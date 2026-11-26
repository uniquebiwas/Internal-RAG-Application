"""AI configuration model for dynamic admin settings."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship
from backend.app.core.database import Base


class AIConfiguration(Base):
    __tablename__ = "ai_configurations"

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    llm_provider = Column(String(50), default="openai", nullable=False)
    llm_model = Column(String(100), default="gpt-4o-mini", nullable=False)
    llm_api_base = Column(String(255), default="https://api.openai.com/v1", nullable=True)
    llm_api_key_encrypted = Column(Text, nullable=True)
    embedding_provider = Column(String(50), default="sentence_transformers", nullable=False)
    embedding_model = Column(String(100), default="all-MiniLM-L6-v2", nullable=False)
    embedding_dim = Column(Integer, default=384, nullable=False)
    temperature = Column(Float, default=0.0, nullable=False)
    max_output_tokens = Column(Integer, default=1024, nullable=False)
    top_k = Column(Integer, default=5, nullable=False)
    similarity_threshold = Column(Float, default=0.55, nullable=False)
    chunk_size = Column(Integer, default=800, nullable=False)
    chunk_overlap = Column(Integer, default=150, nullable=False)
    enable_hybrid_search = Column(Boolean, default=True, nullable=False)
    system_prompt = Column(
        Text,
        default=(
            "You are the Internal Knowledge Assistant for the organization. "
            "Your role is to answer user questions using ONLY the provided document excerpts. "
            "Never assume, extrapolate, or hallucinate information not explicitly present in the provided context. "
            "If the provided context does not contain enough information to answer the question, state: "
            "'I could not find sufficient information in the available internal documents to answer this question.' "
            "Always reference the relevant source documents for every factual claim."
        ),
        nullable=False,
    )
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    organization = relationship("Organization", back_populates="ai_configurations")
