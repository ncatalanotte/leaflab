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


def test_signup_resend_and_recovery_request_contract(monkeypatch):
    from dataclasses import replace

    config = Config(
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
    identity = Identity(config)
    calls = []

    def request(method, path, **kwargs):
        calls.append((method, path, kwargs["json"]))
        return httpx.Response(200, request=httpx.Request(method, config.auth_url))

    monkeypatch.setattr(identity, "_request", request)
    email = "grower@example.invalid"
    identity.request_code(email, "signup-captcha", "a-test-password")
    identity.request_code(email, "resend-captcha", resend_signup=True)
    identity.request_code(email, "recovery-captcha")
    assert [path for _, path, _ in calls] == ["signup", "resend", "recover"]
    assert calls[1][2] == {
        "email": email,
        "type": "signup",
        "gotrue_meta_security": {"captcha_token": "resend-captcha"},
    }
    identity.config = replace(config, beta_signup=False)
    with pytest.raises(AuthError, match="closed"):
        identity.request_code(email, "captcha", resend_signup=True)
    identity.request_code(email, "captcha")
    assert calls[-1][1] == "recover"


def test_verified_signup_reports_when_beta_admission_is_unavailable(monkeypatch):
    identifier = str(uuid4())
    config = Config(
        "",
        "https://example.invalid",
        "",
        frozenset(),
        "UTC",
        False,
        beta_enabled=True,
        beta_signup=True,
    )
    identity = Identity(config, admit=lambda _: False)

    def request(method, path, **kwargs):
        body = (
            {"access_token": "test"}
            if path == "verify"
            else {
                "id": identifier,
                "email_confirmed_at": "2026-01-01T00:00:00Z",
            }
        )
        return httpx.Response(
            200, json=body, request=httpx.Request(method, config.auth_url)
        )

    monkeypatch.setattr(identity, "_request", request)
    with pytest.raises(AuthError, match="full or paused"):
        identity.confirm_code("grower@example.invalid", "12345678")
    assert identity.tokens is None
