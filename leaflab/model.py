"""Deterministic forecasts. Timestamps and elapsed days use UTC instants."""

import math
from dataclasses import dataclass

import numpy as np
from scipy.optimize import least_squares


@dataclass(frozen=True)
class Reference:
    days: tuple[float, ...]
    lengths: tuple[float, ...]

    @property
    def duration(self):
        return self.days[-1]

    def progress(self, day):
        values = np.maximum.accumulate(self.lengths)
        return (np.interp(day, self.days, values) - values[0]) / (
            values[-1] - values[0]
        )


def metrics(days, lengths, initial=None):
    result = []
    for i, (day, length) in enumerate(zip(days, lengths, strict=True)):
        gain = length - lengths[i - 1] if i else None
        gap = day - days[i - 1] if i else None
        rate = gain / gap if gap and gap > 0 else None
        result.append(
            dict(
                day=day,
                length=length,
                gain=gain,
                hours=gap * 24 if gap else None,
                rate=rate,
                gain_pct=100 * gain / lengths[i - 1] if i else None,
                multiplier=length / initial if initial else None,
                mean=(length - initial) / day if initial and day > 0 else None,
            )
        )
    return result


def curve(day, current, target, next_length, plateau, endpoint, ref=None):
    start = (day, current)
    if endpoint is None or plateau is None:
        return [start, (target, next_length)] if next_length is not None else [start]
    plateau = max(day, plateau)
    if target >= plateau:
        knot, knot_length = plateau, endpoint
    else:
        knot, knot_length = target, next_length
    if knot_length >= endpoint and knot > day:
        plateau = knot
    horizon = math.ceil(max(35, plateau + 10))
    breakpoints = (
        {
            ref_day * plateau / ref.duration
            for ref_day in ref.days
            if knot < ref_day * plateau / ref.duration < plateau
        }
        if ref
        else set()
    )
    grid = sorted(
        {day, target, plateau, *range(math.ceil(day), horizon + 1), *breakpoints}
    )
    points = []
    for x in grid:
        if x == day:
            length = current
        elif x >= plateau:
            length = endpoint
        elif x <= knot:
            length = current + (knot_length - current) * (x - day) / (knot - day)
        else:
            fraction = (x - knot) / (plateau - knot)
            if ref:
                left, right = (
                    ref.progress(knot * ref.duration / plateau),
                    ref.progress(x * ref.duration / plateau),
                )
                if 1 - left > 1e-9:
                    fraction = (right - left) / (1 - left)
            length = knot_length + (endpoint - knot_length) * fraction
        points.append((x, float(length)))
    return points


def forecast(
    days, lengths, target, initial=None, ref=None, square=False, confirmed=None
):
    day, current = days[-1], lengths[-1]
    endpoint = plateau = baseline = allometry = relative = None
    confidence, diagnostic = "unavailable", "No usable emergence and reference"
    lower = upper = candidate = None
    if confirmed is not None:
        endpoint, plateau, confidence, diagnostic = (
            confirmed,
            day,
            "confirmed",
            "Confirmed length",
        )
    elif ref and initial:
        baseline = initial * ref.lengths[-1] / ref.lengths[0]
        allometry = initial**2 if square else None
        prior = (baseline + allometry) / 2 if allometry is not None else baseline
        duration = ref.duration
        minimum = max(lengths) + 1e-6
        minimum_t = max(day + 0.25, 0.6 * duration)
        plateau = max(minimum_t, duration)
        fit_t = len(days) >= 6 and day >= 7
        upper_f = max(3 * prior, 1.5 * max(lengths))

        def residual(values):
            final = values[0]
            time = values[1] if fit_t else plateau
            shape = ref.progress(np.asarray(days[1:]) * duration / time)
            errors = initial + (final - initial) * shape - np.asarray(lengths[1:])
            return np.r_[
                errors / (0.125 * math.sqrt(max(1, len(errors)))),
                (final - prior) / 2,
                (time - duration) / 5,
            ]

        try:
            result = least_squares(
                residual,
                [max(prior, minimum)] + ([plateau] if fit_t else []),
                bounds=(
                    [minimum] + ([minimum_t] if fit_t else []),
                    [upper_f] + ([max(1.6 * duration, day + 10)] if fit_t else []),
                ),
                loss="soft_l1",
            )
            if not result.success or not np.all(np.isfinite(result.x)):
                raise ValueError
            fitted = result.x[0]
            plateau = result.x[1] if fit_t else plateau
            diagnostic = "Robust reference fit"
        except (ValueError, FloatingPointError):
            fitted = max(minimum, prior)
            diagnostic = "Fit unavailable; adjusted prior"
        weight = min(1, max(0, day / 12), (len(days) - 1) / 8)
        candidate = (1 - weight) * prior + weight * fitted
        quantum = 0.25 if current < 0.8 * candidate else 0.0625
        endpoint = max(max(lengths), round(candidate / quantum) * quantum)
        comparisons = [baseline, allometry or baseline, endpoint - 1, endpoint + 1]
        lower, upper = max(max(lengths), min(comparisons)), max(comparisons)
        relative = current / np.interp(day, ref.days, ref.lengths) * ref.lengths[-1]
        confidence = "low" if len(days) < 6 or day < 7 else "provisional"

    def predict(at):
        if endpoint is not None and at >= plateau:
            return endpoint, endpoint
        oldest = max(0, len(days) - 4)
        delta = day - days[oldest]
        recent = (current - lengths[oldest]) / delta if delta > 0 else None
        expected = None
        if ref and endpoint is not None and plateau > day:
            expected = (
                (endpoint - initial)
                * (
                    ref.progress(at * ref.duration / plateau)
                    - ref.progress(day * ref.duration / plateau)
                )
                / (at - day)
            )
        if recent is None and expected is None:
            return None, None
        weight = 0.5 if endpoint and current >= 0.8 * endpoint else 0.8
        velocity = (
            weight * recent + (1 - weight) * expected
            if recent is not None and expected is not None
            else recent
            if recent is not None
            else expected
        )
        raw = current + max(0, velocity) * (at - day)
        rounded = max(current, round(raw * 16) / 16)
        return (
            (min(raw, endpoint), min(rounded, endpoint)) if endpoint else (raw, rounded)
        )

    raw, next_length = predict(target)
    points = curve(day, current, target, next_length, plateau, endpoint, ref)
    if endpoint is not None:
        plateau = next((x for x, value in points if value == endpoint), plateau)
    return dict(
        endpoint=endpoint,
        plateau=plateau,
        next_length=next_length,
        points=points,
        lower_bound=lower,
        upper_bound=upper,
        confidence=confidence,
        diagnostic=diagnostic,
        baseline=baseline,
        allometry=allometry,
        relative=relative,
        raw_next=raw,
        candidate=candidate,
        plus_24=predict(day + 1)[1],
    )
