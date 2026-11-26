# Internal AI Knowledge Assistant – Enterprise RAG Platform

A production-grade, secure, web-based Retrieval-Augmented Generation (RAG) platform that enables organizations to upload, process, index, and query internal documents (PDF, DOCX) through an intelligent natural-language assistant with strict source citations and zero hallucination policies.

---

## 🌟 Key Features

### 🏢 1. Administrator Portal
- **Executive Dashboard**: Real-time KPI metrics for uploaded documents, indexing success rate, active pipelines, registered users, total queries, recent uploads, and live security activity.
- **Document Management**:
  - Drag-and-drop multiple file uploads with progress indication.
  - Multi-format support: PDF (`.pdf`) via PyMuPDF and Word (`.docx`) via python-docx.
  - Granular document inspection: view generated chunks, token counts, extracted page numbers, and ingestion logs.
  - Document actions: Download original file, re-index document, and permanent deletion (cascades to vectors and citations).
  - Document-level permission management (assign restricted access by user or role).
- **User & Role Management**:
  - Role-Based Access Control (RBAC) with `super_admin`, `org_admin`, and `org_user` roles; legacy `admin` and `user` roles remain supported.
  - Create, edit, activate/deactivate enterprise accounts.
  - Password hashing with Bcrypt.
  - Administrator password reset capabilities.
- **AI Engine & RAG Configuration**:
  - Provider-independent LLM architecture: OpenAI, Ollama (locally hosted), or custom HTTP endpoints.
  - Embedding configuration: Local SentenceTransformers (`all-MiniLM-L6-v2`), OpenAI embeddings, or Ollama.
  - Adjustable runtime parameters: Temperature slider, max output tokens, top-K retrieval, similarity threshold, chunk size, chunk overlap.
  - Hybrid search toggle (Vector similarity + Keyword search fusion).
  - Real-time connection latency testing with status diagnostics.
  - Secure encrypted storage of API keys (keys are never exposed in plaintext to the frontend).
- **Security & Compliance Audit Trail**:
  - Filterable audit logs capturing logins, uploads, re-indexing, deletions, configuration updates, and user queries with IP tracking.

### 💬 2. Standard User Portal
- **Modern SaaS Interface**: ChatGPT-inspired clean, responsive desktop and mobile interface.
- **Conversational Memory**: Multi-turn contextual chat sessions with automatic title generation, search, pin, rename, and deletion.
- **Context-aware follow-ups**: Retrieval includes recent user questions for short corrections and follow-ups, without using prior assistant claims as search evidence.
- **Verifiable Source Citations**:
  - Every factual answer is linked directly to the referenced document.
  - Clickable citation cards displaying document title, filename, exact page number, section heading, similarity match percentage, and raw excerpt.
- **Zero Hallucination Guardrail**:
  - When internal documents do not answer a question, the assistant can provide clearly labeled general guidance without presenting it as company policy or sourced internal evidence.
  - Public, time-sensitive questions can use Gemini Google Search grounding with linked external sources. Internal-policy and candidate/personnel queries are excluded from this web-search path.
  - Gemini Search grounding may incur separate Google API charges; review current Gemini pricing and quotas before enabling it broadly.
  - Candidate/job-fit answers give a qualified assessment when documented experience supports one and identify important unknowns rather than claiming a guaranteed or "perfect" fit.
  - Deployment and operational procedures must preserve exact documented commands and details; missing links, credentials, filenames, or steps are identified rather than guessed.
- **Feedback & Export**:
  - One-click copy answer or code blocks to clipboard, with a compatibility fallback when browser clipboard permissions are unavailable.
  - Thumbs up / Thumbs down feedback submission with optional comments.

### 🏢 3. Organization Tenancy Foundation
- Organization records include a unique slug, activation state, and optional logo URL.
- New organizations require an allowed email domain; organization admins and user email changes must match that exact domain. Existing organizations without a configured domain remain unrestricted until a Super Admin configures one.
- Tenant ownership is recorded for users, documents, conversations, AI configurations, and audit logs.
- Organization-admin APIs and permission-aware retrieval scope tenant data to the authenticated user's organization.
- The Super Admin console at `/admin/platform.html` manages organizations, organization administrators and users, tenant model settings, and platform-wide audit activity.
- Organization administrators use the existing `/admin` portal for tenant-scoped documents, users, configuration, and logs; the portal reflects the organization's name and logo.
- Platform APIs enforce role boundaries; organization roles cannot grant platform privileges. Model credentials are encrypted at rest and masked in responses.

---

## 🛠️ Technology Stack

