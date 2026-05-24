
import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class Citation:
    """A single source citation derived from a retrieved chunk."""

    clause_excerpt: str     # short excerpt (≤ 120 chars) identifying the clause
    page_number: int        # 1-indexed page in the source document
    filename: str           # original filename of the source document
    chunk_index: int        # position of chunk within the document
    relevance_score: float  # reranker confidence score (0–1 range approx.)


def build_citations(chunks: list[dict[str, Any]]) -> list[Citation]:
    """
    Convert a list of retrieved and reranked chunk dicts into Citation objects.

    Each chunk dict is expected to have:
      - text       : str   — the chunk's raw text
      - metadata   : dict  — must contain filename, page_number, chunk_index
      - rerank_score (optional) : float

    Args:
        chunks: List of chunk dicts from the retrieval pipeline.

    Returns:
        Deduplicated list of Citation objects, one per unique (page, filename) pair,
        ordered by relevance score descending.
    """
    if not chunks:
        return []

    citations: list[Citation] = []
    seen: set[tuple[str, int]] = set()   # (filename, page_number) dedup key

    for chunk in chunks:
        try:
            meta = chunk.get("metadata", {})
            filename    = meta.get("filename", "unknown.pdf")
            page_number = int(meta.get("page_number", 0))
            chunk_index = int(meta.get("chunk_index", 0))
            score       = float(chunk.get("rerank_score", 0.0))
            text        = chunk.get("text", "")

            dedup_key = (filename, page_number)
            if dedup_key in seen:
                continue
            seen.add(dedup_key)

            excerpt = _make_excerpt(text)
            citations.append(
                Citation(
                    clause_excerpt=excerpt,
                    page_number=page_number,
                    filename=filename,
                    chunk_index=chunk_index,
                    relevance_score=score,
                )
            )
        except Exception as exc:
            logger.warning("Skipped malformed chunk during citation build: %s", exc)

    # Sort by relevance descending
    citations.sort(key=lambda c: c.relevance_score, reverse=True)
    return citations


def format_citations_block(citations: list[Citation]) -> str:
    """
    Render a "Sources:" block suitable for appending to an LLM answer.

    Format:
        Sources:
        - [Excerpt text], Page 3, contract.pdf
        - [Excerpt text], Page 7, contract.pdf

    Args:
        citations: List of Citation objects.

    Returns:
        Formatted multi-line string starting with "Sources:\\n".
        Returns empty string if citations list is empty.
    """
    if not citations:
        return ""

    lines = ["Sources:"]
    for c in citations:
        lines.append(f"- {c.clause_excerpt}, Page {c.page_number}, {c.filename}")

    return "\n".join(lines)


def citations_to_dict(citations: list[Citation]) -> list[dict[str, Any]]:
    """
    Serialise a list of Citation objects to plain dicts for JSON storage
    and API response serialisation.

    Args:
        citations: List of Citation objects.

    Returns:
        List of dicts with keys: clause_excerpt, page_number, filename,
        chunk_index, relevance_score.
    """
    return [
        {
            "clause_excerpt":  c.clause_excerpt,
            "page_number":     c.page_number,
            "filename":        c.filename,
            "chunk_index":     c.chunk_index,
            "relevance_score": round(c.relevance_score, 4),
        }
        for c in citations
    ]


def _make_excerpt(text: str, max_len: int = 120) -> str:
    """
    Create a short, clean excerpt from chunk text for use in citations.
    Takes the first sentence or first max_len characters, whichever is shorter.

    Args:
        text:    Full chunk text.
        max_len: Maximum character length of the excerpt.

    Returns:
        Clean excerpt string ending with "…" if truncated.
    """
    if not text:
        return "(no excerpt)"

    text = text.strip().replace("\n", " ")

    # Try to cut at the first sentence boundary
    for sep in (".", ";\n", ";"):
        idx = text.find(sep)
        if 20 < idx <= max_len:
            return text[: idx + 1].strip()

    if len(text) <= max_len:
        return text

    return text[:max_len].rstrip() + "…"