import logging
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.database import get_db
from backend.core.models import (
    CitationItem,
    ConversationORM,
    DocumentORM,
    MessageORM,
    QueryRequest,
    QueryResponse,
)
from backend.rag.agent import run_query

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["Query"])


@router.post(
    "/query",
    response_model=QueryResponse,
    summary="Ask a question about a document",
)
async def query_document(
    payload: QueryRequest,
    db: AsyncSession = Depends(get_db),
) -> QueryResponse:
    """
    Run the LangGraph agent against the specified document and return a cited answer.

    - Verifies the document exists in PostgreSQL.
    - Invokes router → retrieval → answer/risk nodes.
    - Persists the user message and assistant response to the conversation history.
    - Returns the answer with structured citation objects.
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

    # ── Ensure conversation record exists ─────────────────────────────────────
    conv_result = await db.execute(
        select(ConversationORM).where(
            ConversationORM.session_id == payload.session_id,
            ConversationORM.document_id == payload.doc_id,
        )
    )
    conversation = conv_result.scalar_one_or_none()

    if conversation is None:
        conversation = ConversationORM(
            id=uuid.uuid4(),
            session_id=payload.session_id,
            document_id=payload.doc_id,
        )
        db.add(conversation)
        await db.flush()

    # ── Run agent ─────────────────────────────────────────────────────────────
    try:
        agent_state = run_query(
            query=payload.query,
            doc_id=str(payload.doc_id),
            filename=doc.filename,
        )
    except Exception as exc:
        logger.exception("Agent execution failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Agent error: {exc}",
        )

    # ── Persist messages ──────────────────────────────────────────────────────
    user_msg = MessageORM(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        role="user",
        content=payload.query,
        citations_json=None,
    )
    db.add(user_msg)

    citations_raw = agent_state.get("citations", [])
    assistant_msg = MessageORM(
        id=uuid.uuid4(),
        conversation_id=conversation.id,
        role="assistant",
        content=agent_state.get("final_answer", ""),
        citations_json=citations_raw,
    )
    db.add(assistant_msg)
    await db.flush()

    # ── Build response ────────────────────────────────────────────────────────
    citations = [
        CitationItem(
            clause_excerpt=c.get("clause_excerpt", ""),
            page_number=c.get("page_number", 0),
            filename=c.get("filename", doc.filename),
        )
        for c in citations_raw
    ]

    return QueryResponse(
        answer=agent_state.get("final_answer", ""),
        citations=citations,
        query_type=agent_state.get("query_type", "general_qa"),
        session_id=payload.session_id,
    )