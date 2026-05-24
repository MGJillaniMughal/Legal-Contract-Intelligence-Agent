import uuid
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.core.database import Base


# ══════════════════════════════════════════════════════════════════════════════
# ORM MODELS
# ══════════════════════════════════════════════════════════════════════════════


class DocumentORM(Base):
    """Stores metadata for every ingested document."""

    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    total_pages: Mapped[int] = mapped_column(Integer, nullable=False)
    total_chunks: Mapped[int] = mapped_column(Integer, nullable=False)
    upload_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="processed"
    )  # processing | processed | error

    conversations: Mapped[list["ConversationORM"]] = relationship(
        back_populates="document", cascade="all, delete-orphan"
    )


class ConversationORM(Base):
    """A single chat session tied to one document."""

    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    session_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    document: Mapped["DocumentORM"] = relationship(back_populates="conversations")
    messages: Mapped[list["MessageORM"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )


class MessageORM(Base):
    """Individual message within a conversation."""

    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE")
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    citations_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    conversation: Mapped["ConversationORM"] = relationship(back_populates="messages")


# ══════════════════════════════════════════════════════════════════════════════
# PYDANTIC SCHEMAS
# ══════════════════════════════════════════════════════════════════════════════


class DocumentResponse(BaseModel):
    """Serialised document metadata returned to the client."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    file_hash: str
    total_pages: int
    total_chunks: int
    upload_timestamp: datetime
    status: str


class DocumentUploadResponse(BaseModel):
    """Returned immediately after a successful document upload."""

    doc_id: uuid.UUID
    filename: str
    total_pages: int
    total_chunks: int
    message: str


class QueryRequest(BaseModel):
    """Payload sent by the client to ask a question against a document."""

    query: str = Field(..., min_length=3, max_length=2000)
    doc_id: uuid.UUID
    session_id: str = Field(default_factory=lambda: str(uuid.uuid4()))


class CitationItem(BaseModel):
    """A single source citation attached to an answer."""

    clause_excerpt: str
    page_number: int
    filename: str


class QueryResponse(BaseModel):
    """Full answer payload returned to the client."""

    answer: str
    citations: list[CitationItem]
    query_type: str  # clause_extraction | risk_flagging | comparison | general_qa
    session_id: str


class RiskReportRequest(BaseModel):
    """Payload to request a risk report for a given document."""

    doc_id: uuid.UUID


class RiskReportResponse(BaseModel):
    """Full risk report returned to the client."""

    doc_id: uuid.UUID
    filename: str
    report_markdown: str
    overall_risk: str  # LOW | MEDIUM | HIGH
    generated_at: datetime


class HealthResponse(BaseModel):
    """Health check payload."""

    status: str
    app_env: str
    database: str
    pinecone: str