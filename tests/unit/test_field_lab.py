from datetime import UTC, datetime, timedelta
from io import BytesIO

from PIL import Image

from leaflab.field import forecast_evidence, outline
from leaflab.field_cards import share_card


def test_personal_forecast_preserves_historical_sample_count():
    start = datetime(2025, 1, 1, tzinfo=UTC)
    history = [
        {
            "final": value,
            "emergence": start,
            "hardened_at": start + timedelta(days=value),
        }
        for value in (8, 10, 12)
    ]
    result = forecast_evidence(history, [{"id": "reading", "length_in": 10}])
    assert result["length"] == [10, 10, 11]
    assert result["hardening"] == [9, 10, 11]
    assert result["length_samples"] == 3
    assert forecast_evidence(history[:2], [])["length"] is None


def test_calibrated_outline_respects_photo_aspect():
    result = outline(
        {
            "aspect": 2,
            "trace": [[0.1, 0.1], [0.6, 0.1], [0.6, 0.3], [0.4, 0.35], [0.1, 0.3]],
            "marks": [
                [0.1, 0.1],
                [0.6, 0.1],
                [0.3, 0.3],
                [0.3, 0.1],
                [0.1, 0.15],
                [0.6, 0.15],
            ],
        },
        10,
    )
    assert result["length_cm"] == 8
    assert result["lobe_span_cm"] == 10


def test_share_card_embeds_photo_without_metadata():
    sample = BytesIO()
    Image.new("RGB", (80, 120), "green").save(sample, format="JPEG")
    content = share_card(
        "Three leaves", [("Leaf 2", "4.00 in", sample.getvalue())], "Scientific name"
    )
    with Image.open(BytesIO(content)) as result:
        assert result.size == (1080, 560)
        assert "exif" not in result.info
