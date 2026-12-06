from datetime import UTC, datetime, timedelta
from math import hypot, isfinite
from statistics import median, quantiles
from uuid import UUID

from sqlalchemy import text

from .db import insert, one, rows, transaction
from .domain import DomainError, split_at_damage

DAY = timedelta(days=1)
MILESTONES = ("Cataphyll opening", "First unfurling", "Color shift", "Hardening")
LOSSES = ("Aborted", "Damaged", "Stalled")
SETUPS = ("Cabinet", "Greenhouse", "Room", "Grow tent", "Other")
TRIAL_OUTCOMES = {
    "length": "Final length (in)",
    "width": "Final width (in)",
    "duration": "Days to stable length",
}
STUDY = "hardening-days-v1"


def duration(leaf, endpoint):
    start, end = leaf["emergence"], leaf[endpoint]
    return (end - start) / DAY if start and end and end >= start else None


def band(values):
    if not values:
        return None
    low, _, high = (
        quantiles(values, n=4, method="inclusive") if len(values) > 1 else values * 3
    )
    return [round(low, 3), round(median(values), 3), round(high, 3)]


def forecast_evidence(history, actual):
    finals = [float(leaf["final"]) for leaf in history if leaf["final"] is not None]
    hardening = [
        days for leaf in history if (days := duration(leaf, "hardened_at")) is not None
    ]
    largest = max((float(row["length_in"]) for row in actual), default=0)
    return {
        "version": "personal-history-v1",
        "length": [max(largest, value) for value in band(finals)]
        if len(finals) >= 3
        else None,
        "hardening": band(hardening) if len(hardening) >= 3 else None,
        "length_samples": len(finals),
        "hardening_samples": len(hardening),
        "measurements": [str(item["id"]) for item in actual],
    }


def record_forecast(conn, owner, leaf, actual):
    if leaf["cut_off"] or not leaf["emergence"] or leaf["status"] != "expanding":
        return
    history = rows(
        conn,
        """SELECT id,final,emergence,hardened_at FROM leaflab.leaves
        WHERE owner_id=:o AND plant_id=:p AND id<>:l
          AND stable_at <= :start AND status IN ('length_stable','hardened')
          AND final_quality='observed' AND reference_eligible
        ORDER BY stable_at DESC LIMIT 20""",
        o=owner.id,
        p=leaf["plant_id"],
        l=leaf["id"],
        start=leaf["emergence"],
    )
    history = [
        dict(row, hardened_at=None)
        if row["hardened_at"] and row["hardened_at"] > leaf["emergence"]
        else row
        for row in history
    ]
    from .service import json_data

    return insert(
        conn,
        "field_entries",
        owner_id=owner.id,
        plant_id=leaf["plant_id"],
        leaf_id=leaf["id"],
        kind="forecast",
        recorded_at=datetime.now(UTC),
        attributes=json_data(forecast_evidence(history, actual)),
    )


def clean(value, label, limit=200, required=False):
    value = str(value or "").strip()
    if len(value) > limit or (required and not value):
        raise DomainError(f"Enter {label} using 1–{limit} characters.")
    return value


def identifier(value, label):
    try:
        return UUID(str(value))
    except (ValueError, TypeError):
        raise DomainError(f"Select {label}.") from None


def outline(points, ruler_cm):
    try:
        ruler = float(ruler_cm)
        if not isfinite(ruler) or not 0 < ruler <= 300:
            raise ValueError
        aspect = float(points["aspect"])
        if not 0.05 <= aspect <= 20:
            raise ValueError
        trace = points["trace"]
        marks = points["marks"]
        if not 5 <= len(trace) <= 120 or len(marks) != 6:
            raise ValueError

        def point(value):
            x, y = map(float, value)
            if not 0 <= x <= 1 or not 0 <= y <= 1:
                raise ValueError
            return x, y

        trace, marks = list(map(point, trace)), list(map(point, marks))

        def distance(a, b):
            return hypot(a[0] - b[0], (a[1] - b[1]) * aspect)

        ruler_span = distance(*marks[:2])
        if ruler_span < 0.02:
            raise ValueError
        area = (
            abs(
                sum(
                    a[0] * b[1] - a[1] * b[0]
                    for a, b in zip(trace, trace[1:] + trace[:1])
                )
            )
            / 2
        )
        if area < 0.0001:
            raise ValueError
        scale = ruler / ruler_span
        return {
            "trace": trace,
            "marks": marks,
            "length_cm": round(distance(marks[2], marks[3]) * scale, 2),
            "lobe_span_cm": round(distance(marks[4], marks[5]) * scale, 2),
            "area_cm2": round(area * aspect * scale**2, 2),
            "aspect": aspect,
            "cm_per_image_width": scale,
            "ruler_cm": ruler,
        }
    except (ValueError, TypeError, KeyError, OverflowError):
        raise DomainError(
            "Mark both ruler ends, tip, sinus, and two lobes, then trace at least five outline points."
        ) from None


