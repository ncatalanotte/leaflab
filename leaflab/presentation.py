from bisect import bisect_right
from datetime import UTC, datetime
from html import escape
from math import isfinite
from zoneinfo import ZoneInfo

import plotly.graph_objects as go
from shiny import ui

from .insights import condition_label
from .model import metrics
from .scoring import scored_measurements
from .service import DAY
from .width import measured_widths

COLORS = {
    "official": "#6b527f",
    "baseline_constant": "#376c8a",
    "baseline_square": "#966529",
}
LABELS = {
    "official": "Official projection",
    "baseline_constant": "Frozen multiplier",
    "baseline_square": "Frozen square hypothesis",
}


def fmt(value, suffix="", digits=2):
    return "Unavailable" if value is None else f"{value:,.{digits}f}{suffix}"


def date(value, zone, precision=None):
    if not value:
        return "—"
    local = value.astimezone(ZoneInfo(zone))
    if precision and "date" in precision.lower():
        return local.strftime("%b %d, %Y")
    return local.strftime("%b %d, %Y · %I:%M %p %Z")


def local_now(zone):
    return datetime.now(UTC).astimezone(ZoneInfo(zone)).strftime("%Y-%m-%dT%H:%M")


def datetime_field(name, label, value=""):
    return ui.div(
        ui.tags.label(label, **{"for": name}),
        ui.tags.input(
            id=name, type="datetime-local", value=value, class_="form-control"
        ),
        class_="shiny-input-container",
    )


def table(headers, records):
    return ui.div(
        ui.tags.table(
            ui.tags.thead(
                ui.tags.tr(*(ui.tags.th(label, scope="col") for label in headers))
            ),
            ui.tags.tbody(
                *(
                    ui.tags.tr(
                        *(
                            ui.tags.td(str(value) if value is not None else "—")
                            for value in row
                        )
                    )
                    for row in records
                )
            ),
            class_="journal-table",
        ),
        class_="table-scroll",
        tabindex=0,
    )


def elapsed(data):
    actual = data["actual"]
    origin = data["leaf"]["emergence"] or (actual[0]["observed_at"] if actual else None)
    initial = (
        float(actual[0]["length_in"])
        if actual and actual[0]["observed_at"] == data["leaf"]["emergence"]
        else None
    )
    return (
        origin,
        initial,
        metrics(
            [(row["observed_at"] - origin) / DAY for row in actual],
            [float(row["length_in"]) for row in actual],
            initial,
        ),
    )


def interpolate(points, day):
    if not points or day < points[0][0] or day > points[-1][0]:
        return None
    index = bisect_right(points, (day, float("inf")))
    if index == len(points):
        return points[-1][1]
    x0, y0 = points[index - 1]
    x1, y1 = points[index]
    return y0 + (y1 - y0) * (day - x0) / (x1 - x0)


def comparison_curves(data):
    result = {key: [] for key in ("historical", *COLORS)}
    if data["reference"]:
        start = data["reference"]["emergence"]
        result["historical"] = [
            ((row["observed_at"] - start) / DAY, float(row["length_in"]))
            for row in data["anchors"]
        ]
    for point in data["points"]:
        if point["kind"] in result:
            result[point["kind"]].append((point["day"], float(point["length_in"])))
    return result


def chart_frame(y_label, height=365):
    fig = go.Figure()
    fig.update_layout(
        template="plotly_white",
        autosize=True,
        height=height,
        margin=dict(l=53, r=20, t=24, b=60),
        legend=dict(orientation="h", y=-0.27, font=dict(size=11)),
        xaxis_title="Elapsed day",
        yaxis_title=y_label,
        font=dict(family="DM Sans, system-ui", color="#475348", size=12),
        paper_bgcolor="#fffefa",
        plot_bgcolor="#fffefa",
        xaxis=dict(gridcolor="#e9ece4", zerolinecolor="#d9dfd4"),
        yaxis=dict(gridcolor="#e9ece4", zerolinecolor="#d9dfd4"),
        dragmode="pan",
    )
    return fig


def view_range(data, observed, view, alternate=None):
    if not observed or view == "full":
        return None
    start, finish = observed[0]["day"], observed[-1]["day"]
    if view == "growth":
        current = data["current"] or {}
        plateau = current.get("plateau")
        if alternate:
            final = alternate[-1][1]
            plateau = next(
                (day for day, length in alternate if length >= final), plateau
            )
        finish = max(finish, plateau) if plateau is not None else finish + 7
    padding = max(0.4, (finish - start) * 0.035)
    return [start - padding, finish + padding]


