"""Audit logging service to record compliance and security events."""

from typing import Any, Dict, Optional
from sqlalchemy.orm import Session
from backend.app.core.logging import logger
from backend.app.models.audit import AuditLog
from backend.app.models.user import User


class AuditService:
    @staticmethod
    def log_event(
        db: Session,
        action: str,
        resource_type: str,
        resource_id: Optional[str] = None,
        user_id: Optional[int] = None,
        organization_id: Optional[int] = None,
        details: Optional[str] = None,
        ip_address: Optional[str] = None,
    ) -> AuditLog:
        """Record an audit trail event into database."""
        try:
            entry = AuditLog(
                organization_id=organization_id if organization_id is not None else (
                    db.query(User.organization_id).filter(User.id == user_id).scalar()
                    if user_id is not None
                    else None
                ),
                user_id=user_id,
                action=action.upper(),
                resource_type=resource_type,
                resource_id=str(resource_id) if resource_id is not None else None,
                details=details,
                ip_address=ip_address,
            )
            db.add(entry)
            db.commit()
            db.refresh(entry)
            return entry
        except Exception as e:
            db.rollback()
            logger.error(f"Failed to record audit log: {e}")
            return None
