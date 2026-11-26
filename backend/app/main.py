"""Main FastAPI application entrypoint with middleware, routers, and static file serving."""

import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.app.api.admin import router as admin_router
from backend.app.api.ai_config import router as ai_config_router
from backend.app.api.auth import router as auth_router
from backend.app.api.chat import router as chat_router
from backend.app.api.conversations import router as conversations_router
from backend.app.api.documents import router as documents_router
from backend.app.api.organizations import router as organizations_router
from backend.app.api.users import router as users_router
from backend.app.core.config import settings
from backend.app.core.database import SessionLocal
from backend.app.core.logging import logger
from backend.app.database.init_db import init_db

FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown hooks."""
    if settings.DATABASE_PREINITIALIZED:
        logger.info("Database initialization completed before worker startup.")
    else:
        logger.info("Initializing Enterprise RAG Platform database...")
        init_db()
        logger.info("Database initialized successfully.")
    yield
    logger.info("Shutting down application...")


app = FastAPI(
    title=settings.APP_NAME,
    version="1.0.0",
    description="Enterprise Internal AI Knowledge Assistant – Secure RAG Platform",
    lifespan=lifespan,
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Request timing and correlation ID middleware
@app.middleware("http")
async def add_process_time_and_correlation_id(request: Request, call_next):
    correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
    start_time = time.time()

    response = await call_next(request)

    process_time = (time.time() - start_time) * 1000
    response.headers["X-Process-Time"] = f"{process_time:.2f}ms"
    response.headers["X-Correlation-ID"] = correlation_id

    # Avoid logging noisy static asset requests
    if not request.url.path.startswith("/assets"):
        logger.info(
            f"[{correlation_id}] {request.method} {request.url.path} - {response.status_code} ({process_time:.2f}ms)"
        )

    return response


# Health check endpoints
@app.get("/health", tags=["Health"])
@app.get("/api/health", tags=["Health"])
def health_check():
    """Application health and status check endpoint."""
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
        "version": "1.0.0",
    }


# Include API Routers
app.include_router(auth_router, prefix="/api")
app.include_router(admin_router, prefix="/api")
app.include_router(documents_router, prefix="/api")
app.include_router(users_router, prefix="/api")
app.include_router(organizations_router, prefix="/api")
app.include_router(ai_config_router, prefix="/api")
app.include_router(conversations_router, prefix="/api")
app.include_router(chat_router, prefix="/api")

# Mount Static Assets & HTML Portals
assets_path = FRONTEND_DIR / "assets"
if assets_path.exists():
    app.mount("/assets", StaticFiles(directory=str(assets_path)), name="assets")

admin_path = FRONTEND_DIR / "admin"
if admin_path.exists():
    app.mount("/admin-pages", StaticFiles(directory=str(admin_path)), name="admin_pages")


@app.get("/admin", include_in_schema=False)
@app.get("/admin/{page_name}", include_in_schema=False)
def serve_admin(page_name: str = "index.html"):
    if not page_name.endswith(".html"):
        page_name = f"{page_name}.html"
    file_path = FRONTEND_DIR / "admin" / page_name
    if file_path.exists():
        return FileResponse(file_path)
    return FileResponse(FRONTEND_DIR / "admin" / "index.html")


@app.get("/", include_in_schema=False)
@app.get("/login", include_in_schema=False)
@app.get("/chat", include_in_schema=False)
def serve_user_portal():
    file_path = FRONTEND_DIR / "user" / "index.html"
    if file_path.exists():
        return FileResponse(file_path)
    return {"message": f"Welcome to {settings.APP_NAME}. API docs available at /docs"}
