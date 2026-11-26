"""Pydantic schemas for Admin Dashboard statistics and Audit Logs."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel
from backend.app.schemas.document import DocumentResponse


class RecentActivityItem(BaseModel):
    id: int
    user_email: Optional[str] = None
    action: str
    resource_type: str
    resource_id: Optional[str] = None
    created_at: datetime


class DashboardStatsResponse(BaseModel):
    total_documents: int
    indexed_documents: int
    processing_documents: int
    failed_documents: int
    total_users: int
    total_questions: int
    total_conversations: int
    processing_success_rate: float
    recent_uploads: List[DocumentResponse] = []
    recent_activity: List[RecentActivityItem] = []


class AuditLogResponse(BaseModel):
    id: int
    user_id: Optional[int] = None
    organization_id: Optional[int] = None
    user_email: Optional[str] = None
    action: str
    resource_type: str
    resource_id: Optional[str] = None
    details: Optional[str] = None
    ip_address: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}
