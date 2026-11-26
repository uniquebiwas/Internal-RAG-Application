"""Pydantic schemas for AI Model Configuration and Connection Testing."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


class AIConfigResponse(BaseModel):
    id: int
    llm_provider: str
    llm_model: str
    llm_api_base: Optional[str] = None
    llm_api_key_masked: str = ""
    embedding_provider: str
    embedding_model: str
    embedding_dim: int
    temperature: float
    max_output_tokens: int
    top_k: int
    similarity_threshold: float
    chunk_size: int
    chunk_overlap: int
    enable_hybrid_search: bool
    system_prompt: str
    is_active: bool
    updated_at: datetime

    model_config = {"from_attributes": True}


class AIConfigUpdate(BaseModel):
    llm_provider: Optional[str] = Field(None, pattern="^(openai|ollama|gemini|custom_http)$")
    llm_model: Optional[str] = None
    llm_api_base: Optional[str] = None
    llm_api_key: Optional[str] = None  # If provided, updates encrypted key
    embedding_provider: Optional[str] = Field(None, pattern="^(sentence_transformers|openai|ollama|gemini)$")
    embedding_model: Optional[str] = None
    embedding_dim: Optional[int] = Field(None, ge=64, le=4096)
    temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    max_output_tokens: Optional[int] = Field(None, ge=64, le=8192)
    top_k: Optional[int] = Field(None, ge=1, le=50)
    similarity_threshold: Optional[float] = Field(None, ge=0.0, le=1.0)
    chunk_size: Optional[int] = Field(None, ge=100, le=4000)
    chunk_overlap: Optional[int] = Field(None, ge=0, le=1000)
    enable_hybrid_search: Optional[bool] = None
    system_prompt: Optional[str] = None


class TestConnectionRequest(BaseModel):
    llm_provider: str
    llm_model: str
    llm_api_base: Optional[str] = None
    llm_api_key: Optional[str] = None


class TestConnectionResponse(BaseModel):
    success: bool
    message: str
    latency_ms: Optional[float] = None
    response_sample: Optional[str] = None
