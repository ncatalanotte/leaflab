import pytest

from leaflab.specimen_plate import blade_rows, plate, shared_plate_scale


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
        (4, 4, None, "Approx. final"),
        (3, 6, None, "Expanding · remaining blade"),
        (2, 8, None, "Final"),
        (1, 4, 2, "Final"),
    ]
    artwork = plate(leaves, active, "Test plant").children[0].children[0]
    blades = [path for path in artwork.children if "data-blade-span" in path.attrs]
    spans = [float(path.attrs["data-blade-span"]) for path in blades]
    assert spans == pytest.approx([78, 117, 156, 78])
    assert float(blades[3].attrs["data-width-in"]) == 2
    assert blades[1].attrs["class"] == "plate-latest"
    assert blades[0].attrs["class"] == "plate-approximate"
    assert "EXPANDING" in str(artwork)
    assert "6.00 in rem." in str(artwork)
    axes = [line for line in artwork.children if "data-leaf-axis" in line.attrs]
    assert len({line.attrs["y1"] for line in axes}) == 1
    assert all(line.attrs["x1"] == line.attrs["x2"] for line in axes)
    assert all(float(line.attrs["y2"]) > float(line.attrs["y1"]) for line in axes)
    assert [line.attrs["data-leaf-axis"] for line in axes] == ["4", "3", "2", "1"]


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


@pytest.mark.parametrize("include_measured", [True, False])
def test_unmeasured_cut_off_leaf_reserves_its_place_without_a_blade(include_measured):
    first = dict(
        id=1, number=1, status="hardened", final_quality="observed", final=4, width=2
    )
    third = dict(first, id=3, number=3, final=8)
    second = dict(
        first, id=2, number=2, final=None, width=None, final_quality=None, cut_off=True
    )
    leaves = [third, second, first] if include_measured else [second]
    artwork = plate(leaves, [], "Test plant").children[0].children[0]
    (placeholder,) = [
        tag
        for tag in artwork.children
        if tag.attrs.get("data-cut-off-placeholder") == "2"
    ]
    assert placeholder.attrs["class"] == "plate-cut-off-row"
    assert "Leaf 2, cut off, no length recorded" in artwork.attrs["aria-label"]
    blades = [tag for tag in artwork.children if "data-blade-span" in tag.attrs]
    axes = [tag for tag in artwork.children if "data-leaf-axis" in tag.attrs]
    if include_measured:
        assert [float(blade.attrs["data-blade-span"]) for blade in blades] == [156, 78]
        assert [axis.attrs["data-leaf-axis"] for axis in axes] == ["3", "1"]
        assert (
            float(axes[0].attrs["x1"])
            < float(placeholder.attrs["x"])
            < float(axes[1].attrs["x1"])
        )
    else:
        assert not blades and not axes
        assert not any(
            tag.attrs.get("class") == "plate-ruler" for tag in artwork.children
        )


def test_newest_cut_off_leaf_leads_even_without_a_length():
    measured = dict(
        id=1, number=1, status="hardened", final_quality="observed", final=4, width=2
    )
    removed = dict(measured, id=2, number=2, final=None, width=None, cut_off=True)
    artwork = plate([measured, removed], [], "Test plant").children[0].children[0]
    axis = next(tag for tag in artwork.children if "data-leaf-axis" in tag.attrs)
    marker = next(
        tag for tag in artwork.children if "data-cut-off-placeholder" in tag.attrs
    )
    assert float(marker.attrs["x"]) < float(axis.attrs["x1"])


def test_species_plates_share_lengths_rulers_and_attachment_baseline():
    large = dict(
        id=1, number=1, status="hardened", final_quality="observed", final=12, width=6
    )
    small = dict(large, id=2, final=6, width=3, blade_shape="clarinervium")
    args = [([large], [], "standard"), ([small], [], "standard")]
    scale = shared_plate_scale(args)
    drawings = [
        plate(leaves, observations, "Specimen", blade_shape=shape, species_scale=scale)
        .children[0]
        .children[0]
        for leaves, observations, shape in args
    ]
    blades = [
        next(node for node in svg.children if "data-blade-span" in node.attrs)
        for svg in drawings
    ]
    axes = [
        next(node for node in svg.children if "data-leaf-axis" in node.attrs)
        for svg in drawings
    ]
    rulers = [
        next(node for node in svg.children if node.attrs.get("class") == "plate-ruler")
        for svg in drawings
    ]
    assert [float(blade.attrs["data-blade-span"]) for blade in blades] == [156, 78]
    assert axes[0].attrs["y1"] == axes[1].attrs["y1"]
    assert rulers[0].attrs["d"] == rulers[1].attrs["d"]
