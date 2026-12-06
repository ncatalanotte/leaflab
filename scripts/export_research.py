"""Export only consented, structured observations for offline model development."""

import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from leaflab.beta import CONSENT_VERSION

QUERY = text("""
    WITH latest AS (
        SELECT DISTINCT ON (owner_id) owner_id, version, opted_in
        FROM leaflab.research_choices
        ORDER BY owner_id, created_at DESC, id DESC
    )
    SELECT p.owner_id, p.id AS plant_id, l.id AS leaf_id,
           species.scientific_name AS species, l.status,
           EXTRACT(EPOCH FROM (m.observed_at - l.emergence))/86400 AS elapsed_days,
           m.length_in, m.width_in,
           CASE WHEN m.precision = 'exact' THEN 'exact' ELSE 'approximate' END AS time_quality,
           CASE WHEN m.quality = 'observed' THEN 'observed' ELSE 'approximate' END AS length_quality,
           CASE WHEN l.status IN ('length_stable', 'hardened') AND l.stable_at IS NOT NULL
                THEN l.final END AS confirmed_final_in,
           CASE WHEN l.status IN ('length_stable', 'hardened') AND l.stable_at IS NOT NULL
                THEN l.width END AS final_width_in
    FROM latest c
    JOIN leaflab.plants p ON p.owner_id=c.owner_id
    JOIN leaflab.species species ON lower(species.scientific_name)=lower(p.species)
    JOIN leaflab.leaves l ON l.owner_id=p.owner_id AND l.plant_id=p.id
    JOIN leaflab.measurements m ON m.owner_id=l.owner_id AND m.leaf_id=l.id
    WHERE c.opted_in AND c.version=:version
      AND m.current AND NOT m.voided AND l.emergence IS NOT NULL
      AND m.observed_at >= l.emergence
      AND NOT EXISTS (
          SELECT 1 FROM leaflab.measurements damage
          WHERE damage.owner_id=l.owner_id AND damage.leaf_id=l.id
            AND damage.current AND NOT damage.voided AND damage.blade_state='tip broken'
            AND (l.stable_at IS NULL OR damage.observed_at <= l.stable_at)
      )
      AND NOT EXISTS (
          SELECT 1 FROM leaflab.measurements damage
          WHERE damage.owner_id=l.owner_id AND damage.leaf_id=l.id AND damage.current
            AND NOT damage.voided AND damage.blade_state='tip broken'
            AND damage.observed_at <= m.observed_at
      )
    ORDER BY p.owner_id, p.id, l.id, m.observed_at
""")


def export_rows(conn, key):
    for source in conn.execute(QUERY, {"version": CONSENT_VERSION}).mappings():
        row = dict(source)
        for field in ("owner_id", "plant_id", "leaf_id"):
            raw = UUID(str(row.pop(field))).bytes
            label = "grower" if field == "owner_id" else field.removesuffix("_id")
            row[label] = hmac.new(
                key, label.encode() + raw, hashlib.sha256
            ).hexdigest()[:32]
        for field in (
            "elapsed_days",
            "length_in",
            "width_in",
            "confirmed_final_in",
            "final_width_in",
        ):
            if row[field] is not None:
                row[field] = float(row[field])
        yield row


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    path = parser.parse_args().destination
    key = os.environ["LEAFLAB_RESEARCH_EXPORT_KEY"].encode()
    if len(key) < 32:
        raise SystemExit("Use a private export key of at least 32 bytes.")
    url = make_url(os.environ["MIGRATION_DATABASE_URL"]).set(
        drivername="postgresql+psycopg"
    )
    engine = create_engine(url, hide_parameters=True)
    with engine.connect() as conn:
        records = list(export_rows(conn, key))
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as output:
        json.dump({"consent_version": CONSENT_VERSION, "measurements": records}, output)
    print(f"Exported {len(records)} consented measurement rows.")


if __name__ == "__main__":
    main()