def residual_values(data, mode):
    origin, _initial, observed = elapsed(data)
    if origin is None:
        return {}
    if mode == "scored":
        values = scored_measurements(data["scores"], data["actual"])
        return {
            "Scored predictions": [
                (
                    (row["actual_at"] - origin) / DAY,
                    float(row["actual"]),
                    float(
                        row["aligned"]
                        if row["aligned"] is not None
                        else row["prediction"]
                    ),
                )
                for row in values
            ]
        }
    curves = comparison_curves(data)
    return {
        label: [
            (row["day"], row["length"], value)
            for row in observed
            if (value := interpolate(curves[kind], row["day"])) is not None
        ]
        for kind, label in (
            ("historical", "Historical reference"),
            ("baseline_constant", "Frozen multiplier"),
            ("baseline_square", "Frozen square hypothesis"),
        )
    }


def residual_plot(data, mode):
    fig = chart_frame("Residual (in)", height=295)
    fig.update_layout(margin=dict(l=53, r=20, t=20, b=66))
    fig.add_hline(y=0, line_dash="dot", line_color="#788577")
    palette = ("#436b54", COLORS["baseline_constant"], COLORS["baseline_square"])
    for (label, values), color in zip(residual_values(data, mode).items(), palette):
        if not values:
            continue
        days, actual, expected = zip(*values)
        fig.add_scatter(
            x=days,
            y=[a - b for a, b in zip(actual, expected)],
            name=label,
            mode="markers" if mode == "scored" else "lines+markers",
            line=dict(color=color),
            marker=dict(size=7, color=color),
            customdata=list(zip(actual, expected)),
            hovertemplate="Day %{x:.3f}<br>Observed %{customdata[0]:.4f} in"
            "<br>Expected %{customdata[1]:.4f} in<br>Residual %{y:+.4f} in"
            "<extra>%{fullData.name}</extra>",
        )
    if not fig.data:
        fig.add_annotation(
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            showarrow=False,
            text="No scored forecasts yet."
            if mode == "scored"
            else "No observations overlap a reference or baseline.",
        )
    return fig


def velocity_intervals(days, lengths):
    """Yield intervals that are distinguishable at timestamp resolution."""
    resolution = datetime.resolution / DAY
    for index, (left, right, start, end) in enumerate(
        zip(days, days[1:], lengths, lengths[1:])
    ):
        width = right - left
        if not isfinite(width) or width < resolution / 2:
            continue
        rate = (end - start) / width
        if isfinite(rate):
            yield index, left + width / 2, width, rate


