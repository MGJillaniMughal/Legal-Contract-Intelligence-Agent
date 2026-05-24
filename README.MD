<div align="center">

<img src="https://img.shields.io/badge/Jillani%20SofTech-Enterprise%20AI-4f6ef7?style=for-the-badge&logo=brain&logoColor=white" />

# ⚖️ Legal Contract Intelligence Agent

### Production-Grade Agentic RAG System for Legal Document Analysis

[![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688?style=flat-square&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agentic%20RAG-FF6B35?style=flat-square&logo=chainlink&logoColor=white)](https://langchain-ai.github.io/langgraph)
[![GPT-4o](https://img.shields.io/badge/GPT--4o-OpenAI-412991?style=flat-square&logo=openai&logoColor=white)](https://openai.com)
[![Pinecone](https://img.shields.io/badge/Pinecone-Vector%20DB-00C4B4?style=flat-square&logo=pinecone&logoColor=white)](https://pinecone.io)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=flat-square&logo=postgresql&logoColor=white)](https://postgresql.org)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)](https://docker.com)
[![License](https://img.shields.io/badge/License-MIT-22c55e?style=flat-square)](LICENSE)

**Built by [Jillani SofTech](https://jillanisoftech.com) · Enterprise AI Engineering**

[🚀 Quick Start](#-quick-start) · [✨ Features](#-features) · [🏗️ Architecture](#-architecture) · [📡 API Docs](#-api-reference) · [🐳 Docker](#-docker-deployment)

---

![Legal Contract Intelligence Agent UI](https://i.imgur.com/placeholder-screenshot.png)
*Replace with an actual screenshot of your running UI*

</div>

---

## 📌 What Is This?

The **Legal Contract Intelligence Agent** is a full-stack, production-ready AI system that ingests legal contracts, NDAs, and policy documents — then lets you **chat with them**, **extract specific clauses**, **flag risky terms**, and **generate structured risk summary reports** with exact page-level citations.

Built on a **Hybrid RAG pipeline** (BM25 + dense embeddings + cross-encoder reranking) orchestrated by a **stateful LangGraph agent**, this system delivers the accuracy and citation transparency that legal work demands.

> ⚠️ **Not a toy demo.** Every component is production-grade: async FastAPI, Pinecone serverless, PostgreSQL persistence, Docker deployment, and a custom dark-theme SPA frontend — no Streamlit.

---

## ✨ Features

| Feature | Description |
|---|---|
| 📄 **PDF Ingestion** | Page-by-page extraction via PyMuPDF, chunked with overlap, embedded with `text-embedding-3-large` |
| 🔍 **Hybrid Retrieval** | BM25 sparse + Pinecone dense search fused via Reciprocal Rank Fusion (RRF) |
| 🧠 **Cross-Encoder Reranking** | `ms-marco-MiniLM-L-6-v2` reranks top-20 candidates to top-5 with precision |
| 🤖 **LangGraph Agent** | Stateful 5-node agent with automatic query routing (clause extraction, risk flagging, comparison, QA) |
| 📋 **Risk Reports** | Structured HIGH / MEDIUM / LOW risk scoring with exact clause excerpts and page citations |
| 💬 **Chat Interface** | Real-time conversational Q&A with collapsible citation pills per answer |
| 🗄️ **Full Persistence** | PostgreSQL stores conversation history, document metadata, and message citations as JSON |
| 🐳 **Docker Ready** | Single `docker compose up` spins up backend + PostgreSQL with health checks |
| 🎨 **Custom SPA** | Dark-theme HTML/CSS/JS single-page app — no UI framework dependencies |

---

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                     CLIENT  (SPA Frontend)                      │
│            HTML · CSS · Vanilla JS  ·  Port 8000/               │
└─────────────────────┬───────────────────────────────────────────┘
                      │  fetch() REST calls
┌─────────────────────▼───────────────────────────────────────────┐
│                   FastAPI  Backend  (Port 8000)                 │
│   /api/documents   /api/query   /api/reports   /api/health      │
└──────┬──────────────────┬────────────────────┬──────────────────┘
       │                  │                    │
┌──────▼──────┐  ┌────────▼────────┐   ┌───────▼────────┐
│  Ingestion  │  │  LangGraph      │   │  PostgreSQL    │
│  Pipeline   │  │  Agent          │   │  (Metadata +   │
│             │  │                 │   │   History)     │
│  PyMuPDF    │  │  router_node    │   └────────────────┘
│  Chunker    │  │  retrieval_node │
│  Embedder   │  │  answer_node    │
│  Pinecone   │  │  risk_node      │
│  Upsert     │  │  report_node    │
└──────┬──────┘  └────────┬────────┘
       │                  │
┌──────▼──────────────────▼────────┐
│         Retrieval Pipeline       │
│                                  │
│  1. Dense  →  Pinecone top-20    │
│  2. Sparse →  BM25  top-20       │
│  3. Fusion →  RRF merge          │
│  4. Rerank →  CrossEncoder top-5 │
└──────────────────────────────────┘
```

### Agent State Machine

```
[User Query]
     │
     ▼
 router_node ──────────────────────────────────────┐
     │                                             │
     │ clause_extraction / comparison / general_qa │ risk_flagging
     ▼                                             ▼
 retrieval_node                            retrieval_node
     │                                             │
     ▼                                             ▼
 answer_node                                  risk_node
     │                                             │
     ▼                                             ▼
  [Answer + Citations]                      [Risk Flags + Report]
```

---

## 🗂️ Project Structure

```
legal-contract-agent/
├── backend/
│   ├── main.py                    # FastAPI app, lifespan, StaticFiles
│   ├── api/routes/
│   │   ├── documents.py           # Upload / list / delete endpoints
│   │   ├── query.py               # POST /api/query — LangGraph agent
│   │   └── reports.py             # POST /api/reports/risk
│   ├── core/
│   │   ├── config.py              # Pydantic-settings singleton
│   │   ├── database.py            # Async SQLAlchemy engine + get_db
│   │   └── models.py              # ORM models + Pydantic v2 schemas
│   ├── rag/
│   │   ├── ingestion.py           # Full ingestion pipeline
│   │   ├── retrieval.py           # Hybrid BM25 + dense + RRF + reranker
│   │   ├── agent.py               # LangGraph 5-node stateful agent
│   │   └── prompts.py             # All LLM prompt templates
│   └── utils/
│       ├── pdf_parser.py          # PyMuPDF extraction utilities
│       └── citation_builder.py    # Citation formatting helpers
├── frontend/
│   └── index.html                 # Full SPA (HTML + CSS + JS, single file)
├── docker-compose.yml
├── Dockerfile.backend
├── requirements.txt
└── .env.example
```

---

## ⚙️ Tech Stack

| Layer | Technology |
|---|---|
| **LLM** | OpenAI GPT-4o |
| **Embeddings** | OpenAI `text-embedding-3-large` (3072 dims) |
| **Vector Database** | Pinecone Serverless (us-east-1, cosine) |
| **Sparse Retrieval** | BM25 via `rank-bm25` |
| **Reranker** | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| **Agent Orchestration** | LangGraph (stateful graph) |
| **Backend Framework** | FastAPI + Uvicorn (async) |
| **Database** | PostgreSQL 16 + SQLAlchemy (async) |
| **PDF Parsing** | PyMuPDF (fitz) |
| **Frontend** | Pure HTML / CSS / Vanilla JS (SPA) |
| **Deployment** | Docker + Docker Compose |
| **Config** | pydantic-settings + python-dotenv |

---

## 🚀 Quick Start

### Prerequisites

- Python 3.13+
- Docker + Docker Compose (for containerised setup)
- OpenAI API key
- Pinecone API key (free tier works)

### Option A — Docker (Recommended)

```bash
# 1. Clone the repository
git clone https://github.com/jillanisoftech/legal-contract-agent.git
cd legal-contract-agent

# 2. Configure environment
cp .env.example .env
# Open .env and fill in your API keys

# 3. Launch everything
docker compose up --build

# App:      http://localhost:8000
# API docs: http://localhost:8000/api/docs
```

### Option B — Local Development

```bash
# 1. Create and activate virtual environment
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Configure environment
cp .env.example .env
# Fill in OPENAI_API_KEY, PINECONE_API_KEY, DATABASE_URL, SECRET_KEY

# 4. Ensure PostgreSQL is running, then start the server
uvicorn backend.main:app --reload --port 8000

# App:      http://localhost:8000
# API docs: http://localhost:8000/api/docs
```

---

## 🔑 Environment Variables

Copy `.env.example` to `.env` and fill in all values:

```env
# OpenAI
OPENAI_API_KEY=sk-...

# Pinecone
PINECONE_API_KEY=...
PINECONE_INDEX_NAME=legal-contracts
PINECONE_ENVIRONMENT=us-east-1

# PostgreSQL
DATABASE_URL=postgresql+asyncpg://legaluser:legalpass@localhost:5432/legalrag

# App
SECRET_KEY=your-long-random-secret-key
APP_ENV=development
LOG_LEVEL=INFO
```

---

## 📡 API Reference

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/documents/upload` | Upload a PDF — triggers full ingestion pipeline |
| `GET` | `/api/documents/` | List all ingested documents |
| `DELETE` | `/api/documents/{doc_id}` | Delete document from Pinecone + PostgreSQL |
| `POST` | `/api/query` | Ask a question against a document |
| `POST` | `/api/reports/risk` | Generate a full risk report for a document |
| `GET` | `/api/health` | Health check (DB + Pinecone status) |

### Example: Query Request

```json
POST /api/query
{
  "query": "What are the termination clauses?",
  "doc_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "session_id": "session-abc-123"
}
```

### Example: Query Response

```json
{
  "answer": "The contract contains two termination provisions...",
  "citations": [
    {
      "clause_excerpt": "Service Provider may terminate this agreement...",
      "page_number": 12,
      "filename": "Service_Agreement_2024.pdf"
    }
  ],
  "query_type": "clause_extraction",
  "session_id": "session-abc-123"
}
```

---

## 🐳 Docker Deployment

```yaml
# docker-compose.yml includes:
services:
  postgres:   # PostgreSQL 16 with health check + persistent volume
  backend:    # FastAPI on port 8000, serves frontend via StaticFiles
```

```bash
# Start all services
docker compose up --build -d

# Check logs
docker compose logs -f backend

# Stop everything
docker compose down

# Wipe database volume (full reset)
docker compose down -v
```

---

## 🗄️ Database Schema

```sql
-- Document metadata
CREATE TABLE documents (
  id               UUID PRIMARY KEY,
  filename         VARCHAR(512),
  file_hash        VARCHAR(64) UNIQUE,
  total_pages      INTEGER,
  total_chunks     INTEGER,
  upload_timestamp TIMESTAMPTZ DEFAULT NOW(),
  status           VARCHAR(32)
);

-- Conversation sessions
CREATE TABLE conversations (
  id          UUID PRIMARY KEY,
  session_id  VARCHAR(128),
  document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
  created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- Individual messages
CREATE TABLE messages (
  id              UUID PRIMARY KEY,
  conversation_id UUID REFERENCES conversations(id) ON DELETE CASCADE,
  role            VARCHAR(16),
  content         TEXT,
  citations_json  JSONB,
  created_at      TIMESTAMPTZ DEFAULT NOW()
);
```

---

## 🧠 How the Agent Works

1. **Upload** — PDF is extracted page-by-page using PyMuPDF, split into 800-char chunks with 100-char overlap, embedded with `text-embedding-3-large`, and upserted to Pinecone with full metadata (filename, page number, chunk index, timestamp).

2. **Query Routing** — The `router_node` classifies every incoming query into one of four types: `clause_extraction`, `risk_flagging`, `comparison`, or `general_qa`.

3. **Hybrid Retrieval** — `retrieval_node` runs dense vector search (Pinecone top-20) + BM25 over the result pool, fuses both ranked lists with Reciprocal Rank Fusion, then reranks the top-20 candidates using a cross-encoder to return the 5 most relevant chunks.

4. **Answer Generation** — `answer_node` (for QA/extraction) or `risk_node` (for risk analysis) generates a cited answer using GPT-4o with the retrieved context.

5. **Report Generation** — `report_node` produces a full structured Markdown risk report with HIGH / MEDIUM / LOW clause scoring, exact excerpts, page numbers, and 5 actionable recommendations.

---

## 🤝 About Jillani SofTech

<div align="center">

**[Jillani SofTech](https://jillanisoftech.com)** is an Enterprise AI Engineering company specialising in building production-grade AI agents, RAG systems, and intelligent automation solutions for businesses worldwide.

We are a **Top Rated Plus** freelance AI engineering firm on Upwork, trusted by clients across legal, finance, healthcare, and SaaS industries to deliver robust, scalable AI systems — not prototypes.

**What we build:**
- 🤖 Agentic AI Systems (LangGraph, CrewAI, AutoGen)
- 🔍 RAG & Knowledge Base Pipelines
- ⚙️ LLM Fine-tuning & Deployment
- 🏗️ AI-powered SaaS Products
- 📊 Intelligent Document Processing

📧 **Contact:** [m.g.jillani@jillanisoftech.com](mailto:m.g.jillani@jillanisoftech.com)
🌐 **Website:** [jillanisoftech.com](https://jillanisoftech.com)
💼 **Upwork:** [Top Rated Plus Profile](https://www.upwork.com/freelancers/jillanisoftech)
🔗 **LinkedIn:** [Jillani SofTech](https://linkedin.com/company/jillanisoftech)

</div>

---

## 📄 License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.

---

<div align="center">

**Built with ❤️ by [Muhammad Ghulam Jillani](https://www.linkedin.com/in/jillanisofttech/) · [Jillani SofTech](https://jillanisoftech.com)**

⭐ If this project helped you, please give it a star — it means the world!

</div>