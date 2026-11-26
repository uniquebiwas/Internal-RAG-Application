"""Database bootstrap and seed routine."""

from datetime import datetime, timezone
from pathlib import Path
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.database import Base, engine, SessionLocal, enable_pgvector_extension
from backend.app.core.logging import logger
from backend.app.core.security import hash_password, encrypt_secret
from backend.app.models.user import Role, User
from backend.app.models.organization import Organization
from backend.app.models.ai_config import AIConfiguration
from backend.app.models import *  # Ensure all models are registered with Base.metadata


def init_db(db: Session = None) -> None:
    """Initialize database tables and seed baseline records."""
    close_db = False
    if db is None:
        db = SessionLocal()
        close_db = True

    try:
        # Step 1: Enable pgvector extension if Postgres
        enable_pgvector_extension()

        # Step 2: Create missing tables, then migrate existing schemas before ORM access.
        logger.info("Creating database tables if not exist...")
        Base.metadata.create_all(bind=engine)
        alembic_config = Config(str(Path(__file__).resolve().parents[3] / "alembic.ini"))
        with engine.connect() as connection:
            alembic_config.attributes["connection"] = connection
            command.upgrade(alembic_config, "head")

        # Step 3: Seed Roles
        organization = db.query(Organization).filter(Organization.slug == "default").first()
        if not organization:
            organization = Organization(name="Default Organization", slug="default", is_active=True)
            db.add(organization)
            db.commit()
            db.refresh(organization)

        admin_role = db.query(Role).filter(Role.name == "admin").first()
        if not admin_role:
            admin_role = Role(name="admin", description="Full administrative access")
            db.add(admin_role)
            db.commit()
            db.refresh(admin_role)
            logger.info("Created 'admin' role.")

        user_role = db.query(Role).filter(Role.name == "user").first()
        if not user_role:
            user_role = Role(name="user", description="Standard enterprise user access")
            db.add(user_role)
            db.commit()
            db.refresh(user_role)
            logger.info("Created 'user' role.")

        organization_admin_role = db.query(Role).filter(Role.name == "org_admin").first()
        if not organization_admin_role:
            organization_admin_role = Role(
                name="org_admin",
                description="Manages users, documents, and settings within one organization",
            )
            db.add(organization_admin_role)

        organization_user_role = db.query(Role).filter(Role.name == "org_user").first()
        if not organization_user_role:
            organization_user_role = Role(
                name="org_user",
                description="Uses assistant and permitted organizational knowledge",
            )
            db.add(organization_user_role)

        super_admin_role = db.query(Role).filter(Role.name == "super_admin").first()
        if not super_admin_role:
            super_admin_role = Role(name="super_admin", description="Platform-wide organization management")
            db.add(super_admin_role)
        db.commit()
        db.refresh(super_admin_role)

        # Step 4: Seed First Admin User
        admin_user = db.query(User).filter(User.email == settings.FIRST_ADMIN_EMAIL).first()
        if not admin_user:
            admin_user = User(
                organization_id=None,
                email=settings.FIRST_ADMIN_EMAIL,
                hashed_password=hash_password(settings.FIRST_ADMIN_PASSWORD),
                full_name=settings.FIRST_ADMIN_NAME,
                role_id=super_admin_role.id,
                is_active=True,
            )
            db.add(admin_user)
            db.commit()
            logger.info(f"Created default admin user: {settings.FIRST_ADMIN_EMAIL}")
        elif admin_user.role and admin_user.role.name == "admin":
            admin_user.role_id = super_admin_role.id
            admin_user.organization_id = None
            db.commit()

        # Step 5: Seed or Sync AI Configuration
        ai_config = (
            db.query(AIConfiguration)
            .filter(
                AIConfiguration.is_active == True,
                AIConfiguration.organization_id == organization.id,
            )
            .first()
        )
        encrypted_key = encrypt_secret(settings.LLM_API_KEY) if settings.LLM_API_KEY else None
        if not ai_config:
            ai_config = AIConfiguration(
                organization_id=organization.id,
                llm_provider=settings.LLM_PROVIDER,
                llm_model=settings.LLM_MODEL,
                llm_api_base=settings.LLM_API_BASE,
                llm_api_key_encrypted=encrypted_key,
                embedding_provider=settings.EMBEDDING_PROVIDER,
                embedding_model=settings.EMBEDDING_MODEL,
                embedding_dim=settings.EMBEDDING_DIMENSION,
                temperature=settings.LLM_TEMPERATURE,
                max_output_tokens=settings.LLM_MAX_TOKENS,
                top_k=settings.TOP_K_RETRIEVAL,
                similarity_threshold=settings.SIMILARITY_THRESHOLD,
                chunk_size=settings.CHUNK_SIZE_TOKENS,
                chunk_overlap=settings.CHUNK_OVERLAP_TOKENS,
                enable_hybrid_search=settings.ENABLE_HYBRID_SEARCH,
                is_active=True,
            )
            db.add(ai_config)
            db.commit()
            logger.info("Seeded initial AI configuration.")
        else:
            if ai_config.organization_id is None:
                ai_config.organization_id = organization.id
            # Sync provider, model, and api key from settings if updated in environment
            if settings.LLM_PROVIDER:
                ai_config.llm_provider = settings.LLM_PROVIDER
            if settings.LLM_MODEL:
                ai_config.llm_model = settings.LLM_MODEL
            if settings.LLM_API_BASE:
                ai_config.llm_api_base = settings.LLM_API_BASE
            if settings.LLM_API_KEY:
                ai_config.llm_api_key_encrypted = encrypted_key
            db.commit()
            logger.info("Synchronized AI configuration with environment settings.")

    except Exception as e:
        logger.error(f"Error during database initialization: {e}")
        db.rollback()
        raise
    finally:
        if close_db:
            db.close()


if __name__ == "__main__":
    init_db()
    print("Database initialization completed successfully.")
