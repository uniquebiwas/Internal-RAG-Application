"""Organization management APIs for platform and organization administrators."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import desc, func
from sqlalchemy.orm import Session
from backend.app.api.deps import get_client_ip, get_current_user, require_super_admin
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.models.organization import Organization
from backend.app.core.security import decrypt_secret, encrypt_secret, hash_password, mask_secret
from backend.app.models.ai_config import AIConfiguration
from backend.app.models.audit import AuditLog
from backend.app.models.chat import Conversation
from backend.app.models.document import Document
from backend.app.models.user import Role, User
from backend.app.schemas.admin import AuditLogResponse
from backend.app.schemas.ai_config import (
    AIConfigResponse,
    AIConfigUpdate,
    TestConnectionRequest,
    TestConnectionResponse,
)
from backend.app.schemas.organization import (
    OrganizationAdminCreate,
    OrganizationCreate,
    OrganizationResponse,
    OrganizationUpdate,
    PlatformOrganizationSummary,
    PlatformOverviewResponse,
)
from backend.app.schemas.user import RoleResponse, UserResponse, UserUpdate
from backend.app.services.audit_service import AuditService
from backend.app.services.llm_service import LLMService
from backend.app.services.organization_service import email_matches_organization_domain

router = APIRouter(prefix="/organizations", tags=["Organizations"])


@router.get("/me", response_model=OrganizationResponse)
def get_my_organization(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return the authenticated user's organization branding and status."""
    if current_user.organization_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No organization is associated with this platform administrator.",
        )
    organization = (
        db.query(Organization)
        .filter(Organization.id == current_user.organization_id)
        .first()
    )
    if not organization:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    return organization


