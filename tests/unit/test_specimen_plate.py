import pytest

from leaflab.specimen_plate import blade_rows, plate


def test_blades_use_a_common_scale_and_distinguish_latest_measurements():
    leaves = [
        {
            "id": 1,
            "number": 1,
            "status": "hardened",
            "final_quality": "observed",
            "final": 4,
            "width": 2,
        },
        {
            "id": 2,
            "number": 2,
            "status": "length_stable",
            "final_quality": "observed",
            "final": 8,
            "width": None,
        },
        {
            "id": 3,
            "number": 3,
            "status": "expanding",
            "final_quality": None,
            "final": None,
            "width": None,
        },
        {
            "id": 4,
            "number": 4,
            "status": "hardened",
            "final_quality": "approximate",
            "final": 4,
            "width": None,
        },
    ]
    active = [{"id": 3, "last_length": 6, "damaged": True}]
    assert blade_rows(leaves, active) == [
        (1, 4, 2, "Final"),
        (2, 8, None, "Final"),
        (3, 6, None, "Expanding · remaining blade"),
        (4, 4, None, "Approx. final"),
    ]
    artwork = plate(leaves, active, "Test plant").children[0].children[0]
    blades = [path for path in artwork.children if "data-blade-span" in path.attrs]
    spans = [float(path.attrs["data-blade-span"]) for path in blades]
    assert spans[1] == pytest.approx(spans[0] * 2)
    assert spans[2] == pytest.approx(spans[0] * 1.5)
    assert float(blades[0].attrs["data-width-in"]) == 2
    assert blades[2].attrs["class"] == "plate-latest"
    assert blades[3].attrs["class"] == "plate-approximate"
    assert "EXPANDING" in str(artwork)
    assert "6.00 in rem." in str(artwork)
    axes = [line for line in artwork.children if "data-leaf-axis" in line.attrs]
    assert len({line.attrs["y1"] for line in axes}) == 1
    assert all(line.attrs["x1"] == line.attrs["x2"] for line in axes)
    assert all(float(line.attrs["y2"]) > float(line.attrs["y1"]) for line in axes)
    assert len({line.attrs["x1"] for line in axes}) == 4


def test_forecast_tail_does_not_shrink_the_measured_blades():
    leaf = {
        "id": 1,
        "number": 1,
        "status": "expanding",
        "final_quality": None,
        "final": None,
        "width": None,
    }
    active = [{"id": 1, "last_length": 14, "damaged": True}]
    forecast = {
        "bounds": [14, 21, 23, 26, 31, 36, None],
        "illustrated_end": 49,
        "remaining": True,
    }

    def parts(forecasts):
        drawing = plate([leaf], active, "Test plant", forecasts).children[0].children[0]
        blade = next(
            path for path in drawing.children if "data-blade-span" in path.attrs
        )
        return float(blade.attrs["data-blade-span"]), drawing

    length, _ = parts(None)
    with_forecast, drawing = parts({1: forecast})
    assert with_forecast == length
    assert with_forecast == 156
    assert int(drawing.attrs["height"]) < 360