class Field:
    def __init__(self, service):
        self.service = service
        self.engine = service.engine

    def entries(self, owner):
        with transaction(self.engine, owner) as conn:
            return self.service._records(
                conn,
                owner,
                "field_entries",
                "ORDER BY recorded_at DESC,created_at DESC,id",
            )

    def add(self, owner, plant, leaf, kind, at, values):
        if kind not in {
            "milestone",
            "outline",
            "trial",
            "shelf",
            "roots",
            "passport",
            "cross",
            "loss",
        }:
            raise DomainError("Choose a field record.")
        if not at.tzinfo or at > datetime.now(UTC):
            raise DomainError("Choose a date and time at or before now.")
        plant = identifier(plant, "a plant")
        leaf = identifier(leaf, "a leaf") if leaf else None
        if kind in {"milestone", "outline", "loss"} and not leaf:
            raise DomainError("Select a leaf first.")
        from .service import json_data

        with transaction(self.engine, owner) as conn:
            # Composite foreign keys enforce owner and plant membership.
            if leaf:
                item = self.service._lock(conn, owner, leaf)
                if item["plant_id"] != plant:
                    raise DomainError("Select a leaf from this plant.")
                if kind == "loss" and values["stage"] == "Aborted":
                    conn.execute(
                        text("""UPDATE leaflab.leaves SET status='aborted',
                        reference_eligible=false WHERE owner_id=:o AND id=:l
                        AND NOT cut_off AND status IN ('pre_emergence','expanding')"""),
                        {"o": owner.id, "l": leaf},
                    )
            if values.get("photo"):
                photo = self.service._records(
                    conn,
                    owner,
                    "photos",
                    "AND id=:id AND plant_id=:p",
                    id=identifier(values["photo"], "a photo"),
                    p=plant,
                )
                if not photo or (
                    kind in {"outline", "milestone"} and photo[0]["leaf_id"] != leaf
                ):
                    raise DomainError("Choose a photo attached to this record.")
            for key in ("pollen_parent", "seedling", "comparison"):
                related = values.get(key)
                if related and not self.service._records(
                    conn,
                    owner,
                    "plants",
                    "AND id=:id",
                    id=identifier(related, "an existing plant"),
                ):
                    raise DomainError("Choose an existing plant from your collection.")
            return insert(
                conn,
                "field_entries",
                owner_id=owner.id,
                plant_id=plant,
                leaf_id=leaf,
                kind=kind,
                recorded_at=at,
                attributes=json_data(values),
            )

    def contribute(self, owner, leaf, kind, group, setup, metric="length"):
        if kind not in {"cohort", "matchup", "study"} or setup not in SETUPS:
            raise DomainError("Choose a contribution type and growing setup.")
        if metric not in {"length", "width"} or (
            kind == "study" and metric != "length"
        ):
            raise DomainError("Choose a supported comparison metric.")
        from .service import json_data

        with transaction(self.engine, owner) as conn:
            consent = one(
                conn,
                """SELECT opted_in FROM leaflab.research_choices
                WHERE owner_id=:o ORDER BY created_at DESC,id DESC LIMIT 1""",
                o=owner.id,
            )
            if not consent or not consent["opted_in"]:
                raise DomainError(
                    "Enable research participation in Settings before contributing."
                )
            item = self.service._lock(conn, owner, identifier(leaf, "a leaf"))
            _, damaged = split_at_damage(self.service._active(conn, owner, item["id"]))
            if damaged and (
                not item["stable_at"] or damaged[0]["observed_at"] <= item["stable_at"]
            ):
                raise DomainError(
                    "This cycle was damaged before reaching stable length."
                )
            if (
                item["status"] not in {"hardened", "length_stable"}
                or item["final_quality"] != "observed"
            ):
                raise DomainError("Choose a leaf with a confirmed final length.")
            if kind == "study":
                group = STUDY
                value = duration(item, "hardened_at")
                if value is None:
                    raise DomainError(
                        "Record emergence and hardening for this leaf first."
                    )
            else:
                if kind == "cohort":
                    group = str(identifier(group, "a valid private batch code"))
                else:
                    plant = self.service._records(
                        conn, owner, "plants", "AND id=:id", id=item["plant_id"]
                    )[0]
                    species = " ".join(plant["species"].casefold().split())
                    if not species or len(species) > 150:
                        raise DomainError(
                            "Enter a scientific name under 150 characters."
                        )
                    group = f"{species}|{size_band(float(item['final']))}"
                if metric == "width":
                    if item["width"] is None:
                        raise DomainError("Record a final width before contributing.")
                    group = f"{group}|width"
                value = float(item["width"] if metric == "width" else item["final"])
            if not 0 < value <= (730 if kind == "study" else 100):
                raise DomainError(
                    "Check the recorded dates or length before contributing."
                )
            return one(
                conn,
                """INSERT INTO leaflab.field_entries(owner_id,plant_id,leaf_id,kind,recorded_at,attributes)
                VALUES (:o,:p,:l,:k,now(),CAST(:a AS jsonb))
                ON CONFLICT DO NOTHING RETURNING id""",
                o=owner.id,
                p=item["plant_id"],
                l=item["id"],
                k=kind,
                a=json_data(
                    {"group": group, "setup": setup, "value": value, "metric": metric}
                ),
            )

    def results(self, owner, kind, group, setup):
        with transaction(self.engine, owner) as conn:
            return one(
                conn,
                "SELECT * FROM leaflab.field_results(:k,:g,:s)",
                k=kind,
                g=group,
                s=setup or None,
            )

    def withdraw(self, owner, record):
        with transaction(self.engine, owner) as conn:
            conn.execute(
                text("SELECT leaflab.withdraw_field(:id)"),
                {"id": identifier(record, "a record")},
            )


def size_band(length):
    return f"{int(length // 4) * 4}–{int(length // 4) * 4 + 4} in"
