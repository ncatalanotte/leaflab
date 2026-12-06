"""Conditional probability bands for final blade length."""

from math import exp, isfinite, log1p
from statistics import NormalDist, median

from .width import measured_widths

MASS = (10, 15, 25, 25, 15, 10)
QUANTILES = (0.10, 0.25, 0.50, 0.75, 0.90)


def forecast_bands(dashboard, *, width=False):
    """Use a lognormal distribution on future gain, conditional on no further damage."""
    damaged = dashboard["damaged_measurements"]
    if damaged:
        projection = dashboard["remaining_forecast"] or {}
        actual = damaged
        for index in range(len(damaged) - 1, -1, -1):
            if damaged[index]["blade_state"] == "tip broken":
                actual = damaged[index:]
                break
    else:
        projection = dashboard["current"] or {}
        actual = dashboard["actual"]

    field = "width_in" if width else "length_in"
    if width:
        if damaged:
            return None
        actual = measured_widths(actual)
        fit = (
            (dashboard.get("run") or {}).get("diagnostics", {}).get("width_projection")
        )
        projection = {"endpoint": fit["final"]} if fit else {}
    if not actual or projection.get("endpoint") is None:
        return None
    latest = float(actual[-1][field])
    endpoint = float(projection["endpoint"])
    gain = endpoint - latest
    if not isfinite(gain) or gain <= 0:
        return None

    # Use dispersion in recent observed rates to widen the prior spread. A floor
    # preserves uncertainty about the model and unobserved environmental changes.
    recent = actual[-7:]
    rates = [
        max(0.0, (float(b[field]) - float(a[field])) / days)
        for a, b in zip(recent, recent[1:])
        if (days := (b["observed_at"] - a["observed_at"]).total_seconds() / 86400)
        >= 0.25
    ]
    center = median(rates) if rates else 0
    variation = median(abs(rate - center) for rate in rates) if len(rates) >= 3 else 0
    sigma = min(
        0.9,
        max(0.45 if damaged else 0.35, log1p(1.4826 * variation / max(center, 0.1))),
    )

    def quantile(probability):
        return latest + gain * exp(sigma * NormalDist().inv_cdf(probability))

    cuts = [quantile(p) for p in QUANTILES]
    return {
        "cuts": cuts,
        "bounds": [latest, *cuts, None],
        "last": latest,
        "remaining": bool(damaged),
        "illustrated_end": quantile(0.99),
    }
