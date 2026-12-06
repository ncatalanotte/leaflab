from datetime import UTC, datetime, timedelta
from math import isfinite

from .db import rows, transaction
from .domain import DomainError


def all_leaves(engine, owner):
    with transaction(engine, owner) as conn:
        return rows(
            conn,
            """SELECT l.id, l.plant_id, l.number, l.status, l.emergence, l.final, l.width, l.final_quality, l.stable_at, l.cut_off, l.blade_shape, l.blade_trace, l.outline_override,
            l.fenestrations_left, l.fenestrations_right, l.edge_splits_left, l.edge_splits_right,
            p.nickname, p.species, p.archived
            FROM leaflab.leaves l JOIN leaflab.plants p
                ON p.id=l.plant_id AND p.owner_id=l.owner_id
            WHERE l.owner_id=:owner ORDER BY p.archived,p.nickname,l.number""",
            owner=owner.id,
        )


def expanding_leaves(engine, owner, now=None, *, include_cut_off=False):
    now = now or datetime.now(UTC)
    with transaction(engine, owner) as conn:
        items = rows(
            conn,
            """SELECT l.id, l.plant_id, l.number, l.cut_off, p.nickname,
            latest.observed_at AS last_at, latest.length_in AS last_length, latest.width_in AS last_width,
            EXISTS (SELECT 1 FROM leaflab.measurements damage WHERE damage.owner_id=l.owner_id
                AND damage.leaf_id=l.id AND damage.current AND NOT damage.voided
                AND damage.blade_state='tip broken') AS damaged,
            EXISTS (SELECT 1 FROM leaflab.measurements prior
                WHERE prior.owner_id=l.owner_id AND prior.leaf_id=l.id
                AND prior.current AND NOT prior.voided
                AND latest.observed_at-prior.observed_at BETWEEN interval '24 hours' AND interval '48 hours'
                AND abs(latest.length_in-prior.length_in) <= 0.0625) AS stable_length
            FROM leaflab.leaves l JOIN leaflab.plants p
                ON p.id=l.plant_id AND p.owner_id=l.owner_id
            LEFT JOIN LATERAL (
                SELECT m.observed_at,m.length_in,m.width_in FROM leaflab.measurements m
                WHERE m.owner_id=l.owner_id AND m.leaf_id=l.id AND m.current AND NOT m.voided
                ORDER BY m.observed_at DESC LIMIT 1
            ) latest ON true
            WHERE l.owner_id=:owner AND (
                (l.status='expanding' AND NOT p.archived AND NOT l.cut_off)
                OR (:include_cut_off AND l.cut_off)
            )
            ORDER BY latest.observed_at NULLS FIRST,p.nickname,l.number""",
            owner=owner.id,
            include_cut_off=include_cut_off,
        )
    for item in items:
        item["attention"] = (
            "Tip damaged · Track remaining blade"
            if item["damaged"]
            else "Check final length"
            if item["stable_length"]
            else "First reading due"
            if not item["last_at"]
            else "A reading is due"
            if now - item["last_at"] >= timedelta(hours=48)
            else "Recently measured"
        )
    return items


def conditions(medium, temperature, humidity, ppfd, photoperiod):
    output = {}
    if medium.strip():
        if len(medium.strip()) > 120:
            raise DomainError(
                "Keep the growing medium description under 120 characters."
            )
        output["medium"] = medium.strip()
    for key, label, raw, low, high in (
        ("temperature_c", "Temperature (°C)", temperature, -20, 70),
        ("humidity_pct", "Relative humidity (%)", humidity, 0, 100),
        ("ppfd", "PPFD", ppfd, 0, 3000),
        ("light_hours", "Light hours per day", photoperiod, 0, 24),
    ):
        if raw.strip():
            try:
                value = float(raw)
            except ValueError:
                raise DomainError(f"Enter a number for {label}.") from None
            if not isfinite(value) or not low <= value <= high:
                raise DomainError(f"{label} must be between {low} and {high}.")
            output[key] = value
    if not output:
        raise DomainError("Enter at least one growing condition.")
    return output


def condition_label(values):
    return " · ".join(
        str(values[key]) + suffix
        for key, suffix in (
            ("medium", ""),
            ("temperature_c", " °C"),
            ("humidity_pct", "% RH"),
            ("ppfd", " µmol/m²/s"),
            ("light_hours", " h/day"),
        )
        if key in (values or {})
    )


def benchmarks(engine, species):
    with engine.connect() as conn:
        return rows(
            conn,
            """SELECT species, leaves, growers, p25, median, p75, refreshed_at,
                   width_growers, width_leaves, width_p25, width_median, width_p75
            FROM leaflab.species_benchmarks WHERE lower(species)=lower(:species)""",
            species=species,
        )
