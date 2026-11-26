"""Shared organization-level identity validation."""

from sqlalchemy.orm import Session
from backend.app.models.organization import Organization


def email_matches_organization_domain(db: Session, organization_id: int, email: str) -> bool:
    """Return whether an email belongs to the configured tenant domain."""
    organization = (
        db.query(Organization)
        .filter(Organization.id == organization_id)
        .first()
    )
    if not organization:
        return False
    if not organization.email_domain:
        return True
    email_domain = email.rsplit("@", 1)[-1].strip().lower()
    return email_domain == organization.email_domain.lower()
