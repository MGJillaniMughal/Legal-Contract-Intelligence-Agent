import logging
import re
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.database import get_db
from backend.core.models import DocumentORM, RiskReportRequest, RiskReportResponse
from backend.rag.agent import run_risk_report

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/reports", tags=["Reports"])

_RISK_SCORE_RE = re.compile(
    r"Overall Risk Score[:\s*_]+(?:\*\*)?(LOW|MEDIUM|HIGH)(?:\*\*)?", re.IGNORECASE
)


def _extract_overall_risk(markdown: str) -> str:
    """
    Parse the overall risk level from the generated Markdown report.
    Falls back to 'MEDIUM' if the pattern is not found.

    Args:
        markdown: Full Markdown text of the risk report.

    Returns:
        One of: LOW | MEDIUM | HIGH
    """
    match = _RISK_SCORE_RE.search(markdown)
    if match:
        return match.group(1).upper()
    return "MEDIUM"


@router.post(
    "/risk",
    response_model=RiskReportResponse,
    summary="Generate a full risk report for a document",
)
async def generate_risk_report(
    payload: RiskReportRequest,
    db: AsyncSession = Depends(get_db),
) -> RiskReportResponse:
    """
    Trigger a full-document risk scan and return a structured Markdown report.

    - Verifies the document exists in PostgreSQL.
    - Runs a broad retrieval query to surface risky clauses across the entire document.
    - Invokes the risk_node then report_node to produce the Markdown report.
    - Extracts the overall risk score from the report text.
    """
    # ── Validate document ─────────────────────────────────────────────────────
    result = await db.execute(
        select(DocumentORM).where(DocumentORM.id == payload.doc_id)
    )
    doc = result.scalar_one_or_none()

    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document {payload.doc_id} not found.",
        )

    # ── Run report pipeline ───────────────────────────────────────────────────
    try:
        agent_state = run_risk_report(
            doc_id=str(payload.doc_id),
            filename=doc.filename,
        )
    except Exception as exc:
        logger.exception("Risk report generation failed for doc_id=%s: %s", payload.doc_id, exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Report generation error: {exc}",
        )

    report_markdown = agent_state.get("report_markdown", "")
    overall_risk = _extract_overall_risk(report_markdown)

    logger.info(
        "Risk report generated for doc_id=%s overall_risk=%s", payload.doc_id, overall_risk
    )

    return RiskReportResponse(
        doc_id=payload.doc_id,
        filename=doc.filename,
        report_markdown=report_markdown,
        overall_risk=overall_risk,
        generated_at=datetime.now(timezone.utc),
    )