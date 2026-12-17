import uuid
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from fastapi.testclient import TestClient

from app.auth import repository as auth_repository
from app.auth import services as auth_services
from app.auth.constants import KycStatus, UserRole
from app.auth.models import Account, DeviceToken, User
from app.auth.schemas import TokenPair
from app.config import settings
from app.database import get_session
from app.main import app


def _make_user(
    user_id: str | None = None,
    phone: str = "+1234567890",
    email: str = "user@example.com",
    role: UserRole = UserRole.GUEST,
    kyc_status: KycStatus = KycStatus.UNVERIFIED,
) -> User:
    now = datetime.now(UTC)
    return User(
        id=user_id or str(uuid.uuid4()),
        phone_number=phone,
        email=email,
        firebase_uid=None,
        display_name="Test User",
        locale="ar",
        role=str(role),
        kyc_status=str(kyc_status),
        is_active=True,
        created_at=now,
        updated_at=now,
    )


def _make_account(user_id: str) -> Account:
    now = datetime.now(UTC)
    return Account(
        id=str(uuid.uuid4()),
        user_id=user_id,
        legal_name="Test Account",
        national_id="1234567890",
        tax_id="T123",
        created_at=now,
        updated_at=now,
    )


def _make_get_session_override(fake_session: AsyncMock):
    async def _override() -> AsyncMock:
        yield fake_session

    return _override


@pytest.fixture
def auth_client(client: TestClient, fake_session: AsyncMock) -> TestClient:
    app.dependency_overrides[get_session] = _make_get_session_override(fake_session)
    yield client
    app.dependency_overrides.pop(get_session, None)


