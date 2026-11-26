"""Chat and RAG Question-Answering API router."""

from typing import List
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session
from backend.app.api.deps import get_client_ip, get_current_user
from backend.app.core.database import get_db
from backend.app.models.chat import Conversation, Feedback, Message
from backend.app.models.user import User
from backend.app.schemas.chat import (
    FeedbackCreate,
    FeedbackResponse,
    MessageCitationResponse,
    MessageCreate,
    MessageResponse,
)
from backend.app.services.rag_service import RAGService

router = APIRouter(prefix="/chat", tags=["AI Chat & RAG"])


@router.post("/{conversation_id}/messages", response_model=MessageResponse)
def post_message(
    conversation_id: int,
    payload: MessageCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Ask a question within a conversation, invoking the grounded RAG pipeline."""
    try:
        assistant_msg = RAGService.answer_question(
            db=db,
            conversation_id=conversation_id,
            user_message=payload.content.strip(),
            user=current_user,
            ip_address=get_client_ip(request),
        )

        citations_data = [
            MessageCitationResponse(
                id=c.id,
                citation_order=c.citation_order,
                document_id=c.document_id,
                document_title=c.document.title if c.document else "Document",
                document_filename=c.document.filename if c.document else "file",
                page_number=c.page_number,
                section_title=c.section_title,
                snippet=c.snippet,
                similarity_score=c.similarity_score,
            )
            for c in assistant_msg.citations
        ]

        return MessageResponse(
            id=assistant_msg.id,
            conversation_id=assistant_msg.conversation_id,
            role=assistant_msg.role,
            content=assistant_msg.content,
            tokens_used=assistant_msg.tokens_used,
            created_at=assistant_msg.created_at,
            citations=citations_data,
            feedback=assistant_msg.feedback,
        )

    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"RAG generation failed: {str(e)}")


@router.get("/{conversation_id}/messages", response_model=List[MessageResponse])
def get_conversation_messages(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Retrieve message history for a conversation."""
    conv = (
        db.query(Conversation)
        .filter(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user.id,
            Conversation.organization_id == current_user.organization_id,
        )
        .first()
    )
    if not conv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")

    results = []
    for msg in conv.messages:
        citations_data = [
            MessageCitationResponse(
                id=c.id,
                citation_order=c.citation_order,
                document_id=c.document_id,
                document_title=c.document.title if c.document else "Document",
                document_filename=c.document.filename if c.document else "file",
                page_number=c.page_number,
                section_title=c.section_title,
                snippet=c.snippet,
                similarity_score=c.similarity_score,
            )
            for c in msg.citations
        ]
        results.append(
            MessageResponse(
                id=msg.id,
                conversation_id=msg.conversation_id,
                role=msg.role,
                content=msg.content,
                tokens_used=msg.tokens_used,
                created_at=msg.created_at,
                citations=citations_data,
                feedback=msg.feedback,
            )
        )
    return results


@router.post("/messages/{message_id}/feedback", response_model=FeedbackResponse)
def submit_feedback(
    message_id: int,
    payload: FeedbackCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Submit rating and optional feedback comment on an AI-generated answer."""
    msg = (
        db.query(Message)
        .join(Conversation)
        .filter(
            Message.id == message_id,
            Conversation.user_id == current_user.id,
            Conversation.organization_id == current_user.organization_id,
        )
        .first()
    )
    if not msg or msg.role != "assistant":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Assistant message not found.")

    # Update existing feedback or create new
    existing_feedback = db.query(Feedback).filter(Feedback.message_id == message_id).first()
    if existing_feedback:
        existing_feedback.rating = payload.rating
        existing_feedback.comment = payload.comment
        db.commit()
        db.refresh(existing_feedback)
        return existing_feedback

    feedback = Feedback(
        message_id=message_id,
        user_id=current_user.id,
        rating=payload.rating,
        comment=payload.comment,
    )
    db.add(feedback)
    db.commit()
    db.refresh(feedback)
    return feedback
