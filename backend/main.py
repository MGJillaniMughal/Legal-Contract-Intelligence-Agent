import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pinecone import Pinecone

from backend.api.routes import documents, query, reports
from backend.core.config import settings
from backend.core.database import init_db

# ── Logging setup ──────────────────────────────────────────────────────────────
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

# ── Upload directory ───────────────────────────────────────────────────────────
os.makedirs(settings.upload_dir, exist_ok=True)


# ── Lifespan (startup / shutdown) ──────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Run startup tasks before the server begins accepting requests."""
    logger.info("Starting Legal Contract Intelligence Agent...")
    await init_db()
    logger.info("Database ready.")
    yield
    logger.info("Shutting down...")


# ── App factory ────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Legal Contract Intelligence Agent",
    description="Agentic RAG system for legal contract analysis — by Jillani SofTech",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
)

# ── CORS ───────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],      # tighten in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── API Routers ────────────────────────────────────────────────────────────────
app.include_router(documents.router)
app.include_router(query.router)
app.include_router(reports.router)


# ── Health check ───────────────────────────────────────────────────────────────
@app.get("/api/health", tags=["Health"])
async def health_check() -> dict:
    """
    Lightweight health check that verifies database and Pinecone connectivity.
    Returns a JSON object with status fields.
    """
    from sqlalchemy import text
    from backend.core.database import AsyncSessionLocal

    db_status = "ok"
    pinecone_status = "ok"

    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
    except Exception as exc:
        logger.error("DB health check failed: %s", exc)
        db_status = f"error: {exc}"

    try:
        pc = Pinecone(api_key=settings.pinecone_api_key)
        pc.list_indexes()
    except Exception as exc:
        logger.error("Pinecone health check failed: %s", exc)
        pinecone_status = f"error: {exc}"

    return {
        "status": "ok" if db_status == "ok" and pinecone_status == "ok" else "degraded",
        "app_env": settings.app_env,
        "database": db_status,
        "pinecone": pinecone_status,
    }


# ── Static files (frontend) ────────────────────────────────────────────────────
FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")

if os.path.isdir(FRONTEND_DIR):
    app.mount(
        "/static",
        StaticFiles(directory=FRONTEND_DIR),
        name="static",
    )

    @app.get("/", include_in_schema=False)
    async def serve_index():
        """Serve the single-page frontend application."""
        index_path = os.path.join(FRONTEND_DIR, "index.html")
        return FileResponse(index_path, media_type="text/html")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def catch_all(full_path: str):
        """Return index.html for any non-API path (SPA client-side routing)."""
        if full_path.startswith("api/"):
            from fastapi import HTTPException
            raise HTTPException(status_code=404)
        index_path = os.path.join(FRONTEND_DIR, "index.html")
        return FileResponse(index_path, media_type="text/html")