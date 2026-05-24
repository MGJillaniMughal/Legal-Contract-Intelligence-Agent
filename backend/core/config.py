import os
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central settings object injected throughout the application."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # ── OpenAI ────────────────────────────────────────────────────────────────
    openai_api_key: str
    openai_chat_model: str = "gpt-4o"
    openai_embedding_model: str = "text-embedding-3-large"
    openai_embedding_dimensions: int = 3072  # text-embedding-3-large native dim

    # ── Pinecone ──────────────────────────────────────────────────────────────
    pinecone_api_key: str
    pinecone_index_name: str = "legal-contracts"
    pinecone_environment: str = "us-east-1"

    # ── PostgreSQL ────────────────────────────────────────────────────────────
    database_url: str  # must use +asyncpg driver for async

    # ── App ───────────────────────────────────────────────────────────────────
    secret_key: str
    app_env: str = "development"
    log_level: str = "INFO"

    # ── Ingestion ─────────────────────────────────────────────────────────────
    chunk_size: int = 800
    chunk_overlap: int = 100
    embedding_batch_size: int = 100

    # ── Retrieval ─────────────────────────────────────────────────────────────
    pinecone_top_k: int = 20
    rerank_top_k: int = 5
    cross_encoder_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # ── Upload ────────────────────────────────────────────────────────────────
    max_upload_size_mb: int = 50
    upload_dir: str = "uploads"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached singleton Settings instance."""
    return Settings()


settings = get_settings()