from datetime import UTC, datetime, timedelta

import pytest

from leaflab.domain import DomainError
from leaflab.insights import conditions
from leaflab.presentation import comparison_plot


def test_conditions_validate_bounds_and_preserve_zero():
    assert conditions(" Bark ", "", "0", "", "12") == {
        "medium": "Bark",
        "humidity_pct": 0,
        "light_hours": 12,
    }
    with pytest.raises(DomainError, match="Relative humidity"):
        conditions("", "", "101", "", "")
    with pytest.raises(DomainError, match="Temperature"):
        conditions("", "nan", "", "", "")


def test_comparison_aligns_emergence_and_uses_interval_rates():
    start = datetime(2026, 10, 1, tzinfo=UTC)
    measurements = [
        {
            "observed_at": start + timedelta(days=day),
            "length_in": length,
            "precision": "exact",
        }
        for day, length in [(0, 2), (2, 4), (3, 5)]
    ]
    series = [("Leaf 1", {"emergence": start}, measurements)]
    assert list(comparison_plot(series).data[0].x) == [0, 2, 3]
    assert list(comparison_plot(series, True).data[0].y) == [1, 2, 2.5]
    assert list(comparison_plot(series, velocity=True).data[0].y) == [1, 1]
    assert not comparison_plot(
        [("Leaf 2", {"emergence": None}, measurements)], True
    ).data


def test_dashboard_velocity_omits_coincident_forecast_points():
    from datetime import UTC, datetime
    from math import nextafter

    from leaflab.presentation import plot

    observed_at = datetime(2026, 1, 1, tzinfo=UTC)
    points = [(0, 2), (1, 3), (1, 3), (nextafter(1, 2), 3), (2, 4)]
    data = {
        "leaf": {"emergence": observed_at, "hardened_at": None},
        "actual": [
            {
                "observed_at": observed_at,
                "length_in": 2,
                "quality": "observed",
                "precision": "exact",
            }
        ],
        "reference": None,
        "current": None,
        "points": [
            {"day": day, "length_in": length, "kind": "official"}
            for day, length in points
        ],
    }
    modeled = plot(data, "UTC", velocity=True).data[0]
    assert list(modeled.x) == [0.5, 1.5]
    assert list(modeled.y) == pytest.approx([1, 1])
    assert all(width > 0 for width in modeled.width)
    scenario = plot(data, "UTC", alternate=points, velocity=True).data[0]
    assert scenario.name == "Scenario velocity"
    assert len(scenario.text) == len(scenario.y) == 2
