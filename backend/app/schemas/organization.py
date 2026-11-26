"""Organization request and response schemas."""

from datetime import datetime
import re
from typing import Optional
from pydantic import BaseModel, EmailStr, Field, field_validator


class OrganizationCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    slug: str = Field(..., min_length=2, max_length=100, pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$")
    logo_url: Optional[str] = Field(None, max_length=500)
    email_domain: str = Field(..., min_length=3, max_length=253)

    @field_validator("email_domain")
    @classmethod
    def normalize_email_domain(cls, value: str) -> str:
        return validate_email_domain(value)


class OrganizationUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=2, max_length=160)
    slug: Optional[str] = Field(None, min_length=2, max_length=100, pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$")
    logo_url: Optional[str] = Field(None, max_length=500)
    email_domain: Optional[str] = Field(None, min_length=3, max_length=253)
    is_active: Optional[bool] = None

    @field_validator("email_domain")
    @classmethod
    def normalize_email_domain(cls, value: Optional[str]) -> Optional[str]:
        return validate_email_domain(value) if value is not None else None


def validate_email_domain(value: str) -> str:
    domain = value.strip().lower().rstrip(".")
    labels = domain.split(".")
    if (
        len(domain) > 253
        or len(labels) < 2
        or any(
            not label
            or len(label) > 63
            or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
            for label in labels
        )
    ):
        raise ValueError("Enter a valid email domain, such as example.com.")
    return domain


class OrganizationAdminCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=2, max_length=100)
    password: str = Field(..., min_length=12)


class OrganizationResponse(BaseModel):
    id: int
    name: str
    slug: str
    logo_url: Optional[str] = None
    email_domain: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PlatformOrganizationSummary(OrganizationResponse):
    user_count: int
    active_user_count: int
    document_count: int


class PlatformOverviewResponse(BaseModel):
    organization_count: int
    active_organization_count: int
    user_count: int
    document_count: int
    conversation_count: int
