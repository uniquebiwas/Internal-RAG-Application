"""Pytest test configuration, fixtures, and in-memory test database."""

import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Force SQLite in-memory for testing
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["APP_ENV"] = "testing"
os.environ["LLM_PROVIDER"] = "custom_http"
os.environ["EMBEDDING_PROVIDER"] = "sentence_transformers"

from backend.app.core.config import settings
from backend.app.core.database import Base, get_db
from backend.app.core.security import create_access_token, hash_password
from backend.app.main import app
from backend.app.models.user import Role, User
from backend.app.models.ai_config import AIConfiguration
from backend.app.models.organization import Organization
from backend.app.models import *

# In-memory SQLite engine
engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    organization = Organization(name="Test Organization", slug="test-organization")
    db.add(organization)
    db.flush()

    # Seed roles
    admin_role = Role(name="admin", description="Administrator")
    user_role = Role(name="user", description="Standard User")
    super_admin_role = Role(name="super_admin", description="Platform Administrator")
    organization_admin_role = Role(name="org_admin", description="Organization Administrator")
    organization_user_role = Role(name="org_user", description="Organization User")
    db.add_all([admin_role, user_role, super_admin_role, organization_admin_role, organization_user_role])
    db.commit()

    # Seed admin user
    admin_user = User(
        organization_id=organization.id,
        email="test_admin@enterprise.internal",
        hashed_password=hash_password("AdminPass123!"),
        full_name="Test Administrator",
        role_id=admin_role.id,
        is_active=True,
    )
    # Seed standard user
    std_user = User(
        organization_id=organization.id,
        email="test_user@enterprise.internal",
        hashed_password=hash_password("UserPass123!"),
        full_name="Test Standard User",
        role_id=user_role.id,
        is_active=True,
    )
    super_admin_user = User(
        email="platform_admin@enterprise.internal",
        hashed_password=hash_password("PlatformAdminPass123!"),
        full_name="Platform Administrator",
        role_id=super_admin_role.id,
        is_active=True,
    )
    # Seed AI config
    ai_config = AIConfiguration(
        organization_id=organization.id,
        llm_provider="custom_http",
        llm_model="test-model",
        embedding_provider="sentence_transformers",
        embedding_model="all-MiniLM-L6-v2",
        embedding_dim=384,
        temperature=0.0,
        max_output_tokens=512,
        top_k=3,
        similarity_threshold=0.3,
        chunk_size=500,
        chunk_overlap=100,
        enable_hybrid_search=True,
        is_active=True,
    )
    db.add_all([admin_user, std_user, super_admin_user, ai_config])
    db.commit()
    db.close()
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def db_session():
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def admin_token():
    return create_access_token(subject="1", role="admin")


@pytest.fixture
def user_token():
    return create_access_token(subject="2", role="user")


@pytest.fixture
def super_admin_token():
    return create_access_token(subject="3", role="super_admin")
