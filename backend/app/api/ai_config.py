"""AI Model Configuration and Connection Testing API router for administrators."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from backend.app.api.deps import get_client_ip, require_admin
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.security import decrypt_secret, encrypt_secret, mask_secret
from backend.app.models.ai_config import AIConfiguration
from backend.app.models.user import User
from backend.app.schemas.ai_config import (
    AIConfigResponse,
    AIConfigUpdate,
    TestConnectionRequest,
    TestConnectionResponse,
)
from backend.app.services.audit_service import AuditService
from backend.app.services.llm_service import LLMService

router = APIRouter(prefix="/admin/ai", tags=["AI Configuration"])


@router.get("/config", response_model=AIConfigResponse)
def get_ai_config(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Retrieve active AI and RAG configuration parameters with masked secrets."""
    config = db.query(AIConfiguration).filter(
        AIConfiguration.is_active == True,
        AIConfiguration.organization_id == admin.organization_id,
    ).first()
    if not config:
        config = AIConfiguration(
            organization_id=admin.organization_id,
            llm_provider=settings.LLM_PROVIDER,
            llm_model=settings.LLM_MODEL,
            llm_api_base=settings.LLM_API_BASE,
            embedding_provider=settings.EMBEDDING_PROVIDER,
            embedding_model=settings.EMBEDDING_MODEL,
            embedding_dim=settings.EMBEDDING_DIMENSION,
            temperature=settings.LLM_TEMPERATURE,
            max_output_tokens=settings.LLM_MAX_TOKENS,
            top_k=settings.TOP_K_RETRIEVAL,
            similarity_threshold=settings.SIMILARITY_THRESHOLD,
            chunk_size=settings.CHUNK_SIZE_TOKENS,
            chunk_overlap=settings.CHUNK_OVERLAP_TOKENS,
            enable_hybrid_search=settings.ENABLE_HYBRID_SEARCH,
            is_active=True,
        )
        db.add(config)
        db.commit()
        db.refresh(config)

    decrypted_key = decrypt_secret(config.llm_api_key_encrypted) if config.llm_api_key_encrypted else ""
    return AIConfigResponse(
        id=config.id,
        llm_provider=config.llm_provider,
        llm_model=config.llm_model,
        llm_api_base=config.llm_api_base,
        llm_api_key_masked=mask_secret(decrypted_key or settings.LLM_API_KEY),
        embedding_provider=config.embedding_provider,
        embedding_model=config.embedding_model,
        embedding_dim=config.embedding_dim,
        temperature=config.temperature,
        max_output_tokens=config.max_output_tokens,
        top_k=config.top_k,
        similarity_threshold=config.similarity_threshold,
        chunk_size=config.chunk_size,
        chunk_overlap=config.chunk_overlap,
        enable_hybrid_search=config.enable_hybrid_search,
        system_prompt=config.system_prompt,
        is_active=config.is_active,
        updated_at=config.updated_at,
    )


@router.put("/config", response_model=AIConfigResponse)
def update_ai_config(
    payload: AIConfigUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Update AI parameters and securely persist credentials."""
    config = db.query(AIConfiguration).filter(
        AIConfiguration.is_active == True,
        AIConfiguration.organization_id == admin.organization_id,
    ).first()
    if not config:
        config = AIConfiguration(organization_id=admin.organization_id, is_active=True)
        db.add(config)

    if payload.llm_provider is not None:
        config.llm_provider = payload.llm_provider
    if payload.llm_model is not None:
        config.llm_model = payload.llm_model
    if payload.llm_api_base is not None:
        config.llm_api_base = payload.llm_api_base
    if payload.llm_api_key:
        config.llm_api_key_encrypted = encrypt_secret(payload.llm_api_key)
    if payload.embedding_provider is not None:
        config.embedding_provider = payload.embedding_provider
    if payload.embedding_model is not None:
        config.embedding_model = payload.embedding_model
    if payload.embedding_dim is not None:
        config.embedding_dim = payload.embedding_dim
    if payload.temperature is not None:
        config.temperature = payload.temperature
    if payload.max_output_tokens is not None:
        config.max_output_tokens = payload.max_output_tokens
    if payload.top_k is not None:
        config.top_k = payload.top_k
    if payload.similarity_threshold is not None:
        config.similarity_threshold = payload.similarity_threshold
    if payload.chunk_size is not None:
        config.chunk_size = payload.chunk_size
    if payload.chunk_overlap is not None:
        config.chunk_overlap = payload.chunk_overlap
    if payload.enable_hybrid_search is not None:
        config.enable_hybrid_search = payload.enable_hybrid_search
    if payload.system_prompt is not None:
        config.system_prompt = payload.system_prompt

    db.commit()
    db.refresh(config)

    AuditService.log_event(
        db=db,
        action="UPDATE_AI_CONFIG",
        resource_type="ai_config",
        resource_id=str(config.id),
        user_id=admin.id,
        details=f"Provider: {config.llm_provider}, Model: {config.llm_model}",
        ip_address=get_client_ip(request),
    )

    decrypted_key = decrypt_secret(config.llm_api_key_encrypted) if config.llm_api_key_encrypted else ""
    return AIConfigResponse(
        id=config.id,
        llm_provider=config.llm_provider,
        llm_model=config.llm_model,
        llm_api_base=config.llm_api_base,
        llm_api_key_masked=mask_secret(decrypted_key or settings.LLM_API_KEY),
        embedding_provider=config.embedding_provider,
        embedding_model=config.embedding_model,
        embedding_dim=config.embedding_dim,
        temperature=config.temperature,
        max_output_tokens=config.max_output_tokens,
        top_k=config.top_k,
        similarity_threshold=config.similarity_threshold,
        chunk_size=config.chunk_size,
        chunk_overlap=config.chunk_overlap,
        enable_hybrid_search=config.enable_hybrid_search,
        system_prompt=config.system_prompt,
        is_active=config.is_active,
        updated_at=config.updated_at,
    )


@router.post("/test-connection", response_model=TestConnectionResponse)
def test_connection(
    payload: TestConnectionRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Test connectivity to the specified LLM provider before committing configuration changes."""
    api_key = payload.llm_api_key
    if not api_key:
        config = db.query(AIConfiguration).filter(
            AIConfiguration.is_active == True,
            AIConfiguration.organization_id == admin.organization_id,
        ).first()
        if config and config.llm_api_key_encrypted:
            api_key = decrypt_secret(config.llm_api_key_encrypted)
        else:
            api_key = settings.LLM_API_KEY

    service = LLMService(
        provider=payload.llm_provider,
        model=payload.llm_model,
        api_base=payload.llm_api_base,
        api_key=api_key,
    )
    result = service.test_connection()
    return TestConnectionResponse(
        success=result["success"],
        message=result["message"],
        latency_ms=result.get("latency_ms"),
    )
