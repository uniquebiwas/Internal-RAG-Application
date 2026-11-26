"""Document-level access control and permission enforcement service."""

from typing import List, Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session
from backend.app.models.document import Document, DocumentPermission
from backend.app.models.user import User


class PermissionService:
    @staticmethod
    def get_accessible_document_ids(db: Session, user: User) -> List[int]:
        """Return the list of document IDs the given user is authorized to read."""
        if not user.organization_id:
            return []

        # Administrators have unrestricted access to all documents
        if user.role and user.role.name in {"admin", "org_admin", "super_admin"}:
            docs = (
                db.query(Document.id)
                .filter(
                    Document.organization_id == user.organization_id,
                    Document.status == "indexed",
                )
                .all()
            )
            return [d[0] for d in docs]

        # 1. Documents with explicit permissions matching user_id or user's role_id
        permission_doc_ids = (
            db.query(DocumentPermission.document_id)
            .filter(
                DocumentPermission.document_id.in_(
                    db.query(Document.id).filter(Document.organization_id == user.organization_id)
                ),
                or_(
                    DocumentPermission.user_id == user.id,
                    DocumentPermission.role_id == user.role_id,
                )
            )
        )

        # 2. Documents that have ANY permissions configured (to find unconstrained docs)
        docs_with_any_permissions = (
            db.query(DocumentPermission.document_id)
            .join(Document, Document.id == DocumentPermission.document_id)
            .filter(Document.organization_id == user.organization_id)
            .distinct()
        )

        allowed = (
            db.query(Document.id)
            .filter(
                Document.status == "indexed",
                Document.organization_id == user.organization_id,
                or_(
                    Document.id.in_(permission_doc_ids),
                    ~Document.id.in_(docs_with_any_permissions),
                ),
            )
            .all()
        )

        return [d[0] for d in allowed]

    @staticmethod
    def can_access_document(db: Session, user: User, document_id: int) -> bool:
        """Check if user has access to a specific document."""
        document = (
            db.query(Document.id)
            .filter(
                Document.id == document_id,
                Document.organization_id == user.organization_id,
            )
            .first()
        )
        if not document:
            return False
        if user.role and user.role.name in {"admin", "org_admin", "super_admin"}:
            return True
        accessible_ids = PermissionService.get_accessible_document_ids(db, user)
        return document_id in accessible_ids

    @staticmethod
    def set_permission(
        db: Session,
        document_id: int,
        user_id: Optional[int] = None,
        role_id: Optional[int] = None,
        permission_level: str = "read",
    ) -> DocumentPermission:
        """Assign explicit read/admin access to a user or role."""
        perm = DocumentPermission(
            document_id=document_id,
            user_id=user_id,
            role_id=role_id,
            permission_level=permission_level,
        )
        db.add(perm)
        db.commit()
        db.refresh(perm)
        return perm
