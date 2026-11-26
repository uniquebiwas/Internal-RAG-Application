"""Admin Dashboard and Audit Log API endpoints."""

from typing import List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc
from sqlalchemy.orm import Session
from backend.app.api.deps import require_admin
from backend.app.core.database import get_db
from backend.app.models.audit import AuditLog
from backend.app.models.chat import Conversation, Message
from backend.app.models.document import Document
from backend.app.models.user import User
from backend.app.schemas.admin import AuditLogResponse, DashboardStatsResponse, RecentActivityItem
from backend.app.schemas.document import DocumentResponse

router = APIRouter(prefix="/admin", tags=["Admin Dashboard"])


@router.get("/dashboard/stats", response_model=DashboardStatsResponse)
def get_dashboard_stats(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Aggregate metrics and status for the administrator overview dashboard."""
    total_docs = db.query(Document).filter(Document.organization_id == admin.organization_id).count()
    indexed_docs = db.query(Document).filter(
        Document.organization_id == admin.organization_id,
        Document.status == "indexed",
    ).count()
    processing_docs = db.query(Document).filter(
        Document.organization_id == admin.organization_id,
        Document.status.in_(["pending", "processing", "reindexing"]),
    ).count()
    failed_docs = db.query(Document).filter(
        Document.organization_id == admin.organization_id,
        Document.status == "failed",
    ).count()

    total_users = db.query(User).filter(User.organization_id == admin.organization_id).count()
    total_conversations = db.query(Conversation).filter(
        Conversation.organization_id == admin.organization_id,
    ).count()
    total_questions = (
        db.query(Message)
        .join(Conversation)
        .filter(
            Conversation.organization_id == admin.organization_id,
            Message.role == "user",
        )
        .count()
    )

    # Success rate
    completed_jobs_count = indexed_docs + failed_docs
    success_rate = (indexed_docs / completed_jobs_count * 100.0) if completed_jobs_count > 0 else 100.0

    recent_uploads = (
        db.query(Document)
        .filter(Document.organization_id == admin.organization_id)
        .order_by(desc(Document.created_at))
        .limit(5)
        .all()
    )

    recent_logs = (
        db.query(AuditLog)
        .filter(AuditLog.organization_id == admin.organization_id)
        .order_by(desc(AuditLog.created_at))
        .limit(8)
        .all()
    )

    recent_activity = [
        RecentActivityItem(
            id=l.id,
            user_email=l.user.email if l.user else "System",
            action=l.action,
            resource_type=l.resource_type,
            resource_id=l.resource_id,
            created_at=l.created_at,
        )
        for l in recent_logs
    ]

    return DashboardStatsResponse(
        total_documents=total_docs,
        indexed_documents=indexed_docs,
        processing_documents=processing_docs,
        failed_documents=failed_docs,
        total_users=total_users,
        total_questions=total_questions,
        total_conversations=total_conversations,
        processing_success_rate=round(success_rate, 1),
        recent_uploads=[DocumentResponse.model_validate(d) for d in recent_uploads],
        recent_activity=recent_activity,
    )


@router.get("/audit-logs", response_model=List[AuditLogResponse])
def get_audit_logs(
    admin: User = Depends(require_admin),
    limit: int = Query(50, ge=1, le=200),
    action: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Retrieve chronologically ordered audit logs with optional action filtering."""
    query = (
        db.query(AuditLog)
        .filter(AuditLog.organization_id == admin.organization_id)
        .order_by(desc(AuditLog.created_at))
    )
    if action:
        query = query.filter(AuditLog.action == action.upper())

    logs = query.limit(limit).all()
    results = []
    for l in logs:
        item = AuditLogResponse(
            id=l.id,
            user_id=l.user_id,
            organization_id=l.organization_id,
            user_email=l.user.email if l.user else None,
            action=l.action,
            resource_type=l.resource_type,
            resource_id=l.resource_id,
            details=l.details,
            ip_address=l.ip_address,
            created_at=l.created_at,
        )
        results.append(item)
    return results
