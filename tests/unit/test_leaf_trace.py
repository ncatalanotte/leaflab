import base64

import numpy as np
import pytest

from leaflab.domain import DomainError
from leaflab.leaf_trace import (
    PAINT_LAYERS,
    copy_outline,
    latest_outline_source,
    reviewed_trace,
)
from leaflab.specimen_plate import plate, speckle_pattern


def test_reviewed_trace_preserves_holes_and_scales_as_a_leaf_override():
    mask = np.zeros((80, 60), dtype=np.uint8)
    mask[8:72, 10:50] = 1
    mask[28:44, 22:38] = 0
    trace = reviewed_trace(
        dict(
            width=60,
            height=80,
            mask=base64.b64encode(mask.tobytes()).decode(),
            attachment=[30, 8],
            tip=[30, 72],
        )
    )
    assert trace["path"].count(" Z") == 2
    assert trace["width_ratio"] == pytest.approx(40 / 64)
    leaf = dict(
        id=1,
        number=1,
        status="hardened",
        final=8,
        width=3,
        final_quality="observed",
        blade_shape="photo",
        blade_trace=trace,
    )
    result = str(plate([leaf], [], "Demo", blade_shape="veitchii"))
    assert 'data-blade-shape="photo"' in result
    assert 'fill-rule="evenodd"' in result
    assert "scale(58.5 156.0)" in result


@pytest.mark.parametrize("payload", [None, {"width": 9999, "height": 80, "mask": "A"}])
def test_trace_requires_valid_reviewed_geometry(payload):
    with pytest.raises(DomainError, match="Review the trace"):
        reviewed_trace(payload)


def test_photo_outline_is_visible_before_the_first_measurement():
    trace = {
        "path": "M 0 0 L 1 0 L .5 1 Z",
        "width_ratio": 0.5,
        "attachment_x": 0.5,
        "tip_x": 0.5,
        "lobe_height": 0,
    }
    leaf = dict(
        id=1,
        number=1,
        status="expanding",
        final=None,
        width=None,
        final_quality=None,
        blade_shape="photo",
        blade_trace=trace,
    )
    result = str(plate([leaf], [], "Demo", interactive=True))
    assert 'data-blade-shape="photo"' in result
    assert "Unscaled" in result
    assert "no length recorded" in result
    assert "data-blade-span" not in result
    assert "plate-ruler" not in result
    assert "illustrated_leaf" in result


def test_variegation_layers_are_clipped_and_scale_with_the_traced_blade():
    mask = np.zeros((80, 60), dtype=np.uint8)
    mask[8:72, 10:50] = 1
    mask[28:44, 22:38] = 0
    paint = np.ones_like(mask)
    paint[:, 30:] = 2
    payload = dict(
        width=60,
        height=80,
        mask=base64.b64encode(mask.tobytes()).decode(),
        variegation=base64.b64encode(paint.tobytes()).decode(),
        attachment=[30, 8],
        tip=[30, 72],
    )
    assert "variegation" not in reviewed_trace(payload)
    trace = reviewed_trace(payload, variegation_color="#f4efd7")
    assert trace["variegation"]["solid"].startswith("M 0.0000 0.0000")
    leaf = dict(
        id=1,
        number=1,
        status="hardened",
        final=8,
        width=3,
        final_quality="observed",
        blade_shape="photo",
        blade_trace=trace,
    )
    result = str(plate([leaf], [], "Demo"))
    assert 'data-variegation="solid"' in result
    assert 'data-variegation="speckled"' in result
    assert "<clipPath" in result
    assert result.count("scale(58.5 156.0)") == 2
    with pytest.raises(DomainError):
        reviewed_trace(dict(payload, variegation="oops"), variegation_color="#f4efd7")


def test_copy_keeps_geometry_and_new_original_replaces_template():
    original = dict(
        id="leaf-1",
        number=1,
        blade_shape="photo",
        blade_trace={
            "path": "M 0 0 L 1 0 L .5 1 Z",
            "variegation": {"color": "#bde5b5"},
        },
    )
    copied = dict(
        id="leaf-2", number=2, blade_shape="photo", blade_trace=copy_outline(original)
    )
    assert copied["blade_trace"] == {
        "path": original["blade_trace"]["path"],
        "template_leaf_id": "leaf-1",
    }
    assert latest_outline_source([copied, original]) == original
    newer = dict(original, id="leaf-3", number=3)
    assert latest_outline_source([original, newer, copied]) == newer


@pytest.mark.parametrize("layer", [3, 4, 5, 6, 7])
def test_speckle_density_is_saved_and_rendered_as_coverage(layer):
    mask = np.ones((30, 30), dtype=np.uint8)
    painted = np.full_like(mask, layer)
    trace = reviewed_trace(
        dict(
            width=30,
            height=30,
            mask=base64.b64encode(mask).decode(),
            variegation=base64.b64encode(painted).decode(),
            attachment=[15, 1],
            tip=[15, 29],
        ),
        variegation_color="#f4efd7",
    )
    style = PAINT_LAYERS[layer]
    assert style in trace["variegation"]
    density = int(style.split("_")[1])
    pattern = speckle_pattern("test", style, "#f4efd7")
    assert pattern.children[0].attrs["d"].count("M") == density / 5