def plot(
    data, zone, alternate=None, normalize=False, velocity=False, care=False, view="full"
):
    label = (
        "Inches per day"
        if velocity
        else ("Length ÷ emergence length" if normalize else "Blade length (in)")
    )
    fig = chart_frame(label)
    origin, initial, observed = elapsed(data)
    if not origin:
        return fig
    scale = initial if normalize and initial and not velocity else 1
    if window := view_range(data, observed, view, alternate):
        fig.update_xaxes(range=window)

    def trace(
        xs, ys, name, color, dash="solid", mode="lines", hover=None, symbol="circle"
    ):
        fig.add_trace(
            go.Scatter(
                x=xs,
                y=[y / scale for y in ys],
                name=name,
                mode=mode,
                line=dict(color=color, dash=dash, width=2.5),
                marker=dict(symbol=symbol, size=8),
                text=hover,
                hovertemplate="%{text}<br>Day %{x:.3f} · %{y:.3f}<extra>%{fullData.name}</extra>"
                if hover
                else None,
            )
        )

    def bars(xs, ys, labels, name, color):
        intervals = list(velocity_intervals(xs, ys))
        if not intervals:
            return []
        fig.add_bar(
            x=[center for _, center, _, _ in intervals],
            y=[rate for _, _, _, rate in intervals],
            width=[width for _, _, width, _ in intervals],
            name=name,
            marker_color=color,
            opacity=0.65,
            text=[labels[index] for index, _, _, _ in intervals],
            hovertemplate="%{text}<br>%{y:.4f} in/day<extra></extra>",
        )
        return [rate for _, _, _, rate in intervals]

    actual_x = [row["day"] for row in observed]
    actual_y = [row["length"] for row in observed]
    actual_symbols = [
        "circle"
        if row["precision"] == "exact" and row["quality"] == "observed"
        else "diamond-open"
        for row in data["actual"]
    ]
    actual_info = [
        f"{date(row['observed_at'], zone)}<br>{row['quality']} · {row['precision']}"
        for row in data["actual"]
    ]
    if velocity:
        bars(
            actual_x,
            actual_y,
            [
                f"{entry['gain']:.3f} in over {entry['hours']:.2f}h<br>{actual_info[i - 1]} → {actual_info[i]}"
                for i, entry in enumerate(observed[1:], start=1)
            ],
            "Observed intervals",
            "#579174",
        )
    else:
        trace(
            actual_x,
            actual_y,
            "Actual observations",
            "#276649",
            mode="lines+markers",
            hover=actual_info,
            symbol=actual_symbols,
        )

    if data["reference"]:
        reference = data["reference"]
        ref_x = [
            (row["observed_at"] - reference["emergence"]) / DAY
            for row in data["anchors"]
        ]
        ref_y = [float(row["length_in"]) for row in data["anchors"]]
        label = f"Reference {reference.get('specimen', '')} L{reference['number']} · {reference['medium'] or 'medium unspecified'}"
        if normalize and initial and ref_y:
            ref_y = [y * initial / ref_y[0] for y in ref_y]
        if velocity:
            rates = bars(
                ref_x,
                ref_y,
                ["Reference interval mean"] * (len(ref_x) - 1),
                label,
                "#838984",
            )
            peak = max(rates, default=None)
            if peak is not None:
                fig.add_hline(
                    y=peak, line_dash="dot", annotation_text="Reference peak interval"
                )
        else:
            trace(ref_x, ref_y, "Reference interpolation", "#999e9a", "dash")
            trace(
                ref_x,
                ref_y,
                label,
                "#777d78",
                mode="markers",
                hover=[
                    date(row["observed_at"], zone, row["precision"])
                    + " · "
                    + row["precision"]
                    for row in data["anchors"]
                ],
            )

    current = data["current"]
    for kind, color in COLORS.items():
        points = [
            (row["day"], float(row["length_in"]))
            for row in data["points"]
            if row["kind"] == kind
        ]
        if kind == "official" and alternate:
            points = alternate
        if not points:
            continue
        xs, ys = zip(*points)
        if velocity:
            if kind == "official":
                bars(
                    xs,
                    ys,
                    ["Modeled interval"] * (len(xs) - 1),
                    "Scenario velocity" if alternate else "Modeled velocity",
                    color,
                )
            continue
        trace(
            xs,
            ys,
            "Explored scenario" if kind == "official" and alternate else LABELS[kind],
            color,
            "dash",
            hover=[date(origin + day * DAY, zone) + " · modeled" for day in xs],
        )
    if current and not velocity and not alternate:
        if current["next_length"] is not None:
            trace(
                [(current["target"] - origin) / DAY],
                [float(current["next_length"])],
                "Next scheduled measurement",
                COLORS["official"],
                mode="markers",
                symbol="circle-open",
            )
        if current["plateau"] is not None:
            fig.add_vline(x=current["plateau"], line_dash="dot")
            fig.add_annotation(
                x=current["plateau"],
                y=1,
                yref="paper",
                showarrow=False,
                text="Projected length plateau"
                + (
                    "<br>Hardening unmeasured"
                    if not data["leaf"]["hardened_at"]
                    else ""
                ),
            )
    if not velocity and data["leaf"]["hardened_at"]:
        fig.add_vline(
            x=(data["leaf"]["hardened_at"] - origin) / DAY,
            line_dash="dot",
            annotation_text="Hardening recorded",
        )
    if care and not velocity:
        latest_day = observed[-1]["day"]
        for event in data["care"]:
            start = (event["starts_at"] - origin) / DAY
            end = (event["ends_at"] - origin) / DAY if event["ends_at"] else start
            if event["starts_at"] > datetime.now(UTC) or end < min(
                -30, latest_day - 60
            ):
                continue
            if end > start:
                fig.add_vrect(
                    x0=start, x1=end, fillcolor="#a6b69f", opacity=0.18, line_width=0
                )
            else:
                fig.add_vline(x=start, line_dash="dot", line_color="#609276")
            fig.add_annotation(
                x=start,
                y=0,
                yref="paper",
                showarrow=False,
                yshift=15,
                text=(
                    f"Conditions: {escape(condition_label(event['attributes']))}"
                    if event["category"] == "growing conditions"
                    else f"{event['category']} ({event['precision']})"
                ),
            )
    return fig


