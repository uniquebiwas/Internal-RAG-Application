"""Authentication and Security Unit & Integration Tests."""

from backend.app.core.security import hash_password, verify_password, create_access_token, decode_token


def test_password_hashing():
    raw = "SuperSecretPassword123!"
    hashed = hash_password(raw)
    assert hashed != raw
    assert verify_password(raw, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False


def test_jwt_token_creation_and_decoding():
    token = create_access_token(subject="42", role="admin")
    decoded = decode_token(token)
    assert decoded is not None
    assert decoded["sub"] == "42"
    assert decoded["role"] == "admin"
    assert decoded["type"] == "access"


def test_login_success(client):
    res = client.post(
        "/api/auth/login",
        json={"email": "test_admin@enterprise.internal", "password": "AdminPass123!"},
    )
    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["user"]["email"] == "test_admin@enterprise.internal"


def test_login_invalid_password(client):
    res = client.post(
        "/api/auth/login",
        json={"email": "test_admin@enterprise.internal", "password": "IncorrectPassword"},
    )
    assert res.status_code == 401
    assert "Incorrect email or password" in res.json()["detail"]


def test_token_refresh(client):
    login_res = client.post(
        "/api/auth/login",
        json={"email": "test_user@enterprise.internal", "password": "UserPass123!"},
    )
    refresh_token = login_res.json()["refresh_token"]

    res = client.post(
        "/api/auth/refresh",
        json={"refresh_token": refresh_token},
    )
    assert res.status_code == 200
    assert "access_token" in res.json()


def test_get_me(client, user_token):
    res = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert res.status_code == 200
    assert res.json()["email"] == "test_user@enterprise.internal"


def test_authenticated_user_can_change_password(client):
    """Password rotation verifies the current secret and accepts a unique replacement."""
    login = client.post(
        "/api/auth/login",
        json={"email": "test_admin@enterprise.internal", "password": "AdminPass123!"},
    )
    token = login.json()["access_token"]
    change = client.post(
        "/api/auth/change-password",
        json={
            "current_password": "AdminPass123!",
            "new_password": "NewUniquePasswordForTests123!",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert change.status_code == 200

    old_password = client.post(
        "/api/auth/login",
        json={"email": "test_admin@enterprise.internal", "password": "AdminPass123!"},
    )
    new_password = client.post(
        "/api/auth/login",
        json={
            "email": "test_admin@enterprise.internal",
            "password": "NewUniquePasswordForTests123!",
        },
    )
    assert old_password.status_code == 401
    assert new_password.status_code == 200
