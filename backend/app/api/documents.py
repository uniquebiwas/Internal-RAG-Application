"""Document management API endpoints for administrators."""

from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import desc
from sqlalchemy.orm import Session
from backend.app.api.deps import get_client_ip, require_admin
from backend.app.core.database import SessionLocal, get_db
from backend.app.core.logging import logger
from backend.app.models.document import Document, DocumentChunk, DocumentPermission, IngestionJob
from backend.app.models.user import User
from backend.app.schemas.document import (
    DocumentChunkResponse,
    DocumentDetailResponse,
    DocumentPermissionCreate,
    DocumentPermissionResponse,
    DocumentResponse,
    IngestionJobResponse,
)
from backend.app.services.audit_service import AuditService
from backend.app.services.document_service import DocumentService
from backend.app.services.storage_service import storage_service

router = APIRouter(prefix="/admin/documents", tags=["Document Management"])


def run_background_ingestion(document_id: int, organization_id: int):
    """Background task runner to execute document processing in an isolated DB session."""
    db = SessionLocal()
    try:
        DocumentService.process_document_ingestion(db, document_id, organization_id)
    except Exception as e:
        logger.error(f"Background ingestion error on doc {document_id}: {e}")
    finally:
        db.close()


@router.post("/upload", response_model=List[DocumentResponse])
async def upload_documents(
    background_tasks: BackgroundTasks,
    request: Request,
    files: List[UploadFile] = File(...),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Upload one or multiple PDF / DOCX documents and trigger background ingestion."""
    uploaded_docs: List[DocumentResponse] = []
    errors = []

    for file in files:
        try:
            doc, job = DocumentService.upload_document(db=db, file=file, user=admin)
            uploaded_docs.append(DocumentResponse.model_validate(doc))

            AuditService.log_event(
                db=db,
                action="UPLOAD_DOCUMENT",
                resource_type="document",
                resource_id=str(doc.id),
                user_id=admin.id,
                details=f"Uploaded {doc.filename} ({doc.file_size} bytes)",
                ip_address=get_client_ip(request),
            )

            # Enqueue background processing
            background_tasks.add_task(run_background_ingestion, doc.id, doc.organization_id)

        except Exception as e:
            errors.append(f"File '{file.filename}': {str(e)}")

    if not uploaded_docs and errors:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="; ".join(errors),
        )

    return uploaded_docs


@router.get("", response_model=List[DocumentResponse])
def list_documents(
    status_filter: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """List all documents with optional filtering and search."""
    query = (
        db.query(Document)
        .filter(Document.organization_id == admin.organization_id)
        .order_by(desc(Document.created_at))
    )

    if status_filter:
        query = query.filter(Document.status == status_filter.lower())
    if search:
        query = query.filter(Document.title.ilike(f"%{search}%"))

    docs = query.offset(offset).limit(limit).all()
    return docs


@router.get("/{document_id}", response_model=DocumentDetailResponse)
def get_document_details(
    document_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Get details of a document including its chunks and latest ingestion job."""
    doc = db.query(Document).filter(
        Document.id == document_id,
        Document.organization_id == admin.organization_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    chunks = (
        db.query(DocumentChunk)
        .filter(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index)
        .limit(50)
        .all()
    )

    latest_job = (
        db.query(IngestionJob)
        .filter(IngestionJob.document_id == document_id)
        .order_by(desc(IngestionJob.created_at))
        .first()
    )

    return DocumentDetailResponse(
        id=doc.id,
        title=doc.title,
        filename=doc.filename,
        file_type=doc.file_type,
        file_size=doc.file_size,
        page_count=doc.page_count,
        chunk_count=doc.chunk_count,
        status=doc.status,
        error_message=doc.error_message,
        uploaded_by_id=doc.uploaded_by_id,
        created_at=doc.created_at,
        indexed_at=doc.indexed_at,
        chunks=[DocumentChunkResponse.model_validate(c) for c in chunks],
        latest_job=IngestionJobResponse.model_validate(latest_job) if latest_job else None,
    )


@router.delete("/{document_id}")
def delete_document(
    document_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Permanently delete a document, its vector chunks, citations, and file on disk."""
    doc = db.query(Document).filter(
        Document.id == document_id,
        Document.organization_id == admin.organization_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    doc_title = doc.title
    DocumentService.delete_document(db, document_id)

    AuditService.log_event(
        db=db,
        action="DELETE_DOCUMENT",
        resource_type="document",
        resource_id=str(document_id),
        user_id=admin.id,
        details=f"Deleted document '{doc_title}' and removed embeddings.",
        ip_address=get_client_ip(request),
    )

    return {"message": f"Document '{doc_title}' deleted successfully."}


@router.post("/{document_id}/reindex")
def reindex_document(
    document_id: int,
    background_tasks: BackgroundTasks,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Trigger re-extraction and re-embedding for an existing document."""
    doc = db.query(Document).filter(
        Document.id == document_id,
        Document.organization_id == admin.organization_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    job = DocumentService.reindex_document(db, document_id)
    background_tasks.add_task(run_background_ingestion, document_id, doc.organization_id)

    AuditService.log_event(
        db=db,
        action="REINDEX_DOCUMENT",
        resource_type="document",
        resource_id=str(document_id),
        user_id=admin.id,
        details=f"Triggered re-index for document '{doc.title}'",
        ip_address=get_client_ip(request),
    )

    return {"message": "Re-indexing initiated.", "job_id": job.id}


@router.get("/{document_id}/status", response_model=IngestionJobResponse)
def get_document_status(
    document_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Check the real-time status and progress of a document's ingestion job."""
    if not db.query(Document.id).filter(
        Document.id == document_id,
        Document.organization_id == admin.organization_id,
    ).first():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    job = (
        db.query(IngestionJob)
        .filter(IngestionJob.document_id == document_id)
        .order_by(desc(IngestionJob.created_at))
        .first()
    )
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No ingestion job found.")
    return job


@router.get("/{document_id}/download")
def download_document(
    document_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Download the original uploaded document."""
    doc = db.query(Document).filter(
        Document.id == document_id,
        Document.organization_id == admin.organization_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    path = storage_service.get_file_path(doc.file_path)
    media_type = "application/pdf" if doc.file_type == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return FileResponse(
        path=path,
        media_type=media_type,
        filename=doc.filename,
    )


@router.post("/{document_id}/permissions", response_model=DocumentPermissionResponse)
def add_document_permission(
    document_id: int,
    payload: DocumentPermissionCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Assign explicit document access permission to a user or role."""
    doc = db.query(Document).filter(
        Document.id == document_id,
        Document.organization_id == admin.organization_id,
    ).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    if payload.user_id is not None and not db.query(User.id).filter(
        User.id == payload.user_id,
        User.organization_id == admin.organization_id,
    ).first():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="User does not belong to this organization.")

    perm = DocumentPermission(
        document_id=document_id,
        user_id=payload.user_id,
        role_id=payload.role_id,
        permission_level=payload.permission_level,
    )
    db.add(perm)
    db.commit()
    db.refresh(perm)
    return perm


@router.get("/{document_id}/permissions", response_model=List[DocumentPermissionResponse])
def get_document_permissions(
    document_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """List all explicit access permissions configured for a document."""
    document_exists = db.query(Document.id).filter(
        Document.id == document_id,
        Document.organization_id == admin.organization_id,
    ).first()
    if not document_exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    perms = db.query(DocumentPermission).filter(DocumentPermission.document_id == document_id).all()
    return perms


@router.delete("/{document_id}/permissions/{permission_id}")
def delete_document_permission(
    document_id: int,
    permission_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Revoke a document access permission."""
    perm = (
        db.query(DocumentPermission)
        .filter(DocumentPermission.id == permission_id, DocumentPermission.document_id == document_id)
        .first()
    )
    document_exists = db.query(Document.id).filter(
        Document.id == document_id,
        Document.organization_id == admin.organization_id,
    ).first()
    if not perm or not document_exists:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Permission not found.")

    db.delete(perm)
    db.commit()
    return {"message": "Permission revoked successfully."}
