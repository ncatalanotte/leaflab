from datetime import UTC, datetime, timedelta
from hashlib import sha256

import pytest

from leaflab.diagnostics import REPLAY_VERSION, replay_fit, revision_reasons
from leaflab.model import Reference, forecast
from leaflab.service import open_model


def synthetic_archive(day):
    ref = Reference((0, 9, 17, 25), (4, 6, 12, 16))
    days = [0, 1, 2, 3, 4.5, day]
    lengths = [4, 5, 6, 7, 8.5, 11]
    result = forecast(days, lengths, 9, 4, ref, square=True)
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return {
        "version": "historical_blend_v1",
        "code_version": REPLAY_VERSION,
        "snapshot": {
            "origin": start.isoformat(),
            "target": (start + timedelta(days=9)).isoformat(),
            "reference_days": ref.days,
            "reference_lengths": ref.lengths,
            "square": True,
            "status": "expanding",
            "actual": [
                {
                    "id": str(i),
                    "observed_at": (start + timedelta(days=t)).isoformat(),
                    "length_in": y,
                }
                for i, (t, y) in enumerate(zip(days, lengths, strict=True))
            ],
        },
        "diagnostics": result,
    }


def test_day_seven_can_discontinuously_revise_endpoint_with_same_sample_count():
    assert sha256(open_model()).hexdigest().startswith(REPLAY_VERSION)
    early, later = synthetic_archive(6.99999), synthetic_archive(7.00001)
    first, second = replay_fit(early), replay_fit(later)
    assert first["unlocked"] is False
    assert second["unlocked"] is True
    assert first["duration"] == 25
    assert 15 <= second["duration"] < 20
    assert early["diagnostics"]["endpoint"] - later["diagnostics"]["endpoint"] >= 2
    assert second["blended"] == pytest.approx(later["diagnostics"]["candidate"])
    assert second["scenarios"][0][0] == 15
    assert len(second["residuals"]) == 5
    assert any(
        "switched on" in reason
        for reason in revision_reasons(later, early, second, first)
    )


def test_replay_declines_unknown_or_mismatched_archives():
    record = synthetic_archive(7.1)
    assert replay_fit({**record, "code_version": "unknown"}) is None
    record["diagnostics"]["candidate"] += 1
    assert replay_fit(record) is None


def test_v2_duration_is_continuous_across_day_seven():
    from leaflab.model_v2 import forecast as regularized_forecast

    reference = Reference((0, 6, 12, 18, 25), (4, 7, 12, 15, 16))
    lengths = [4, 5, 6, 7, 8.5, 11]
    early, later = [
        regularized_forecast(
            [0, 1, 2, 3, 4.5, day], lengths, 9, 4, reference, square=True
        )
        for day in (6.99999, 7.00001)
    ]
    assert abs(early["fit"]["duration"] - later["fit"]["duration"]) < 0.001
    assert abs(early["candidate"] - later["candidate"]) < 0.001
    assert early["endpoint"] == later["endpoint"]
    assert later["fit"]["duration_scale"] > 0
    assert later["fit"]["active_mask"] == [0, 0]
    assert len(later["fit"]["scenarios"]) >= 3


def test_v2_can_revise_endpoint_down_when_growth_slows():
    from leaflab.model_v2 import forecast as regularized_forecast

    reference = Reference((0, 6, 12, 18, 25), (4, 7, 12, 15, 16))
    days = [0, 2, 4, 6, 8, 10, 12, 14, 16]
    lengths = [4, 5, 6.5, 8, 10, 12, 12.1, 12.2, 12.3]
    initial = regularized_forecast(days[:6], lengths[:6], 11, 4, reference)
    updated = regularized_forecast(days, lengths, 17, 4, reference)
    assert max(lengths) <= updated["endpoint"] < initial["endpoint"]
    assert (
        updated["fit"]["duration_information"] > initial["fit"]["duration_information"]
    )
    assert updated["fit"]["duration_scale"] > initial["fit"]["duration_scale"]
