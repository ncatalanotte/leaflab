from statistics import fmean

from .service import DAY


def aligned_prediction(points, actual_at):
    for left, right in zip(points, points[1:]):
        if left["target"] <= actual_at <= right["target"]:
            span = (right["target"] - left["target"]) / DAY
            if span:
                fraction = ((actual_at - left["target"]) / DAY) / span
                return float(left["length_in"]) + fraction * float(
                    right["length_in"] - left["length_in"]
                )
    return None


def matching_outcome(forecast, observations):
    eligible = [
        row
        for row in observations
        if row["precision"] == "exact"
        and forecast["issued_at"] < row["observed_at"]
        and abs((row["observed_at"] - forecast["target"]) / DAY) <= 0.5
    ]
    return min(
        eligible,
        key=lambda row: abs(row["observed_at"] - forecast["target"]),
        default=None,
    )


def scored_measurements(scores, measurements):
    superseded = {row["supersedes"] for row in scores}
    current = {str(row["id"]) for row in measurements}
    by_target = {}
    for row in scores:
        if (
            row["target"]
            and row["id"] not in superseded
            and str(row["measurement_id"]) in current
        ):
            previous = by_target.get(row["target"])
            if previous is None or row["issued_at"] > previous["issued_at"]:
                by_target[row["target"]] = row
    return sorted(by_target.values(), key=lambda row: row["actual_at"])


def assessment(scores, measurements):
    errors = [
        float(row["actual"] - (row["aligned"] or row["prediction"]))
        for row in scored_measurements(scores, measurements)
    ]
    if not errors:
        return None
    return dict(
        count=len(errors),
        mae=fmean(map(abs, errors)),
        rmse=fmean(error**2 for error in errors) ** 0.5,
        bias=fmean(errors),
    )
