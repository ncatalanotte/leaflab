"""Verify the configured restricted role and optional published app reachability."""

import argparse
from uuid import uuid4

import httpx
from sqlalchemy import text

from leaflab.auth import Owner
from leaflab.config import Config
from leaflab.db import engine_for, transaction
from leaflab.service import TABLES, Service


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app-url")
    args = parser.parse_args()
    config = Config.load()
    engine = engine_for(config.database)
    with engine.connect() as conn:
        role = conn.execute(
            text("""SELECT r.rolsuper, r.rolbypassrls, n.nspowner=r.oid AS owns_schema
            FROM pg_roles r CROSS JOIN pg_namespace n WHERE r.rolname=current_user
            AND n.nspname='leaflab'""")
        ).one()
        assert not any(role), (
            "Runtime role must be unprivileged and separate from schema owner"
        )
        assert (
            conn.execute(text("SELECT count(*) FROM leaflab.plants")).scalar_one() == 0
        )
        secured = conn.execute(
            text("""SELECT c.relname FROM pg_class c JOIN pg_namespace n
            ON c.relnamespace=n.oid WHERE n.nspname='leaflab' AND c.relrowsecurity
            AND c.relforcerowsecurity""")
        ).scalars()
        assert set(secured) == set(TABLES)
    owner = Owner(uuid4())
    with transaction(engine, owner) as conn:
        assert (
            conn.execute(text("SELECT count(*) FROM leaflab.plants")).scalar_one() == 0
        )
    assert Service(engine).list_plants(owner) == []
    if args.app_url:
        if not args.app_url.startswith("https://"):
            raise ValueError("Hosted smoke requires HTTPS")
        response = httpx.get(args.app_url, timeout=20, follow_redirects=True)
        response.raise_for_status()
        assert response.url.scheme == "https" and "LeafLab" in response.text
    print("Restricted PostgreSQL role and owner scope verified.")
    if args.app_url:
        print(
            "HTTPS app is reachable. Run the authenticated persistence smoke separately."
        )


if __name__ == "__main__":
    main()
