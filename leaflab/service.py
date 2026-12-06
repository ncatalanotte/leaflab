import csv
import hashlib
import io
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import text

from .blade_profiles import BLADE_SHAPE_CHOICES
from .db import insert, one, rows, transaction
from .domain import DomainError, inches, local_time, split_at_damage
from .field import record_forecast
from .leaf_trace import (
    SHARED_OUTLINE_PREFIX,
    copy_outline,
    effective_outline,
    latest_outline_source,
    outline_species_key,
    repaint_trace,
)
from .model import Reference
from .model_v2 import VERSION, forecast
from .remaining import remaining_forecast
from .width import width_projection

TABLES = (
    "profiles",
    "pots",
    "plants",
    "leaves",
    "measurements",
    "care_events",
    "model_runs",
    "forecasts",
    "forecast_points",
    "forecast_scores",
    "research_choices",
    "field_entries",
    "pot_moves",
    "pot_events",
    "chops",
    "propagation",
    "propagation_leaves",
    "photos",
)
DAY = timedelta(days=1)


def json_data(value):
    return json.dumps(value, default=str, allow_nan=False)


class Service:
    def __init__(self, engine):
        self.engine = engine

    def _records(self, conn, owner, table, condition="", **params):
        if table not in TABLES:
            raise ValueError("Unknown table")
        return rows(
            conn,
            f"SELECT * FROM leaflab.{table} WHERE owner_id=:owner {condition}",
            owner=owner.id,
            **params,
        )

    def list_plants(self, owner):
        with transaction(self.engine, owner) as conn:
            return self._records(
                conn,
                owner,
                "plants",
                "ORDER BY archived,COALESCE(NULLIF(nickname,''),species),created_at",
            )

    def create_plant(self, owner, *, species, nickname="", pot_setup=None, **fields):
        from .collection_records import assign_pot

        scientific = species.strip()
        if not scientific:
            raise DomainError("Enter a scientific name.")
        plant_id = uuid4()
        with transaction(self.engine, owner) as conn:
            known = one(
                conn,
                "SELECT id FROM leaflab.species WHERE lower(scientific_name)=lower(:name)",
                name=species.strip(),
            )
            plant = insert(
                conn,
                "plants",
                owner_id=owner.id,
                id=plant_id,
                species=scientific,
                species_id=known["id"] if known else None,
                nickname=nickname.strip(),
                **fields,
            )
            if pot_setup:
                pot_id = assign_pot(conn, owner, plant["id"], initial=True, **pot_setup)
                plant["initial_pot_id"] = pot_id
                plant["initial_pot_on"] = pot_setup["on"]
            return plant

    def archive_plant(self, owner, plant, archived=True):
        with transaction(self.engine, owner) as conn:
            conn.execute(
                text(
                    "UPDATE leaflab.plants SET archived=:archived WHERE owner_id=:o AND id=:p"
                ),
                dict(o=owner.id, p=plant, archived=archived),
            )

    def leaves(self, owner, plant):
        with transaction(self.engine, owner) as conn:
            return self._records(
                conn, owner, "leaves", "AND plant_id=:p ORDER BY number DESC", p=plant
            )

    def set_leaf_cut_off(self, owner, leaf, *, cut_off):
        with transaction(self.engine, owner) as conn:
            item = one(
                conn,
                """UPDATE leaflab.leaves SET cut_off=:cut_off
                WHERE owner_id=:o AND id=:l RETURNING *""",
                cut_off=cut_off,
                o=owner.id,
                l=leaf,
            )
            if not item:
                raise DomainError("Select a leaf")
            return item

    def set_plant_outline(self, owner, plant, choice):
        with transaction(self.engine, owner) as conn:
            row = one(
                conn,
                "SELECT * FROM leaflab.plants WHERE owner_id=:o AND id=:p FOR UPDATE",
                o=owner.id,
                p=plant,
            )
            if not row:
                raise DomainError("Select a plant.")
            reuse = choice == "saved_trace" or choice.startswith(SHARED_OUTLINE_PREFIX)
            source_plant = None
            if reuse:
                self._plant_outline(conn, owner, row, choice)
                if choice.startswith(SHARED_OUTLINE_PREFIX):
                    source_plant = UUID(choice.removeprefix(SHARED_OUTLINE_PREFIX))
            elif choice not in BLADE_SHAPE_CHOICES:
                raise DomainError("Choose a plant outline.")
            if not reuse and choice != row["blade_shape"]:
                conn.execute(
                    text("""UPDATE leaflab.leaves SET blade_shape=:old
                            WHERE owner_id=:o AND plant_id=:p AND blade_shape IS NULL"""),
                    dict(old=row["blade_shape"], o=owner.id, p=plant),
                )
            conn.execute(
                text("""UPDATE leaflab.plants SET blade_shape=:shape, reuse_blade_trace=:reuse,
                        outline_source_plant_id=:source WHERE owner_id=:o AND id=:p"""),
                dict(
                    shape=row["blade_shape"] if reuse else choice,
                    reuse=reuse,
                    source=source_plant,
                    o=owner.id,
                    p=plant,
                ),
            )

    def _plant_outline(self, conn, owner, plant, choice):
        use_default = choice == "inherit"
        if use_default:
            source_id = plant["outline_source_plant_id"]
            if plant["reuse_blade_trace"]:
                choice = (
                    f"{SHARED_OUTLINE_PREFIX}{source_id}"
                    if source_id
                    else "saved_trace"
                )
            else:
                choice = plant["blade_shape"]
        if choice == "saved_trace" or choice.startswith(SHARED_OUTLINE_PREFIX):
            source_plant = plant
            if choice != "saved_trace":
                try:
                    key = UUID(choice.removeprefix(SHARED_OUTLINE_PREFIX))
                except ValueError as exc:
                    raise DomainError(
                        "Choose a saved outline from this species."
                    ) from exc
                source_plant = one(
                    conn,
                    "SELECT * FROM leaflab.plants WHERE owner_id=:o AND id=:p",
                    o=owner.id,
                    p=key,
                )
                if not source_plant or outline_species_key(
                    source_plant["species"]
                ) != outline_species_key(plant["species"]):
                    if use_default:
                        return plant["blade_shape"], None
                    raise DomainError("Choose a saved outline from this species.")
            source = latest_outline_source(
                self._records(
                    conn, owner, "leaves", "AND plant_id=:p", p=source_plant["id"]
                )
            )
            if source:
                return "photo", copy_outline(source)
            if use_default:
                return plant["blade_shape"], None
            raise DomainError("Choose a plant with a saved photo trace.")
        if choice not in BLADE_SHAPE_CHOICES:
            raise DomainError("Choose a leaf outline.")
        return choice, None

    def set_leaf_outline(self, owner, leaf, choice):
        with transaction(self.engine, owner) as conn:
            item = self._lock(conn, owner, leaf)
            if choice == "current":
                return
            override = None
            if choice != "original":
                plant = one(
                    conn,
                    "SELECT * FROM leaflab.plants WHERE owner_id=:o AND id=:p",
                    o=owner.id,
                    p=item["plant_id"],
                )
                shape, trace = self._plant_outline(conn, owner, plant, choice)
                current_trace = (item["outline_override"] or {}).get("trace")
                if (
                    trace
                    and current_trace
                    and trace["template_leaf_id"]
                    == current_trace.get("template_leaf_id")
                ):
                    trace = current_trace
                override = {"shape": shape, "trace": trace}
            conn.execute(
                text("""UPDATE leaflab.leaves SET outline_override=CAST(:outline AS jsonb)
                        WHERE owner_id=:o AND id=:l"""),
                dict(
                    outline=json_data(override) if override else None,
                    o=owner.id,
                    l=leaf,
                ),
            )

    def paint_leaf_trace(self, owner, leaf, payload):
        with transaction(self.engine, owner) as conn:
            item = self._lock(conn, owner, leaf)
            shape, trace = effective_outline(item)
            if shape != "photo" or not trace:
                raise DomainError("Choose a leaf with a saved photo trace.")
            updated = repaint_trace(trace, payload)
            if item["outline_override"]:
                conn.execute(
                    text("""UPDATE leaflab.leaves SET outline_override=CAST(:value AS jsonb)
                            WHERE owner_id=:o AND id=:l"""),
                    dict(
                        value=json_data({"shape": shape, "trace": updated}),
                        o=owner.id,
                        l=leaf,
                    ),
                )
            else:
                conn.execute(
                    text("""UPDATE leaflab.leaves SET blade_trace=CAST(:value AS jsonb)
                            WHERE owner_id=:o AND id=:l"""),
                    dict(value=json_data(updated), o=owner.id, l=leaf),
                )

    def set_leaf_fenestrations(
        self, owner, leaf, *, left, right, edge_left=None, edge_right=None
    ):
        with transaction(self.engine, owner) as conn:
            item = one(
                conn,
                """UPDATE leaflab.leaves
                SET fenestrations_left=:left, fenestrations_right=:right,
                    edge_splits_left=:edge_left, edge_splits_right=:edge_right
                WHERE owner_id=:o AND id=:l RETURNING *""",
                left=fenestration_count(left),
                right=fenestration_count(right),
                edge_left=fenestration_count(edge_left),
                edge_right=fenestration_count(edge_right),
                o=owner.id,
                l=leaf,
            )
            if not item:
                raise DomainError("Select a leaf")
            return item

    def start_leaf(
        self,
        owner,
        plant,
        *,
        emergence=None,
        initial=None,
        initial_observed_at=None,
        initial_width=None,
        initial_unit="in",
        precision="exact",
        status="expanding",
        override=False,
        request_id=None,
        fenestrations_left=None,
        fenestrations_right=None,
        edge_splits_left=None,
        edge_splits_right=None,
        **fields,
    ):
        with transaction(self.engine, owner) as conn:
            parent = one(
                conn,
                """SELECT * FROM leaflab.plants
                WHERE owner_id=:o AND id=:p AND NOT archived FOR UPDATE""",
                o=owner.id,
                p=plant,
            )
            if not parent:
                raise DomainError("Select an unarchived plant")
            if request_id:
                existing = self._records(
                    conn, owner, "leaves", "AND id=:id", id=request_id
                )
                if existing:
                    return existing[0]
            leaves = self._records(conn, owner, "leaves", "AND plant_id=:p", p=plant)
            if (
                not override
                and status in {"pre_emergence", "expanding"}
                and any(
                    leaf["status"] in {"pre_emergence", "expanding"}
                    and not leaf["cut_off"]
                    for leaf in leaves
                )
            ):
                raise DomainError(
                    "Confirm simultaneous growth to start another active leaf"
                )
            choice = fields.get("blade_shape") or "inherit"
            if choice in ("inherit", "saved_trace") or choice.startswith(
                SHARED_OUTLINE_PREFIX
            ):
                shape, trace = self._plant_outline(conn, owner, parent, choice)
                fields.update(
                    blade_shape=shape, blade_trace=json_data(trace) if trace else None
                )
            ids = {"id": request_id} if request_id else {}
            leaf = insert(
                conn,
                "leaves",
                owner_id=owner.id,
                plant_id=plant,
                status=status,
                number=max((item["number"] for item in leaves), default=0) + 1,
                emergence=emergence,
                precision=precision,
                medium=parent["medium"],
                fenestrations_left=fenestration_count(fenestrations_left),
                fenestrations_right=fenestration_count(fenestrations_right),
                edge_splits_left=fenestration_count(edge_splits_left),
                edge_splits_right=fenestration_count(edge_splits_right),
                **ids,
                **fields,
            )
            if initial_width and not initial:
                raise DomainError("Enter an emergence length alongside the width.")
            if initial:
                if status == "pre_emergence":
                    raise DomainError(
                        "Choose expanding to log an emergence measurement"
                    )
                observed_at = initial_observed_at or emergence
                if (
                    not observed_at
                    or not observed_at.tzinfo
                    or observed_at > datetime.now(UTC)
                ):
                    raise DomainError("Enter a valid time for the initial measurement.")
                if (
                    initial_observed_at
                    and emergence
                    and initial_observed_at <= emergence
                ):
                    raise DomainError(
                        "The current measurement must follow the estimated emergence."
                    )
                insert(
                    conn,
                    "measurements",
                    owner_id=owner.id,
                    leaf_id=leaf["id"],
                    observed_at=observed_at,
                    length_in=inches(initial, initial_unit),
                    original=initial,
                    unit=initial_unit,
                    width_in=inches(initial_width, initial_unit)
                    if initial_width
                    else None,
                    width_original=initial_width or None,
                    width_unit=initial_unit if initial_width else None,
                    precision="exact" if initial_observed_at else precision,
                    quality="observed" if initial_observed_at else precision,
                    request_id=leaf["id"],
                )
            record_forecast(conn, owner, leaf, self._active(conn, owner, leaf["id"]))
            return leaf

    def log_hardened_leaf(
        self,
        owner,
        plant,
        *,
        length=None,
        width=None,
        unit="in",
        quality="observed",
        cut_off=False,
        emergence=None,
        stable_at=None,
        hardened_at=None,
        notes=None,
        request_id=None,
        blade_shape=None,
        blade_trace=None,
        fenestrations_left=None,
        fenestrations_right=None,
        edge_splits_left=None,
        edge_splits_right=None,
    ):
        if not cut_off and quality not in {"observed", "approximate"}:
            raise DomainError("Choose the quality of the final dimensions.")
        dates = [
            value for value in (emergence, stable_at, hardened_at) if value is not None
        ]
        if any(value.tzinfo is None or value > datetime.now(UTC) for value in dates):
            raise DomainError("Use dates at or before today.")
        if dates != sorted(dates):
            raise DomainError("Emergence must precede stability and hardening.")
        return self.start_leaf(
            owner,
            plant,
            status="hardened",
            cut_off=cut_off,
            final=None if cut_off else inches(length, unit),
            width=inches(width, unit) if width and not cut_off else None,
            final_quality=None if cut_off else quality,
            emergence=emergence,
            stable_at=stable_at,
            hardened_at=hardened_at,
            precision="date only",
            notes=notes or None,
            request_id=request_id,
            blade_shape=blade_shape,
            blade_trace=blade_trace,
            fenestrations_left=fenestrations_left,
            fenestrations_right=fenestrations_right,
            edge_splits_left=edge_splits_left,
            edge_splits_right=edge_splits_right,
            reference_eligible=False,
            eligibility_reason="Removed leaf without dimensions."
            if cut_off
            else "Final dimensions only; no expansion observations.",
        )

    def correct_hardened_dimensions(
        self,
        owner,
        leaf,
        *,
        length=None,
        width=None,
        unit="in",
        quality="observed",
        clear=False,
    ):
        if not clear and quality not in {"observed", "approximate"}:
            raise DomainError("Choose the quality of the final dimensions.")
        with transaction(self.engine, owner) as conn:
            item = self._lock(conn, owner, leaf)
            if item["status"] != "hardened" or self._active(conn, owner, leaf):
                raise DomainError(
                    "Select a hardened leaf with a final-dimensions record."
                )
            return one(
                conn,
                """UPDATE leaflab.leaves SET final=:length,
                width=CASE WHEN :clear THEN NULL ELSE COALESCE(:width,width) END,
                final_quality=:quality WHERE owner_id=:o AND id=:id RETURNING *""",
                length=None if clear else inches(length, unit),
                width=inches(width, unit) if width and not clear else None,
                quality=None if clear else quality,
                clear=clear,
                o=owner.id,
                id=item["id"],
            )

    def _lock(self, conn, owner, leaf):
        record = one(
            conn,
            "SELECT * FROM leaflab.leaves WHERE owner_id=:o AND id=:l FOR UPDATE",
            o=owner.id,
            l=leaf,
        )
        if not record:
            raise DomainError("Select a leaf")
        return record

    def _active(self, conn, owner, leaf):
        return self._records(
            conn,
            owner,
            "measurements",
            "AND leaf_id=:l AND current AND NOT voided ORDER BY observed_at",
            l=leaf,
        )

    def get_active_measurements(self, owner, leaf):
        with transaction(self.engine, owner) as conn:
            return self._active(conn, owner, leaf)

    def save_measurement(
        self,
        owner,
        leaf,
        *,
        observed_at,
        original,
        unit,
        request_id,
        width=None,
        clear_width=False,
        precision="exact",
        quality="observed",
        blade_state=None,
        notes=None,
        replace=False,
        confirm=False,
        revision=None,
        void=False,
    ):
        original = original.strip() if isinstance(original, str) else original
        width = width.strip() if isinstance(width, str) else width
        width_unit = unit if width else None
        measurement_width = inches(width, width_unit) if width else None
        if width and clear_width:
            raise DomainError("Enter a width or clear the saved width, not both.")
        if not observed_at.tzinfo or observed_at > datetime.now(UTC):
            raise DomainError("Measurements require a timestamp at or before now")
        with transaction(self.engine, owner) as conn:
            item = self._lock(conn, owner, leaf)
            duplicate = self._records(
                conn, owner, "measurements", "AND request_id=:r", r=request_id
            )
            if duplicate:
                if duplicate[0]["leaf_id"] != UUID(str(leaf)):
                    raise DomainError("This request belongs to another leaf")
                return duplicate[0]
            if item["emergence"] and observed_at < item["emergence"]:
                raise DomainError(
                    "Correct emergence before saving an earlier observation"
                )
            existing = self._active(conn, owner, leaf)
            matched = next(
                (row for row in existing if row["observed_at"] == observed_at), None
            )
            superseded = (
                next((row for row in existing if str(row["id"]) == str(revision)), None)
                if revision
                else matched
            )
            if revision and not superseded:
                raise DomainError("This observation is no longer current")
            if matched and (not replace or matched != superseded):
                raise DomainError(
                    "An observation already exists at this time. Select replacement."
                )
            width_only = (
                not original
                and superseded
                and (measurement_width is not None or clear_width)
            )
            if width_only:
                original, unit = superseded["original"], superseded["unit"]
                precision, quality = superseded["precision"], superseded["quality"]
                blade_state, notes = superseded["blade_state"], superseded["notes"]
            length = inches(original, unit)
            prior = next(
                (row for row in reversed(existing) if row["observed_at"] < observed_at),
                None,
            )
            if (
                not confirm
                and not void
                and not width_only
                and (
                    length > 100
                    or (
                        prior
                        and length < prior["length_in"]
                        and blade_state != "tip broken"
                    )
                )
            ):
                raise DomainError("Confirm the unusual length or decrease to save")
            if superseded:
                conn.execute(
                    text(
                        "UPDATE leaflab.measurements SET current=false WHERE owner_id=:o AND id=:i"
                    ),
                    dict(o=owner.id, i=superseded["id"]),
                )
            saved = insert(
                conn,
                "measurements",
                owner_id=owner.id,
                leaf_id=leaf,
                observed_at=observed_at,
                length_in=length,
                original=original,
                unit=unit,
                precision=precision,
                quality=quality,
                blade_state=blade_state,
                notes=notes,
                request_id=request_id,
                supersedes=superseded["id"] if superseded else None,
                width_in=measurement_width
                if width or clear_width
                else superseded["width_in"]
                if superseded
                else None,
                width_original=width
                if width
                else superseded["width_original"]
                if superseded and not clear_width
                else None,
                width_unit=width_unit
                if width
                else superseded["width_unit"]
                if superseded and not clear_width
                else None,
                voided=void,
            )
            intact, damaged = split_at_damage(self._active(conn, owner, leaf))
            if not damaged:
                record_forecast(conn, owner, item, intact)
            return saved

    def correct_measurement(self, owner, leaf, **values):
        return self.save_measurement(owner, leaf, replace=True, **values)

    def correct_emergence(self, owner, leaf, emergence, precision):
        with transaction(self.engine, owner) as conn:
            self._lock(conn, owner, leaf)
            actual = self._active(conn, owner, leaf)
            if emergence and actual and emergence > actual[0]["observed_at"]:
                raise DomainError("Emergence cannot follow the first observation")
            if emergence and emergence > datetime.now(UTC):
                raise DomainError("Emergence cannot be in the future")
            return one(
                conn,
                """UPDATE leaflab.leaves SET emergence=:e, precision=:p
                WHERE owner_id=:o AND id=:l RETURNING *""",
                e=emergence,
                p=precision,
                o=owner.id,
                l=leaf,
            )

    def complete_leaf(
        self,
        owner,
        leaf,
        *,
        status,
        final=None,
        width=None,
        width_unit="in",
        at=None,
        stressed=False,
        eligible=True,
        reason=None,
        notes=None,
    ):
        with transaction(self.engine, owner) as conn:
            item = self._lock(conn, owner, leaf)
            if at and at > datetime.now(UTC):
                raise DomainError("Lifecycle events cannot be in the future")
            if status == "length_stable" and not final and not item["final"]:
                raise DomainError("Confirm the final blade length")
            if status == "hardened" and not item["stable_at"]:
                raise DomainError("Confirm length stability before recording hardening")
            if stressed and eligible and not reason:
                raise DomainError(
                    "Explain why the stressed cycle is eligible for reference use"
                )
            stable = (
                (at or datetime.now(UTC))
                if status == "length_stable"
                else item["stable_at"]
            )
            hard = (
                (at or datetime.now(UTC))
                if status == "hardened"
                else item["hardened_at"]
            )
            if stable and hard and hard < stable:
                raise DomainError("Hardening cannot precede length stability")
            return one(
                conn,
                """UPDATE leaflab.leaves SET status=:status, final=COALESCE(:final,final),
                width=COALESCE(:width,width), stable_at=:stable, hardened_at=:hard,
                stressed=:stressed, reference_eligible=:eligible, eligibility_reason=:reason,
                notes=COALESCE(:notes,notes),final_quality=CASE WHEN :confirmed THEN 'observed' ELSE final_quality END
                WHERE owner_id=:o AND id=:l RETURNING *""",
                status=status,
                final=inches(final) if final else None,
                width=inches(width, width_unit) if width else None,
                stable=stable,
                hard=hard,
                stressed=stressed,
                eligible=eligible,
                reason=reason,
                notes=notes,
                confirmed=bool(final),
                o=owner.id,
                l=leaf,
            )

    def log_care_event(
        self,
        owner,
        plant,
        *,
        leaf=None,
        category,
        starts_at,
        ends_at=None,
        precision="exact",
        severity=None,
        notes=None,
        attributes=None,
    ):
        if ends_at and ends_at < starts_at:
            raise DomainError("Event end must follow its start")
        with transaction(self.engine, owner) as conn:
            return insert(
                conn,
                "care_events",
                owner_id=owner.id,
                plant_id=plant,
                leaf_id=leaf,
                category=category,
                starts_at=starts_at,
                ends_at=ends_at,
                precision=precision,
                severity=severity,
                notes=notes,
                attributes=json_data(attributes or {}),
            )

    def settings(self, owner, timezone, preferred_time, preferred_unit="in"):
        ZoneInfo(timezone)
        if preferred_unit not in {"in", "cm"}:
            raise DomainError("Choose inches or centimeters")
        with transaction(self.engine, owner) as conn:
            return one(
                conn,
                """INSERT INTO leaflab.profiles(owner_id,timezone,preferred_time,preferred_unit)
                VALUES (:o,:z,CAST(:t AS time),:u) ON CONFLICT(owner_id) DO UPDATE SET
                timezone=EXCLUDED.timezone,preferred_time=EXCLUDED.preferred_time,
                preferred_unit=EXCLUDED.preferred_unit RETURNING *""",
                o=owner.id,
                z=timezone,
                t=preferred_time,
                u=preferred_unit,
            )

    def profile(self, owner):
        with transaction(self.engine, owner) as conn:
            profiles = self._records(conn, owner, "profiles")
            return profiles[0] if profiles else {}

    def _reference(self, conn, owner, leaf):
        candidates = rows(
            conn,
            """SELECT r.*, p.species, COALESCE(NULLIF(p.nickname,''),p.species) AS specimen FROM leaflab.leaves r
            JOIN leaflab.plants p ON (p.owner_id,p.id)=(r.owner_id,r.plant_id)
            JOIN leaflab.plants active ON active.owner_id=:o AND active.id=:p
            WHERE r.owner_id=:o AND r.id<>:l AND lower(p.species)=lower(active.species)
            AND r.reference_eligible AND (NOT r.stressed OR r.eligibility_reason IS NOT NULL)
            AND r.status IN ('length_stable','hardened') AND r.emergence IS NOT NULL
            AND r.final IS NOT NULL ORDER BY (r.plant_id=:p) DESC,r.stable_at DESC NULLS LAST,r.number DESC""",
            o=owner.id,
            l=leaf["id"],
            p=leaf["plant_id"],
        )
        for candidate in candidates:
            actual, damaged = split_at_damage(
                self._active(conn, owner, candidate["id"])
            )
            if damaged and (
                not candidate["stable_at"]
                or damaged[0]["observed_at"] <= candidate["stable_at"]
            ):
                continue
            if len(actual) < 3 or actual[0]["observed_at"] != candidate["emergence"]:
                continue
            all_anchors = actual
            if candidate["stable_at"]:
                actual = [
                    item
                    for item in actual
                    if item["observed_at"] <= candidate["stable_at"]
                ]
            if len(actual) < 3:
                continue
            start = candidate["emergence"]
            days = [(item["observed_at"] - start) / DAY for item in actual]
            lengths = [float(item["length_in"]) for item in actual]
            final = float(candidate["final"])
            if final <= lengths[0] or max(lengths) > final:
                continue
            if (
                final > lengths[-1]
                and candidate["stable_at"]
                and candidate["stable_at"] > actual[-1]["observed_at"]
            ):
                days.append((candidate["stable_at"] - start) / DAY)
                lengths.append(final)
            if lengths[-1] != final:
                continue
            while len(days) > 2 and lengths[-2] == final:
                days.pop()
                lengths.pop()
            return candidate, Reference(tuple(days), tuple(lengths)), all_anchors
        return None, None, []

    def run_forecast(self, owner, leaf, zone, preferred="21:30", target=None):
        with transaction(self.engine, owner) as conn:
            item = self._lock(conn, owner, leaf)
            actual, damaged = split_at_damage(self._active(conn, owner, leaf))
            if (
                item["cut_off"]
                or damaged
                or not actual
                or item["status"] in {"aborted", "hardened", "pre_emergence"}
            ):
                return None
            latest = actual[-1]["observed_at"]
            now = datetime.now(UTC)
            if target is None:
                local_date = (max(now, latest).astimezone(ZoneInfo(zone)) + DAY).date()
                target = local_time(f"{local_date}T{preferred}", zone, 1)
            if target <= max(latest, now) or target > now + 365 * DAY:
                raise DomainError("Choose a future target within one year")
            origin = item["emergence"] or actual[0]["observed_at"]
            initial = (
                float(actual[0]["length_in"])
                if actual[0]["observed_at"] == item["emergence"]
                else None
            )
            days = [(row["observed_at"] - origin) / DAY for row in actual]
            lengths = [float(row["length_in"]) for row in actual]
            reference, ref, anchors = self._reference(conn, owner, item)
            square = bool(
                reference
                and reference["species"].casefold() == "anthurium warocqueanum"
            )
            snapshot = dict(
                actual=actual,
                reference=reference,
                anchors=anchors,
                origin=origin,
                emergence=item["emergence"],
                target=target,
                status=item["status"],
                final=item["final"],
                square=square,
                reference_days=ref.days if ref else [],
                reference_lengths=ref.lengths if ref else [],
            )
            serialized = json_data(snapshot)
            code_version = hashlib.sha256(
                open_model() + open_model("model_v2.py") + open_model("width.py")
            ).hexdigest()[:16]
            key = hashlib.sha256(
                (VERSION + code_version + serialized).encode()
            ).hexdigest()
            old = self._records(
                conn,
                owner,
                "model_runs",
                "AND leaf_id=:l AND input_key=:k",
                l=leaf,
                k=key,
            )
            if old:
                forecasts = self._records(
                    conn,
                    owner,
                    "forecasts",
                    "AND run_id=:r AND kind='official'",
                    r=old[0]["id"],
                )
                return forecasts[0] if forecasts else None
            confirmed = (
                max(lengths[-1], float(item["final"] or lengths[-1]))
                if item["status"] == "length_stable"
                else None
            )
            values = forecast(
                days, lengths, (target - origin) / DAY, initial, ref, square, confirmed
            )
            points = values.pop("points")
            if item["status"] != "length_stable":
                values["width_projection"] = width_projection(
                    actual, values["endpoint"], values["next_length"]
                )
            run = insert(
                conn,
                "model_runs",
                owner_id=owner.id,
                leaf_id=leaf,
                version=VERSION,
                code_version=code_version,
                issued_at=datetime.now(UTC),
                snapshot=serialized,
                diagnostics=json_data(values),
                input_key=key,
                reference_id=reference["id"] if reference else None,
            )
            record = self._store_forecast(
                conn, owner, run, latest, origin, target, points, "official", values
            )
            if (
                ref
                and initial
                and not self._records(
                    conn,
                    owner,
                    "forecasts",
                    "AND leaf_id=:l AND kind LIKE 'baseline_%%'",
                    l=leaf,
                )
            ):
                for label, endpoint in (
                    ("constant", values["baseline"]),
                    ("square", values["allometry"]),
                ):
                    if endpoint is None:
                        continue
                    times = sorted({*ref.days, *range(36), ref.duration})
                    baseline_points = [
                        (day, float(initial + (endpoint - initial) * ref.progress(day)))
                        for day in times
                    ]
                    if any(length <= 0 for _, length in baseline_points):
                        continue
                    self._store_forecast(
                        conn,
                        owner,
                        run,
                        latest,
                        origin,
                        None,
                        baseline_points,
                        f"baseline_{label}",
                        dict(
                            endpoint=endpoint,
                            plateau=ref.duration,
                            confidence="experimental",
                        ),
                    )
            return record

    def _store_forecast(
        self, conn, owner, run, cutoff, origin, target, points, kind, values
    ):
        keys = (
            "endpoint",
            "next_length",
            "plateau",
            "lower_bound",
            "upper_bound",
            "confidence",
        )
        record = insert(
            conn,
            "forecasts",
            owner_id=owner.id,
            run_id=run["id"],
            leaf_id=run["leaf_id"],
            kind=kind,
            issued_at=run["issued_at"],
            cutoff=cutoff,
            target=target,
            status="issued",
            **{key: values.get(key) for key in keys},
        )
        conn.execute(
            text("""INSERT INTO leaflab.forecast_points
            (owner_id,forecast_id,day,target,length_in,kind) VALUES (:o,:f,:d,:t,:v,:k)"""),
            [
                dict(
                    o=owner.id,
                    f=record["id"],
                    d=day,
                    t=origin + day * DAY,
                    v=length,
                    k=kind,
                )
                for day, length in points
            ],
        )
        return record

    def confirm_width(self, owner, leaf, width, unit):
        value = inches(width, unit)
        with transaction(self.engine, owner) as conn:
            item = self._lock(conn, owner, leaf)
            if item["status"] not in {"length_stable", "hardened"}:
                raise DomainError(
                    "Confirm the leaf's length stability before recording final width."
                )
            return one(
                conn,
                """UPDATE leaflab.leaves SET width=:width
                WHERE owner_id=:o AND id=:l RETURNING *""",
                width=value,
                o=owner.id,
                l=item["id"],
            )

    def score_forecasts(self, owner, leaf):
        from .scoring import aligned_prediction, matching_outcome

        with transaction(self.engine, owner) as conn:
            item = self._lock(conn, owner, leaf)
            actual, damaged = split_at_damage(self._active(conn, owner, leaf))
            history = self._records(
                conn,
                owner,
                "forecasts",
                "AND leaf_id=:l AND kind='official' AND status='issued'",
                l=leaf,
            )
            previous = self._records(
                conn,
                owner,
                "forecast_scores",
                "AND leaf_id=:l ORDER BY created_at DESC",
                l=leaf,
            )
            for record in history:
                if record["target"] and record["next_length"]:
                    outcome = matching_outcome(record, actual)
                    if outcome:
                        points = self._records(
                            conn,
                            owner,
                            "forecast_points",
                            "AND forecast_id=:f ORDER BY target",
                            f=record["id"],
                        )
                        gap = abs((record["target"] - outcome["observed_at"]) / DAY)
                        aligned = (
                            aligned_prediction(points, outcome["observed_at"])
                            if gap
                            else None
                        )
                        if gap <= 1 / 24 or aligned is not None:
                            self._score(
                                conn,
                                owner,
                                record,
                                previous,
                                outcome["id"],
                                record["target"],
                                outcome["observed_at"],
                                record["next_length"],
                                aligned,
                                outcome["length_in"],
                            )
                if (
                    item["stable_at"]
                    and (not damaged or item["stable_at"] < damaged[0]["observed_at"])
                    and item["final"]
                    and record["endpoint"]
                    and record["issued_at"] < item["stable_at"]
                ):
                    self._score(
                        conn,
                        owner,
                        record,
                        previous,
                        None,
                        None,
                        item["stable_at"],
                        record["endpoint"],
                        None,
                        item["final"],
                    )

    def _score(
        self,
        conn,
        owner,
        record,
        previous,
        measurement,
        target,
        at,
        predicted,
        aligned,
        actual,
    ):
        old = next(
            (
                row
                for row in previous
                if row["forecast_id"] == record["id"] and row["target"] == target
            ),
            None,
        )
        if old and (old["measurement_id"], old["actual_at"], old["actual"]) == (
            measurement,
            at,
            actual,
        ):
            return
        insert(
            conn,
            "forecast_scores",
            owner_id=owner.id,
            forecast_id=record["id"],
            leaf_id=record["leaf_id"],
            measurement_id=measurement,
            target=target,
            actual_at=at,
            prediction=predicted,
            aligned=aligned,
            actual=actual,
            supersedes=old["id"] if old else None,
            version="aligned_v1",
        )

    def get_forecast_history(self, owner, leaf):
        with transaction(self.engine, owner) as conn:
            return self._records(
                conn,
                owner,
                "forecasts",
                "AND leaf_id=:l ORDER BY issued_at DESC,cutoff DESC",
                l=leaf,
            )

    def get_dashboard(self, owner, leaf, archived_forecast=None):
        with transaction(self.engine, owner) as conn:
            leaf_rows = self._records(conn, owner, "leaves", "AND id=:l", l=leaf)
            if not leaf_rows:
                raise DomainError("Select a leaf")
            actual, damaged = split_at_damage(self._active(conn, owner, leaf))
            history = self._records(
                conn,
                owner,
                "forecasts",
                "AND leaf_id=:l ORDER BY issued_at DESC,cutoff DESC",
                l=leaf,
            )
            pre_break = remaining = None
            if damaged:
                break_at = damaged[0]["observed_at"]
                pre_break = next(
                    (
                        row
                        for row in history
                        if row["kind"] == "official"
                        and row["issued_at"] <= break_at
                        and row["cutoff"] < break_at
                        and row["endpoint"] is not None
                    ),
                    None,
                )
                damage_points = (
                    self._records(
                        conn,
                        owner,
                        "forecast_points",
                        "AND forecast_id=:f ORDER BY target,day",
                        f=pre_break["id"],
                    )
                    if pre_break
                    else []
                )
                confirmed = leaf_rows[0]
                if not confirmed["cut_off"]:
                    remaining = remaining_forecast(
                        damaged,
                        damage_points,
                        confirmed=confirmed["final"]
                        if confirmed["stable_at"]
                        and confirmed["stable_at"] >= damaged[-1]["observed_at"]
                        and confirmed["status"] in {"length_stable", "hardened"}
                        else None,
                    )
            revision_ids = [str(row["id"]) for row in actual]
            runs = {
                row["id"]: row
                for row in self._records(
                    conn, owner, "model_runs", "AND leaf_id=:l", l=leaf
                )
            }
            current = next(
                (
                    row
                    for row in history
                    if row["kind"] == "official"
                    and [
                        entry["id"]
                        for entry in runs[row["run_id"]]["snapshot"].get("actual", [])
                    ]
                    == revision_ids
                ),
                None,
            )
            if damaged or leaf_rows[0]["cut_off"]:
                current = None
            if (
                current
                and runs[current["run_id"]]["snapshot"].get("status")
                != leaf_rows[0]["status"]
            ):
                current = None
            if current:
                snapshot = runs[current["run_id"]]["snapshot"]
                origin = leaf_rows[0]["emergence"] or (
                    actual[0]["observed_at"] if actual else None
                )
                if (
                    snapshot.get("origin")
                    and datetime.fromisoformat(snapshot["origin"]) != origin
                    or "final" in snapshot
                    and snapshot["final"]
                    != (
                        str(leaf_rows[0]["final"])
                        if leaf_rows[0]["final"] is not None
                        else None
                    )
                ):
                    current = None
            leaf_record = leaf_rows[0]
            archive_snapshot = None
            if archived_forecast:
                current = next(
                    (
                        row
                        for row in history
                        if str(row["id"]) == archived_forecast
                        and row["kind"] == "official"
                    ),
                    None,
                )
                if current:
                    archive_snapshot = runs[current["run_id"]]["snapshot"]
                    actual = decode_measurements(archive_snapshot.get("actual", []))
                    if "emergence" in archive_snapshot:
                        saved = archive_snapshot["emergence"]
                        leaf_record = {
                            **leaf_record,
                            "emergence": datetime.fromisoformat(saved)
                            if saved
                            else None,
                        }
            ids = [row["id"] for row in history if row["kind"].startswith("baseline")]
            if current:
                ids.append(current["id"])
            points = self._records(
                conn,
                owner,
                "forecast_points",
                "AND forecast_id=ANY(:ids) ORDER BY day",
                ids=ids,
            )
            reference, _ref, anchors = self._reference(conn, owner, leaf_rows[0])
            if archive_snapshot and "reference" in archive_snapshot:
                saved = archive_snapshot["reference"]
                reference = (
                    {
                        **saved,
                        "emergence": datetime.fromisoformat(saved["emergence"]),
                        "final": Decimal(saved["final"]),
                    }
                    if saved
                    else None
                )
                anchors = decode_measurements(archive_snapshot.get("anchors", []))
            care = self._records(
                conn,
                owner,
                "care_events",
                "AND plant_id=:p ORDER BY starts_at DESC",
                p=leaf_rows[0]["plant_id"],
            )
            scores = self._records(
                conn,
                owner,
                "forecast_scores",
                "AND leaf_id=:l ORDER BY actual_at",
                l=leaf,
            )
            history_by_id = {row["id"]: row for row in history}
            for score in scores:
                record = history_by_id[score["forecast_id"]]
                score["issued_at"] = record["issued_at"]
                if score["target"] is None and leaf_rows[0]["emergence"]:
                    start = leaf_rows[0]["emergence"]
                    duration = (score["actual_at"] - start) / DAY
                    if duration > 0:
                        fraction = ((record["cutoff"] - start) / DAY) / duration
                        score["stage"] = (
                            "early"
                            if fraction < 1 / 3
                            else "mid"
                            if fraction < 2 / 3
                            else "late"
                        )
                        score["days_before_plateau"] = (
                            score["actual_at"] - record["issued_at"]
                        ) / DAY
            previous = next(
                (
                    row
                    for row in history
                    if current
                    and row["kind"] == "official"
                    and row["issued_at"] < current["issued_at"]
                ),
                None,
            )
            return dict(
                leaf=leaf_record,
                actual=actual,
                damaged_measurements=damaged,
                width_history=[
                    dict(issued_at=row["issued_at"], projection=fit)
                    for row in history
                    if row["kind"] == "official"
                    and (
                        fit := runs[row["run_id"]]["diagnostics"].get(
                            "width_projection"
                        )
                    )
                ],
                pre_break=pre_break,
                remaining_forecast=remaining,
                history=history,
                current=current,
                points=points,
                reference=reference,
                anchors=anchors,
                care=care,
                scores=scores,
                run=runs[current["run_id"]] if current else None,
                previous_run=runs[previous["run_id"]] if previous else None,
            )

    def export_owner_data(self, owner):
        with transaction(self.engine, owner, snapshot=True) as conn:
            return {
                "schema_version": 1,
                **{
                    table: self._records(conn, owner, table, "ORDER BY id")
                    for table in TABLES
                },
            }


def decode_measurements(entries):
    return [
        {
            **row,
            "observed_at": datetime.fromisoformat(row["observed_at"]),
            "length_in": Decimal(str(row["length_in"])),
            "width_in": Decimal(str(row["width_in"]))
            if row.get("width_in") is not None
            else None,
        }
        for row in entries
    ]


def open_model(filename="model.py"):
    from pathlib import Path

    return Path(__file__).with_name(filename).read_bytes()


def fenestration_count(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    digits = str(value).strip()
    if not digits.isascii() or not digits.isdecimal() or len(digits) > 4:
        raise DomainError("Enter a whole count from 0 to 9999, or leave it blank.")
    return int(digits)


def export_csv(records):
    if not records:
        return ""
    stream = io.StringIO()
    writer = csv.DictWriter(stream, records[0].keys())
    writer.writeheader()
    for record in records:
        writer.writerow(
            {
                key: "'" + value
                if isinstance(value, str)
                and (
                    value.startswith(("\t", "\r", "\n"))
                    or value.lstrip().startswith(("=", "+", "-", "@"))
                )
                else value
                for key, value in record.items()
            }
        )
    return stream.getvalue()
