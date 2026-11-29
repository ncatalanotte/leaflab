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
