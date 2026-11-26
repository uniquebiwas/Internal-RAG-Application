"""User and Role management API endpoints for administrators."""

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import desc
from sqlalchemy.orm import Session
from backend.app.api.deps import get_client_ip, require_admin
from backend.app.core.database import get_db
from backend.app.core.security import hash_password
from backend.app.models.user import Role, User
from backend.app.schemas.user import RoleResponse, UserCreate, UserPasswordReset, UserResponse, UserUpdate
from backend.app.services.audit_service import AuditService
from backend.app.services.organization_service import email_matches_organization_domain

router = APIRouter(prefix="/admin", tags=["User Management"])


@router.get("/roles", response_model=List[RoleResponse])
def list_roles(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Retrieve all available system roles."""
    return db.query(Role).filter(Role.name.in_(["org_admin", "org_user"])).all()


@router.get("/users", response_model=List[UserResponse])
def list_users(
    search: Optional[str] = None,
    role_id: Optional[int] = None,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """List users with search and role filtering."""
    query = (
        db.query(User)
        .filter(User.organization_id == admin.organization_id)
        .order_by(desc(User.created_at))
    )
    if search:
        query = query.filter(
            (User.email.ilike(f"%{search}%")) | (User.full_name.ilike(f"%{search}%"))
        )
    if role_id:
        query = query.filter(User.role_id == role_id)
    return query.all()


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Create a new user account."""
    clean_email = payload.email.lower().strip()
    if not email_matches_organization_domain(db, admin.organization_id, clean_email):
        allowed_domain = admin.organization.email_domain if admin.organization else None
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"User email must use the organization's @{allowed_domain} domain.",
        )
    existing = db.query(User).filter(User.email == clean_email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"User with email '{clean_email}' already exists.",
        )

    role = db.query(Role).filter(Role.id == payload.role_id).first()
    if not role or role.name not in {"org_admin", "org_user"}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Specified role is not assignable within an organization.",
        )

    new_user = User(
        organization_id=admin.organization_id,
        email=clean_email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name.strip(),
        role_id=payload.role_id,
        is_active=payload.is_active,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    AuditService.log_event(
        db=db,
        action="CREATE_USER",
        resource_type="user",
        resource_id=str(new_user.id),
        user_id=admin.id,
        details=f"Created user {new_user.email} with role {role.name}",
        ip_address=get_client_ip(request),
    )

    return new_user


@router.get("/users/{user_id}", response_model=UserResponse)
def get_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Fetch user by ID."""
    user = db.query(User).filter(
        User.id == user_id,
        User.organization_id == admin.organization_id,
    ).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


@router.put("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Update user information, role assignment, or status."""
    user = db.query(User).filter(
        User.id == user_id,
        User.organization_id == admin.organization_id,
    ).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if payload.email is not None:
        clean_email = payload.email.lower().strip()
        if not email_matches_organization_domain(db, admin.organization_id, clean_email):
            organization = admin.organization
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"User email must use the organization's @{organization.email_domain} domain.",
            )
        existing = db.query(User).filter(
            User.email == clean_email,
            User.id != user_id,
        ).first()
        if existing:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already in use.")
        user.email = clean_email

    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()

    if payload.role_id is not None:
        role = db.query(Role).filter(Role.id == payload.role_id).first()
        if not role or role.name not in {"org_admin", "org_user"}:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Role not found.")
        user.role_id = payload.role_id

    if payload.is_active is not None:
        if user.id == admin.id and not payload.is_active:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot deactivate your own account.")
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
        details=f"Updated user {user.email}",
        ip_address=get_client_ip(request),
    )

    return user


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Delete a user account."""
    if user_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete your own account.",
        )

    user = db.query(User).filter(
        User.id == user_id,
        User.organization_id == admin.organization_id,
    ).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    email = user.email
    db.delete(user)
    db.commit()

    AuditService.log_event(
        db=db,
        action="DELETE_USER",
        resource_type="user",
        resource_id=str(user_id),
        user_id=admin.id,
        details=f"Deleted user {email}",
        ip_address=get_client_ip(request),
    )

    return {"message": f"User {email} deleted successfully."}


@router.post("/users/{user_id}/reset-password")
def reset_user_password(
    user_id: int,
    payload: UserPasswordReset,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Reset a user's password."""
    user = db.query(User).filter(
        User.id == user_id,
        User.organization_id == admin.organization_id,
    ).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    user.hashed_password = hash_password(payload.new_password)
    db.commit()

    AuditService.log_event(
        db=db,
        action="RESET_PASSWORD",
        resource_type="user",
        resource_id=str(user.id),
        user_id=admin.id,
        details=f"Password reset for {user.email}",
        ip_address=get_client_ip(request),
    )

    return {"message": f"Password for {user.email} reset successfully."}
