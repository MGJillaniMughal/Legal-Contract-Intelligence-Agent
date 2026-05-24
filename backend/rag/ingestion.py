import hashlib
import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pinecone import Pinecone, ServerlessSpec
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import settings
from backend.core.models import DocumentORM

logger = logging.getLogger(__name__)


# ── Pinecone client (module-level singleton) ────────────────────────────────────
def _get_pinecone_index():
    """Initialise and return the Pinecone index, creating it if absent."""
    pc = Pinecone(api_key=settings.pinecone_api_key)
    existing = [idx.name for idx in pc.list_indexes()]

    if settings.pinecone_index_name not in existing:
        logger.info("Creating Pinecone index '%s'...", settings.pinecone_index_name)
        pc.create_index(
            name=settings.pinecone_index_name,
            dimension=settings.openai_embedding_dimensions,
            metric="cosine",
            spec=ServerlessSpec(cloud="aws", region=settings.pinecone_environment),
        )
        logger.info("Pinecone index created.")

    return pc.Index(settings.pinecone_index_name)


# ── Helpers ─────────────────────────────────────────────────────────────────────

def _hash_file(content: bytes) -> str:
    """Return the SHA-256 hex digest of file content."""
    return hashlib.sha256(content).hexdigest()


def _extract_pages(pdf_bytes: bytes) -> list[dict[str, Any]]:
    """
    Extract text from every page of a PDF using PyMuPDF.

    Returns a list of dicts:
      { "page_number": int (1-indexed), "text": str }
    """
    pages = []
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        for page_idx in range(len(doc)):
            page = doc[page_idx]
            text = page.get_text("text").strip()
            if text:
                pages.append({"page_number": page_idx + 1, "text": text})
        doc.close()
    except Exception as exc:
        logger.exception("PDF text extraction failed: %s", exc)
        raise RuntimeError(f"Failed to extract text from PDF: {exc}") from exc

    logger.info("Extracted text from %d pages.", len(pages))
    return pages


def _chunk_pages(
    pages: list[dict[str, Any]], filename: str, document_type: str
) -> list[dict[str, Any]]:
    """
    Split page texts into overlapping chunks and attach rich metadata.

    Returns a list of dicts:
      { "text": str, "metadata": { filename, page_number, chunk_index, upload_timestamp, document_type } }
    """
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        separators=["\n\n", "\n", ".", " ", ""],
    )

    chunks = []
    chunk_index = 0
    timestamp = datetime.now(timezone.utc).isoformat()

    for page in pages:
        page_chunks = splitter.split_text(page["text"])
        for chunk_text in page_chunks:
            if chunk_text.strip():
                chunks.append(
                    {
                        "text": chunk_text.strip(),
                        "metadata": {
                            "filename": filename,
                            "page_number": page["page_number"],
                            "chunk_index": chunk_index,
                            "upload_timestamp": timestamp,
                            "document_type": document_type,
                        },
                    }
                )
                chunk_index += 1

    logger.info("Created %d chunks from %d pages.", len(chunks), len(pages))
    return chunks


