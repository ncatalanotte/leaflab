import pytest

from leaflab.width import width_projection


def test_width_forecast_requires_three_paired_readings_and_reuses_the_leaf_ratio():
    readings = [
        {"length_in": 3, "width_in": 1.5},
        {"length_in": 4, "width_in": None},
        {"length_in": 5, "width_in": 2},
        {"length_in": 6, "width_in": 3},
    ]
    assert width_projection(readings[:-1], 10) is None
    assert width_projection(readings, None) is None
    projection = width_projection(readings, 10, 7)
    assert projection["pairs"] == 3
    assert projection["final"] == pytest.approx(5)
    assert projection["next"] == pytest.approx(3.5)
    assert width_projection(readings, 4)["final"] == 3
