"""Authentication API endpoints: login, token refresh, and user profile."""

from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from backend.app.api.deps import get_client_ip, get_current_user
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from backend.app.models.user import User
from backend.app.models.organization import Organization
from backend.app.schemas.auth import LoginRequest, PasswordChangeRequest, RefreshTokenRequest, TokenResponse
from backend.app.schemas.user import UserResponse
from backend.app.services.audit_service import AuditService

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Authenticate user with email and password."""
    user = db.query(User).filter(User.email == payload.email.lower().strip()).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        AuditService.log_event(
            db=db,
            action="LOGIN_FAILED",
            resource_type="auth",
            details=f"Failed login attempt for {payload.email}",
            ip_address=get_client_ip(request),
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is currently disabled. Please contact an administrator.",
        )

    is_super_admin = user.role is not None and user.role.name == "super_admin"
    organization = (
        db.query(Organization)
        .filter(Organization.id == user.organization_id)
        .first()
        if user.organization_id is not None
        else None
    )
    if not is_super_admin and (not organization or not organization.is_active):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your organization is not active. Please contact an administrator.",
        )

    # Update last login timestamp
    user.last_login = datetime.now(timezone.utc)
    db.commit()

    role_name = user.role.name if user.role else "user"
    access_token = create_access_token(subject=str(user.id), role=role_name)
    refresh_token = create_refresh_token(subject=str(user.id), role=role_name)

    AuditService.log_event(
        db=db,
        action="LOGIN_SUCCESS",
        resource_type="auth",
        user_id=user.id,
        details=f"User {user.email} logged in",
        ip_address=get_client_ip(request),
    )

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.post("/refresh", response_model=TokenResponse)
def refresh_token(
    payload: RefreshTokenRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Exchange a valid refresh token for a fresh token pair."""
    decoded = decode_token(payload.refresh_token)
    if not decoded or decoded.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )

    user_id = decoded.get("sub")
    user = db.query(User).filter(User.id == int(user_id)).first()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
        )

    is_super_admin = user.role is not None and user.role.name == "super_admin"
    organization = (
        db.query(Organization)
        .filter(Organization.id == user.organization_id)
        .first()
        if user.organization_id is not None
        else None
    )
    if not is_super_admin and (not organization or not organization.is_active):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User organization is inactive or unavailable.",
        )

    role_name = user.role.name if user.role else "user"
    new_access_token = create_access_token(subject=str(user.id), role=role_name)
    new_refresh_token = create_refresh_token(subject=str(user.id), role=role_name)

    return TokenResponse(
        access_token=new_access_token,
        refresh_token=new_refresh_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    """Return the profile and role details of the current authenticated user."""
    return current_user


@router.post("/change-password")
def change_password(
    payload: PasswordChangeRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Change the authenticated user's password after verifying the current password."""
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    if verify_password(payload.new_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="New password must be different from the current password.",
        )

    current_user.hashed_password = hash_password(payload.new_password)
    db.commit()
    AuditService.log_event(
        db=db,
        action="CHANGE_PASSWORD",
        resource_type="user",
        resource_id=str(current_user.id),
        user_id=current_user.id,
        organization_id=current_user.organization_id,
        details="User changed their password.",
        ip_address=get_client_ip(request),
    )
    return {"message": "Password changed successfully. Sign in again with the new password."}


@router.post("/logout")
def logout(
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Log out event tracking."""
    AuditService.log_event(
        db=db,
        action="LOGOUT",
        resource_type="auth",
        user_id=current_user.id,
        details=f"User {current_user.email} logged out",
        ip_address=get_client_ip(request),
    )
    return {"message": "Logged out successfully."}
