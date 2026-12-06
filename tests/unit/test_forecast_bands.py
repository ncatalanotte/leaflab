from datetime import UTC, datetime, timedelta

import pytest

from leaflab.forecast_bands import MASS, forecast_bands
from leaflab.specimen_plate import band_graph


def test_probability_bands_order_and_use_remaining_blade_for_damaged_leaf():
    start = datetime(2026, 1, 1, tzinfo=UTC)
    data = {
        "actual": [{"length_in": 15, "observed_at": start}],
        "damaged_measurements": [
            {
                "length_in": 13.5,
                "observed_at": start + timedelta(days=1),
                "blade_state": "tip broken",
            },
            {
                "length_in": 14,
                "observed_at": start + timedelta(days=2),
                "blade_state": None,
            },
        ],
        "current": {"endpoint": 30},
        "remaining_forecast": {"endpoint": 20},
    }
    result = forecast_bands(data)
    assert result["remaining"]
    assert result["cuts"][2] == pytest.approx(20)
    assert result["bounds"][0] == 14
    assert sorted(result["cuts"]) == result["cuts"]
    assert result["illustrated_end"] > result["cuts"][-1]
    assert result["bounds"][-1] is None
    assert sum(MASS) == 100
    elements, labels = band_graph(result, 62, 3, 12)
    assert len(labels) == 6
    assert (
        len([element for element in elements if "data-probability" in element.attrs])
        == 6
    )

    data["remaining_forecast"]["endpoint"] = 22
    assert forecast_bands(data)["cuts"][2] == pytest.approx(22)
    data["remaining_forecast"]["endpoint"] = 14
    assert forecast_bands(data) is None
