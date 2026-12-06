"""Import an operator-owned structured seed. All tables commit together."""

import argparse
import json
import os
from pathlib import Path
from uuid import UUID, uuid5

from dotenv import load_dotenv
from sqlalchemy import text

from leaflab.auth import Owner
from leaflab.db import engine_for, insert, transaction
from leaflab.service import TABLES, json_data

LIMIT = 2_000_000
UUID_FIELDS = {
    "id",
    "plant_id",
    "leaf_id",
    "request_id",
    "supersedes",
    "reference_id",
    "run_id",
    "forecast_id",
    "measurement_id",
    "initial_pot_id",
    "outline_source_plant_id",
    "pot_id",
    "parent_plant_id",
    "resulting_plant_id",
    "batch_id",
    "propagation_id",
    "chop_id",
}


def convert(owner, table, record, columns):
    if not isinstance(record.get("id"), str) or not record["id"]:
        raise ValueError(f"{table} requires an external id")
    if set(record) - (
        set(columns) - {"owner_id", "created_at", "updated_at", "species_id"}
    ):
        raise ValueError(f"Unknown or reserved field in {table}")
    if table == "forecasts" and record.get("status") not in {"legacy", "retrospective"}:
        raise ValueError("Seed forecasts must be identified as legacy or retrospective")
    if table == "model_runs" and "snapshot" in record:
        snapshot = record["snapshot"]
        actual = [
            {**row, "id": str(uuid5(owner.id, row["id"]))}
            for row in snapshot.get("actual", [])
        ]
        record = {**record, "snapshot": {**snapshot, "actual": actual}}
    return {
        key: uuid5(owner.id, value)
        if key in UUID_FIELDS and value is not None
        else json_data(value)
        if key
        in {"attributes", "snapshot", "diagnostics", "blade_trace", "outline_override"}
        and value is not None
        else value
        for key, value in record.items()
    }


def import_seed(engine, owner, seed, dry_run=True):
    if seed.get("schema_version") != 1 or set(seed) - {*TABLES, "schema_version"}:
        raise ValueError("Expected a LeafLab schema version 1 seed")
    counts = {}
    with transaction(engine, owner) as conn:
        savepoint = conn.begin_nested()
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:o))"), {"o": str(owner.id)}
        )
        for table in TABLES:
            columns = conn.execute(
                text(f"SELECT * FROM leaflab.{table} LIMIT 0")
            ).keys()
            counts[table] = 0
            shared_sources = []
            for record in seed.get(table, []):
                values = convert(owner, table, record, columns)
                exists = conn.execute(
                    text(f"SELECT 1 FROM leaflab.{table} WHERE owner_id=:o AND id=:i"),
                    dict(o=owner.id, i=values["id"]),
                ).first()
                if not exists:
                    if table == "plants" and values.get("outline_source_plant_id"):
                        shared_sources.append(
                            (values["id"], values.pop("outline_source_plant_id"))
                        )
                    insert(conn, table, owner_id=owner.id, **values)
                    counts[table] += 1
            for plant, source in shared_sources:
                conn.execute(
                    text("""UPDATE leaflab.plants SET outline_source_plant_id=:source
                            WHERE owner_id=:owner AND id=:plant"""),
                    dict(source=source, owner=owner.id, plant=plant),
                )
        if dry_run:
            savepoint.rollback()
        else:
            savepoint.commit()
    return counts


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--owner", type=UUID, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    if args.file.stat().st_size > LIMIT:
        raise SystemExit("Seed exceeds the 2 MB limit")
    if args.owner not in {
        UUID(item.strip()) for item in os.environ["LEAFLAB_ALLOWED_USER_IDS"].split(",")
    }:
        raise SystemExit("Owner must be allowlisted")
    try:
        data = json.loads(args.file.read_text())
        counts = import_seed(
            engine_for(os.environ["DATABASE_URL"]),
            Owner(args.owner),
            data,
            dry_run=not args.apply,
        )
    except Exception as error:
        raise SystemExit(
            f"Import rolled back ({type(error).__name__}). Check fields and references."
        ) from None
    print("Applied" if args.apply else "Dry run", counts)


if __name__ == "__main__":
    main()