def _embed_chunks(chunks: list[dict[str, Any]]) -> list[list[float]]:
    """
    Generate embeddings for all chunks using OpenAI text-embedding-3-large.
    Processes in batches to stay within API limits.
    """
    embedder = OpenAIEmbeddings(
        model=settings.openai_embedding_model,
        openai_api_key=settings.openai_api_key,
        dimensions=settings.openai_embedding_dimensions,
    )

    texts = [c["text"] for c in chunks]
    all_embeddings: list[list[float]] = []
    batch_size = settings.embedding_batch_size

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        try:
            batch_embeddings = embedder.embed_documents(batch)
            all_embeddings.extend(batch_embeddings)
            logger.debug("Embedded batch %d/%d.", i // batch_size + 1, -(-len(texts) // batch_size))
        except Exception as exc:
            logger.exception("Embedding batch %d failed: %s", i // batch_size, exc)
            raise RuntimeError(f"Embedding generation failed: {exc}") from exc

    return all_embeddings


def _upsert_to_pinecone(
    index,
    doc_id: str,
    chunks: list[dict[str, Any]],
    embeddings: list[list[float]],
) -> None:
    """
    Upsert chunk vectors with metadata to Pinecone in batches of 100.
    Each vector ID is formatted as  {doc_id}#{chunk_index}.
    """
    vectors = []
    for chunk, embedding in zip(chunks, embeddings):
        chunk_index = chunk["metadata"]["chunk_index"]
        vector_id = f"{doc_id}#{chunk_index}"
        vectors.append(
            {
                "id": vector_id,
                "values": embedding,
                "metadata": {**chunk["metadata"], "text": chunk["text"], "doc_id": doc_id},
            }
        )

    batch_size = 100
    for i in range(0, len(vectors), batch_size):
        batch = vectors[i : i + batch_size]
        try:
            index.upsert(vectors=batch)
            logger.debug("Upserted %d vectors to Pinecone.", len(batch))
        except Exception as exc:
            logger.exception("Pinecone upsert failed at batch %d: %s", i // batch_size, exc)
            raise RuntimeError(f"Pinecone upsert failed: {exc}") from exc

    logger.info("Upserted %d vectors to Pinecone for doc_id=%s.", len(vectors), doc_id)


async def _save_document_record(
    db: AsyncSession,
    doc_id: uuid.UUID,
    filename: str,
    file_hash: str,
    total_pages: int,
    total_chunks: int,
) -> DocumentORM:
    """
    Persist document metadata to PostgreSQL.
    Returns the created DocumentORM instance.
    """
    doc = DocumentORM(
        id=doc_id,
        filename=filename,
        file_hash=file_hash,
        total_pages=total_pages,
        total_chunks=total_chunks,
        status="processed",
    )
    db.add(doc)
    await db.flush()
    logger.info("Saved document record: id=%s filename=%s", doc_id, filename)
    return doc


# ── Public entry point ──────────────────────────────────────────────────────────

async def ingest_document(
    pdf_bytes: bytes,
    filename: str,
    db: AsyncSession,
    document_type: str = "contract",
) -> dict[str, Any]:
    """
    Full ingestion pipeline:
      1. Hash the file to detect duplicates
      2. Extract text page by page
      3. Chunk with overlap
      4. Embed in batches
      5. Upsert to Pinecone
      6. Store metadata in PostgreSQL
      7. Return summary dict

    Args:
        pdf_bytes:      Raw bytes of the uploaded PDF file.
        filename:       Original filename of the uploaded file.
        db:             Async SQLAlchemy session (injected by FastAPI).
        document_type:  Type tag stored in metadata (default "contract").

    Returns:
        dict with keys: doc_id, filename, total_pages, total_chunks, status
    """
    logger.info("Starting ingestion for '%s'...", filename)

    file_hash = _hash_file(pdf_bytes)
    doc_id = uuid.uuid4()

    # Step 1 – extract pages
    pages = _extract_pages(pdf_bytes)
    if not pages:
        raise ValueError("No extractable text found in the uploaded PDF.")

    total_pages = max(p["page_number"] for p in pages)

    # Step 2 – chunk
    chunks = _chunk_pages(pages, filename, document_type)
    if not chunks:
        raise ValueError("Chunking produced no output. The document may be empty.")

    # Step 3 – embed
    embeddings = _embed_chunks(chunks)

    # Step 4 – upsert to Pinecone
    index = _get_pinecone_index()
    _upsert_to_pinecone(index, str(doc_id), chunks, embeddings)

    # Step 5 – persist to PostgreSQL
    await _save_document_record(
        db,
        doc_id=doc_id,
        filename=filename,
        file_hash=file_hash,
        total_pages=total_pages,
        total_chunks=len(chunks),
    )

    summary = {
        "doc_id": str(doc_id),
        "filename": filename,
        "total_pages": total_pages,
        "total_chunks": len(chunks),
        "status": "processed",
    }
    logger.info("Ingestion complete: %s", summary)
    return summary


async def delete_document_vectors(doc_id: str) -> None:
    """
    Delete all Pinecone vectors belonging to a given document.
    Uses metadata filter on doc_id to locate the vectors.

    Args:
        doc_id: UUID string of the document to delete.
    """
    try:
        index = _get_pinecone_index()
        # Pinecone serverless supports delete by metadata filter
        index.delete(filter={"doc_id": {"$eq": doc_id}})
        logger.info("Deleted Pinecone vectors for doc_id=%s.", doc_id)
    except Exception as exc:
        logger.exception("Failed to delete Pinecone vectors for doc_id=%s: %s", doc_id, exc)
        raise RuntimeError(f"Vector deletion failed: {exc}") from exc