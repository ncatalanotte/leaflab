"""Reference-shaped forecast with continuously relaxed duration regularization."""

import numpy as np
from scipy.optimize import least_squares

from .model import curve
from .model import forecast as legacy_forecast

VERSION = "historical_blend_v2"


def duration_information(days, ref):
    """Measure duration sensitivity that cannot be absorbed by an endpoint change."""
    ages = np.asarray(days[1:], dtype=float)
    shape = ref.progress(ages)
    # A finite window avoids step changes as an observation crosses a reference knot.
    duration_shift = 0.1
    derivative = (
        ref.progress(ages / (1 + duration_shift))
        - ref.progress(ages / (1 - duration_shift))
    ) / (2 * duration_shift)
    norm = np.dot(shape, shape)
    independent = (
        derivative - shape * np.dot(shape, derivative) / norm if norm else derivative
    )
    sensitivity = np.linalg.norm(independent) / np.sqrt(max(1, len(ages)))
    # Combine curvature with temporal coverage. Early linear growth gives little information.
    coverage = min(1.0, max(0.0, days[-1] / ref.duration))
    return float(coverage * sensitivity / (sensitivity + 0.06))


def forecast(
    days, lengths, target, initial=None, ref=None, square=False, confirmed=None
):
    if confirmed is not None or not ref or not initial:
        return legacy_forecast(days, lengths, target, initial, ref, square, confirmed)
    day, current = days[-1], lengths[-1]
    baseline = initial * ref.lengths[-1] / ref.lengths[0]
    allometry = initial**2 if square else None
    prior = (baseline + allometry) / 2 if allometry is not None else baseline
    ref_duration = ref.duration
    minimum = max(lengths) + 1e-6
    maximum = max(3 * prior, 1.5 * max(lengths), minimum + 1e-6)
    minimum_t = max(day + 0.25, 0.6 * ref_duration)
    maximum_t = max(1.6 * ref_duration, day + 10)
    duration_anchor = max(minimum_t, ref_duration)
    information = duration_information(days, ref)
    duration_scale = ref_duration * (0.02 + 0.18 * information)
    age = np.asarray(days[1:])
    observed = np.asarray(lengths[1:])
    observation_scale = 0.125 * np.sqrt(max(1, len(age)))

    def prediction(final, duration):
        return initial + (final - initial) * ref.progress(age * ref_duration / duration)

    def residual(final, duration):
        duration_offset = (duration - duration_anchor) / duration_scale
        # Encode a quadratic time penalty inside SciPy's soft-L1 objective.
        duration_residual = duration_offset * np.sqrt(1 + duration_offset**2 / 4)
        return np.r_[
            (prediction(final, duration) - observed) / observation_scale,
            (final - prior) / 2,
            duration_residual,
        ]

    fit_bounds = ([minimum, minimum_t], [maximum, maximum_t])
    start_f = max(prior, minimum)
    fits = []
    for start_duration in sorted({minimum_t, duration_anchor, maximum_t}):
        try:
            candidate = least_squares(
                lambda x: residual(*x),
                [start_f, start_duration],
                bounds=fit_bounds,
                loss="soft_l1",
            )
        except (ValueError, FloatingPointError):
            continue
        if (
            candidate.success
            and np.isfinite(candidate.x).all()
            and np.isfinite(candidate.cost)
        ):
            fits.append(candidate)
    fit = (
        min(fits, key=lambda result: (result.cost, abs(result.x[1] - duration_anchor)))
        if fits
        else None
    )
    fitted, duration = (
        map(float, fit.x) if fit is not None else (start_f, duration_anchor)
    )
    weight = min(1.0, max(0.0, day / 12), (len(days) - 1) / 8)
    blended = (1 - weight) * prior + weight * fitted
    quantum = 0.25 if current < 0.8 * blended else 0.0625
    endpoint = max(max(lengths), round(blended / quantum) * quantum)
    relative = current / np.interp(day, ref.days, ref.lengths) * ref.lengths[-1]
    recent_weight = 0.5 if current >= 0.8 * endpoint else 0.8
    oldest = max(0, len(days) - 4)
    delta = day - days[oldest]
    recent = (current - lengths[oldest]) / delta if delta > 0 else None

    def predict(at):
        if at >= duration:
            return endpoint, endpoint
        expected = (
            (endpoint - initial)
            * (
                ref.progress(at * ref_duration / duration)
                - ref.progress(day * ref_duration / duration)
            )
            / (at - day)
        )
        velocity = (
            expected
            if recent is None
            else recent_weight * recent + (1 - recent_weight) * expected
        )
        raw = min(endpoint, current + max(0, velocity) * (at - day))
        return raw, min(endpoint, max(current, round(raw * 16) / 16))

    raw, next_length = predict(target)
    points = curve(day, current, target, next_length, duration, endpoint, ref)
    plateau = next((x for x, value in points if value == endpoint), duration)
    scenarios = []
    for term in sorted({minimum_t, duration_anchor, duration, maximum_t}):
        try:
            solution = least_squares(
                lambda x: residual(x[0], term),
                [start_f],
                bounds=([minimum], [maximum]),
                loss="soft_l1",
            )
        except (ValueError, FloatingPointError):
            continue
        if solution.success:
            scenarios.append([term, float(solution.x[0]), float(solution.cost)])
    comparisons = [baseline, allometry or baseline, endpoint - 1, endpoint + 1]
    return dict(
        endpoint=endpoint,
        plateau=plateau,
        next_length=next_length,
        points=points,
        lower_bound=max(max(lengths), min(comparisons)),
        upper_bound=max(comparisons),
        confidence="provisional"
        if fit is not None and len(days) >= 6 and information >= 0.15
        else "low",
        diagnostic="Regularized reference fit"
        if fit is not None
        else "Fit unavailable; adjusted prior",
        baseline=baseline,
        allometry=allometry,
        relative=relative,
        raw_next=raw,
        candidate=blended,
        plus_24=predict(day + 1)[1],
        fit=dict(
            fitted=fitted,
            duration=duration,
            unlocked=True,
            baseline=baseline,
            allometry=allometry,
            prior=prior,
            weight=weight,
            blended=blended,
            quantum=quantum,
            bounds=fit_bounds,
            active_mask=fit.active_mask.tolist() if fit is not None else [],
            cost=float(fit.cost) if fit is not None else None,
            status="Fitted" if fit is not None else "Adjusted prior",
            duration_information=information,
            duration_anchor=duration_anchor,
            duration_scale=duration_scale,
            scenarios=scenarios,
            recent_velocity_weight=recent_weight,
            residuals=[
                list(map(float, row))
                for row in zip(age, observed, prediction(fitted, duration))
            ],
        ),
    )
