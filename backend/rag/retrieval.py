import logging
from typing import Any

import numpy as np
from langchain_openai import OpenAIEmbeddings
from pinecone import Pinecone
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder

from backend.core.config import settings

logger = logging.getLogger(__name__)

# ── Module-level singletons (initialised once per worker) ──────────────────────
_embedder: OpenAIEmbeddings | None = None
_cross_encoder: CrossEncoder | None = None
_pinecone_index = None


def _get_embedder() -> OpenAIEmbeddings:
    """Return or initialise the OpenAI embeddings client."""
    global _embedder
    if _embedder is None:
        _embedder = OpenAIEmbeddings(
            model=settings.openai_embedding_model,
            openai_api_key=settings.openai_api_key,
            dimensions=settings.openai_embedding_dimensions,
        )
    return _embedder


def _get_cross_encoder() -> CrossEncoder:
    """Return or initialise the cross-encoder reranking model."""
    global _cross_encoder
    if _cross_encoder is None:
        logger.info("Loading cross-encoder model '%s'...", settings.cross_encoder_model)
        _cross_encoder = CrossEncoder(settings.cross_encoder_model)
        logger.info("Cross-encoder loaded.")
    return _cross_encoder


def _get_pinecone_index():
    """Return or initialise the Pinecone index client."""
    global _pinecone_index
    if _pinecone_index is None:
        pc = Pinecone(api_key=settings.pinecone_api_key)
        _pinecone_index = pc.Index(settings.pinecone_index_name)
    return _pinecone_index


# ── Stage 1 – Dense retrieval ──────────────────────────────────────────────────

def _dense_retrieve(
    query: str, doc_id: str, top_k: int = 20
) -> list[dict[str, Any]]:
    """
    Embed the query and retrieve the top_k most similar chunks from Pinecone,
    filtered to a single document.

    Args:
        query:  User's natural language query.
        doc_id: UUID string of the target document.
        top_k:  Number of results to fetch from Pinecone.

    Returns:
        List of dicts with keys: id, score, text, metadata.
    """
    try:
        embedder = _get_embedder()
        query_vector = embedder.embed_query(query)

        index = _get_pinecone_index()
        response = index.query(
            vector=query_vector,
            top_k=top_k,
            filter={"doc_id": {"$eq": doc_id}},
            include_metadata=True,
        )

        results = []
        for match in response.matches:
            results.append(
                {
                    "id": match.id,
                    "score": match.score,
                    "text": match.metadata.get("text", ""),
                    "metadata": match.metadata,
                }
            )

        logger.debug("Dense retrieval returned %d results for doc_id=%s.", len(results), doc_id)
        return results

    except Exception as exc:
        logger.exception("Dense retrieval failed: %s", exc)
        raise RuntimeError(f"Dense retrieval error: {exc}") from exc


# ── Stage 2 – Sparse retrieval (BM25) ─────────────────────────────────────────

def _sparse_retrieve(
    query: str, corpus_chunks: list[dict[str, Any]], top_k: int = 20
) -> list[dict[str, Any]]:
    """
    Run BM25 over the provided corpus of chunks and return the top_k matches.

    Args:
        query:         User's natural language query.
        corpus_chunks: List of chunk dicts (must have "text" key).
        top_k:         Number of BM25 results to return.

    Returns:
        List of chunk dicts sorted by BM25 score descending, with "bm25_score" added.
    """
    if not corpus_chunks:
        return []

    try:
        tokenised_corpus = [chunk["text"].lower().split() for chunk in corpus_chunks]
        bm25 = BM25Okapi(tokenised_corpus)
        tokenised_query = query.lower().split()
        scores = bm25.get_scores(tokenised_query)

        scored = [
            {**chunk, "bm25_score": float(scores[i])}
            for i, chunk in enumerate(corpus_chunks)
        ]
        scored.sort(key=lambda x: x["bm25_score"], reverse=True)
        top = scored[:top_k]

        logger.debug("BM25 retrieval returned %d results.", len(top))
        return top

    except Exception as exc:
        logger.exception("BM25 retrieval failed: %s", exc)
        raise RuntimeError(f"BM25 retrieval error: {exc}") from exc


# ── Stage 3 – Reciprocal Rank Fusion ──────────────────────────────────────────

