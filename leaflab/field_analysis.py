from datetime import UTC, datetime, timedelta
from statistics import median

from .field import DAY, duration


def trial_points(trial, leaves, records):
    specification = trial["attributes"]
    change = trial["recorded_at"]
    grouped = {"Earlier leaves": [], "After change": [], "Comparison plant": []}
    for leaf in leaves:
        if (
            leaf["status"] not in {"length_stable", "hardened"}
            or leaf["final_quality"] != "observed"
        ):
            continue
        if not leaf["emergence"] or not leaf["stable_at"]:
            continue
        if leaf["plant_id"] == trial["plant_id"]:
            if leaf["emergence"] >= change:
                group = "After change"
            elif leaf["stable_at"] <= change:
                group = "Earlier leaves"
            else:
                continue
        elif (
            str(leaf["plant_id"]) == specification.get("comparison")
            and leaf["emergence"] >= change
        ):
            group = "Comparison plant"
        else:
            continue
        outcome = specification["outcome"]
        if outcome == "duration":
            value = duration(leaf, "stable_at")
        else:
            size = leaf.get("width") if outcome == "width" else leaf["final"]
            value = float(size) if size is not None else None
        if value is not None:
            changes = [
                row["category"]
                for row in records
                if row["plant_id"] == leaf["plant_id"]
                and leaf["emergence"] <= row["starts_at"] <= leaf["stable_at"]
            ]
            grouped[group].append(
                (leaf["number"], value, ", ".join(dict.fromkeys(changes)))
            )
    return grouped


def next_measurement(leaf, actual, now=None):
    if leaf.get("cut_off"):
        return "This leaf is cut off and has no pending expansion measurement."
    now = now or datetime.now(UTC)
    if leaf["status"] == "pre_emergence":
        return "Record emergence and a starting length when the blade appears."
    if leaf["status"] != "expanding":
        return "This leaf has no pending expansion measurement."
    if not actual:
        return "Take the first measurement now to establish a baseline."
    latest = actual[-1]
    change = (
        abs(float(latest["length_in"] - actual[-2]["length_in"]))
        if len(actual) >= 2
        else None
    )
    wait = (
        latest["observed_at"]
        + (DAY if change is not None and change <= 1 / 16 else 2 * DAY)
        - now
    )
    purpose = (
        "check whether length has stabilized"
        if wait is not None and change is not None and change <= 1 / 16
        else "measure the next growth interval"
    )
    return f"{'Measure now' if wait <= timedelta(0) else f'Measure in about {max(1, round(wait / timedelta(hours=1)))} hours'} to {purpose}."


def anomalies(leaf, leaves, actual):
    history = [
        other
        for other in leaves
        if other["id"] != leaf["id"]
        and other["number"] < leaf["number"]
        and other["final_quality"] == "observed"
        and other["status"] in {"length_stable", "hardened"}
    ]
    if len(history) < 3:
        return ["Three earlier confirmed cycles are needed to flag unusual growth."]
    values = [float(item["final"]) for item in history if item["final"]]
    days = [age for item in history if (age := duration(item, "stable_at")) is not None]
    signals = []
    if (
        leaf["final"]
        and len(values) >= 3
        and float(leaf["final"]) <= median(values) * 0.75
    ):
        signals.append(
            f"Final length is at least 25% below this plant’s prior median ({median(values):.2f} in)."
        )
    if leaf["emergence"] and len(days) >= 3:
        age = ((leaf["stable_at"] or datetime.now(UTC)) - leaf["emergence"]) / DAY
        if age >= median(days) * 1.5:
            signals.append(
                f"Expansion time is at least 50% above this plant’s prior median ({median(days):.1f} days)."
            )
    if len(actual) < 3:
        signals.append("Fewer than three measurements are available for this cycle.")
    return signals or ["No size or timing flag based on the current record."]
