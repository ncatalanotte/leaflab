"""Restore an exact owner JSON export into a migrated database without overwriting rows."""

import argparse
import json
import os
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv
from sqlalchemy import text

from leaflab.auth import Owner
from leaflab.db import engine_for, insert, transaction
from leaflab.service import TABLES, json_data


def restore_export(engine, owner, exported):
    optional = {
        "photos",
        "research_choices",
        "field_entries",
        "pots",
        "pot_moves",
        "pot_events",
        "chops",
        "propagation",
        "propagation_leaves",
    }
    if exported.get("schema_version") != 1 or set(exported) | optional != {
        *TABLES,
        "schema_version",
    }:
        raise ValueError("Expected a complete schema version 1 export")
    with transaction(engine, owner) as conn:
        conn.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:o))"), {"o": str(owner.id)}
        )
        for table in TABLES:
            columns = set(
                conn.execute(text(f"SELECT * FROM leaflab.{table} LIMIT 0")).keys()
            )
            if conn.execute(
                text(f"SELECT count(*) FROM leaflab.{table} WHERE owner_id=:o"),
                {"o": owner.id},
            ).scalar_one():
                raise ValueError("Restore requires an empty destination owner")
            records = exported.get(table, [])
            if table in {"measurements", "forecast_scores"}:
                records = sorted(
                    records,
                    key=lambda row: (row["created_at"], bool(row["supersedes"])),
                )
            if table == "propagation":
                records = sorted(records, key=lambda row: row["created_at"])
            shared_sources = []
            for record in records:
                if table == "plants":
                    record = {
                        "variegation": "Unknown",
                        "nursery_label": None,
                        "initial_pot_id": None,
                        "initial_pot_on": None,
                        "reuse_blade_trace": False,
                        "outline_source_plant_id": None,
                        **record,
                    }
                if table == "measurements":
                    record = {
                        "width_in": None,
                        "width_original": None,
                        "width_unit": None,
                        **record,
                    }
                if table == "photos":
                    record = {"captured_at": None, "propagation_id": None, **record}
                if table == "propagation":
                    record = (
                        dict.fromkeys(
                            (
                                "chop_id",
                                "stem_order",
                                "node_position",
                                "stem_variegation",
                                "growth_point_variegation",
                            )
                        )
                        | record
                    )
                if table == "leaves":
                    record = (
                        dict.fromkeys(
                            (
                                "blade_shape",
                                "blade_trace",
                                "outline_override",
                                "fenestrations_left",
                                "fenestrations_right",
                                "edge_splits_left",
                                "edge_splits_right",
                            )
                        )
                        | record
                    )
                    record.setdefault("cut_off", False)
                if table == "plants" and record.get("outline_source_plant_id"):
                    shared_sources.append(
                        (record["id"], record["outline_source_plant_id"])
                    )
                    record = {**record, "outline_source_plant_id": None}
                if set(record) != columns or UUID(str(record["owner_id"])) != owner.id:
                    raise ValueError(
                        "Backup fields or owner do not match the restore destination"
                    )
                insert(
                    conn,
                    table,
                    **{
                        field: json_data(value)
                        if field
                        in {
                            "snapshot",
                            "diagnostics",
                            "attributes",
                            "blade_trace",
                            "outline_override",
                        }
                        and value is not None
                        else value
                        for field, value in record.items()
                    },
                )
            for plant, source in shared_sources:
                conn.execute(
                    text("""UPDATE leaflab.plants SET outline_source_plant_id=:source
                            WHERE owner_id=:owner AND id=:plant"""),
                    dict(source=source, owner=owner.id, plant=plant),
                )
    return {table: len(exported.get(table, [])) for table in TABLES}


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--owner", type=UUID, required=True)
    args = parser.parse_args()
    if args.owner not in {
        UUID(item.strip()) for item in os.environ["LEAFLAB_ALLOWED_USER_IDS"].split(",")
    }:
        raise SystemExit("Owner must be allowlisted")
    try:
        result = restore_export(
            engine_for(os.environ["DATABASE_URL"]),
            Owner(args.owner),
            json.loads(args.file.read_text()),
        )
    except Exception as error:
        raise SystemExit(f"Restore rolled back ({type(error).__name__}).") from None
    print("Restored", result)


if __name__ == "__main__":
    main()