def _reciprocal_rank_fusion(
    dense_results: list[dict[str, Any]],
    sparse_results: list[dict[str, Any]],
    k: int = 60,
) -> list[dict[str, Any]]:
    """
    Merge dense and sparse ranked lists using Reciprocal Rank Fusion (RRF).

    RRF score = sum(1 / (k + rank_i)) across all lists where the item appears.
    Items that appear in both lists are boosted.

    Args:
        dense_results:  Ranked list from Pinecone.
        sparse_results: Ranked list from BM25.
        k:              RRF smoothing constant (default 60 per the original paper).

    Returns:
        Unified list sorted by RRF score descending, deduplicated by chunk text.
    """
    rrf_scores: dict[str, float] = {}
    chunk_map: dict[str, dict[str, Any]] = {}

    for rank, item in enumerate(dense_results, start=1):
        cid = item["id"]
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (k + rank)
        chunk_map[cid] = item

    for rank, item in enumerate(sparse_results, start=1):
        # BM25 items may not have a Pinecone vector id; use chunk_index as key
        cid = item.get("id") or f"bm25_{item['metadata']['chunk_index']}"
        rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (k + rank)
        if cid not in chunk_map:
            chunk_map[cid] = {**item, "id": cid}

    fused = sorted(chunk_map.values(), key=lambda x: rrf_scores[x["id"]], reverse=True)
    logger.debug("RRF fusion produced %d unique candidates.", len(fused))
    return fused


# ── Stage 4 – Cross-encoder reranking ─────────────────────────────────────────

def _rerank(
    query: str,
    candidates: list[dict[str, Any]],
    top_k: int = 5,
) -> list[dict[str, Any]]:
    """
    Score each candidate chunk against the query using a cross-encoder and
    return the top_k highest-scoring chunks.

    Args:
        query:      User query string.
        candidates: Candidate chunks from RRF (must have "text" key).
        top_k:      Number of final results to return.

    Returns:
        Top-k reranked chunks with "rerank_score" added.
    """
    if not candidates:
        return []

    try:
        cross_encoder = _get_cross_encoder()
        pairs = [(query, c["text"]) for c in candidates]
        scores = cross_encoder.predict(pairs)

        for chunk, score in zip(candidates, scores):
            chunk["rerank_score"] = float(score)

        candidates.sort(key=lambda x: x["rerank_score"], reverse=True)
        top = candidates[:top_k]

        logger.debug("Cross-encoder reranking done; returning top %d chunks.", len(top))
        return top

    except Exception as exc:
        logger.exception("Reranking failed: %s", exc)
        raise RuntimeError(f"Reranking error: {exc}") from exc


# ── Public entry point ──────────────────────────────────────────────────────────

def hybrid_retrieve(query: str, doc_id: str) -> list[dict[str, Any]]:
    """
    Full hybrid retrieval pipeline for a single query against one document.

    Pipeline:
      1. Dense retrieval from Pinecone (top 20)
      2. BM25 sparse retrieval over the dense result set
      3. Reciprocal Rank Fusion to merge both lists
      4. Cross-encoder reranking; return top 5

    Args:
        query:  User's natural language query.
        doc_id: UUID string of the document to search within.

    Returns:
        List of up to 5 chunk dicts, each with keys:
          id, text, metadata (filename, page_number, chunk_index, ...), rerank_score
    """
    logger.info("Hybrid retrieval start: doc_id=%s query='%s'", doc_id, query[:80])

    # Stage 1 – dense
    dense_results = _dense_retrieve(query, doc_id, top_k=settings.pinecone_top_k)

    if not dense_results:
        logger.warning("Dense retrieval returned no results for doc_id=%s.", doc_id)
        return []

    # Stage 2 – sparse (BM25 over the dense pool — avoids a full corpus scan)
    sparse_results = _sparse_retrieve(query, dense_results, top_k=settings.pinecone_top_k)

    # Stage 3 – RRF fusion
    fused = _reciprocal_rank_fusion(dense_results, sparse_results)

    # Stage 4 – cross-encoder rerank
    final = _rerank(query, fused, top_k=settings.rerank_top_k)

    logger.info(
        "Hybrid retrieval complete: %d chunks returned for doc_id=%s.", len(final), doc_id
    )
    return final