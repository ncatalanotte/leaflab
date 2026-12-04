"""A separate, damage-anchored projection for the measurable blade."""

from bisect import bisect_right
from datetime import timedelta

DAY = timedelta(days=1)


def remaining_forecast(readings, points, *, confirmed=None):
    """Adjust remaining growth using only observations after the latest documented break."""
    latest_break = max(
        index
        for index, row in enumerate(readings)
        if row["blade_state"] == "tip broken"
    )
    baseline, *followups = readings[latest_break:]
    latest = followups[-1] if followups else baseline
    start = float(baseline["length_in"])
    current = float(latest["length_in"])
    result = {
        "start_length": start,
        "started_at": baseline["observed_at"],
        "followups": len(followups),
        "endpoint": None,
        "status": "No intact forecast curve is available to estimate remaining growth.",
    }
    if confirmed is not None:
        return {
            **result,
            "endpoint": float(confirmed),
            "status": "Confirmed remaining blade length.",
        }
    if not points:
        return result

    times = [point["target"] for point in points]
    lengths = [float(point["length_in"]) for point in points]

    def projected_at(at):
        right = bisect_right(times, at)
        if right == 0:
            return lengths[0]
        if right == len(times):
            return lengths[-1]
        left = right - 1
        fraction = (at - times[left]) / (times[right] - times[left])
        return lengths[left] + fraction * (lengths[right] - lengths[left])

    at_break = projected_at(baseline["observed_at"])
    at_latest = projected_at(latest["observed_at"])
    expected_gain = max(0.0, at_latest - at_break)
    remaining_growth = max(0.0, lengths[-1] - at_latest)
    # A one-day prior keeps a single short interval from overwhelming the old curve.
    span = (latest["observed_at"] - baseline["observed_at"]) / DAY
    span_weight = span / (span + 1)
    evidence_weight = span_weight * expected_gain / (expected_gain + 0.25)
    adjusted_growth = remaining_growth
    if expected_gain > 0:
        observed_gain = max(0.0, current - start)
        adjusted_growth *= (
            1 - evidence_weight
        ) + evidence_weight * observed_gain / expected_gain
    return {
        **result,
        "endpoint": current + adjusted_growth,
        "status": (
            "Intact projection has reached its plateau. The estimate tracks the latest remaining-blade reading."
            if not remaining_growth
            else "Provisional · updated from post-break readings."
            if followups
            else "Provisional · assumes the pre-break expansion pattern continues."
        ),
    }
