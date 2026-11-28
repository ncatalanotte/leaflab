import os
from dataclasses import dataclass
from urllib.parse import urlparse
from uuid import UUID
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from sqlalchemy.engine import make_url


@dataclass(frozen=True)
class Config:
    database: str
    auth_url: str
    auth_key: str
    owners: frozenset[UUID]
    timezone: str
    fake: bool
    beta_enabled: bool = False
    beta_signup: bool = False
    beta_capacity: int = 20
    captcha_site_key: str = ""
    privacy_contact: str = ""

    @classmethod
    def load(cls):
        load_dotenv()
        env = os.environ
        mode = env.get("APP_ENV", "production")
        if mode not in {"production", "development", "test"}:
            raise RuntimeError("APP_ENV must be production, development, or test")
        fake = env.get("LEAFLAB_TEST_AUTH") == "1"
        if fake and mode != "test":
            raise RuntimeError("Test authentication requires APP_ENV=test")
        keys = ["DATABASE_URL", "LEAFLAB_ALLOWED_USER_IDS"]
        if not fake:
            keys += ["SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY"]
        missing = [key for key in keys if not env.get(key)]
        if missing:
            raise RuntimeError("Missing configuration: " + ", ".join(missing))
        auth_url = env.get("SUPABASE_URL", "").rstrip("/")
        if auth_url and urlparse(auth_url).scheme != "https":
            raise RuntimeError("Supabase Auth requires HTTPS")
        database = env["DATABASE_URL"]
        url = make_url(database)
        if mode == "production":
            if url.query.get("sslmode") != "verify-full" or not url.query.get(
                "sslrootcert"
            ):
                raise RuntimeError(
                    "Production requires verified PostgreSQL TLS and a trusted CA"
                )
        timezone = env.get("DEFAULT_TIMEZONE", "America/Denver")
        ZoneInfo(timezone)
        beta_enabled = env.get("LEAFLAB_BETA_ENABLED") == "1"
        beta_signup = env.get("LEAFLAB_BETA_SIGNUP") == "1"
        capacity = int(env.get("LEAFLAB_BETA_CAPACITY", "20"))
        site_key = env.get("LEAFLAB_CAPTCHA_SITE_KEY", "")
        if not 1 <= capacity <= 100:
            raise RuntimeError("Beta capacity must be between 1 and 100")
        privacy_contact = env.get("LEAFLAB_PRIVACY_CONTACT", "").strip()
        if beta_signup and (not beta_enabled or not site_key or not privacy_contact):
            raise RuntimeError(
                "Beta signup requires beta mode, CAPTCHA and a privacy contact"
            )
        return cls(
            database,
            auth_url,
            env.get("SUPABASE_PUBLISHABLE_KEY", ""),
            frozenset(
                UUID(item.strip())
                for item in env["LEAFLAB_ALLOWED_USER_IDS"].split(",")
            ),
            timezone,
            fake,
            beta_enabled,
            beta_signup,
            capacity,
            site_key,
            privacy_contact,
        )
