"""A measured-scale comparison of blades with a shared base-to-tip axis."""

from shiny import ui

from .forecast_bands import MASS


def blade_rows(leaves, active):
    readings = {row["id"]: row for row in active}
    result = []
    for leaf in sorted(leaves, key=lambda row: row["number"]):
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
            result.append(
                (
                    leaf["number"],
                    float(reading["last_length"]),
                    None,
                    "Expanding · remaining blade"
                    if reading.get("damaged")
                    else "Expanding",
                )
            )
    return result


def band_graph(bands, x, scale, base):
    """Draw forecast segments beside the measured blade on its vertical axis."""
    bounds = bands["bounds"]
    ends = [*bounds[:-1], bands["illustrated_end"]]
    parts = [
        ui.Tag(
            "rect",
            {
                "x": x,
                "y": base + left * scale,
                "width": 9,
                "height": (right - left) * scale,
                "class": f"plate-band plate-band-{index}",
                "data-probability": MASS[index],
            },
        )
        for index, (left, right) in enumerate(zip(ends, ends[1:]))
    ]
    labels = [
        f"{probability}% · {lo:.2f}–{hi:.2f} in"
        if hi is not None
        else f"{probability}% · ≥ {lo:.2f} in"
        for lo, hi, probability in zip(bounds, bounds[1:], MASS, strict=False)
    ]
    return parts, labels


def plate(leaves, active, name, forecasts=None):
    rows = blade_rows(leaves, active)
    if not rows:
        return ui.p("Record a leaf length to see its blade here.", class_="plate-note")

    forecasts = forecasts or {}
    scale = 280 / max(
        [row[1] for row in rows]
        + [band["illustrated_end"] for band in forecasts.values() if band]
    )
    base = 55
    x = 27
    graphic = []
    legends = []
    for number, length, width, status in rows:
        tip = base + length * scale
        breadth = width * scale if width else min(25, length * scale * 0.28)
        expanding = status.startswith("Expanding")
        lane = max(91 if expanding else 76, breadth + (37 if expanding else 16))
        middle = x + lane / 2 - (7 if expanding else 0)
        half = breadth / 2
        lobe = base + (tip - base) * 0.43
        shape = (
            f"M {middle} {base} Q {middle - half} {base} {middle - half} {lobe} "
            f"Q {middle - half} {lobe + (tip - lobe) * 0.51} {middle} {tip} "
            f"Q {middle + half} {lobe + (tip - lobe) * 0.51} {middle + half} {lobe} "
            f"Q {middle + half} {base} {middle} {base} Z"
        )
        if expanding:
            graphic.append(
                ui.Tag(
                    "rect",
                    {
                        "x": x + 2,
                        "y": 4,
                        "width": lane - 4,
                        "height": 343,
                        "rx": 5,
                        "class": "plate-growing-row",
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
                        else "plate-measurement",
                    },
                    "EXPANDING" if expanding else status,
                ),
                ui.Tag(
                    "text",
                    {
                        "x": middle,
                        "y": 43,
                        "text-anchor": "middle",
                        "class": "plate-measurement",
                    },
                    f"{length:.2f} in"
                    + (" rem." if status.endswith("remaining blade") else ""),
                ),
                ui.Tag(
                    "path",
                    {
                        "d": shape,
                        "class": "plate-latest"
                        if expanding
                        else "plate-approximate"
                        if status == "Approx. final"
                        else "plate-final",
                        "data-length-in": length,
                        "data-width-in": width,
                        "data-blade-span": length * scale,
                    },
                ),
                ui.Tag(
                    "line",
                    {
                        "x1": middle,
                        "x2": middle,
                        "y1": base,
                        "y2": tip,
                        "class": "plate-vein",
                        "data-leaf-axis": number,
                    },
                ),
            ]
        )
        if expanding and (bands := forecasts.get(number)):
            parts, labels = band_graph(bands, x + lane - 16, scale, base)
            graphic.extend(parts)
            legends.append(
                (
                    f"Leaf {number} · Final {'remaining ' if bands['remaining'] else ''}length",
                    labels,
                )
            )
        elif expanding and number in forecasts:
            legends.append((f"Leaf {number} · No forecast available", []))
        x += lane

    ruler = next(
        (value for value in (10, 5, 2, 1, 0.5, 0.25, 0.1) if value * scale <= 120), None
    )
    if ruler is None:
        ruler = 80 / scale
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
    y = 349
    for title, labels in legends:
        graphic.append(
            ui.Tag("text", {"x": 8, "y": y + 13, "class": "plate-index"}, title)
        )
        for index, label in enumerate(labels):
            col = 8 + (index % 2) * 111
            row = y + 29 + (index // 2) * 14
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
                        {"x": col + 10, "y": row, "class": "plate-measurement"},
                        label,
                    ),
                ]
            )
        y += 72 if labels else 20
    summary = "; ".join(
        f"Leaf {n}, {length:.2f} inches, {status.lower()}"
        for n, length, _, status in rows
    )
    band_summaries = [
        title + ": " + "; ".join(labels) for title, labels in legends if labels
    ]
    width = max(240 if legends else 0, int(x + 2))
    height = y + 8
    artwork = ui.Tag(
        "svg",
        {
            "viewBox": f"0 0 {width} {height}",
            "width": width,
            "height": height,
            "role": "img",
            "aria-label": f"{name}, measured blade lengths. {summary}. "
            + ". ".join(band_summaries)
            if band_summaries
            else f"{name}, measured blade lengths. {summary}",
        },
        *graphic,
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
            "Attachment ends are aligned at the top. Blades share one scale. Shape is schematic; measured widths are to scale.",
            " Forecast bands are model estimates conditional on no further damage. The strip ends at the 99th percentile."
            if band_summaries
            else "",
        ),
        ui.tags.button(
            "Download illustration",
            type="button",
            class_="btn journal-link",
            data_download_plate=name,
        ),
        class_="specimen-plate",
    )
