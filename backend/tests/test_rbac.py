"""Role-Based Access Control (RBAC) tests."""


def test_standard_user_forbidden_from_admin_dashboard(client, user_token):
    res = client.get(
        "/api/admin/dashboard/stats",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert res.status_code == 403
    assert "restricted to administrators" in res.json()["detail"]


def test_standard_user_forbidden_from_user_management(client, user_token):
    res = client.get(
        "/api/admin/users",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert res.status_code == 403


def test_standard_user_forbidden_from_ai_config(client, user_token):
    res = client.get(
        "/api/admin/ai/config",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert res.status_code == 403


def test_admin_allowed_on_admin_routes(client, admin_token):
    res_stats = client.get(
        "/api/admin/dashboard/stats",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_stats.status_code == 200

    res_users = client.get(
        "/api/admin/users",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_users.status_code == 200

    res_ai = client.get(
        "/api/admin/ai/config",
        headers={"Authorization": f"Bearer {admin_token}"},
    )
    assert res_ai.status_code == 200
