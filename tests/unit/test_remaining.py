from datetime import UTC, datetime, timedelta

import pytest

from leaflab.remaining import remaining_forecast

START = datetime(2026, 1, 1, tzinfo=UTC)


def reading(day, length, damaged=False):
    return {
        "observed_at": START + timedelta(days=day),
        "length_in": length,
        "blade_state": "tip broken" if damaged else None,
    }


def curve():
    return [
        {"target": START + timedelta(days=day), "length_in": length}
        for day, length in [(0, 14), (1, 15), (2, 16), (5, 17)]
    ]


def test_remaining_forecast_starts_at_damage_length_and_responds_to_new_readings():
    broken = reading(0.5, 13.5, damaged=True)
    initial = remaining_forecast([broken], curve())
    assert initial["start_length"] == 13.5
    assert initial["endpoint"] == 16
    slow = remaining_forecast([broken, reading(2, 14)], curve())
    fast = remaining_forecast([broken, reading(2, 16)], curve())
    assert 14 <= slow["endpoint"] < initial["endpoint"] < fast["endpoint"]
    assert fast["followups"] == 1


def test_repeat_break_restarts_and_confirmed_length_works_without_reference():
    damage = [reading(0.5, 13.5, damaged=True), reading(2, 12.75, damaged=True)]
    model = remaining_forecast(damage, curve())
    assert model["start_length"] == 12.75
    assert model["followups"] == 0
    assert model["endpoint"] == pytest.approx(13.75)
    assert remaining_forecast(damage, [])["endpoint"] is None
    assert remaining_forecast(damage, [], confirmed=13)["endpoint"] == 13
