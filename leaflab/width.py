"""Width measurements and a secondary projection derived from paired readings."""

from statistics import median


def measured_widths(readings):
    return [row for row in readings if row.get("width_in") is not None]


def width_projection(readings, length_endpoint, next_length=None):
    """Estimate aspect ratio from successive paired readings of the same leaf."""
    pairs = measured_widths(readings)[-6:]
    if len(pairs) < 3 or length_endpoint is None:
        return None
    ratios = [float(row["width_in"]) / float(row["length_in"]) for row in pairs]
    ratio = median(ratios)
    latest = float(pairs[-1]["width_in"])
    return {
        "final": max(latest, float(length_endpoint) * ratio),
        "next": max(latest, float(next_length) * ratio)
        if next_length is not None
        else None,
        "ratio": ratio,
        "pairs": len(pairs),
        "method": "Median width-to-length ratio from recent paired readings.",
    }
