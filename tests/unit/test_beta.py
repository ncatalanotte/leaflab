from uuid import uuid4

import httpx
import pytest

from leaflab.auth import AuthError, Identity
from leaflab.config import Config


def test_beta_login_requires_confirmed_identity_and_admission(monkeypatch):
    user = uuid4()
    identity = Identity(
        Config(
            "",
            "https://example.invalid",
            "",
            frozenset(),
            "UTC",
            False,
            beta_enabled=True,
        ),
        lambda candidate: candidate == user,
    )
    confirmed = False

    def request(method, path, **kwargs):
        data = (
            {"access_token": "test"}
            if path.startswith("token")
            else {
                "id": str(user),
                "email_confirmed_at": "2026-01-01" if confirmed else None,
            }
        )
        return httpx.Response(
            200, json=data, request=httpx.Request(method, "https://example.invalid")
        )

    monkeypatch.setattr(identity, "_request", request)
    with pytest.raises(AuthError):
        identity.login("test@example.invalid", "test", "")
    confirmed = True
    assert identity.login("test@example.invalid", "test", "").id == user
    identity.logout()
    identity.admit = lambda candidate: False
    with pytest.raises(AuthError):
        identity.login("test@example.invalid", "test", "")


def test_beta_signup_rejects_missing_captcha(monkeypatch):
    identity = Identity(
        Config(
            "",
            "https://example.invalid",
            "",
            frozenset(),
            "UTC",
            False,
            beta_enabled=True,
            beta_signup=True,
            captcha_site_key="test",
        )
    )
    monkeypatch.setattr(
        identity, "_request", lambda *args, **kwargs: pytest.fail("Auth was called")
    )
    with pytest.raises(AuthError, match="challenge"):
        identity.request_code("test@example.invalid", None, "test password")
