"""A measured-scale comparison of blades with a shared base-to-tip axis."""

from uuid import uuid4

from shiny import ui

from .blade_profiles import BLADE_PROFILES, BladeProfile
from .forecast_bands import MASS
from .leaf_trace import PAINT_LAYERS, effective_outline


def speckle_pattern(key, style, color):
    if style == "speckled":
        return ui.Tag(
            "pattern",
            {
                "id": key,
                "patternUnits": "userSpaceOnUse",
                "width": 0.13,
                "height": 0.09,
            },
            *(
                ui.Tag("ellipse", {"cx": x, "cy": y, "rx": rx, "ry": ry, "fill": color})
                for x, y, rx, ry in (
                    (0.022, 0.020, 0.012, 0.007),
                    (0.091, 0.021, 0.021, 0.006),
                    (0.060, 0.050, 0.012, 0.008),
                    (0.112, 0.073, 0.014, 0.008),
                    (0.023, 0.075, 0.019, 0.006),
                )
            ),
        )
    density = int(style.partition("_")[2])
    cell_width, cell_height = 0.019, 0.012
    # Each of the 20 cells covers five percent of the repeating tile.
    cells = [(i % 4, i // 4) for i in range(20) if (i * 7 + 3) % 20 < density / 5]
    return ui.Tag(
        "pattern",
        {
            "id": key,
            "patternUnits": "userSpaceOnUse",
            "width": 4 * cell_width,
            "height": 5 * cell_height,
            "data-speckle-density": density,
        },
        ui.Tag(
            "path",
            {
                "fill": color,
                "d": " ".join(
                    f"M{x * cell_width:.3f} {y * cell_height:.3f} h{cell_width} v{cell_height} h{-cell_width}Z"
                    for x, y in cells
                ),
            },
        ),
    )


def _painted_variegation(profile, transform, number):
    layer = profile.variegation
    if not layer:
        return None
    key = f"variegation-{uuid4().hex}"
    color = layer["color"]
    styles = [style for style in PAINT_LAYERS.values() if style in layer]
    return ui.Tag(
        "g",
        {"transform": transform, "pointer-events": "none", "aria-hidden": "true"},
        ui.Tag(
            "defs",
            {},
            ui.Tag(
                "clipPath",
                {"id": f"{key}-blade"},
                ui.Tag("path", {"d": profile.path, "clip-rule": "evenodd"}),
            ),
            *(
                speckle_pattern(f"{key}-{style}", style, color)
                for style in styles
                if style != "solid"
            ),
        ),
        ui.Tag(
            "g",
            {"clip-path": f"url(#{key}-blade)"},
            *(
                ui.Tag(
                    "path",
                    {
                        "d": layer[style],
                        "fill": color if style == "solid" else f"url(#{key}-{style})",
                        "fill-rule": "evenodd",
                        "data-variegation": style,
                        "data-leaf-number": number,
                    },
                )
                for style in styles
            ),
        ),
    )


def blade_rows(leaves, active):
    readings = {row["id"]: row for row in active}
    result = []
    for leaf in sorted(leaves, key=lambda row: row["number"], reverse=True):
        if (
            leaf["status"] in {"length_stable", "hardened"}
            and leaf["final_quality"] in {"observed", "approximate"}
            and leaf["final"]
        ):
            result.append(
                (
                    leaf["number"],
                    float(leaf["final"]),
                    float(leaf["width"]) if leaf["width"] else None,
                    "Final" if leaf["final_quality"] == "observed" else "Approx. final",
                )
            )
        elif (reading := readings.get(leaf["id"])) and reading["last_length"]:
            phase = "Last measured" if leaf.get("cut_off") else "Expanding"
            result.append(
                (
                    leaf["number"],
                    float(reading["last_length"]),
                    float(reading["last_width"]) if reading.get("last_width") else None,
                    f"{phase} · remaining blade" if reading.get("damaged") else phase,
                )
            )
        elif leaf.get("cut_off"):
            result.append((leaf["number"], None, None, "Cut off"))
        elif effective_outline(leaf)[1]:
            result.append((leaf["number"], None, None, "Photo outline"))
    return result


def band_graph(bands, x, width, y):
    """Draw forecast segments on their own horizontal scale."""
    bounds = bands["bounds"]
    ends = [*bounds[:-1], bands["illustrated_end"]]
    first = ends[0]
    scale = width / (ends[-1] - first)
    parts = [
        ui.Tag(
            "rect",
            {
                "x": x + (left - first) * scale,
                "y": y,
                "width": (right - left) * scale,
                "height": 9,
                "class": f"plate-band plate-band-{index}",
                "data-probability": MASS[index],
            },
        )
        for index, (left, right) in enumerate(zip(ends, ends[1:]))
    ]
    labels = [
        f"{probability}% · {lo:.2f}–{hi:.2f}"
        if hi is not None
        else f"{probability}% · ≥ {lo:.2f}"
        for lo, hi, probability in zip(bounds, bounds[1:], MASS, strict=False)
    ]
    return parts, labels


BLADE_HEIGHT = 156
PREVIEW_HEIGHT = 84


def blade_profile(leaf, default_shape):
    shape, trace = effective_outline(leaf)
    return (
        BladeProfile(**trace) if trace else BLADE_PROFILES.get(shape or default_shape)
    )


def shared_plate_scale(specimens):
    """Return a length reference and lobe clearance for a species group."""
    specimens = [
        (blade_rows(leaves, readings), {leaf["number"]: leaf for leaf in leaves}, shape)
        for leaves, readings, shape in specimens
    ]
    longest = max(
        (length for rows, _, _ in specimens for _, length, _, _ in rows if length),
        default=None,
    )
    clearance = 0
    for rows, leaves, shape in specimens:
        for number, length, _, status in rows:
            profile = blade_profile(leaves[number], shape)
            if profile:
                span = (
                    length * BLADE_HEIGHT / longest
                    if length
                    else PREVIEW_HEIGHT
                    if status == "Photo outline"
                    else 0
                )
                clearance = max(clearance, profile.lobe_height * span)
    return longest, clearance


def plate(
    leaves,
    active,
    name,
    forecasts=None,
    width_forecasts=None,
    *,
    blade_shape="standard",
    interactive=False,
    species_scale=None,
):
    rows = blade_rows(leaves, active)
    if not rows:
        return ui.p("Record a leaf length to see its blade here.", class_="plate-note")

    forecasts = forecasts or {}
    cut_off_leaves = {leaf["number"] for leaf in leaves if leaf.get("cut_off")}
    leaf_ids = {leaf["number"]: leaf["id"] for leaf in leaves} if interactive else {}
    longest = max(
        (length for _, length, _, _ in rows if length is not None), default=None
    )
    reference = species_scale[0] if species_scale else longest
    shapes = {
        leaf["number"]: effective_outline(leaf)[0] or blade_shape for leaf in leaves
    }
    profiles = {leaf["number"]: blade_profile(leaf, blade_shape) for leaf in leaves}
    placeholder_height = PREVIEW_HEIGHT
    blade_height = BLADE_HEIGHT if reference else placeholder_height
    scale = blade_height / reference if reference else None
    spans = {
        n: length * scale
        if length is not None
        else placeholder_height
        if status == "Photo outline"
        else None
        for n, length, _, status in rows
    }
    clearance = max(
        (
            profiles[n].lobe_height * span
            for n, span in spans.items()
            if span and profiles[n]
        ),
        default=0,
    )
    base = 53 + (species_scale[1] if species_scale else clearance)
    x = 27
    graphic = []
    legends = []
    targets = []
    for number, length, width, status in rows:
        profile = profiles[number]
        span = spans[number]
        breadth = (
            width * scale
            if width
            else (span or 0) * profile.width_ratio
            if profile
            else min(32, (span or 0) * 0.28)
        )
        expanding = status.startswith("Expanding")
        cut_off = number in cut_off_leaves
        lane = max(87 if expanding else 76, breadth + 16)
        middle = x + lane / 2
        tip = base + span if span is not None else base + placeholder_height
        extent = tip + (profile.tip_overhang * span if profile and span else 0)
        if expanding or cut_off:
            graphic.append(
                ui.Tag(
                    "rect",
                    {
                        "x": x + 2,
                        "y": base if span is None else 4,
                        "width": lane - 4,
                        "height": placeholder_height if span is None else extent + 7,
                        "rx": 5,
                        "data-cut-off-placeholder": number if span is None else None,
                        "class": "plate-cut-off-row"
                        if cut_off
                        else "plate-growing-row",
                    },
                )
            )
        graphic.extend(
            [
                ui.Tag(
                    "text",
                    {
                        "x": middle,
                        "y": 16,
                        "text-anchor": "middle",
                        "class": "plate-index",
                    },
                    f"Leaf {number}",
                ),
                ui.Tag(
                    "text",
                    {
                        "x": middle,
                        "y": 30,
                        "text-anchor": "middle",
                        "class": "plate-measurement plate-growing-label"
                        if expanding
                        else "plate-measurement plate-cut-off-label"
                        if cut_off
                        else "plate-measurement",
                    },
                    "CUT OFF" if cut_off else "EXPANDING" if expanding else status,
                ),
            ]
        )
        if interactive:
            targets.append(
                ui.Tag(
                    "rect",
                    {
                        "x": x + 2,
                        "y": 4,
                        "width": lane - 4,
                        "height": extent + 7,
                        "rx": 5,
                        "class": "plate-leaf-target",
                        "role": "button",
                        "tabindex": 0,
                        "aria-label": f"Open Leaf {number}, {status.lower()}",
                        "data-journal-route": "illustrated_leaf",
                        "data-journal-value": str(leaf_ids[number]),
                    },
                )
            )
        x += lane
        if span is None:
            continue

        half = breadth / 2
        lobe = base + (tip - base) * 0.43
        shape = (
            f"M {middle} {base} Q {middle - half} {base} {middle - half} {lobe} "
            f"Q {middle - half} {lobe + (tip - lobe) * 0.51} {middle} {tip} "
            f"Q {middle + half} {lobe + (tip - lobe) * 0.51} {middle + half} {lobe} "
            f"Q {middle + half} {base} {middle} {base} Z"
        )
        left = middle - half
        transform = (
            f"translate({left} {base}) scale({breadth} {span})" if profile else None
        )
        graphic.extend(
            [
                ui.Tag(
                    "text",
                    {
                        "x": middle,
                        "y": 43,
                        "text-anchor": "middle",
                        "class": "plate-measurement",
                    },
                    "Unscaled"
                    if length is None
                    else f"{length:.2f} in"
                    + (" rem." if status.endswith("remaining blade") else ""),
                ),
                ui.Tag(
                    "path",
                    {
                        "d": profile.path if profile else shape,
                        "transform": transform,
                        "vector-effect": "non-scaling-stroke" if profile else None,
                        "data-blade-shape": shapes[number],
                        "style": "fill: #427254"
                        if profile and profile.variegation
                        else None,
                        "fill-rule": "evenodd",
                        "class": "plate-latest"
                        if expanding or status.startswith("Last measured")
                        else "plate-approximate"
                        if status == "Approx. final"
                        else "plate-final",
                        "data-length-in": length,
                        "data-width-in": width,
                        "data-blade-span": span if length is not None else None,
                    },
                ),
                _painted_variegation(profile, transform, number) if profile else None,
                ui.Tag(
                    "line",
                    {
                        "x1": left + breadth * profile.attachment_x
                        if profile
                        else middle,
                        "x2": left + breadth * profile.tip_x if profile else middle,
                        "y1": base,
                        "y2": tip,
                        "class": "plate-vein",
                        "data-leaf-axis": number,
                    },
                ),
            ]
        )
        if expanding and number in forecasts:
            bands = forecasts[number]
            title = (
                f"Leaf {number} · Final {'remaining ' if bands['remaining'] else ''}length (in)"
                if bands
                else f"Leaf {number} · No forecast available"
            )
            legends.append((title, bands))
        if expanding and (width_band := (width_forecasts or {}).get(number)):
            legends.append((f"Leaf {number} · Final width (in)", width_band))

    if scale is not None and longest:
        ruler = next(
            (
                value
                for value in (10, 5, 2, 1, 0.5, 0.25, 0.1)
                if value * scale <= min(120, blade_height - 17)
            ),
            None,
        )
        if ruler is None:
            ruler = (blade_height / 2) / scale
        ruler_end = base + ruler * scale
        graphic.extend(
            [
                ui.Tag(
                    "path",
                    {
                        "d": f"M 12 {base} h 6 v {ruler_end - base} h -6",
                        "class": "plate-ruler",
                    },
                ),
                ui.Tag(
                    "text",
                    {"x": 4, "y": ruler_end + 13, "class": "plate-measurement"},
                    f"{ruler:.3g} in",
                ),
            ]
        )
    width = max(222 if legends else 0, int(x + 2))
    y = (
        base
        + max(
            blade_height,
            max(
                (
                    (1 + profiles[n].tip_overhang) * span
                    for n, span in spans.items()
                    if span and profiles[n]
                ),
                default=0,
            ),
        )
        + 13
    )
    band_summaries = []
    for title, bands in legends:
        graphic.append(
            ui.Tag("text", {"x": 8, "y": y + 10, "class": "plate-index"}, title)
        )
        if bands is None:
            y += 20
            continue

        parts, labels = band_graph(bands, 8, width - 16, y + 17)
        graphic.extend(parts)
        band_summaries.append(title + ": " + "; ".join(labels))
        # Allow for monospace glyph widths plus the swatch and a column gap.
        columns = 2 if (width - 16) / 2 >= max(map(len, labels)) * 6.2 + 17 else 1
        for index, label in enumerate(labels):
            col = 8 + (index % columns) * ((width - 16) / columns)
            row = y + 42 + (index // columns) * 14
            graphic.extend(
                [
                    ui.Tag(
                        "rect",
                        {
                            "x": col,
                            "y": row - 8,
                            "width": 7,
                            "height": 7,
                            "class": f"plate-band plate-band-{index}",
                        },
                    ),
                    ui.Tag(
                        "text",
                        {
                            "x": col + 10,
                            "y": row,
                            "class": "plate-measurement plate-band-label",
                        },
                        label,
                    ),
                ]
            )
        y += 38 + ((len(labels) + columns - 1) // columns) * 14
    summary = "; ".join(
        f"Leaf {n}, {status.lower()}, no length recorded"
        if length is None
        else f"Leaf {n}, {length:.2f} inches, {status.lower()}"
        + (", cut off" if n in cut_off_leaves else "")
        for n, length, _, status in rows
    )
    height = y + 8
    artwork = ui.Tag(
        "svg",
        {
            "viewBox": f"0 0 {width} {height}",
            "width": width,
            "height": height,
            "role": "group" if interactive else "img",
            "aria-label": f"{name}, {'measured blade lengths' if longest else 'leaf outlines'}. {summary}"
            + (". " + ". ".join(band_summaries) if band_summaries else ""),
        },
        *graphic,
        *targets,
    )
    return ui.tags.figure(
        ui.div(
            artwork,
            class_="specimen-plate-scroll",
            tabindex="0",
            role="region",
            aria_label="Leaf illustration, scroll horizontally when needed",
        ),
        ui.tags.figcaption(
            "Leaves are shown newest to oldest. Measured blades use the same scale across this species. Shapes are schematic and measured widths are to scale."
            if longest and species_scale
            else "Leaves are shown newest to oldest. Blades share one scale. Attachment ends align at the top. Shapes are schematic and measured widths are to scale."
            if longest
            else "",
            " Missing widths are estimated from the selected outline."
            if any(
                profiles[n] and length is not None and width is None
                for n, length, width, _ in rows
            )
            else "",
            " Photo outlines marked Unscaled are shown at preview size until a length is recorded."
            if any(status == "Photo outline" for _, _, _, status in rows)
            else "",
            " Blank yellow boxes mark cut-off leaves without recorded lengths."
            if any(status == "Cut off" for _, _, _, status in rows)
            else "",
            " Forecast bands are model estimates conditional on no further damage. The forecast strip uses its own scale and ends at the 99th percentile."
            if band_summaries
            else "",
        ),
        ui.tags.button(
            "Download illustration",
            type="button",
            class_="btn journal-link",
            data_download_plate=name,
        ),
        class_="specimen-plate specimen-plate-shared"
        if species_scale
        else "specimen-plate",
        style=f"--plate-width: {width}px",
    )
