import logging
from dataclasses import dataclass
from typing import Optional, cast

import fitz  # PyMuPDF

logger = logging.getLogger(__name__)


@dataclass
class PageContent:
    """Holds extracted content for a single PDF page."""

    page_number: int        # 1-indexed
    text: str               # raw extracted text
    char_count: int         # character count after stripping
    word_count: int         # approximate word count
    has_content: bool       # True if page contains non-whitespace text


@dataclass
class DocumentContent:
    """Holds the full extraction result for an entire PDF document."""

    filename: str
    total_pages: int
    pages: list[PageContent]
    total_chars: int
    total_words: int
    empty_pages: list[int]   # 1-indexed list of pages with no extractable text


def extract_pages(pdf_bytes: bytes, filename: str = "document.pdf") -> DocumentContent:
    """
    Extract text from every page of a PDF file using PyMuPDF.

    Text is extracted in reading order. Pages with no extractable text
    (e.g. scanned images without OCR) are tracked in empty_pages.

    Args:
        pdf_bytes: Raw bytes of the PDF file.
        filename:  Original filename used for logging and metadata.

    Returns:
        DocumentContent with per-page text and aggregate statistics.

    Raises:
        RuntimeError: If the PDF cannot be opened or is corrupt.
        ValueError:   If pdf_bytes is empty.
    """
    if not pdf_bytes:
        raise ValueError("pdf_bytes must not be empty.")

    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise RuntimeError(f"Failed to open PDF '{filename}': {exc}") from exc

    pages: list[PageContent] = []
    empty_pages: list[int] = []
    total_chars = 0
    total_words = 0

    try:
        for page_idx in range(len(doc)):
            try:
                page = doc[page_idx]
                raw_text = cast(str, page.get_text("text"))
                clean_text = raw_text.strip()
                char_count = len(clean_text)
                word_count = len(clean_text.split()) if clean_text else 0
                has_content = char_count > 10  # ignore near-empty pages

                page_num = page_idx + 1
                if not has_content:
                    empty_pages.append(page_num)

                pages.append(
                    PageContent(
                        page_number=page_num,
                        text=clean_text,
                        char_count=char_count,
                        word_count=word_count,
                        has_content=has_content,
                    )
                )

                total_chars += char_count
                total_words += word_count

            except Exception as exc:
                logger.warning(
                    "Could not extract text from page %d of '%s': %s",
                    page_idx + 1, filename, exc
                )
                pages.append(
                    PageContent(
                        page_number=page_idx + 1,
                        text="",
                        char_count=0,
                        word_count=0,
                        has_content=False,
                    )
                )
                empty_pages.append(page_idx + 1)

    finally:
        doc.close()

    result = DocumentContent(
        filename=filename,
        total_pages=len(pages),
        pages=pages,
        total_chars=total_chars,
        total_words=total_words,
        empty_pages=empty_pages,
    )

    logger.info(
        "Extracted '%s': %d pages, %d words, %d empty pages.",
        filename, result.total_pages, result.total_words, len(empty_pages),
    )
    return result


def get_page_text(pdf_bytes: bytes, page_number: int) -> Optional[str]:
    """
    Extract text from a single page of a PDF (1-indexed).

    Args:
        pdf_bytes:   Raw bytes of the PDF file.
        page_number: 1-indexed page number to extract.

    Returns:
        Extracted text string, or None if the page has no content.

    Raises:
        ValueError:  If page_number is out of range.
        RuntimeError: If the PDF cannot be opened.
    """
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise RuntimeError(f"Failed to open PDF: {exc}") from exc

    try:
        if page_number < 1 or page_number > len(doc):
            raise ValueError(
                f"page_number {page_number} is out of range "
                f"(document has {len(doc)} pages)."
            )
        page = doc[page_number - 1]
        text = page.get_text("text").strip()
        return text if text else None
    finally:
        doc.close()


def get_pdf_metadata(pdf_bytes: bytes) -> dict:
    """
    Extract document-level metadata from a PDF (author, title, subject, etc.).

    Args:
        pdf_bytes: Raw bytes of the PDF file.

    Returns:
        Dict with metadata fields; empty strings for absent fields.
    """
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        meta = doc.metadata or {}
        page_count = len(doc)
        doc.close()
        return {
            "title":    meta.get("title", ""),
            "author":   meta.get("author", ""),
            "subject":  meta.get("subject", ""),
            "creator":  meta.get("creator", ""),
            "producer": meta.get("producer", ""),
            "pages":    page_count,
        }
    except Exception as exc:
        logger.warning("Could not read PDF metadata: %s", exc)
        return {"title": "", "author": "", "subject": "", "creator": "", "producer": "", "pages": 0}