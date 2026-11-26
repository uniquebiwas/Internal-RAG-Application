"""Pydantic schemas for Conversations, Messages, Citations, and Feedback."""

from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class MessageCitationResponse(BaseModel):
    id: int
    citation_order: int
    document_id: int
    document_title: Optional[str] = None
    document_filename: Optional[str] = None
    page_number: Optional[int] = None
    section_title: Optional[str] = None
    snippet: str
    similarity_score: Optional[float] = None

    model_config = {"from_attributes": True}


class FeedbackCreate(BaseModel):
    rating: str = Field(..., pattern="^(thumbs_up|thumbs_down)$")
    comment: Optional[str] = None


class FeedbackResponse(BaseModel):
    id: int
    message_id: int
    user_id: int
    rating: str
    comment: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    tokens_used: int
    created_at: datetime
    citations: List[MessageCitationResponse] = []
    feedback: Optional[FeedbackResponse] = None

    model_config = {"from_attributes": True}


class MessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class ConversationCreate(BaseModel):
    title: Optional[str] = Field("New Conversation", max_length=255)


class ConversationUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=255)
    is_pinned: Optional[bool] = None


class ConversationResponse(BaseModel):
    id: int
    user_id: int
    title: str
    is_pinned: bool
    created_at: datetime
    updated_at: datetime
    message_count: Optional[int] = 0

    model_config = {"from_attributes": True}


class ConversationDetailResponse(ConversationResponse):
    messages: List[MessageResponse] = []