| Layer | Technologies |
|---|---|
| **Backend** | Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, Uvicorn |
| **Database & Vector Store** | PostgreSQL 16 with `pgvector` extension (and SQLite fallback for test environments) |
| **Text Extraction** | PyMuPDF (`pymupdf`) for PDFs, `python-docx` for Word documents |
| **Embeddings & AI** | Sentence-Transformers (`all-MiniLM-L6-v2`), OpenAI API, Ollama |
| **Security & Auth** | JWT (Access + Refresh Token rotation), Bcrypt password hashing, RBAC |
| **Frontend** | Semantic HTML5, CSS3 Custom Design System, Vanilla JavaScript (ES6 Modules), Fetch API |
| **Deployment** | Docker, Docker Compose, Gunicorn/Uvicorn |

---

## 🚀 Quick Start with Docker Compose (Recommended)

### Prerequisites
- [Docker](https://www.docker.com/) & Docker Compose installed.

### Steps

1. **Clone the repository and enter the directory**:
   ```bash
   git clone <repo-url>
   cd Internal-Rag-Application
   ```

2. **Configure environment variables**:
   ```bash
   cp .env.example .env
   ```
   Set a unique `FIRST_ADMIN_PASSWORD` of at least 16 characters in `.env` before
   starting the stack. *(Optional)* If using OpenAI, add your `LLM_API_KEY`; the
   default embedding provider uses local Sentence Transformers.

3. **Launch the services**:
   ```bash
   docker compose up --build -d
   ```

   The container applies Alembic upgrades once before starting its Uvicorn workers. Existing
   records are assigned to a `Default Organization`; back up the PostgreSQL volume before
   upgrading an existing deployment.

   The `app` service loads all runtime configuration from `.env` via `env_file` (see
   `.env.example`). Only container-specific values are set in `docker-compose.yml` itself:
   `DATABASE_URL` is composed to point at the `postgres` service host, `STORAGE_DIR` points at
   the container path, `PORT` is fixed to the internal `8000`, and `APP_ENV`/`DEBUG` are forced
   to production values. `FIRST_ADMIN_PASSWORD` is still required — Compose fails fast with a
   clear error if it is missing from `.env`. Optional `POSTGRES_USER`, `POSTGRES_PASSWORD`,
   `POSTGRES_DB`, and `POSTGRES_PORT` variables in `.env` customize the database container and
   the composed `DATABASE_URL`.

4. **Access the application**:
   - **User Chat Portal**: [http://localhost:8000/](http://localhost:8000/)
   - **Admin Portal**: [http://localhost:8000/admin](http://localhost:8000/admin)
   - **Interactive Swagger API Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)
   - **Health Check**: [http://localhost:8000/health](http://localhost:8000/health)

---

## 💻 Local Development Setup (Without Docker)

### 1. Prerequisites
- Python 3.12 or 3.13
- Git

### 2. Setup Virtual Environment
```bash
# Create virtual environment
python -m venv .venv

# Activate virtual environment
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
source .venv/bin/activate

# Install dependencies
pip install -r backend/requirements.txt
```

### 3. Initialize Environment & Database
```bash
cp .env.example .env

# Initialize database schema and default admin seed
python -m backend.app.database.init_db
```

### 4. Start Development Server
```bash
uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

---

## 🔑 Bootstrap Administrator

Set `FIRST_ADMIN_EMAIL` and a unique `FIRST_ADMIN_PASSWORD` (at least 16 characters) in
`.env` before starting the application. The first configured account is provisioned as
the platform `super_admin`. No default password is shipped. Changing this environment
value does not rotate an account that already exists; signed-in platform administrators
can rotate their account password from the Super Admin console.

---

## 🧪 Automated Testing Suite

The project includes an automated test suite covering authentication, RBAC, document extraction, chunking, embeddings, vector search, RAG grounding, citations, and conversation isolation.

Run the test suite using pytest:

```bash
# Activate virtual environment
.\.venv\Scripts\Activate.ps1  # (or source .venv/bin/activate on Linux)

# Execute test suite
pytest backend/tests -v
```

### Test Coverage Highlights
- ✅ **Authentication**: Password hashing, JWT token generation, invalid password rejections, refresh token exchange.
- ✅ **RBAC**: Enforces that standard users cannot access admin dashboards, user CRUD, document upload, or AI settings.
- ✅ **PDF Extraction**: Multi-page PyMuPDF extraction preserving page numbers.
- ✅ **DOCX Extraction**: python-docx section extraction preserving headings and tables.
- ✅ **Recursive Chunking**: Token-aware sliding window with configurable overlap and metadata preservation.
- ✅ **RAG Strict Grounding**: Rejects hallucination when context is insufficient.
- ✅ **Source Citations**: Validates that answers correctly cite document IDs, page numbers, and excerpts.
- ✅ **User Isolation**: Ensures users cannot access or delete conversations belonging to others.
- ✅ **Document Permissions**: Ensures restricted documents are excluded from standard user search queries.

---

## 📁 Project Structure

```
Internal-Rag-Application/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── admin.py            # Admin dashboard stats and audit logs
│   │   │   ├── ai_config.py        # AI parameters & test-connection endpoint
│   │   │   ├── auth.py             # Login, refresh, me, logout
│   │   │   ├── chat.py             # RAG question answering & feedback
│   │   │   ├── conversations.py    # Conversation CRUD with isolation
│   │   │   ├── deps.py             # Auth & RBAC FastAPI dependencies
│   │   │   ├── documents.py        # Ingestion, upload, permissions, status
│   │   │   └── users.py            # User management CRUD & password reset
│   │   ├── core/
│   │   │   ├── config.py           # Pydantic BaseSettings configuration
│   │   │   ├── database.py         # SQLAlchemy engine & session factory
│   │   │   ├── logging.py          # Structured logger with secret sanitization
│   │   │   └── security.py         # Bcrypt hashing, JWT tokens, encryption
│   │   ├── database/
│   │   │   └── init_db.py          # Bootstrap tables & seed initial admin
│   │   ├── models/                 # SQLAlchemy 2.0 Declarative Models
│   │   │   ├── ai_config.py        # AIConfiguration model
│   │   │   ├── audit.py            # AuditLog model
│   │   │   ├── chat.py             # Conversation, Message, Citation, Feedback
│   │   │   ├── document.py         # Document, Chunk, Permission, IngestionJob
│   │   │   ├── types.py            # Dialect-adaptive pgvector/SQLite VectorType
│   │   │   └── user.py             # Role and User models
│   │   ├── schemas/                # Pydantic request & response schemas
│   │   ├── services/
│   │   │   ├── audit_service.py    # Compliance audit logger
│   │   │   ├── chunking_service.py # Recursive text chunker with overlap
│   │   │   ├── document_service.py # High-level ingestion orchestrator
│   │   │   ├── docx_service.py     # python-docx heading & section parser
│   │   │   ├── embedding_service.py# Multi-provider embedding generator
│   │   │   ├── llm_service.py      # OpenAI & Ollama chat completions
│   │   │   ├── pdf_service.py      # PyMuPDF page-aware extractor
│   │   │   ├── permission_service.py# Document-level access authorization
│   │   │   ├── rag_service.py      # Strict RAG pipeline & citation binder
│   │   │   ├── retrieval_service.py# Hybrid vector + keyword search fusion
│   │   │   ├── storage_service.py  # Local storage & S3 abstraction
│   │   │   └── vector_service.py   # pgvector cosine similarity search
│   │   └── main.py                 # FastAPI application entrypoint
│   ├── tests/                      # Pytest automated test suite
│   ├── alembic/                    # Database migration scripts
│   └── requirements.txt            # Python dependencies
├── frontend/
│   ├── admin/
│   │   ├── index.html              # Admin Overview Dashboard
│   │   ├── documents.html          # Document Management & Ingestion UI
│   │   ├── users.html              # User Management & Role Assignment
│   │   ├── ai-settings.html        # AI Configuration & Latency Tester
│   │   └── audit.html              # Security Audit Trail Viewer
│   ├── user/
│   │   └── index.html              # Conversational ChatGPT-style UI
│   └── assets/
│       ├── css/styles.css          # Design system & responsive styles
│       └── js/
│           ├── api.js              # Fetch client with token rotation
│           └── auth.js             # RBAC session manager
├── storage/
│   └── documents/                  # Persistent original document files
├── docker-compose.yml              # Multi-container orchestration (App + Postgres/pgvector)
├── Dockerfile                      # Production container image
├── .env.example                    # Environment variable template
└── README.md                       # Documentation
```

---

## 🔒 Security Architecture

- **Zero Untrusted Document Execution**: Document contents are injected into the RAG context as untrusted data blocks, preventing prompt injection attacks from overriding system guidelines.
- **SQL Injection Prevention**: All queries use SQLAlchemy 2.0 parameterized queries.
- **Credential Sanitization**: The structured logger automatically scrubs passwords, API keys, and authorization headers from logs.
- **Path Traversal Protection**: Uploaded filenames are sanitized and files are stored with random UUID prefixes within designated storage bounds.
- **Secret Encryption**: Stored provider API keys in the database are encrypted using AES/symmetric encryption keyed to `SECRET_KEY`.
- **JWT Protection**: Short-lived access tokens with rotating refresh tokens; passwords hashed with Bcrypt (cost factor 12).
- **Tenant Scoping**: Current user, document, configuration, audit, conversation, and retrieval queries apply organization ownership. Existing installations are backfilled to a `Default Organization` by the Alembic migration.

---

## 📄 License
Enterprise Proprietary Software. All rights reserved.
