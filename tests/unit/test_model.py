from datetime import UTC, datetime, timedelta

import pytest

from leaflab.domain import DomainError, inches, local_time
from leaflab.model import Reference, forecast, metrics
from leaflab.scoring import aligned_prediction, matching_outcome
from leaflab.service import export_csv


@pytest.mark.parametrize(
    "value,unit,expected",
    [
        ("6 1/4", "in", 6.25),
        ("2.54", "cm", 1),
        ("200", "in", 200),
        ("0.000001", "in", 0.000001),
    ],
)
def test_inch_conversion(value, unit, expected):
    assert float(inches(value, unit)) == expected


@pytest.mark.parametrize("value", ["NaN", "Infinity", "0", "-3", "1/0", "a", "1000000"])
def test_invalid_length(value):
    with pytest.raises(DomainError):
        inches(value)


def test_dst():
    zone = "America/Denver"
    with pytest.raises(DomainError, match="does not exist"):
        local_time("2024-03-10T02:30", zone)
    with pytest.raises(DomainError, match="earlier or later"):
        local_time("2024-11-03T01:30", zone)
    assert local_time("2024-11-03T01:30", zone, 1) - local_time(
        "2024-11-03T01:30", zone, 0
    ) == timedelta(hours=1)


@pytest.mark.parametrize("target", [4.25, 14, 25, 40])
@pytest.mark.parametrize("square", [False, True])
def test_forecast_conserves_growth(target, square):
    ref = Reference((0, 8, 15, 24), (3, 5.5, 8, 12))
    model = forecast([0, 1, 2.5, 3.5], [3.125, 3.5, 4, 5], target, 3.125, ref, square)
    points = model["points"]
    assert points[0] == (3.5, 5)
    assert dict(points)[target] == pytest.approx(model["next_length"])
    assert points[-1][0] >= max(35, model["plateau"] + 10)
    assert points[-1][1] == pytest.approx(model["endpoint"])
    assert all(0 < a <= b for (_, a), (_, b) in zip(points, points[1:]))
    integrated = sum(
        ((b - a) / (right - left)) * (right - left)
        for (left, a), (right, b) in zip(points, points[1:])
    )
    assert integrated == pytest.approx(model["endpoint"] - 5)
    assert model["baseline"] == 12.5


def test_reference_absent_and_negative_rate():
    model = forecast([0, 1], [4.5, 4], 2)
    assert model["endpoint"] is None
    assert model["next_length"] == 4
    assert metrics([0, 1], [4.5, 4])[-1]["rate"] == -0.5
    assert metrics([0, 0], [4.5, 4])[-1]["rate"] is None


def test_reference_prior_exceeded():
    model = forecast([0, 2], [1.25, 5], 3, 1.25, Reference((0, 5, 10), (1, 1.5, 2)))
    assert model["endpoint"] >= 5
    assert model["baseline"] == 2.5


def test_fit_failure_uses_adjusted_prior(monkeypatch):
    def fail(*_args, **_kwargs):
        raise ValueError

    monkeypatch.setattr("leaflab.model.least_squares", fail)
    model = forecast([0, 2], [2.25, 3], 4, 2.25, Reference((0, 5, 10), (1, 1.5, 2)))
    assert "adjusted prior" in model["diagnostic"]


def test_scoring_alignment_and_cutoff():
    start = datetime(2024, 3, 1, tzinfo=UTC)
    target = start + timedelta(days=1)
    before = {"precision": "exact", "observed_at": start - timedelta(hours=1)}
    actual = {"precision": "exact", "observed_at": target - timedelta(hours=6)}
    record = {"issued_at": start, "target": target}
    assert matching_outcome(record, [before, actual]) == actual
    assert (
        aligned_prediction(
            [{"target": start, "length_in": 4}, {"target": target, "length_in": 5}],
            actual["observed_at"],
        )
        == 4.75
    )


def test_csv_formula_escape():
    assert "'=SUM" in export_csv([{"value": "=SUM(1+1)"}])


def test_production_rejects_fake_auth(monkeypatch):
    from leaflab.config import Config

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LEAFLAB_TEST_AUTH", "1")
    with pytest.raises(RuntimeError, match="APP_ENV=test"):
        Config.load()


def test_provider_identity_is_verified_before_owner_context(monkeypatch):
    from uuid import uuid4

    import httpx

    from leaflab.auth import AuthError, Identity
    from leaflab.config import Config

    allowed = uuid4()
    identity = Identity(
        Config(
            "",
            "https://auth.invalid",
            "demo-key",
            frozenset({allowed}),
            "America/Denver",
            False,
        )
    )
    requests = []

    def response(method, path, **options):
        requests.append((method, path, options))
        if method == "POST":
            return httpx.Response(
                200,
                json={"access_token": "opaque", "refresh_token": "opaque"},
                request=httpx.Request("POST", "https://auth.invalid"),
            )
        return httpx.Response(
            200,
            json={"id": str(allowed), "email_confirmed_at": "2024-01-01T00:00:00Z"},
            request=httpx.Request("GET", "https://auth.invalid"),
        )

    monkeypatch.setattr(identity, "_request", response)
    with pytest.raises(AuthError):
        identity.owner()
    assert identity.login("owner@example.test", "test-only", "127.0.0.1").id == allowed
    assert [entry[:2] for entry in requests] == [
        ("POST", "token?grant_type=password"),
        ("GET", "user"),
    ]
    identity.logout()
    with pytest.raises(AuthError):
        identity.owner()


def test_growth_window_excludes_distant_targets():
    from leaflab.presentation import view_range

    data = {"current": {"plateau": 20}}
    points = [{"day": 0}, {"day": 4}]
    assert view_range(data, points, "full") is None
    assert view_range(data, points, "growth") == [-0.7000000000000001, 20.7]
    assert view_range(data, points, "observed") == [-0.4, 4.4]


def test_reference_residuals_only_compare_overlapping_observations():
    from datetime import UTC, datetime, timedelta

    from leaflab.presentation import residual_values

    start = datetime(2026, 1, 1, tzinfo=UTC)
    data = {
        "leaf": {"emergence": start},
        "actual": [
            {"observed_at": start, "length_in": 2},
            {"observed_at": start + timedelta(days=1), "length_in": 4},
            {"observed_at": start + timedelta(days=3), "length_in": 8},
        ],
        "reference": None,
        "points": [
            {"kind": "baseline_constant", "day": 0, "length_in": 2},
            {"kind": "baseline_constant", "day": 2, "length_in": 5},
        ],
    }
    assert residual_values(data, "baseline")["Frozen multiplier"] == [
        (0.0, 2.0, 2.0),
        (1.0, 4.0, 3.5),
    ]
