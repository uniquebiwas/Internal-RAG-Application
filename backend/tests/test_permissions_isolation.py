"""Document Permissions and Conversation Isolation tests."""

from backend.app.core.security import create_access_token
from backend.app.models.ai_config import AIConfiguration
from backend.app.models.chat import Conversation
from backend.app.models.document import Document, DocumentChunk, DocumentPermission
from backend.app.models.user import Role, User
from backend.app.models.organization import Organization
from backend.app.services.embedding_service import deterministic_fallback_embedding
from backend.app.services.permission_service import PermissionService


def test_conversation_isolation(client, db_session):
    """User B cannot access or delete User A's conversation."""
    user_a = db_session.query(User).filter(User.email == "test_user@enterprise.internal").first()
    user_b = db_session.query(User).filter(User.email == "test_admin@enterprise.internal").first()

    # Create conversation for User A
    conv_a = Conversation(
        organization_id=user_a.organization_id,
        user_id=user_a.id,
        title="User A Confidential Chat",
    )
    db_session.add(conv_a)
    db_session.commit()

    # User B tries to view User A's conversation
    token_b = create_access_token(subject=str(user_b.id), role="admin")
    res_get = client.get(
        f"/api/conversations/{conv_a.id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    # Even though user_b is admin, conversation routes enforce owner isolation
    assert res_get.status_code == 404

    # User B tries to delete User A's conversation
    res_del = client.delete(
        f"/api/conversations/{conv_a.id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert res_del.status_code == 404


def test_document_permission_filtering(db_session):
    """Standard user cannot access documents restricted to admin role."""
    std_user = db_session.query(User).filter(User.email == "test_user@enterprise.internal").first()
    admin_role = db_session.query(Role).filter(Role.name == "admin").first()

    # Create restricted document
    doc = Document(
        organization_id=std_user.organization_id,
        title="Admin Executive Compensation",
        filename="Executive-Comp.pdf",
        file_type="pdf",
        file_size=2048,
        file_path="/storage/Executive-Comp.pdf",
        checksum="secretchecksum888",
        page_count=2,
        status="indexed",
    )
    db_session.add(doc)
    db_session.commit()

    # Restrict to Admin role
    perm = DocumentPermission(document_id=doc.id, role_id=admin_role.id, permission_level="read")
    db_session.add(perm)
    db_session.commit()

    # Standard user check
    allowed_ids = PermissionService.get_accessible_document_ids(db_session, std_user)
    assert doc.id not in allowed_ids
    assert PermissionService.can_access_document(db_session, std_user, doc.id) is False


def test_document_and_admin_api_tenant_isolation(client, db_session, admin_token):
    """Organization admins cannot list or inspect another organization's documents."""
    admin = db_session.query(User).filter(User.email == "test_admin@enterprise.internal").first()
    other_org = Organization(name="Other Organization", slug="other-organization")
    db_session.add(other_org)
    db_session.flush()

    other_doc = Document(
        organization_id=other_org.id,
        title="Other tenant confidential",
        filename="confidential.pdf",
        file_type="pdf",
        file_size=1024,
        file_path="confidential.pdf",
        checksum="other-tenant-checksum",
        page_count=1,
        status="indexed",
    )
    other_user_role = db_session.query(Role).filter(Role.name == "user").first()
    other_user = User(
        organization_id=other_org.id,
        email="other_user@other-org.internal",
        hashed_password="not-used-in-test",
        full_name="Other Organization User",
        role_id=other_user_role.id,
        is_active=True,
    )
    db_session.add_all([other_doc, other_user])
    db_session.commit()
    other_conversation = Conversation(
        organization_id=other_org.id,
        user_id=other_user.id,
        title="Other tenant conversation",
    )
    db_session.add(other_conversation)
    db_session.commit()

    response = client.get(
        "/api/admin/documents",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response.status_code == 200
    assert all(item["id"] != other_doc.id for item in response.json())

    detail_response = client.get(
        f"/api/admin/documents/{other_doc.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert detail_response.status_code == 404
    assert other_doc.id not in PermissionService.get_accessible_document_ids(db_session, admin)

    users_response = client.get(
        "/api/admin/users",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert users_response.status_code == 200
    assert all(item["id"] != other_user.id for item in users_response.json())

    conversation_response = client.get(
        f"/api/conversations/{other_conversation.id}",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert conversation_response.status_code == 404


def test_super_admin_can_provision_tenant_and_org_admin(client, super_admin_token):
    """Platform organization provisioning is limited to the super-admin role."""
    org_payload = {
        "name": "Acme Research",
        "slug": "acme-research",
        "logo_url": "https://example.com/acme.svg",
        "email_domain": "acme.internal",
    }
    forbidden = client.post(
        "/api/organizations/platform",
        json=org_payload,
        headers={"Authorization": f"Bearer {create_access_token(subject='1', role='admin')}"},
    )
    assert forbidden.status_code == 403

    created = client.post(
        "/api/organizations/platform",
        json=org_payload,
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert created.status_code == 201
    organization = created.json()
    assert organization["slug"] == "acme-research"

    provisioned = client.post(
        f"/api/organizations/platform/{organization['id']}/admins",
        json={
            "email": "tenant_admin@acme.internal",
            "full_name": "Acme Administrator",
            "password": "TenantAdminPass123!",
        },
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert provisioned.status_code == 201
    assert provisioned.json()["organization_id"] == organization["id"]
    assert provisioned.json()["role"]["name"] == "org_admin"


def test_platform_controls_are_super_admin_only_and_tenant_scoped(
    client,
    db_session,
    super_admin_token,
    admin_token,
):
    """Super-admin controls span tenants while tenant admins remain organization-scoped."""
    org_response = client.post(
        "/api/organizations/platform",
        json={
            "name": "Platform Test Org",
            "slug": "platform-test-org",
            "email_domain": "example.com",
        },
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert org_response.status_code == 201
    organization_id = org_response.json()["id"]

    invalid_admin_email = client.post(
        f"/api/organizations/platform/{organization_id}/admins",
        json={
            "email": "platform_test_admin@outside.com",
            "full_name": "Invalid Domain Admin",
            "password": "TenantAdminPass123!",
        },
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert invalid_admin_email.status_code == 422

    user_response = client.post(
        f"/api/organizations/platform/{organization_id}/admins",
        json={
            "email": "platform_test_admin@example.com",
            "full_name": "Platform Test Admin",
            "password": "TenantAdminPass123!",
        },
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert user_response.status_code == 201
    user_id = user_response.json()["id"]

    summary = client.get(
        "/api/organizations/platform/summary",
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert summary.status_code == 200
    tenant_summary = next(row for row in summary.json() if row["id"] == organization_id)
    assert tenant_summary["user_count"] == 1
    assert tenant_summary["active_user_count"] == 1

    users = client.get(
        f"/api/organizations/platform/{organization_id}/users",
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert users.status_code == 200
    assert [row["id"] for row in users.json()] == [user_id]

    invalid_email_update = client.patch(
        f"/api/organizations/platform/{organization_id}/users/{user_id}",
        json={"email": "admin@outside.com"},
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert invalid_email_update.status_code == 422

    valid_email_update = client.patch(
        f"/api/organizations/platform/{organization_id}/users/{user_id}",
        json={"email": "updated-admin@example.com"},
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert valid_email_update.status_code == 200

    org_user_role = db_session.query(Role).filter(Role.name == "org_user").first()
    if not org_user_role:
        org_user_role = Role(name="org_user", description="Organization User")
        db_session.add(org_user_role)
        db_session.commit()
    roles = client.get(
        "/api/organizations/platform/roles",
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    org_user_role_id = next(role["id"] for role in roles.json() if role["name"] == "org_user")
    updated = client.patch(
        f"/api/organizations/platform/{organization_id}/users/{user_id}",
        json={"role_id": org_user_role_id},
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert updated.status_code == 200
    assert updated.json()["role"]["name"] == "org_user"

    super_role_id = db_session.query(Role).filter(Role.name == "super_admin").first().id
    forbidden_promotion = client.patch(
        f"/api/organizations/platform/{organization_id}/users/{user_id}",
        json={"role_id": super_role_id},
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert forbidden_promotion.status_code == 422

    config = client.put(
        f"/api/organizations/platform/{organization_id}/ai-config",
        json={
            "llm_provider": "openai",
            "llm_model": "gpt-test",
            "llm_api_key": "do-not-return-this-key",
            "embedding_provider": "sentence_transformers",
            "embedding_model": "all-MiniLM-L6-v2",
            "embedding_dim": 384,
        },
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert config.status_code == 200
    assert "do-not-return-this-key" not in config.text
    stored_config = (
        db_session.query(AIConfiguration)
        .filter(AIConfiguration.organization_id == organization_id)
        .first()
    )
    assert stored_config.llm_api_key_encrypted != "do-not-return-this-key"

    tenant_activity = client.get(
        f"/api/organizations/platform/audit-logs?organization_id={organization_id}",
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert tenant_activity.status_code == 200
    assert tenant_activity.json()
    assert all(row["organization_id"] == organization_id for row in tenant_activity.json())

    super_admin_tenant_users = client.get(
        "/api/admin/users",
        headers={"Authorization": f"Bearer {super_admin_token}"},
    )
    assert super_admin_tenant_users.status_code == 403

    denied = client.get(
        "/api/organizations/platform/overview",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert denied.status_code == 403


def test_organization_admin_cannot_assign_platform_or_legacy_roles(
    client,
    db_session,
    admin_token,
):
    """Tenant administration may assign only organization-scoped roles."""
    listed_roles = client.get(
        "/api/admin/roles",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert listed_roles.status_code == 200
    assert {role["name"] for role in listed_roles.json()} == {"org_admin", "org_user"}

    user = db_session.query(User).filter(User.email == "test_user@enterprise.internal").first()
    platform_role = db_session.query(Role).filter(Role.name == "super_admin").first()
    response = client.put(
        f"/api/admin/users/{user.id}",
        json={"role_id": platform_role.id},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert response.status_code == 400


def test_organization_email_domain_is_enforced_for_create_and_update(
    client,
    db_session,
    admin_token,
):
    """Organization admins may create and rename users only within their configured domain."""
    admin = db_session.query(User).filter(User.email == "test_admin@enterprise.internal").first()
    organization = db_session.query(Organization).filter(Organization.id == admin.organization_id).first()
    organization.email_domain = "enterprise.internal"
    db_session.commit()
    org_user_role = db_session.query(Role).filter(Role.name == "org_user").first()

    wrong_domain = client.post(
        "/api/admin/users",
        json={
            "email": "new-user@outside.test",
            "full_name": "New User",
            "password": "TenantUserPassword123!",
            "role_id": org_user_role.id,
            "is_active": True,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert wrong_domain.status_code == 422

    created = client.post(
        "/api/admin/users",
        json={
            "email": "new-user@enterprise.internal",
            "full_name": "New User",
            "password": "TenantUserPassword123!",
            "role_id": org_user_role.id,
            "is_active": True,
        },
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert created.status_code == 201
    user_id = created.json()["id"]

    invalid_email_update = client.put(
        f"/api/admin/users/{user_id}",
        json={"email": "changed@outside.test"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert invalid_email_update.status_code == 422

    valid_email_update = client.put(
        f"/api/admin/users/{user_id}",
        json={"email": "changed@enterprise.internal"},
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert valid_email_update.status_code == 200
    assert valid_email_update.json()["email"] == "changed@enterprise.internal"
