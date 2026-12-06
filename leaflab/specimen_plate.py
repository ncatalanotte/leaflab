"""A measured-scale comparison of blades with a shared base-to-tip axis."""

from shiny import ui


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


def plate(leaves, active, name):
    rows = blade_rows(leaves, active)
    if not rows:
        return ui.p("Record a leaf length to see its blade here.", class_="plate-note")

    # Use one uniform scale for lengths and any measured widths.
    scale = 292 / max(row[1] for row in rows)
    base = 62
    y = 5
    graphic = []
    for number, length, width, status in rows:
        end = base + length * scale
        breadth = width * scale if width else min(23, length * scale * 0.2)
        mid = y + 23 + breadth / 2
        half = breadth / 2
        lobe = base + (end - base) * 0.43
        shape = (
            f"M {base} {mid} Q {base} {mid - half} {lobe} {mid - half} "
            f"Q {lobe + (end - lobe) * 0.51} {mid - half} {end} {mid} "
            f"Q {lobe + (end - lobe) * 0.51} {mid + half} {lobe} {mid + half} "
            f"Q {base} {mid + half} {base} {mid} Z"
        )
        expanding = status.startswith("Expanding")
        if expanding:
            graphic.append(
                ui.Tag(
                    "rect",
                    {
                        "x": 0,
                        "y": y - 2,
                        "width": 365,
                        "height": breadth + 31,
                        "rx": 5,
                        "class": "plate-growing-row",
                    },
                )
            )
        graphic.extend(
            [
                ui.Tag(
                    "text",
                    {"x": 5, "y": mid + 4, "class": "plate-index"},
                    f"Leaf {number}",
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
                        "x1": base,
                        "x2": end,
                        "y1": mid,
                        "y2": mid,
                        "class": "plate-vein",
                    },
                ),
                ui.Tag(
                    "text",
                    {
                        "x": base,
                        "y": y + 13,
                        "class": "plate-measurement plate-growing-label"
                        if expanding
                        else "plate-measurement",
                    },
                    f"{status.upper()} · {length:.2f} in"
                    if expanding
                    else f"{length:.2f} in · {status}",
                ),
            ]
        )
        y += breadth + 31

    ruler = next(
        (value for value in (10, 5, 2, 1, 0.5, 0.25, 0.1) if value * scale <= 160), None
    )
    if ruler is None:
        ruler = 100 / scale
    right = base + ruler * scale
    graphic.extend(
        [
            ui.Tag(
                "path",
                {
                    "d": f"M {base} {y - 4} v 7 h {right - base} v -7",
                    "class": "plate-ruler",
                },
            ),
            ui.Tag(
                "text",
                {"x": right + 8, "y": y + 5, "class": "plate-measurement"},
                f"{ruler:.3g} in scale",
            ),
        ]
    )
    summary = "; ".join(
        f"Leaf {n}, {length:.2f} inches, {status.lower()}"
        for n, length, _, status in rows
    )
    return ui.tags.figure(
        ui.Tag(
            "svg",
            {
                "viewBox": f"0 0 365 {y + 15}",
                "role": "img",
                "aria-label": f"{name}, measured blade lengths. {summary}",
            },
            *graphic,
        ),
        ui.tags.figcaption(
            "Blades share one scale. Shape is schematic; widths are to scale where measured. Dashed, highlighted blades are still expanding. Approximate final lengths are labeled."
        ),
        ui.tags.button(
            "Download illustration",
            type="button",
            class_="btn journal-link",
            data_download_plate=name,
        ),
        class_="specimen-plate",
    )
