"""Privileged, owner-scoped erasure after an independently verified request."""

import argparse
import os
from uuid import UUID

import httpx
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from leaflab.service import TABLES


def purge_rows(conn, owner):
    conn.execute(
        text("SELECT set_config('leaflab.purge_owner', :owner, true)"),
        {"owner": str(owner)},
    )
    for name in reversed((*TABLES, "beta_members")):
        conn.execute(
            text(f"DELETE FROM leaflab.{name} WHERE owner_id=:owner"), {"owner": owner}
        )


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("owner", type=UUID)
    parser.add_argument("--confirm-owner", type=UUID)
    args = parser.parse_args()
    owner = args.owner
    engine = create_engine(
        make_url(os.environ["MIGRATION_DATABASE_URL"]).set(
            drivername="postgresql+psycopg"
        ),
        hide_parameters=True,
    )
    if not args.confirm_owner:
        with engine.begin() as conn:
            count = conn.execute(
                text("SELECT count(*) FROM leaflab.photos WHERE owner_id=:owner"),
                {"owner": owner},
            ).scalar_one()
        print(f"Dry run. Owner {owner} has {count} photo record(s).")
        return
    if args.confirm_owner != owner:
        raise SystemExit("Owner confirmation did not match.")
    key = os.environ["SUPABASE_SECRET_KEY"]
    base = os.environ["SUPABASE_URL"].rstrip("/")
    if not base.startswith("https://"):
        raise SystemExit("Supabase URL must use HTTPS.")
    headers = {"apikey": key}
    if not key.startswith("sb_secret_"):
        headers["Authorization"] = f"Bearer {key}"
    with httpx.Client(base_url=base, timeout=20, headers=headers) as client:
        # Suspend sign-in before removing files. Supabase requires files to be
        # removed before the Auth user who owns them can be deleted.
        response = client.put(
            f"/auth/v1/admin/users/{owner}", json={"ban_duration": "876000h"}
        )
        if response.status_code != 404:
            response.raise_for_status()
        with engine.begin() as conn:
            paths = (
                conn.execute(
                    text("""SELECT name FROM storage.objects
                WHERE bucket_id='leaflab-photos'
                  AND (storage.foldername(name))[1] = :owner"""),
                    {"owner": str(owner)},
                )
                .scalars()
                .all()
            )
        for start in range(0, len(paths), 100):
            client.request(
                "DELETE",
                "/storage/v1/object/leaflab-photos",
                json={"prefixes": paths[start : start + 100]},
            ).raise_for_status()
        response = client.delete(f"/auth/v1/admin/users/{owner}")
        if response.status_code != 404:
            response.raise_for_status()
    with engine.begin() as conn:
        purge_rows(conn, owner)
    print(
        "Removed the account and owner-scoped journal records. Review prior exports per the runbook."
    )


if __name__ == "__main__":
    main()
