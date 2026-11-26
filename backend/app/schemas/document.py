"""Pydantic schemas for Documents, Chunks, and Ingestion."""

from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class DocumentResponse(BaseModel):
    id: int
    title: str
    filename: str
    file_type: str
    file_size: int
    page_count: int
    chunk_count: int
    status: str
    error_message: Optional[str] = None
    uploaded_by_id: Optional[int] = None
    created_at: datetime
    indexed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class DocumentChunkResponse(BaseModel):
    id: int
    document_id: int
    chunk_index: int
    content: str
    page_number: Optional[int] = None
    section_title: Optional[str] = None
    token_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


class IngestionJobResponse(BaseModel):
    id: int
    document_id: int
    status: str
    stage: str
    progress_percent: int
    logs: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentDetailResponse(DocumentResponse):
    chunks: List[DocumentChunkResponse] = []
    latest_job: Optional[IngestionJobResponse] = None


class DocumentPermissionCreate(BaseModel):
    document_id: int
    user_id: Optional[int] = None
    role_id: Optional[int] = None
    permission_level: str = Field(default="read", pattern="^(read|admin)$")


class DocumentPermissionResponse(BaseModel):
    id: int
    document_id: int
    user_id: Optional[int] = None
    role_id: Optional[int] = None
    permission_level: str
    created_at: datetime

    model_config = {"from_attributes": True}