@router.get("/platform", response_model=List[OrganizationResponse])
def list_organizations(
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """List organizations for platform administration."""
    return db.query(Organization).order_by(Organization.name).all()


@router.get("/platform/summary", response_model=List[PlatformOrganizationSummary])
def list_organization_summaries(
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """List organizations with tenant-level user and document totals."""
    organizations = db.query(Organization).order_by(Organization.name).all()
    user_counts = dict(
        db.query(User.organization_id, func.count(User.id))
        .filter(User.organization_id.isnot(None))
        .group_by(User.organization_id)
        .all()
    )
    active_user_counts = dict(
        db.query(User.organization_id, func.count(User.id))
        .filter(User.organization_id.isnot(None), User.is_active.is_(True))
        .group_by(User.organization_id)
        .all()
    )
    document_counts = dict(
        db.query(Document.organization_id, func.count(Document.id))
        .filter(Document.organization_id.isnot(None))
        .group_by(Document.organization_id)
        .all()
    )
    return [
        PlatformOrganizationSummary(
            id=organization.id,
            name=organization.name,
            slug=organization.slug,
            logo_url=organization.logo_url,
            email_domain=organization.email_domain,
            is_active=organization.is_active,
            created_at=organization.created_at,
            updated_at=organization.updated_at,
            user_count=user_counts.get(organization.id, 0),
            active_user_count=active_user_counts.get(organization.id, 0),
            document_count=document_counts.get(organization.id, 0),
        )
        for organization in organizations
    ]


@router.get("/platform/overview", response_model=PlatformOverviewResponse)
def get_platform_overview(
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Return platform-wide organization, user, document, and conversation totals."""
    return PlatformOverviewResponse(
        organization_count=db.query(Organization.id).count(),
        active_organization_count=db.query(Organization.id).filter(Organization.is_active.is_(True)).count(),
        user_count=db.query(User.id).filter(User.organization_id.isnot(None)).count(),
        document_count=db.query(Document.id).count(),
        conversation_count=db.query(Conversation.id).count(),
    )


@router.get("/platform/roles", response_model=List[RoleResponse])
def list_organization_roles(
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """List roles that can be assigned within an organization."""
    return (
        db.query(Role)
        .filter(Role.name.in_(["org_admin", "org_user"]))
        .order_by(Role.name)
        .all()
    )


@router.post("/platform", response_model=OrganizationResponse, status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreate,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Create an organization without changing its tenant configuration."""
    if db.query(Organization.id).filter(Organization.slug == payload.slug).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Organization slug is already in use.")

    organization = Organization(
        name=payload.name.strip(),
        slug=payload.slug,
        logo_url=payload.logo_url,
        email_domain=payload.email_domain,
        is_active=True,
    )
    db.add(organization)
    db.commit()
    db.refresh(organization)

    AuditService.log_event(
        db=db,
        action="CREATE_ORGANIZATION",
        resource_type="organization",
        resource_id=str(organization.id),
        user_id=admin.id,
        organization_id=organization.id,
        details=f"Created organization '{organization.name}'",
        ip_address=get_client_ip(request),
    )
    return organization


@router.post(
    "/platform/{organization_id}/admins",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_organization_admin(
    organization_id: int,
    payload: OrganizationAdminCreate,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Provision the first organization administrator."""
    organization = db.query(Organization).filter(Organization.id == organization_id).first()
    if not organization:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    if not organization.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Activate the organization before provisioning users.")

    email = payload.email.lower().strip()
    if not email_matches_organization_domain(db, organization.id, email):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Administrator email must use the organization's @{organization.email_domain} domain.",
        )
    if db.query(User.id).filter(User.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already in use.")
    role = db.query(Role).filter(Role.name == "org_admin").first()
    if not role:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Organization administrator role is not configured.")

    organization_admin = User(
        organization_id=organization.id,
        email=email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role_id=role.id,
        is_active=True,
    )
    db.add(organization_admin)
    db.commit()
    db.refresh(organization_admin)

    AuditService.log_event(
        db=db,
        action="CREATE_ORGANIZATION_ADMIN",
        resource_type="user",
        resource_id=str(organization_admin.id),
        user_id=admin.id,
        organization_id=organization.id,
        details=f"Provisioned organization administrator {email}",
        ip_address=get_client_ip(request),
    )
    return organization_admin


@router.get(
    "/platform/{organization_id}/users",
    response_model=List[UserResponse],
)
def list_organization_users(
    organization_id: int,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """List users belonging to a selected organization."""
    organization = db.query(Organization.id).filter(Organization.id == organization_id).first()
    if not organization:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    return (
        db.query(User)
        .filter(User.organization_id == organization_id)
        .order_by(desc(User.created_at))
        .all()
    )


@router.patch(
    "/platform/{organization_id}/users/{user_id}",
    response_model=UserResponse,
)
def update_organization_user(
    organization_id: int,
    user_id: int,
    payload: UserUpdate,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Update an organization user's profile, role, activation, or password."""
    organization = db.query(Organization).filter(Organization.id == organization_id).first()
    if not organization:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    user = (
        db.query(User)
        .filter(User.id == user_id, User.organization_id == organization_id)
        .first()
    )
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization user not found.")

    if payload.email is not None:
        email = payload.email.lower().strip()
        if not email_matches_organization_domain(db, organization_id, email):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"User email must use the organization's @{organization.email_domain} domain.",
            )
        duplicate = db.query(User.id).filter(User.email == email, User.id != user_id).first()
        if duplicate:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already in use.")
        user.email = email
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.role_id is not None:
        role = db.query(Role).filter(Role.id == payload.role_id).first()
        if not role or role.name not in {"org_admin", "org_user"}:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Only organization roles can be assigned to tenant users.",
            )
        user.role_id = role.id
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.password:
        user.hashed_password = hash_password(payload.password)

    db.commit()
    db.refresh(user)
    AuditService.log_event(
        db=db,
        action="UPDATE_USER",
        resource_type="user",
        resource_id=str(user.id),
        user_id=admin.id,
        organization_id=organization_id,
        details=f"Platform administrator updated user {user.email}",
        ip_address=get_client_ip(request),
    )
    return user


@router.get("/platform/audit-logs", response_model=List[AuditLogResponse])
def list_platform_audit_logs(
    organization_id: Optional[int] = None,
    action: Optional[str] = None,
    limit: int = 100,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Search recent platform-wide or organization-specific audit events."""
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Limit must be between 1 and 500.")
    query = db.query(AuditLog).order_by(desc(AuditLog.created_at))
    if organization_id is not None:
        query = query.filter(AuditLog.organization_id == organization_id)
    if action:
        query = query.filter(AuditLog.action == action.strip().upper())
    return [
        AuditLogResponse(
            id=entry.id,
            user_id=entry.user_id,
            organization_id=entry.organization_id,
            user_email=entry.user.email if entry.user else None,
            action=entry.action,
            resource_type=entry.resource_type,
            resource_id=entry.resource_id,
            details=entry.details,
            ip_address=entry.ip_address,
            created_at=entry.created_at,
        )
        for entry in query.limit(limit).all()
    ]


def _organization_ai_config(db: Session, organization_id: int) -> AIConfiguration:
    config = (
        db.query(AIConfiguration)
        .filter(
            AIConfiguration.organization_id == organization_id,
            AIConfiguration.is_active.is_(True),
        )
        .first()
    )
    if config:
        return config

    config = AIConfiguration(
        organization_id=organization_id,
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
    return config


def _to_ai_config_response(config: AIConfiguration) -> AIConfigResponse:
    key = decrypt_secret(config.llm_api_key_encrypted) if config.llm_api_key_encrypted else ""
    return AIConfigResponse(
        id=config.id,
        llm_provider=config.llm_provider,
        llm_model=config.llm_model,
        llm_api_base=config.llm_api_base,
        llm_api_key_masked=mask_secret(key or settings.LLM_API_KEY),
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


@router.get(
    "/platform/{organization_id}/ai-config",
    response_model=AIConfigResponse,
)
def get_organization_ai_config(
    organization_id: int,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Read an organization's active model settings without exposing credentials."""
    organization = db.query(Organization.id).filter(Organization.id == organization_id).first()
    if not organization:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    return _to_ai_config_response(_organization_ai_config(db, organization_id))


@router.put(
    "/platform/{organization_id}/ai-config",
    response_model=AIConfigResponse,
)
def update_organization_ai_config(
    organization_id: int,
    payload: AIConfigUpdate,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Update an organization's model settings and encrypt any supplied key."""
    organization = db.query(Organization.id).filter(Organization.id == organization_id).first()
    if not organization:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    config = _organization_ai_config(db, organization_id)
    for field in (
        "llm_provider", "llm_model", "llm_api_base", "embedding_provider",
        "embedding_model", "embedding_dim", "temperature", "max_output_tokens",
        "top_k", "similarity_threshold", "chunk_size", "chunk_overlap",
        "enable_hybrid_search", "system_prompt",
    ):
        value = getattr(payload, field)
        if value is not None:
            setattr(config, field, value)
    if payload.llm_api_key:
        config.llm_api_key_encrypted = encrypt_secret(payload.llm_api_key)
    db.commit()
    db.refresh(config)
    AuditService.log_event(
        db=db,
        action="UPDATE_AI_CONFIG",
        resource_type="ai_config",
        resource_id=str(config.id),
        user_id=admin.id,
        organization_id=organization_id,
        details=f"Platform administrator updated {config.llm_provider}/{config.llm_model}",
        ip_address=get_client_ip(request),
    )
    return _to_ai_config_response(config)


@router.post(
    "/platform/{organization_id}/ai-config/test-connection",
    response_model=TestConnectionResponse,
)
def test_organization_ai_connection(
    organization_id: int,
    payload: TestConnectionRequest,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Test an organization's configured LLM without persisting submitted credentials."""
    config = (
        db.query(AIConfiguration)
        .filter(
            AIConfiguration.organization_id == organization_id,
            AIConfiguration.is_active.is_(True),
        )
        .first()
    )
    if not db.query(Organization.id).filter(Organization.id == organization_id).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    api_key = payload.llm_api_key
    if not api_key and config and config.llm_api_key_encrypted:
        api_key = decrypt_secret(config.llm_api_key_encrypted)
    elif not api_key:
        api_key = settings.LLM_API_KEY
    result = LLMService(
        provider=payload.llm_provider,
        model=payload.llm_model,
        api_base=payload.llm_api_base,
        api_key=api_key,
    ).test_connection()
    return TestConnectionResponse(
        success=result["success"],
        message=result["message"],
        latency_ms=result.get("latency_ms"),
    )


@router.patch("/platform/{organization_id}", response_model=OrganizationResponse)
def update_organization(
    organization_id: int,
    payload: OrganizationUpdate,
    request: Request,
    admin: User = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    """Update organization profile, branding, or activation status."""
    organization = db.query(Organization).filter(Organization.id == organization_id).first()
    if not organization:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")

    changes = payload.model_dump(exclude_unset=True)
    if any(changes.get(field) is None for field in ("name", "slug", "is_active") if field in changes):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Organization name, slug, and activation status cannot be null.",
        )
    if "slug" in changes and db.query(Organization.id).filter(
        Organization.slug == changes["slug"],
        Organization.id != organization.id,
    ).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Organization slug is already in use.")

    for field, value in changes.items():
        setattr(organization, field, value.strip() if field == "name" and value else value)
    db.commit()
    db.refresh(organization)

    AuditService.log_event(
        db=db,
        action="UPDATE_ORGANIZATION",
        resource_type="organization",
        resource_id=str(organization.id),
        user_id=admin.id,
        organization_id=organization.id,
        details=f"Updated organization '{organization.name}'",
        ip_address=get_client_ip(request),
    )
    return organization