def comparison_plot(series, relative=False, velocity=False, *, width=False):
    dimension, field = ("Width", "width_in") if width else ("Length", "length_in")
    label = (
        ("Relative growth per day" if relative else "Inches per day")
        if velocity
        else (
            f"{dimension} ÷ emergence {dimension.lower()}"
            if relative
            else f"Blade {dimension.lower()} (in)"
        )
    )
    fig = chart_frame(label, height=350)
    fig.update_layout(legend=dict(orientation="h", y=-0.23, font=dict(size=11)))
    for (name, leaf, measurements), color in zip(series, ("#276649", "#79598b")):
        origin = leaf["emergence"] or (
            measurements[0]["observed_at"] if measurements else None
        )
        if origin is None:
            continue
        measurements = measured_widths(measurements) if width else measurements
        marker = (
            width
            and not velocity
            and leaf.get("width") is not None
            and leaf.get("stable_at")
            and leaf["status"] in {"length_stable", "hardened"}
        )
        initial = float(measurements[0][field]) if measurements else None
        if marker and (
            not relative
            or (measurements and measurements[0]["observed_at"] == leaf["emergence"])
        ):
            fig.add_scatter(
                x=[(leaf["stable_at"] - origin) / DAY],
                y=[float(leaf["width"]) / (initial if relative else 1)],
                name=f"{name} · final width",
                mode="markers",
                marker={"symbol": "diamond", "color": color, "size": 10},
            )
        if not measurements:
            continue
        if relative and measurements[0]["observed_at"] != leaf["emergence"]:
            continue
        days = [(row["observed_at"] - origin) / DAY for row in measurements]
        lengths = [
            float(row[field]) / (initial if relative else 1) for row in measurements
        ]
        common = {"name": name, "line": {"color": color}, "marker": {"color": color}}
        if velocity:
            intervals = list(velocity_intervals(days, lengths))
            fig.add_scatter(
                x=[center for _, center, _, _ in intervals],
                y=[rate for _, _, _, rate in intervals],
                mode="lines+markers",
                **common,
                hovertemplate="Day %{x:.3f}<br>Rate %{y:.4f}<extra>%{fullData.name}</extra>",
            )
        else:
            fig.add_scatter(
                x=days,
                y=lengths,
                mode="lines+markers",
                customdata=[row["precision"] for row in measurements],
                hovertemplate=f"Day %{{x:.3f}}<br>{dimension} %{{y:.4f}}<br>Timing: %{{customdata}}<extra>%{{fullData.name}}</extra>",
                **common,
            )
    return fig


def blade_width_plot(data):
    fig = chart_frame("Blade width (in)", height=310)
    actual = data["actual"] + data["damaged_measurements"]
    origin = data["leaf"]["emergence"] or (actual[0]["observed_at"] if actual else None)
    if origin is None:
        return fig
    for readings, name, color in (
        (data["actual"], "Measured width", "#276649"),
        (data["damaged_measurements"], "Width after tip damage", "#966529"),
    ):
        points = measured_widths(readings)
        if points:
            fig.add_scatter(
                x=[(row["observed_at"] - origin) / DAY for row in points],
                y=[float(row["width_in"]) for row in points],
                mode="lines+markers",
                name=name,
                line={"color": color},
            )
    leaf = data["leaf"]
    if (
        leaf["width"]
        and leaf["stable_at"]
        and leaf["status"] in {"length_stable", "hardened"}
    ):
        fig.add_scatter(
            x=[(leaf["stable_at"] - origin) / DAY],
            y=[float(leaf["width"])],
            mode="markers",
            name="Confirmed final width",
            marker={"size": 10, "symbol": "diamond"},
        )
    elif (
        data["current"]
        and data["run"]
        and (projection := data["run"]["diagnostics"].get("width_projection"))
    ):
        latest = measured_widths(actual)[-1]
        current = data["current"]
        days = [(latest["observed_at"] - origin) / DAY]
        values = [float(latest["width_in"])]
        if projection["next"] is not None and (
            current["plateau"] is None
            or (current["target"] - origin) / DAY < current["plateau"]
        ):
            days.append((current["target"] - origin) / DAY)
            values.append(projection["next"])
        if current["plateau"] is not None:
            days.append(current["plateau"])
            values.append(projection["final"])
        fig.add_scatter(
            x=days,
            y=values,
            mode="lines+markers",
            name="Estimated width",
            line={"color": "#79598b", "dash": "dash"},
        )
    if not fig.data:
        fig.add_annotation(
            x=0.5,
            y=0.5,
            xref="paper",
            yref="paper",
            text="Add a blade width measurement to start this chart.",
            showarrow=False,
        )
    return fig