def test_get_otp_challenge(auth_client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(auth_services.settings, "AKEDLY_API_KEY", "test_key")
    monkeypatch.setattr(auth_services.settings, "AKEDLY_PIPELINE_ID", "test_pipeline")

    async def fake_akedly_call(method, path, *, params=None, json_body=None):
        return {
            "status": "success",
            "data": {
                "challenge": "deadbeef",
                "difficulty": 4,
                "challengeToken": "tok-1",
                "challengeRequired": True,
                "turnstile": {"required": True, "siteKey": "site-key-1"},
            },
        }

    monkeypatch.setattr(auth_services, "_akedly_call", fake_akedly_call)

    response = auth_client.get("/api/v1/auth/otp/challenge")

    assert response.status_code == 200
    data = response.json()
    assert data["challenge"] == "deadbeef"
    assert data["difficulty"] == 4
    assert data["challenge_token"] == "tok-1"
    assert data["turnstile_required"] is True
    assert data["turnstile_site_key"] == "site-key-1"
    # The response body must never leak the API key/pipeline ID.
    assert "test_key" not in response.text
    assert "test_pipeline" not in response.text


def test_send_otp(auth_client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(auth_services.settings, "AKEDLY_API_KEY", "test_key")
    monkeypatch.setattr(auth_services.settings, "AKEDLY_PIPELINE_ID", "test_pipeline")

    async def fake_akedly_call(method, path, *, params=None, json_body=None):
        if path == "/transactions/challenge":
            return {
                "status": "success",
                "data": {
                    "challenge": "aa",
                    "difficulty": 0,
                    "challengeToken": "tok-1",
                    "challengeRequired": True,
                    "turnstile": {"required": False},
                },
            }
        return {
            "status": "success",
            "message": "OTP sent successfully",
            "data": {"transactionID": "txn-1", "transactionReqID": "req-1"},
        }

    monkeypatch.setattr(auth_services, "_akedly_call", fake_akedly_call)

    response = auth_client.post("/api/v1/auth/otp/send", json={"phone_number": "+1234567890"})

    assert response.status_code == 200
    data = response.json()
    assert data["phone_number"] == "+1234567890"
    assert data["status"] == "OTP sent successfully"


def test_verify_otp(auth_client: TestClient, monkeypatch) -> None:
    user = _make_user()
    token_pair = TokenPair(access_token="access", refresh_token="refresh", expires_in=900)
    monkeypatch.setattr("app.auth.services.verify_otp", AsyncMock(return_value=True))
    monkeypatch.setattr(
        "app.auth.services.get_or_create_user_by_phone", AsyncMock(return_value=user)
    )
    monkeypatch.setattr(
        "app.auth.services.create_token_pair", AsyncMock(return_value=token_pair)
    )

    response = auth_client.post(
        "/api/v1/auth/otp/verify",
        json={"phone_number": "+1234567890", "code": "123456"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["access_token"] == "access"
    assert data["refresh_token"] == "refresh"


def test_verify_otp_invalid(auth_client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr("app.auth.services.verify_otp", AsyncMock(return_value=False))

    response = auth_client.post(
        "/api/v1/auth/otp/verify",
        json={"phone_number": "+1234567890", "code": "000000"},
    )

    assert response.status_code == 401


def test_firebase_auth(auth_client: TestClient, monkeypatch) -> None:
    user = _make_user()
    token_pair = TokenPair(access_token="access", refresh_token="refresh", expires_in=900)
    monkeypatch.setattr(
        "app.auth.services.verify_firebase_id_token",
        AsyncMock(return_value={"sub": "firebase123", "email": "fb@example.com"}),
    )
    monkeypatch.setattr(
        "app.auth.services.get_or_create_user_from_firebase", AsyncMock(return_value=user)
    )
    monkeypatch.setattr(
        "app.auth.services.create_token_pair", AsyncMock(return_value=token_pair)
    )

    response = auth_client.post("/api/v1/auth/firebase", json={"id_token": "token"})

    assert response.status_code == 200
    data = response.json()
    assert data["access_token"] == "access"


def test_refresh_token(auth_client: TestClient, monkeypatch) -> None:
    token_pair = TokenPair(access_token="access2", refresh_token="refresh2", expires_in=900)
    monkeypatch.setattr(
        "app.auth.services.rotate_refresh_token", AsyncMock(return_value=token_pair)
    )

    response = auth_client.post("/api/v1/auth/refresh", json={"refresh_token": "old"})

    assert response.status_code == 200
    data = response.json()
    assert data["access_token"] == "access2"


def test_logout(auth_client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.auth.services.revoke_refresh_token", AsyncMock(return_value=None)
    )

    response = auth_client.post("/api/v1/auth/logout", json={"refresh_token": "old"})

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_get_me(auth_client: TestClient, monkeypatch) -> None:
    user = _make_user()
    monkeypatch.setattr(
        "app.auth.repository.get_user_by_id", AsyncMock(return_value=user)
    )
    token = auth_services.create_access_token(user)

    response = auth_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == user.id
    assert data["kyc_status"] == "unverified"


def test_get_me_missing_token(auth_client: TestClient) -> None:
    response = auth_client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_get_account(auth_client: TestClient, monkeypatch) -> None:
    user = _make_user()
    account = _make_account(user.id)
    monkeypatch.setattr(
        "app.auth.repository.get_user_by_id", AsyncMock(return_value=user)
    )
    monkeypatch.setattr(
        "app.auth.repository.get_account_by_user_id",
        AsyncMock(return_value=account),
    )
    token = auth_services.create_access_token(user)

    response = auth_client.get(
        "/api/v1/auth/me/account", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["user_id"] == user.id
    assert data["legal_name"] == "Test Account"


def test_update_account(auth_client: TestClient, monkeypatch) -> None:
    user = _make_user()
    account = _make_account(user.id)
    monkeypatch.setattr(
        "app.auth.repository.get_user_by_id", AsyncMock(return_value=user)
    )
    monkeypatch.setattr(
        "app.auth.repository.get_account_by_user_id",
        AsyncMock(return_value=account),
    )
    monkeypatch.setattr(
        "app.auth.repository.update_account",
        AsyncMock(return_value=account),
    )
    token = auth_services.create_access_token(user)

    response = auth_client.patch(
        "/api/v1/auth/me/account",
        json={"legal_name": "New Name"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["legal_name"] == "Test Account"


def test_update_me_display_name(auth_client: TestClient, monkeypatch) -> None:
    user = _make_user()
    updated = _make_user(user_id=user.id)
    updated.display_name = "New Display"
    monkeypatch.setattr(
        "app.auth.repository.get_user_by_id", AsyncMock(return_value=user)
    )
    monkeypatch.setattr(
        "app.auth.repository.update_user", AsyncMock(return_value=updated)
    )
    token = auth_services.create_access_token(user)

    response = auth_client.patch(
        "/api/v1/auth/me",
        json={"display_name": "New Display"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["display_name"] == "New Display"


def test_update_me_ignores_identity_fields(
    auth_client: TestClient, monkeypatch
) -> None:
    """PATCH /me must not mutate sign-in identities or legal fields — extra
    keys are dropped by the restricted schema."""
    user = _make_user()
    update_user = AsyncMock(return_value=user)
    monkeypatch.setattr(
        "app.auth.repository.get_user_by_id", AsyncMock(return_value=user)
    )
    monkeypatch.setattr("app.auth.repository.update_user", update_user)
    token = auth_services.create_access_token(user)

    response = auth_client.patch(
        "/api/v1/auth/me",
        json={"email": "attacker@example.com", "legal_name": "X"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    update_user.assert_not_awaited()


def test_update_account_legal_name_locked_when_kyc_verified(
    auth_client: TestClient, monkeypatch
) -> None:
    user = _make_user(kyc_status=KycStatus.VERIFIED)
    account = _make_account(user.id)
    monkeypatch.setattr(
        "app.auth.repository.get_user_by_id", AsyncMock(return_value=user)
    )
    monkeypatch.setattr(
        "app.auth.repository.get_account_by_user_id",
        AsyncMock(return_value=account),
    )
    update_account_mock = AsyncMock(return_value=account)
    monkeypatch.setattr(
        "app.auth.repository.update_account", update_account_mock
    )
    token = auth_services.create_access_token(user)

    response = auth_client.patch(
        "/api/v1/auth/me/account",
        json={"legal_name": "New Name"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422
    update_account_mock.assert_not_awaited()


def test_public_key(auth_client: TestClient) -> None:
    response = auth_client.get("/api/v1/auth/.well-known/jwks.json")
    assert response.status_code == 200
    assert response.json()["public_key"] == settings.JWT_PUBLIC_KEY


def test_jwt_round_trip() -> None:
    user = _make_user()
    token = auth_services.create_access_token(user)
    payload = jwt.decode(
        token, settings.JWT_PUBLIC_KEY, algorithms=[settings.JWT_ALGORITHM]
    )
    assert payload["sub"] == user.id
    assert payload["type"] == "access"
    assert payload["kyc_status"] == "unverified"


# ============================================================
# AUTH REPOSITORY COVERAGE
# ============================================================

@pytest.mark.asyncio
async def test_get_device_token_by_token(fake_session: AsyncMock) -> None:
    token = DeviceToken(
        id=str(uuid.uuid4()),
        user_id="user-1",
        token="device-token-1",
        platform="ios",
        app_version="1.0",
        is_active=True,
        last_used_at=datetime.now(UTC),
    )
    mock_result = MagicMock()
    mock_result.scalar_one_or_none.return_value = token
    fake_session.execute = AsyncMock(return_value=mock_result)
    result = await auth_repository.get_device_token_by_token(fake_session, "device-token-1")
    assert result == token


@pytest.mark.asyncio
async def test_upsert_device_token_updates_existing(fake_session: AsyncMock, monkeypatch) -> None:
    existing = DeviceToken(
        id=str(uuid.uuid4()),
        user_id="user-1",
        token="device-token-1",
        platform="ios",
        app_version="1.0",
        is_active=True,
        last_used_at=datetime.now(UTC),
    )
    monkeypatch.setattr(
        auth_repository,
        "get_device_token_by_token",
        AsyncMock(return_value=existing),
    )
    result = await auth_repository.upsert_device_token(
        fake_session, "user-1", "device-token-1", "android", "2.0"
    )
    assert result.platform == "android"
    assert result.app_version == "2.0"


@pytest.mark.asyncio
async def test_upsert_device_token_creates_new(fake_session: AsyncMock, monkeypatch) -> None:
    monkeypatch.setattr(
        auth_repository,
        "get_device_token_by_token",
        AsyncMock(return_value=None),
    )
    result = await auth_repository.upsert_device_token(
        fake_session, "user-1", "new-token", "ios", "1.0"
    )
    assert result.token == "new-token"
    assert result.user_id == "user-1"
    assert fake_session.add.called


# ============================================================
# AUTH DEPENDENCIES COVERAGE
# ============================================================

def test_get_current_user_invalid_payload(auth_client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(
        auth_services,
        "decode_token",
        MagicMock(return_value={"sub": ""}),
    )
    response = auth_client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer invalid-token"}
    )
    assert response.status_code == 401


def test_get_current_user_not_found(auth_client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(
        auth_services,
        "decode_token",
        MagicMock(return_value={"sub": "missing-user"}),
    )
    monkeypatch.setattr(
        auth_repository,
        "get_user_by_id",
        AsyncMock(return_value=None),
    )
    response = auth_client.get(
        "/api/v1/auth/me", headers={"Authorization": "Bearer some-token"}
    )
    assert response.status_code == 401


def test_get_current_user_disabled(auth_client: TestClient, monkeypatch) -> None:
    user = _make_user()
    user.is_active = False
    monkeypatch.setattr(
        auth_services,
        "decode_token",
        MagicMock(return_value={"sub": user.id}),
    )
    monkeypatch.setattr(
        auth_repository,
        "get_user_by_id",
        AsyncMock(return_value=user),
    )
    token = auth_services.create_access_token(user)
    response = auth_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401


def test_get_current_user_kyc_changed(auth_client: TestClient, monkeypatch) -> None:
    user = _make_user(kyc_status=KycStatus.VERIFIED)
    monkeypatch.setattr(
        auth_services,
        "decode_token",
        MagicMock(return_value={"sub": user.id, "kyc_status": "rejected"}),
    )
    monkeypatch.setattr(
        auth_repository,
        "get_user_by_id",
        AsyncMock(return_value=user),
    )
    token = auth_services.create_access_token(user)
    response = auth_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert response.status_code == 401


def test_require_kyc_verified_rejects_unverified(auth_client: TestClient, monkeypatch) -> None:
    user = _make_user(kyc_status=KycStatus.UNVERIFIED)
    monkeypatch.setattr(
        auth_repository,
        "get_user_by_id",
        AsyncMock(return_value=user),
    )
    token = auth_services.create_access_token(user)
    response = auth_client.patch(
        "/api/v1/auth/me/role",
        json={"role": "host"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 422


def test_delete_me_account_blocks_active_booking(
    auth_client: TestClient, fake_session: AsyncMock
) -> None:
    user = _make_user()
    fake_session.get.return_value = user
    result = _make_session_result()
    result.scalars.return_value.first.return_value = MagicMock()
    fake_session.execute.return_value = result
    token = auth_services.create_access_token(user)

    response = auth_client.delete(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422
    assert user.is_active is True


def test_delete_me_account_blocks_listed_unit(
    auth_client: TestClient, fake_session: AsyncMock
) -> None:
    user = _make_user()
    fake_session.get.return_value = user
    result = _make_session_result()
    result.scalars.return_value.first = MagicMock(side_effect=[None, MagicMock()])
    fake_session.execute.return_value = result
    token = auth_services.create_access_token(user)

    response = auth_client.delete(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422
    assert user.is_active is True


def _make_session_result() -> MagicMock:
    """Return a MagicMock that mimics session.execute().scalars() results."""
    result = MagicMock()
    result.scalars.return_value = MagicMock(
        all=MagicMock(return_value=[]),
        first=MagicMock(return_value=None),
    )
    result.scalar_one_or_none.return_value = None
    return result


def test_get_me_export(auth_client: TestClient, fake_session: AsyncMock) -> None:
    user = _make_user()
    fake_session.get.return_value = user
    fake_session.execute.return_value = _make_session_result()
    token = auth_services.create_access_token(user)

    response = auth_client.get(
        "/api/v1/auth/me/export",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["export"]["profile"]["id"] == user.id
    assert body["export"]["profile"]["role"] == user.role
    assert "listings" in body["export"]
    assert "bookings" in body["export"]
    assert "payments" in body["export"]


def test_delete_me_account(auth_client: TestClient, fake_session: AsyncMock) -> None:
    user = _make_user()
    fake_session.get.return_value = user
    fake_session.execute.return_value = _make_session_result()
    token = auth_services.create_access_token(user)

    response = auth_client.delete(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "deleted"
    assert user.is_active is False
    assert user.phone_number is None
    assert user.email is None
    assert user.display_name == "Deleted user"


def test_dev_token_success(auth_client: TestClient, monkeypatch) -> None:
    """Dev-token endpoint issues tokens for a known user in development.
    The acceptance Guest fixture (seed-accept-gues-0000-000000000001) is the
    local Dev Login target for Guest — not Layla (who was upgraded to host)."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", True)
    user = _make_user(user_id="seed-accept-gues-0000-000000000001")
    token_pair = TokenPair(access_token="access", refresh_token="refresh", expires_in=900)
    monkeypatch.setattr(
        auth_repository, "get_user_by_id", AsyncMock(return_value=user)
    )
    monkeypatch.setattr(
        auth_services, "create_token_pair", AsyncMock(return_value=token_pair)
    )

    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "seed-accept-gues-0000-000000000001"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["access_token"] == "access"
    assert data["refresh_token"] == "refresh"


def test_dev_token_user_not_found(auth_client: TestClient, monkeypatch) -> None:
    """Dev-token returns 401 for an unknown user ID."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", True)
    monkeypatch.setattr(
        auth_repository, "get_user_by_id", AsyncMock(return_value=None)
    )

    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "nonexistent-user-id"},
    )

    assert response.status_code == 401


def test_dev_token_inactive_user(auth_client: TestClient, monkeypatch) -> None:
    """Dev-token rejects inactive users."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", True)
    user = _make_user()
    user.is_active = False
    monkeypatch.setattr(
        auth_repository, "get_user_by_id", AsyncMock(return_value=user)
    )

    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": user.id},
    )

    assert response.status_code == 401


def test_otp_verify_creates_new_user_as_guest(
    auth_client: TestClient, monkeypatch
) -> None:
    """OTP verification creates a new user with GUEST role (registration flow)."""
    new_user = _make_user(
        user_id="new-user-id", phone="+201000000000", role=UserRole.GUEST
    )
    token_pair = TokenPair(access_token="access", refresh_token="refresh", expires_in=900)
    monkeypatch.setattr("app.auth.services.verify_otp", AsyncMock(return_value=True))
    monkeypatch.setattr(
        "app.auth.services.get_or_create_user_by_phone", AsyncMock(return_value=new_user)
    )
    monkeypatch.setattr(
        "app.auth.services.create_token_pair", AsyncMock(return_value=token_pair)
    )

    response = auth_client.post(
        "/api/v1/auth/otp/verify",
        json={"phone_number": "+201000000000", "code": "123456"},
    )

    assert response.status_code == 200
    # Verify get_or_create_user_by_phone was called (registration = first OTP login)
    auth_services.get_or_create_user_by_phone.assert_called_once()


def test_role_upgrade_to_host_requires_kyc(
    auth_client: TestClient, monkeypatch
) -> None:
    """Role upgrade to host requires KYC verification — no public host registration."""
    user = _make_user(kyc_status=KycStatus.UNVERIFIED, role=UserRole.GUEST)
    monkeypatch.setattr(
        auth_repository, "get_user_by_id", AsyncMock(return_value=user)
    )
    token = auth_services.create_access_token(user)

    response = auth_client.patch(
        "/api/v1/auth/me/role",
        json={"role": "host"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422


def test_role_upgrade_to_admin_rejected(
    auth_client: TestClient, monkeypatch
) -> None:
    """Role upgrade to admin is not supported — no privilege escalation."""
    user = _make_user(kyc_status=KycStatus.VERIFIED, role=UserRole.GUEST)
    monkeypatch.setattr(
        auth_repository, "get_user_by_id", AsyncMock(return_value=user)
    )
    token = auth_services.create_access_token(user)

    response = auth_client.patch(
        "/api/v1/auth/me/role",
        json={"role": "admin"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 422


def test_dev_token_rejected_in_production(auth_client: TestClient, monkeypatch) -> None:
    """Dev-token must not be available in production environment."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "production")
    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "seed-accept-gues-0000-000000000001"},
    )
    assert response.status_code == 404


def test_dev_token_acceptance_guest_is_guest_role(
    auth_client: TestClient, monkeypatch
) -> None:
    """The acceptance Guest Dev Login target must have role=guest, not host."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", True)
    user = _make_user(
        user_id="seed-accept-gues-0000-000000000001", role=UserRole.GUEST
    )
    token_pair = TokenPair(access_token="access", refresh_token="refresh", expires_in=900)
    monkeypatch.setattr(
        auth_repository, "get_user_by_id", AsyncMock(return_value=user)
    )
    monkeypatch.setattr(
        auth_services, "create_token_pair", AsyncMock(return_value=token_pair)
    )

    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "seed-accept-gues-0000-000000000001"},
    )
    assert response.status_code == 200
    # The user object passed to create_token_pair must have guest role
    called_user = auth_services.create_token_pair.call_args[0][1]
    assert called_user.role == UserRole.GUEST


# ---------------------------------------------------------------------------
# REGRESSION: Dev Login must work in staging (Preview) environment
# and CORS must support regex patterns for Vercel preview URLs.
# ---------------------------------------------------------------------------


def test_dev_token_rejected_in_staging(auth_client: TestClient, monkeypatch) -> None:
    """Dev-token in staging requires the TEMPORARY allowlist — with an
    empty allowlist every user ID is rejected."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", True)
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ALLOWED_USER_IDS", "")

    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "seed-accept-gues-0000-000000000001"},
    )
    assert response.status_code == 404


def test_dev_token_staging_allowlisted_user_succeeds(
    auth_client: TestClient, monkeypatch
) -> None:
    """TEMPORARY: staging dev-token works for allowlisted demo IDs only."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", True)
    monkeypatch.setattr(
        auth_services.settings,
        "DEV_TOKEN_ALLOWED_USER_IDS",
        "seed-accept-gues-0000-000000000001, qa-host-0000-0000-0000000000002",
    )
    user = _make_user(user_id="seed-accept-gues-0000-000000000001")
    token_pair = TokenPair(access_token="access", refresh_token="refresh", expires_in=900)
    monkeypatch.setattr(
        auth_repository, "get_user_by_id", AsyncMock(return_value=user)
    )
    monkeypatch.setattr(
        auth_services, "create_token_pair", AsyncMock(return_value=token_pair)
    )

    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "seed-accept-gues-0000-000000000001"},
    )
    assert response.status_code == 200
    assert response.json()["access_token"] == "access"


def test_dev_token_staging_rejects_non_allowlisted_user(
    auth_client: TestClient, monkeypatch
) -> None:
    """TEMPORARY: staging dev-token rejects arbitrary/real user IDs even
    when the allowlist is configured."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", True)
    monkeypatch.setattr(
        auth_services.settings,
        "DEV_TOKEN_ALLOWED_USER_IDS",
        "seed-accept-gues-0000-000000000001",
    )

    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "bfb21a4a-0f25-4136-bfaa-29ec77e0706c"},
    )
    assert response.status_code == 404


def test_dev_token_production_rejects_allowlisted_user(
    auth_client: TestClient, monkeypatch
) -> None:
    """ENVIRONMENT=production dominates the allowlist: even a listed demo
    ID gets 404 in production."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", True)
    monkeypatch.setattr(
        auth_services.settings,
        "DEV_TOKEN_ALLOWED_USER_IDS",
        "seed-accept-gues-0000-000000000001",
    )
    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "seed-accept-gues-0000-000000000001"},
    )
    assert response.status_code == 404


def test_dev_token_rejected_in_production_env(auth_client: TestClient, monkeypatch) -> None:
    """Dev-token must NOT be available in production environment."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "production")
    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "seed-accept-gues-0000-000000000001"},
    )
    assert response.status_code == 404


def test_dev_token_rejected_in_staging_without_opt_in(
    auth_client: TestClient, monkeypatch
) -> None:
    """ENVIRONMENT=staging alone must NOT expose dev-token — a production
    deployment mislabeled as staging still cannot mint dev tokens unless
    DEV_TOKEN_ENABLED is explicitly set."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "staging")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", False)
    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "seed-accept-gues-0000-000000000001"},
    )
    assert response.status_code == 404


def test_dev_token_rejected_in_development_without_opt_in(
    auth_client: TestClient, monkeypatch
) -> None:
    """Dev-token is off by default even in development — requires the
    explicit DEV_TOKEN_ENABLED opt-in."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", False)
    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "seed-accept-gues-0000-000000000001"},
    )
    assert response.status_code == 404


def test_dev_token_production_overrides_flag(
    auth_client: TestClient, monkeypatch
) -> None:
    """ENVIRONMENT=production must dominate: dev-token stays 404 even if
    DEV_TOKEN_ENABLED is accidentally set."""
    monkeypatch.setattr(auth_services.settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(auth_services.settings, "DEV_TOKEN_ENABLED", True)
    response = auth_client.post(
        "/api/v1/auth/dev-token",
        json={"user_id": "seed-accept-gues-0000-000000000001"},
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Email + password authentication
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_register_with_email_creates_guest_and_tokens(
    fake_session: AsyncMock, monkeypatch
) -> None:
    monkeypatch.setattr(
        auth_repository, "get_user_by_email", AsyncMock(return_value=None)
    )
    created = _make_user(email="new@example.com")
    created.password_hash = "x"
    monkeypatch.setattr(
        auth_repository, "create_user", AsyncMock(return_value=created)
    )
    token_pair = TokenPair(access_token="a", refresh_token="r", expires_in=900)
    monkeypatch.setattr(
        auth_services, "create_token_pair", AsyncMock(return_value=token_pair)
    )

    req = auth_services.auth_schemas.EmailRegisterRequest(
        email="New@Example.com", password="password123", display_name="New"
    )
    result = await auth_services.register_with_email(fake_session, req)

    assert result.access_token == "a"
    # email normalized to lowercase + stored hash, never the plaintext
    kwargs = auth_repository.create_user.call_args.kwargs
    assert kwargs["email"] == "new@example.com"
    assert kwargs["password_hash"] != "password123"
    assert kwargs["password_hash"].startswith("$2")
    assert kwargs["role"] == UserRole.GUEST


@pytest.mark.asyncio
async def test_register_with_email_duplicate_rejected(
    fake_session: AsyncMock, monkeypatch
) -> None:
    monkeypatch.setattr(
        auth_repository,
        "get_user_by_email",
        AsyncMock(return_value=_make_user()),
    )
    req = auth_services.auth_schemas.EmailRegisterRequest(
        email="user@example.com", password="password123"
    )
    from app.shared.exceptions import ConflictError

    with pytest.raises(ConflictError):
        await auth_services.register_with_email(fake_session, req)


@pytest.mark.asyncio
async def test_register_with_email_invalid_format(fake_session: AsyncMock) -> None:
    req = auth_services.auth_schemas.EmailRegisterRequest(
        email="not-an-email", password="password123"
    )
    from app.shared.exceptions import ValidationError

    with pytest.raises(ValidationError):
        await auth_services.register_with_email(fake_session, req)


@pytest.mark.asyncio
async def test_authenticate_by_email_success(
    fake_session: AsyncMock, monkeypatch
) -> None:
    user = _make_user(email="user@example.com")
    user.password_hash = auth_services._hash_password("password123")
    monkeypatch.setattr(
        auth_repository, "get_user_by_email", AsyncMock(return_value=user)
    )
    monkeypatch.setattr(auth_services, "_check_rate_limit", AsyncMock())
    monkeypatch.setattr(auth_services, "_increment_rate_limit", AsyncMock())
    token_pair = TokenPair(access_token="a", refresh_token="r", expires_in=900)
    monkeypatch.setattr(
        auth_services, "create_token_pair", AsyncMock(return_value=token_pair)
    )

    req = auth_services.auth_schemas.EmailLoginRequest(
        email="user@example.com", password="password123"
    )
    result = await auth_services.authenticate_by_email(fake_session, req)
    assert result.access_token == "a"


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["unknown", "wrong_password", "no_password"])
async def test_authenticate_by_email_uniform_failure(
    fake_session: AsyncMock, monkeypatch, case: str
) -> None:
    """Unknown email, wrong password, and OTP-only accounts must all fail
    identically — no user enumeration via distinct errors."""
    user = _make_user()
    if case == "wrong_password":
        user.password_hash = auth_services._hash_password("real-password")
    elif case == "no_password":
        user.password_hash = None
    monkeypatch.setattr(
        auth_repository,
        "get_user_by_email",
        AsyncMock(return_value=None if case == "unknown" else user),
    )
    monkeypatch.setattr(auth_services, "_check_rate_limit", AsyncMock())
    monkeypatch.setattr(auth_services, "_increment_rate_limit", AsyncMock())

    req = auth_services.auth_schemas.EmailLoginRequest(
        email="user@example.com", password="password123"
    )
    from app.shared.exceptions import AuthenticationError

    with pytest.raises(AuthenticationError, match="Invalid email or password"):
        await auth_services.authenticate_by_email(fake_session, req)


@pytest.mark.asyncio
async def test_set_password_first_time_and_change(
    fake_session: AsyncMock, monkeypatch
) -> None:
    user = _make_user()
    user.password_hash = None
    monkeypatch.setattr(auth_repository, "update_user", AsyncMock(return_value=user))

    # OTP-only account sets a first password — no current_password required.
    await auth_services.set_password(
        fake_session,
        user,
        auth_services.auth_schemas.PasswordSetRequest(new_password="newpass123"),
    )
    assert auth_repository.update_user.called

    # Once a hash exists, current_password is enforced.
    user.password_hash = auth_services._hash_password("newpass123")
    auth_repository.update_user.reset_mock()
    from app.shared.exceptions import AuthenticationError

    with pytest.raises(AuthenticationError):
        await auth_services.set_password(
            fake_session,
            user,
            auth_services.auth_schemas.PasswordSetRequest(
                new_password="another123", current_password="wrong"
            ),
        )
    await auth_services.set_password(
        fake_session,
        user,
        auth_services.auth_schemas.PasswordSetRequest(
            new_password="another123", current_password="newpass123"
        ),
    )
    assert auth_repository.update_user.called


def test_email_login_route(auth_client: TestClient, monkeypatch) -> None:
    token_pair = TokenPair(access_token="a", refresh_token="r", expires_in=900)
    monkeypatch.setattr(
        auth_services, "authenticate_by_email", AsyncMock(return_value=token_pair)
    )
    response = auth_client.post(
        "/api/v1/auth/login",
        json={"email": "user@example.com", "password": "password123"},
    )
    assert response.status_code == 200
    assert response.json()["access_token"] == "a"


def test_email_register_route(auth_client: TestClient, monkeypatch) -> None:
    token_pair = TokenPair(access_token="a", refresh_token="r", expires_in=900)
    monkeypatch.setattr(
        auth_services, "register_with_email", AsyncMock(return_value=token_pair)
    )
    response = auth_client.post(
        "/api/v1/auth/register",
        json={"email": "user@example.com", "password": "password123"},
    )
    assert response.status_code == 200


def test_email_login_short_password_rejected(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/api/v1/auth/register",
        json={"email": "user@example.com", "password": "short"},
    )
    assert response.status_code == 422
