"""Read-only reconstruction of diagnostics omitted by the archived v1 solver."""

from datetime import datetime

import numpy as np
from scipy.optimize import least_squares

from .model import Reference
from .model_v2 import VERSION
from .service import DAY, decode_measurements

REPLAY_VERSION = "58688e4c76fdf35d"


def replay_fit(run):
    if run and run["version"] == VERSION:
        return run["diagnostics"].get("fit")
    if (
        not run
        or run["version"] != "historical_blend_v1"
        or run["code_version"] != REPLAY_VERSION
    ):
        return None
    snapshot = run["snapshot"]
    if snapshot.get("status") == "length_stable" or not snapshot.get("reference_days"):
        return None
    origin = datetime.fromisoformat(snapshot["origin"])
    observations = decode_measurements(snapshot["actual"])
    if not observations or observations[0]["observed_at"] != origin:
        return None
    days = np.array([(row["observed_at"] - origin) / DAY for row in observations])
    lengths = np.array([float(row["length_in"]) for row in observations])
    ref = Reference(
        tuple(snapshot["reference_days"]), tuple(snapshot["reference_lengths"])
    )
    initial = lengths[0]
    baseline = initial * ref.lengths[-1] / ref.lengths[0]
    allometry = initial**2 if snapshot["square"] else None
    prior = (baseline + allometry) / 2 if allometry is not None else baseline
    day = float(days[-1])
    unlocked = len(days) >= 6 and day >= 7
    lower_f = max(lengths) + 1e-6
    upper_f = max(3 * prior, 1.5 * max(lengths))
    lower_t = max(day + 0.25, 0.6 * ref.duration)
    upper_t = max(1.6 * ref.duration, day + 10)
    fixed_t = max(lower_t, ref.duration)
    scale = 0.125 * np.sqrt(max(1, len(days) - 1))

    def prediction(final, duration):
        return initial + (final - initial) * ref.progress(
            days[1:] * ref.duration / duration
        )

    def residual(final, duration):
        return np.r_[
            (prediction(final, duration) - lengths[1:]) / scale,
            (final - prior) / 2,
            (duration - ref.duration) / 5,
        ]

    start_f = max(prior, lower_f)
    try:
        start = [start_f, fixed_t] if unlocked else [start_f]
        bounds = (
            ([lower_f, lower_t], [upper_f, upper_t])
            if unlocked
            else ([lower_f], [upper_f])
        )
        fit = least_squares(
            lambda values: residual(values[0], values[1] if unlocked else fixed_t),
            start,
            bounds=bounds,
            loss="soft_l1",
        )
        if not fit.success or not np.isfinite(fit.x).all():
            return None
        fitted = float(fit.x[0])
        duration = float(fit.x[1]) if unlocked else fixed_t
        weight = min(1, max(0, day / 12), (len(days) - 1) / 8)
        blended = (1 - weight) * prior + weight * fitted
        if not np.isclose(
            blended, run["diagnostics"].get("candidate", np.nan), atol=1e-6, rtol=0
        ):
            return None
        quantum = 0.25 if lengths[-1] < 0.8 * blended else 0.0625
        scenarios = []
        for term in sorted({lower_t, fixed_t, upper_t}):
            solution = least_squares(
                lambda values: residual(values[0], term),
                [start_f],
                bounds=([lower_f], [upper_f]),
                loss="soft_l1",
            )
            if solution.success:
                scenarios.append((term, float(solution.x[0]), float(solution.cost)))
    except (ValueError, FloatingPointError):
        return None

    return {
        "fitted": fitted,
        "duration": duration,
        "unlocked": unlocked,
        "baseline": baseline,
        "allometry": allometry,
        "prior": prior,
        "weight": weight,
        "blended": blended,
        "quantum": quantum,
        "bounds": bounds if unlocked else ([lower_f, fixed_t], [upper_f, fixed_t]),
        "active_mask": fit.active_mask.tolist(),
        "cost": float(fit.cost),
        "recent_velocity_weight": 0.5
        if lengths[-1] >= 0.8 * max(max(lengths), round(blended / quantum) * quantum)
        else 0.8,
        "scenarios": scenarios,
        "residuals": list(zip(days[1:], lengths[1:], prediction(fitted, duration))),
    }


def revision_reasons(run, previous, fit, prior_fit):
    if not previous:
        return ["No earlier official forecast for this leaf is available."]
    current, old = run["snapshot"], previous["snapshot"]
    reasons = []
    new_ids, old_ids = (
        {row["id"] for row in snapshot.get("actual", [])} for snapshot in (current, old)
    )
    if new_ids != old_ids:
        reasons.append(
            f"Observation snapshot changed: {len(new_ids - old_ids)} added or revised, {len(old_ids - new_ids)} superseded or removed."
        )
    for key, label in (
        ("reference", "Selected reference"),
        ("reference_days", "Reference timing"),
        ("reference_lengths", "Reference measurements"),
        ("origin", "Elapsed-time origin"),
        ("status", "Leaf lifecycle status"),
        ("final", "Confirmed length"),
        ("target", "Next observation target"),
        ("square", "Endpoint prior recipe"),
    ):
        if current.get(key) != old.get(key):
            reasons.append(f"{label} changed.")
    if fit and prior_fit:
        if (
            "duration_scale" in fit
            and "duration_scale" in prior_fit
            and not np.isclose(fit["duration_scale"], prior_fit["duration_scale"])
        ):
            reasons.append(
                f"Duration regularization scale moved from {prior_fit['duration_scale']:.3f} to {fit['duration_scale']:.3f} days as observation coverage and curvature changed."
            )
        if (
            run["version"] == previous["version"]
            and fit["unlocked"] != prior_fit["unlocked"]
        ):
            reasons.append(
                "Duration fitting switched on at day 7 with at least six observations."
                if fit["unlocked"]
                else "Duration fitting switched off because the day or observation-count threshold is no longer met."
            )
        if not np.isclose(fit["duration"], prior_fit["duration"]):
            reasons.append(
                f"Fitted duration moved from {prior_fit['duration']:.2f} to {fit['duration']:.2f} days."
            )
        if not np.isclose(fit["weight"], prior_fit["weight"]):
            reasons.append(
                f"Fitted endpoint blend weight moved from {prior_fit['weight']:.1%} to {fit['weight']:.1%}."
            )
        if fit["quantum"] != prior_fit["quantum"]:
            reasons.append(f"Rounding increment changed to {fit['quantum']:g} in.")
    if (
        run["version"] != previous["version"]
        or run["code_version"] != previous["code_version"]
    ):
        reasons.append("Model code changed.")
    return reasons or ["No differences detected in the archived forecast inputs."]
