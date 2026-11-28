from dataclasses import dataclass
from uuid import UUID

import httpx

from .config import Config


class AuthError(ValueError):
    pass


@dataclass(frozen=True)
class Owner:
    id: UUID


class Identity:
    def __init__(self, config: Config):
        self.config = config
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

    def login(self, email, password, peer):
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
                json={"email": email, "password": password},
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
                if not user.get("email_confirmed_at"):
                    raise AuthError("Sign in to continue")
                identity = UUID(user["id"])
            else:
                identity = None
            if identity not in self.config.owners:
                raise AuthError("Sign in to continue")
            return Owner(identity)
        except (httpx.HTTPError, ValueError, KeyError):
            self.logout()
            raise AuthError("Sign in to continue") from None

    def logout(self):
        self.tokens = None
        self.test_owner = None

    def close(self):
        self.logout()
        self.http.close()
