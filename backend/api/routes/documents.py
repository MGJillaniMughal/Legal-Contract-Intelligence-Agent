import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import settings
from backend.core.database import get_db
from backend.core.models import DocumentORM, DocumentResponse, DocumentUploadResponse
from backend.rag.ingestion import delete_document_vectors, ingest_document

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/documents", tags=["Documents"])

_MAX_BYTES = settings.max_upload_size_mb * 1024 * 1024


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and ingest a PDF contract",
)
async def upload_document(
    file: UploadFile = File(..., description="PDF contract file to ingest"),
    db: AsyncSession = Depends(get_db),
) -> DocumentUploadResponse:
    """
    Accept a PDF upload, run the full ingestion pipeline, and return a summary.

    - Validates file type (application/pdf) and size (≤ MAX_UPLOAD_SIZE_MB).
    - Extracts text, chunks, embeds, upserts to Pinecone, and persists to PostgreSQL.
    - Returns the new document id for use in subsequent queries.
    """
    if file.content_type not in ("application/pdf", "application/octet-stream"):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Only PDF files are supported.",
        )

    pdf_bytes = await file.read()

    if len(pdf_bytes) > _MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the {settings.max_upload_size_mb} MB limit.",
        )

    if not pdf_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    try:
        summary = await ingest_document(
            pdf_bytes=pdf_bytes,
            filename=file.filename or "unknown.pdf",
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))

    logger.info("Uploaded document: %s", summary)

    return DocumentUploadResponse(
        doc_id=uuid.UUID(summary["doc_id"]),
        filename=summary["filename"],
        total_pages=summary["total_pages"],
        total_chunks=summary["total_chunks"],
        message="Document ingested successfully.",
    )


@router.get(
    "/",
    response_model=list[DocumentResponse],
    summary="List all ingested documents",
)
async def list_documents(
    db: AsyncSession = Depends(get_db),
) -> list[DocumentResponse]:
    """
    Return metadata for every document stored in PostgreSQL,
    ordered by upload_timestamp descending (newest first).
    """
    try:
        result = await db.execute(
            select(DocumentORM).order_by(DocumentORM.upload_timestamp.desc())
        )
        docs = result.scalars().all()
        return [DocumentResponse.model_validate(d) for d in docs]
    except Exception as exc:
        logger.exception("Failed to list documents: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not retrieve document list.",
        )


@router.delete(
    "/{doc_id}",
    status_code=status.HTTP_200_OK,
    summary="Delete a document and all associated vectors",
)
async def delete_document(
    doc_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """
    Delete a document from both Pinecone (vectors) and PostgreSQL (metadata).

    - Removes all Pinecone vectors whose metadata.doc_id matches.
    - Cascades the delete to conversations and messages in PostgreSQL.
    """
    result = await db.execute(
        select(DocumentORM).where(DocumentORM.id == doc_id)
    )
    doc = result.scalar_one_or_none()

    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document {doc_id} not found.",
        )

    try:
        await delete_document_vectors(str(doc_id))
    except RuntimeError as exc:
        logger.error("Pinecone deletion failed for %s: %s", doc_id, exc)
        # Continue to delete PostgreSQL record even if Pinecone fails
        # (vectors may already be absent)

    await db.delete(doc)
    await db.flush()

    logger.info("Deleted document: id=%s filename=%s", doc_id, doc.filename)
    return {"message": f"Document '{doc.filename}' deleted successfully.", "doc_id": str(doc_id)}