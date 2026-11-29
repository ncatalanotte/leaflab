from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import httpx

from .config import Config


class AuthError(ValueError):
    pass


class EnrollmentError(AuthError):
    pass


@dataclass(frozen=True)
class Owner:
    id: UUID


class Identity:
    def __init__(self, config: Config, admit=None):
        self.config = config
        self.admit = admit
        self.admitted = None
        self.http = httpx.Client(timeout=8)
        self.tokens = None
        self.test_owner = None

    def _request(self, method, path, **kwargs):
        headers = {"apikey": self.config.auth_key}
        headers.update(kwargs.pop("headers", {}))
        return self.http.request(
            method,
            self.config.auth_url + "/auth/v1/" + path,
            headers=headers,
            **kwargs,
        )

    def login(self, email, password, peer, captcha=None):
        self.logout()
        if self.config.fake:
            if peer not in {"127.0.0.1", "::1"} or password != "leaflab-test":
                raise AuthError("Sign-in failed")
            try:
                self.test_owner = UUID(email)
                return self.owner()
            except ValueError:
                raise AuthError("Sign-in failed") from None
        try:
            response = self._request(
                "POST",
                "token?grant_type=password",
                json={"email": email, "password": password, **self._captcha(captcha)},
            )
            response.raise_for_status()
            self.tokens = response.json()
            return self.owner()
        except (httpx.HTTPError, ValueError, KeyError):
            self.logout()
            raise AuthError("Sign-in failed") from None

    def owner(self):
        try:
            if self.config.fake:
                identity = self.test_owner
            elif self.tokens:

                def get_user():
                    return self._request(
                        "GET",
                        "user",
                        headers={
                            "Authorization": "Bearer " + self.tokens["access_token"]
                        },
                    )

                response = get_user()
                if response.status_code == 401:
                    refreshed = self._request(
                        "POST",
                        "token?grant_type=refresh_token",
                        json={"refresh_token": self.tokens["refresh_token"]},
                    )
                    refreshed.raise_for_status()
                    self.tokens = refreshed.json()
                    response = get_user()
                response.raise_for_status()
                user = response.json()
                banned = user.get("banned_until")
                if banned and datetime.fromisoformat(banned) > datetime.now(UTC):
                    raise AuthError("Sign in to continue")
                if not user.get("email_confirmed_at"):
                    raise AuthError("Sign in to continue")
                identity = UUID(user["id"])
            else:
                identity = None
            if identity not in self.config.owners and identity != self.admitted:
                if not (
                    identity
                    and self.config.beta_enabled
                    and self.admit
                    and self.admit(identity)
                ):
                    raise EnrollmentError("Beta enrollment is full or paused.")
                self.admitted = identity
            if identity is None:
                raise AuthError("Sign in to continue")
            return Owner(identity)
        except EnrollmentError:
            self.logout()
            raise
        except (httpx.HTTPError, ValueError, KeyError):
            self.logout()
            raise AuthError("Sign in to continue") from None

    def _captcha(self, token):
        if self.config.captcha_site_key and not token:
            raise AuthError("Complete the verification challenge")
        return {"gotrue_meta_security": {"captcha_token": token}} if token else {}

    def request_code(self, email, captcha, password=None, *, resend_signup=False):
        if self.config.fake or not self.config.beta_enabled:
            raise AuthError("Account setup is unavailable")
        if (resend_signup or password is not None) and not self.config.beta_signup:
            raise AuthError("Registration is closed")
        path = (
            "resend"
            if resend_signup
            else "signup"
            if password is not None
            else "recover"
        )
        data = {"email": email, **self._captcha(captcha)}
        if resend_signup:
            data["type"] = "signup"
        elif password is not None:
            data["password"] = password
        try:
            self._request("POST", path, json=data).raise_for_status()
        except httpx.HTTPError:
            raise AuthError(
                "Request could not be completed. Try again later."
            ) from None

    def confirm_code(self, email, token, password=None):
        if self.config.fake or not self.config.beta_enabled:
            raise AuthError("Account setup is unavailable")
        self.logout()
        try:
            response = self._request(
                "POST",
                "verify",
                json={
                    "type": "recovery" if password is not None else "email",
                    "email": email,
                    "token": token,
                },
            )
            response.raise_for_status()
            self.tokens = response.json()
            owner = self.owner()
            if password is not None:
                self._request(
                    "PUT",
                    "user",
                    json={"password": password},
                    headers={
                        "Authorization": f"Bearer {self.tokens['access_token']}",
                    },
                ).raise_for_status()
            return owner
        except EnrollmentError:
            raise
        except (httpx.HTTPError, ValueError, KeyError):
            self.logout()
            raise AuthError("The code or account could not be verified.") from None

    def logout(self):
        self.admitted = None
        self.tokens = None
        self.test_owner = None

    def close(self):
        self.logout()
        self.http.close()
