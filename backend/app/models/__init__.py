"""Expose all SQLAlchemy database models for easy import and Alembic metadata discovery."""

from backend.app.core.database import Base
from backend.app.models.types import VectorType
from backend.app.models.user import Role, User
from backend.app.models.organization import Organization
from backend.app.models.document import (
    Document,
    DocumentChunk,
    DocumentPermission,
    IngestionJob,
)
from backend.app.models.chat import (
    Conversation,
    Message,
    MessageCitation,
    Feedback,
)
from backend.app.models.ai_config import AIConfiguration
from backend.app.models.audit import AuditLog

__all__ = [
    "Base",
    "VectorType",
    "Role",
    "User",
    "Organization",
    "Document",
    "DocumentChunk",
    "DocumentPermission",
    "IngestionJob",
    "Conversation",
    "Message",
    "MessageCitation",
    "Feedback",
    "AIConfiguration",
    "AuditLog",
]
