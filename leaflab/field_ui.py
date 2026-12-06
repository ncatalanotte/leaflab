import base64
import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from uuid import uuid4

from shiny import reactive, render, ui
from starlette.exceptions import HTTPException

from .auth import AuthError
from .domain import DomainError, local_time, split_at_damage
from .field import (
    DAY,
    LOSSES,
    MILESTONES,
    SETUPS,
    STUDY,
    TRIAL_OUTCOMES,
    Field,
    clean,
    duration,
    identifier,
    outline,
)
from .field_analysis import anomalies, next_measurement, trial_points
from .field_cards import share_card
from .insights import condition_label
from .presentation import datetime_field, local_now, table
from .service import json_data

FEATURES = {
    "forecast": "Next Leaf Forecast",
    "card": "The Last Three Leaves",
    "outline": "Leaf Fingerprints",
    "replay": "Emergence Replay",
    "next": "The Next Best Measurement",
    "milestone": "Anthurium Field Notes",
    "trial": "The Repot Trial",
    "cohort": "Sibling Cohorts",
    "matchup": "Grower Matchups",
    "detective": "Growth Detective",
    "shelf": "Shelf Map",
    "roots": "Root Window",
    "passport": "Plant Passport",
    "cross": "Flower and Cross Journal",
    "loss": "The Lost Leaf Log",
    "study": "Community Field Studies",
    "yearbook": "Collection Yearbook",
    "model": "Model Workbench",
}
WRITABLE = {
    "outline",
    "milestone",
    "trial",
    "shelf",
    "roots",
    "passport",
    "cross",
    "loss",
}
COMMUNITY = {"cohort", "matchup", "study"}


def panel():
    return ui.nav_panel(
        "Field Lab",
        ui.h1("Field Lab"),
        ui.input_select("field_feature", "Tool", FEATURES),
        ui.output_ui("field_tool"),
        ui.output_ui("field_result"),
    )


def register(
    input,
    output,
    identity,
    service,
    photos,
    signed_in,
    revision,
    plants,
    selected_plant,
    selected_leaf,
    zone,
    action,
    photo_route,
    storage,
    beta,
):
    field = Field(service)

    @reactive.calc
    def context():
        revision.get()
        owner = identity.owner()
        plant = next(
            (item for item in plants() if str(item["id"]) == selected_plant()), None
        )
        if not plant:
            return None, None, [], []
        leaves = service.leaves(owner, plant["id"])
        leaf = next(
            (item for item in leaves if str(item["id"]) == selected_leaf()), None
        )
        return plant, leaf, leaves, field.entries(owner)

    @reactive.calc
    def gallery():
        plant, _, _, _ = context()
        return (
            photos.gallery(identity.owner(), plant["id"]) if plant and storage else []
        )

    def photo_url(item, full=False):
        return f"{photo_route}&id={item['id']}" + ("&size=full" if full else "")

    def img(item, full=False):
        return ui.tags.img(
            src=photo_url(item, full),
            alt=item["caption"] or "Plant photo",
            loading="lazy",
        )

    def photo_options(leaf=None):
        return {
            str(item["id"]): item["caption"] or f"Photo · {item['created_at']:%Y-%m-%d}"
            for item in gallery()
            if not leaf or item["leaf_id"] == leaf["id"]
        }

    def at():
        return datetime_field("field_at", "When (your local time)", local_now(zone()))

    def options(*, without=None):
        return {
            str(plant["id"]): plant["display_name"]
            for plant in plants()
            if plant["id"] != without
        }

    def records(entries, kind, plant=None, leaf=None):
        return [
            item
            for item in entries
            if item["kind"] == kind
            and (plant is None or item["plant_id"] == plant["id"])
            and (leaf is None or item["leaf_id"] == leaf["id"])
        ]

    def short_text():
        return ui.input_text_area("field_notes", "Notes", rows=2)

    @output
    @render.ui
    def field_tool():
        if not signed_in():
            return None
        kind = input.field_feature()
        plant, leaf, leaves, entries = context()
        title = ui.h2(FEATURES[kind])
        if not plant:
            return ui.div(title, ui.p("Add a plant from Collection to get started."))
        if (
            kind
            in {
                "forecast",
                "next",
                "milestone",
                "replay",
                "loss",
                "outline",
                "detective",
                "model",
                *COMMUNITY,
            }
            and not leaf
        ):
            return ui.div(title, ui.p("Select a leaf using the journal selectors."))
        controls = []
        if kind in WRITABLE:
            controls = [
                at(),
                {
                    "milestone": lambda: ui.div(
                        ui.input_select("field_stage", "Milestone", MILESTONES),
                        ui.input_select(
                            "field_photo",
                            "Optional leaf photo",
                            {"": "None", **photo_options(leaf)},
                        ),
                    ),
                    "loss": lambda: ui.input_select("field_stage", "Outcome", LOSSES),
                    "outline": lambda: ui.div(
                        ui.input_select(
                            "field_photo",
                            "Calibrated leaf photo",
                            {"": "Choose a photo", **photo_options(leaf)},
                        ),
                        ui.input_numeric(
                            "field_ruler",
                            "Marked ruler span (cm)",
                            10,
                            min=0.1,
                            max=300,
                        ),
                        ui.p(
                            "Tap in order: the two ruler ends, blade tip, sinus, left lobe, right lobe. Then tap around the leaf boundary."
                        ),
                        ui.output_ui("field_canvas"),
                    ),
                    "trial": lambda: ui.div(
                        ui.input_text("field_title", "What changed?"),
                        ui.input_select(
                            "field_outcome", "Primary outcome", TRIAL_OUTCOMES
                        ),
                        ui.input_select(
                            "field_other",
                            "Optional comparison plant",
                            {"": "None", **options(without=plant["id"])},
                        ),
                    ),
                    "shelf": lambda: ui.div(
                        ui.input_text("field_title", "Shelf or cabinet name"),
                        ui.input_select(
                            "field_mode",
                            "Record type",
                            ["Plant move", "Shared conditions"],
                        ),
                        ui.input_numeric(
                            "field_temp", "Temperature (°C)", None, min=-20, max=70
                        ),
                        ui.input_numeric(
                            "field_rh", "Relative humidity (%)", None, min=0, max=100
                        ),
                        ui.input_numeric(
                            "field_light", "PPFD (µmol/m²/s)", None, min=0, max=3000
                        ),
                    ),
                    "roots": lambda: ui.div(
                        ui.input_select(
                            "field_photo",
                            "Photo from this plant",
                            {"": "Choose a photo", **photo_options()},
                        ),
                        ui.input_file(
                            "field_root_file",
                            "Or upload a root photo",
                            accept=["image/*", ".heic"],
                            multiple=False,
                        )
                        if storage
                        else None,
                    ),
                    "passport": lambda: ui.div(
                        ui.p(
                            "Record provenance or import a passport file to this plant."
                        ),
                        ui.input_text("field_title", "Source"),
                        ui.input_text("field_parentage", "Parentage"),
                        ui.input_text("field_method", "Propagation method"),
                        ui.input_select(
                            "field_photo",
                            "Optional passport photo",
                            {"": "None", **photo_options()},
                        ),
                        ui.input_file(
                            "field_passport_file",
                            "Import passport (optional)",
                            accept=[".json"],
                            multiple=False,
                        ),
                    ),
                    "cross": lambda: ui.div(
                        ui.input_select(
                            "field_stage",
                            "Stage",
                            [
                                "Spathe opening",
                                "Receptive",
                                "Pollen collected",
                                "Pollinated",
                                "Berries",
                                "Seedlings",
                            ],
                        ),
                        ui.input_text("field_title", "Batch name"),
                        ui.input_select(
                            "field_other",
                            "Pollen parent",
                            {"": "Unrecorded", **options()},
                        ),
                        ui.input_select(
                            "field_seedling",
                            "Link resulting seedling",
                            {"": "None", **options(without=plant["id"])},
                        ),
                    ),
                }[kind](),
                short_text(),
                ui.input_action_button("field_save", "Save record"),
            ]
        if kind in COMMUNITY:
            instructions = {
                "cohort": "Create a batch code and share it privately with growers raising seedlings from the same cross. Each contributor chooses a whole-blade measurement and shares the growing setup.",
                "matchup": "Contribute final length or width to compare leaves in the same species and four-inch length bracket. Choose a setup filter after contributing.",
                "study": "Days from emergence to hardening. Record the first visible emergence and the first observation of a fully firm blade, then submit the finished cycle. Results summarize observed timing.",
            }
            controls = [ui.p(instructions[kind])]
            if not (beta.choice(identity.owner()) or {}).get("opted_in", False):
                controls.append(
                    ui.p("Enable research participation in Settings to contribute.")
                )
            else:
                if kind == "cohort":
                    controls.extend(
                        [
                            ui.input_text("field_code", "Private batch code"),
                            ui.input_action_button(
                                "field_generate", "Generate batch code"
                            ),
                        ]
                    )
                controls.extend(
                    [
                        ui.input_select("field_setup", "Growing setup", SETUPS),
                        ui.input_select(
                            "field_metric",
                            "Measurement to share",
                            {"length": "Final length", "width": "Final width"},
                        )
                        if kind in {"cohort", "matchup"}
                        else None,
                        ui.input_checkbox(
                            "field_publish",
                            "Share this leaf’s numeric result and setup in the aggregate.",
                        ),
                        ui.input_action_button(
                            "field_submit", "Contribute selected leaf"
                        ),
                    ]
                )
        if kind in {"card", "yearbook", "passport", "model"}:
            controls.extend(
                [
                    ui.input_checkbox(
                        "field_include_species", "Include scientific name in share file"
                    )
                    if kind in {"card", "yearbook"}
                    else None,
                    ui.input_checkbox(
                        "field_include_photos", "Include photos in share file", True
                    )
                    if kind in {"card", "yearbook"}
                    else None,
                    ui.input_checkbox(
                        "field_include_provenance",
                        "Include source, parentage and propagation",
                        True,
                    )
                    if kind == "passport"
                    else None,
                    ui.input_checkbox(
                        "field_include_conditions", "Include latest growing conditions"
                    )
                    if kind == "card"
                    else None,
                    ui.input_checkbox("field_include_photo", "Include passport photo")
                    if kind == "passport"
                    else None,
                    ui.download_button(
                        "field_download",
                        "Download "
                        + {
                            "card": "PNG",
                            "yearbook": "PNG",
                            "passport": "passport copy",
                            "model": "CSV",
                        }[kind],
                    ),
                ]
            )
        if kind == "replay":
            controls.append(
                ui.input_select(
                    "field_replay_other",
                    "Align with another leaf",
                    {
                        "": "None",
                        **{
                            str(item["id"]): f"Leaf {item['number']}"
                            for item in leaves
                            if item["id"] != leaf["id"]
                        },
                    },
                )
            )
            controls.append(ui.output_ui("field_age_control"))
        if kind == "trial":
            controls.append(
                ui.input_select(
                    "field_trial_choice",
                    "View trial",
                    {
                        str(row["id"]): row["attributes"]["title"]
                        for row in records(entries, kind, plant)
                    },
                )
            )
        if kind == "model":
            controls.append(
                ui.input_checkbox("field_incomplete", "Include incomplete cycles", True)
            )
        if kind in COMMUNITY:
            own = records(entries, kind)
            controls.extend(
                [
                    ui.input_select(
                        "field_group",
                        "Your contributions",
                        {
                            str(
                                record["id"]
                            ): f"{record['attributes']['group']} · {record['attributes']['setup']} · {record['recorded_at']:%Y-%m-%d}"
                            for record in own
                        },
                    ),
                    ui.input_select(
                        "field_filter",
                        "Result setup",
                        {"": "All setups", **{setup: setup for setup in SETUPS}},
                    ),
                    ui.input_action_button(
                        "field_withdraw", "Withdraw selected contribution"
                    ),
                ]
            )
        return ui.tags.section(
            title,
            ui.p(
                f"{plant['display_name']}"
                + (f" · Leaf {leaf['number']}" if leaf else "")
            ),
            *controls,
            class_="analysis-panel",
        )

    @output
    @render.ui
    def field_canvas():
        if input.field_feature() != "outline":
            return None
        pick = input.field_photo()
        item = next((photo for photo in gallery() if str(photo["id"]) == pick), None)
        if not item:
            return None
        return ui.div(
            ui.tags.canvas(
                data_leaf_trace=photo_url(item, True),
                aria_label="Leaf outline tracing surface",
            ),
            ui.tags.button("Undo point", type="button", data_trace_undo="true"),
            ui.tags.button("Reset drawing", type="button", data_trace_reset="true"),
            ui.tags.p(role="status", data_trace_status="true"),
            class_="field-trace",
        )

    @reactive.effect
    @reactive.event(input.field_generate)
    def generate():
        ui.update_text("field_code", value=str(uuid4()))

    @reactive.effect
    @reactive.event(input.field_save)
    def save():
        def operation(owner):
            kind = input.field_feature()
            plant, leaf, _, _ = context()
            if kind not in WRITABLE or not plant:
                raise DomainError("Choose a record and plant first.")
            at_value = local_time(input.field_at(), zone())
            if at_value > datetime.now(UTC):
                raise DomainError("Choose a date and time at or before now.")
            values = {"notes": clean(input.field_notes(), "notes", 1500)}
            if kind in {"shelf", "trial", "cross"}:
                values["title"] = clean(
                    input.field_title(), "a name or description", required=True
                )
            if kind in {"milestone", "loss", "cross"}:
                stage = input.field_stage()
                allowed = {
                    "milestone": MILESTONES,
                    "loss": LOSSES,
                    "cross": (
                        "Spathe opening",
                        "Receptive",
                        "Pollen collected",
                        "Pollinated",
                        "Berries",
                        "Seedlings",
                    ),
                }[kind]
                if stage not in allowed:
                    raise DomainError("Choose an available stage.")
                values["stage"] = stage
            if kind == "outline":
                values["photo"] = str(identifier(input.field_photo(), "a photo"))
            if kind == "roots":
                root_file = input.field_root_file() if storage else None
                if root_file and identity.tokens:
                    image = photos.add(
                        owner,
                        identity.tokens["access_token"],
                        plant["id"],
                        root_file[0]["datapath"],
                        caption="Root observation",
                        captured_at=at_value,
                    )
                    values["photo"] = str(image)
                else:
                    values["photo"] = str(identifier(input.field_photo(), "a photo"))
            if kind in {"milestone", "passport"} and input.field_photo():
                values["photo"] = str(identifier(input.field_photo(), "a photo"))
            if kind == "outline":
                sketch = input.field_trace()
                if not sketch or sketch.get("source") != next(
                    (
                        photo_url(photo, True)
                        for photo in gallery()
                        if str(photo["id"]) == values["photo"]
                    ),
                    None,
                ):
                    raise DomainError("Trace the selected photo before saving.")
                values.update(outline(sketch, input.field_ruler()))
            if kind == "trial":
                values["outcome"] = input.field_outcome()
                if values["outcome"] not in TRIAL_OUTCOMES:
                    raise DomainError("Select a trial outcome.")
                values["comparison"] = input.field_other()
            if kind == "cross":
                values["pollen_parent"] = input.field_other()
                values["seedling"] = input.field_seedling()
            if kind == "shelf":
                values["mode"] = input.field_mode()
                readings = {
                    "temperature_c": input.field_temp(),
                    "humidity": input.field_rh(),
                    "ppfd": input.field_light(),
                }
                bounds = {
                    "temperature_c": (-20, 70),
                    "humidity": (0, 100),
                    "ppfd": (0, 3000),
                }
                for key, reading in readings.items():
                    if reading is not None:
                        lo, hi = bounds[key]
                        if not lo <= reading <= hi:
                            raise DomainError(
                                "Check temperature, humidity and light values."
                            )
                        values[key] = reading
                if values["mode"] not in {"Plant move", "Shared conditions"}:
                    raise DomainError("Choose a shelf record type.")
                if values["mode"] == "Shared conditions" and all(
                    value is None for value in readings.values()
                ):
                    raise DomainError("Enter at least one growing condition.")
            if kind == "passport":
                values.update(
                    source=clean(input.field_title(), "source"),
                    parentage=clean(input.field_parentage(), "parentage"),
                    propagation=clean(input.field_method(), "propagation method"),
                )
                upload = input.field_passport_file()
                if upload:
                    path = Path(upload[0]["datapath"])
                    if path.stat().st_size > 600_000:
                        raise DomainError("Choose a LeafLab passport under 600 KB.")
                    try:
                        document = json.loads(path.read_text())
                        if (
                            not isinstance(document, dict)
                            or document.get("format") != "leaflab-passport-v1"
                        ):
                            raise ValueError
                        provenance = document.get("provenance", {})
                        if not isinstance(provenance, dict):
                            raise ValueError
                        values.update(
                            **{
                                key: clean(provenance.get(key), key)
                                for key in ("source", "parentage", "propagation")
                            }
                        )
                        values["transferred_summary"] = clean(
                            document.get("summary"), "transferred growth summary", 3000
                        )
                    except (TypeError, ValueError, OSError):
                        raise DomainError(
                            "Choose a valid LeafLab passport file."
                        ) from None
                    encoded = document.get("photo_jpeg")
                    if encoded and storage and identity.tokens:
                        try:
                            content = base64.b64decode(encoded, validate=True)
                        except (TypeError, ValueError):
                            raise DomainError(
                                "The passport photo could not be read."
                            ) from None
                        with TemporaryDirectory() as directory:
                            path = Path(directory) / "passport.jpg"
                            path.write_bytes(content)
                            photo = photos.add(
                                owner,
                                identity.tokens["access_token"],
                                plant["id"],
                                path,
                                caption="Transferred passport photo",
                                captured_at=at_value,
                            )
                            values["photo"] = str(photo)
            field.add(
                owner,
                plant["id"],
                leaf["id"]
                if leaf and kind in {"milestone", "outline", "loss"}
                else None,
                kind,
                at_value,
                values,
            )

        action(operation, "Field record saved.")

    @reactive.effect
    @reactive.event(input.field_submit)
    def contribute():
        def operation(owner):
            kind = input.field_feature()
            if not input.field_publish() or not (beta.choice(owner) or {}).get(
                "opted_in", False
            ):
                raise DomainError(
                    "Confirm research participation and consent for this result."
                )
            field.contribute(
                owner,
                selected_leaf(),
                kind,
                input.field_code() if kind == "cohort" else STUDY,
                input.field_setup(),
                metric=input.field_metric()
                if kind in {"cohort", "matchup"}
                else "length",
            )

        action(operation, "Contribution recorded.")

    @reactive.effect
    @reactive.event(input.field_withdraw)
    def withdraw():
        action(
            lambda owner: field.withdraw(owner, input.field_group()),
            "Contribution withdrawn.",
        )

    def age(item):
        taken = item["captured_at"] or item["observed_at"]
        if item["emergence"] and taken and taken >= item["emergence"]:
            return (taken - item["emergence"]) / DAY
        return None

    def chronological(item):
        return item["captured_at"] or item["observed_at"] or item["created_at"]

    @reactive.calc
    def replay_photos():
        _, leaf, _, _ = context()
        if not leaf:
            return [], []
        primary, other = [], []
        for item in sorted(gallery(), key=chronological):
            if item["leaf_id"] == leaf["id"]:
                primary.append(item)
            elif (
                str(item["leaf_id"]) == input.field_replay_other()
                and age(item) is not None
            ):
                other.append(item)
        return primary, other

    @output
    @render.ui
    def field_age_control():
        if input.field_feature() == "replay":
            primary, _ = replay_photos()
            if len(primary) > 1:
                return ui.input_slider(
                    "field_frame", "Photo frame", 1, len(primary), 1, step=1
                )

    def photos_for_card():
        plant, _, leaves, entries = context()
        finished = [
            leaf
            for leaf in leaves
            if leaf["final_quality"] == "observed"
            and leaf["status"] in {"length_stable", "hardened"}
        ]
        calibrations = {}
        for row in records(entries, "outline", plant):
            values = row["attributes"]
            calibrations.setdefault(values["photo"], values["cm_per_image_width"])
        result = []
        for leaf in finished[:3]:
            candidates = [
                photo for photo in gallery() if photo["leaf_id"] == leaf["id"]
            ]
            photo = max(
                candidates,
                key=lambda item: (str(item["id"]) in calibrations, chronological(item)),
                default=None,
            )
            result.append(
                (leaf, photo, calibrations.get(str(photo["id"])) if photo else None)
            )
        return result

    def card_detail(leaf):
        days = duration(leaf, "stable_at")
        width = (
            f" × {float(leaf['width']):.2f}" if leaf.get("width") is not None else ""
        )
        return f"{float(leaf['final']):.2f}{width} in" + (
            f" · {days:.1f} days to stable" if days is not None else ""
        )

    def forecast_table(leaf, entries):
        forecasts = records(entries, "forecast", leaf=leaf)
        if not forecasts:
            return ui.p(
                "Forecast history starts when an expanding leaf has an emergence date and is started or measured."
            )
        actual_days = duration(leaf, "hardened_at")

        def cell(values):
            return (
                f"{values[1]:.2f} ({values[0]:.2f}–{values[2]:.2f})"
                if values
                else "More completed cycles needed"
            )

        selected = [("Original", forecasts[-1])]
        if len(forecasts) > 1:
            selected.append(("Latest", forecasts[0]))
        return ui.div(
            ui.p(
                "Median and middle 50% of up to 20 qualifying prior cycles from this plant. New readings set a lower limit for the length estimate."
            ),
            table(
                [
                    "Forecast",
                    "Final inches",
                    "Days to hardening",
                    "Prior cycles (length / hardening)",
                    "Length error",
                    "Timing error",
                ],
                [
                    [
                        label,
                        cell(data["length"]),
                        cell(data["hardening"]),
                        f"{data['length_samples']} / {data['hardening_samples']}",
                        f"{data['length'][1] - float(leaf['final']):+.2f} in"
                        if data["length"]
                        and leaf["final_quality"] == "observed"
                        and leaf["status"] != "aborted"
                        else "—",
                        f"{data['hardening'][1] - actual_days:+.1f} days"
                        if data["hardening"] and actual_days is not None
                        else "—",
                    ]
                    for label, row in selected
                    for data in (row["attributes"],)
                ],
            ),
        )

    def yearbook_data():
        owner = identity.owner()
        all_leaves = [
            leaf for plant in plants() for leaf in service.leaves(owner, plant["id"])
        ]
        since = datetime.now(UTC) - 365 * DAY
        grown = [
            leaf
            for leaf in all_leaves
            if leaf["stable_at"]
            and leaf["stable_at"] >= since
            and leaf["final_quality"] == "observed"
            and leaf["status"] != "aborted"
        ]
        biggest = max((float(leaf["final"]) for leaf in grown), default=0)
        cross = [
            row
            for row in records(context()[3], "cross")
            if row["recorded_at"] >= since
            and row["attributes"]["stage"] == "Spathe opening"
        ]
        pauses = []
        for plant in plants():
            events = sorted(
                leaf["emergence"]
                for leaf in all_leaves
                if leaf["plant_id"] == plant["id"] and leaf["emergence"]
            )
            pauses.extend(
                (later - earlier) / DAY
                for earlier, later in zip(events, events[1:])
                if later >= since
            )
        return len(grown), biggest, len(cross), max(pauses, default=0)

    def model_rows(leaf):
        data = service.get_dashboard(identity.owner(), leaf["id"])
        measurements = service.get_active_measurements(identity.owner(), leaf["id"])
        scores = data["scores"]
        return measurements, scores, data["width_history"]

    @output
    @render.ui
    def field_result():
        if not signed_in():
            return None
        kind = input.field_feature()
        plant, leaf, leaves, entries = context()
        if not plant:
            return None
        owned = records(
            entries,
            kind,
            plant,
            leaf if kind in {"forecast", "milestone", "loss"} else None,
        )
        if kind in {"forecast", "next"} and leaf:
            actual, damaged = split_at_damage(
                service.get_active_measurements(identity.owner(), leaf["id"])
            )
            if damaged:
                return ui.p(
                    "Tip damage recorded. Check the Dashboard for the remaining-blade forecast and continue measuring to the broken edge."
                )
            if kind == "forecast":
                return forecast_table(leaf, entries)
            return ui.p(next_measurement(leaf, actual))
        if kind == "detective" and leaf:
            owner = identity.owner()
            signals = anomalies(
                leaf, leaves, service.get_active_measurements(owner, leaf["id"])
            )
            data = service.get_dashboard(owner, leaf["id"])
            relevant = [
                item
                for item in data["care"]
                if not leaf["emergence"]
                or leaf["emergence"] - 14 * DAY
                <= item["starts_at"]
                <= (leaf["stable_at"] or datetime.now(UTC))
            ]
            return ui.div(
                ui.tags.ul(*(ui.tags.li(signal) for signal in signals)),
                table(
                    ["Date", "Care event", "Note"],
                    [
                        [
                            f"{row['starts_at']:%Y-%m-%d}",
                            row["category"],
                            row["notes"] or "—",
                        ]
                        for row in relevant
                    ],
                ),
            )
        if kind == "replay" and leaf:
            primary, other = replay_photos()
            if not primary:
                return ui.p("Add photos to this leaf to build a replay.")
            index = input.field_frame() if len(primary) > 1 else 1
            selected = primary[min(max(0, (index or 1) - 1), len(primary) - 1)]
            day = age(selected)
            match = (
                min(other, key=lambda item: abs(age(item) - day))
                if other and day is not None
                else None
            )

            def frame(item):
                d = age(item)
                return ui.tags.figure(
                    img(item, True),
                    ui.tags.figcaption(
                        f"Leaf {item['number']} · "
                        + (
                            f"Day {d:.1f}"
                            if d is not None
                            else f"{chronological(item):%Y-%m-%d} · age unknown"
                        )
                    ),
                )

            return ui.div(
                frame(selected), frame(match) if match else None, class_="field-photos"
            )
        if kind == "card":
            photos_to_share = photos_for_card()
            if not photos_to_share:
                return ui.p("Confirm final lengths to preview your share card.")
            return ui.div(
                ui.p(
                    "Preview. The export uses a shared scale for photos calibrated in Leaf Fingerprints. Other photos are individually fitted."
                ),
                ui.div(
                    *(
                        ui.tags.figure(
                            img(photo) if photo else None,
                            ui.tags.figcaption(
                                f"Leaf {item['number']} · {card_detail(item)}"
                            ),
                        )
                        for item, photo, _ in photos_to_share
                    ),
                    class_="field-photos",
                ),
            )
        if kind == "yearbook":
            count, biggest, blooms, pause = yearbook_data()
            return ui.div(
                ui.h3("Past 365 days"),
                table(
                    [
                        "Completed leaves",
                        "Largest leaf",
                        "Spathe openings",
                        "Longest emergence gap",
                    ],
                    [
                        [
                            count,
                            f"{biggest:.2f} in" if biggest else "—",
                            blooms,
                            f"{pause:.0f} days" if pause else "—",
                        ]
                    ],
                ),
                ui.div(
                    *(
                        img(item)
                        for item in sorted(gallery(), key=chronological)[
                            :: max(1, len(gallery()) - 1)
                        ][:2]
                    ),
                    class_="field-photos",
                ),
            )
        if kind == "trial":
            chosen = input.field_trial_choice()
            trial = next((row for row in owned if str(row["id"]) == chosen), None)
            if not trial:
                return ui.p("Save a change and outcome before comparing cycles.")
            from .db import transaction

            owner = identity.owner()
            with transaction(service.engine, owner, snapshot=True) as conn:
                trial_leaves = service._records(
                    conn, owner, "leaves", "ORDER BY emergence"
                )
                changes = service._records(
                    conn, owner, "care_events", "ORDER BY starts_at"
                )
            groups = trial_points(trial, trial_leaves, changes)
            maximum = max(
                (value for points in groups.values() for _, value, _ in points),
                default=1,
            )
            return ui.div(
                ui.h3(trial["attributes"]["title"]),
                ui.p(
                    f"Primary outcome: {TRIAL_OUTCOMES[trial['attributes']['outcome']]}. Only confirmed cycles are included. Other care changes may affect the result."
                ),
                *(
                    ui.div(
                        ui.h4(group),
                        ui.p("No qualifying cycles yet")
                        if not points
                        else ui.tags.ul(
                            *(
                                ui.tags.li(
                                    f"Leaf {number} · {value:.2f}",
                                    ui.tags.meter(min=0, max=maximum, value=value),
                                    f" · care: {events}" if events else "",
                                )
                                for number, value, events in points
                            )
                        ),
                    )
                    for group, points in groups.items()
                ),
            )
        if kind in COMMUNITY:
            choice = input.field_group()
            if not choice:
                return ui.p(
                    "Contribute a qualifying leaf to view the group’s aggregate."
                )
            owned_record = next(
                (row for row in records(entries, kind) if str(row["id"]) == choice),
                None,
            )
            if not owned_record:
                return None
            data = owned_record["attributes"]
            chosen_setup = input.field_filter()
            result = field.results(identity.owner(), kind, data["group"], chosen_setup)
            if not result:
                return ui.p(
                    f"Results appear once {'three' if kind == 'cohort' else 'ten'} growers have contributed to this group and filter."
                )
            unit = "days" if kind == "study" else "in"
            return table(
                ["Your contribution", "Growers", "Leaves", "Median", "Middle 50%"],
                [
                    [
                        f"{data['value']:.2f} {unit}",
                        result["growers"],
                        result["leaves"],
                        f"{result['median']:.2f} {unit}",
                        f"{result['low']:.2f}–{result['high']:.2f} {unit}",
                    ]
                ],
            )
        if kind == "shelf":
            moves = records(entries, "shelf")
            names = {str(item["id"]): item["display_name"] for item in plants()}
            locs = {}
            for row in moves:
                if row["attributes"]["mode"] == "Plant move":
                    locs.setdefault(row["plant_id"], row["attributes"]["title"])
            return ui.div(
                ui.h3("Current locations"),
                table(
                    ["Plant", "Shelf"],
                    [
                        [names[str(key)], value]
                        for key, value in locs.items()
                        if str(key) in names
                    ],
                ),
                ui.h3("Where these leaves emerged"),
                table(
                    [
                        "Leaf",
                        "Shelf at emergence",
                        "Most recent shelf readings at emergence",
                    ],
                    [
                        [
                            f"Leaf {item['number']}",
                            location_for(item, moves),
                            readings(shelf_reading(item, moves)),
                        ]
                        for item in leaves
                        if item["emergence"]
                    ],
                ),
                ui.h3("Shelf history"),
                table(
                    ["Date", "Shelf", "Record", "Conditions"],
                    [
                        [
                            f"{row['recorded_at']:%Y-%m-%d}",
                            row["attributes"]["title"],
                            row["attributes"]["mode"],
                            readings(row["attributes"]),
                        ]
                        for row in moves[:40]
                    ],
                ),
            )
        if kind == "roots":
            return (
                ui.div(
                    *(
                        ui.tags.figure(
                            img(photo),
                            ui.tags.figcaption(
                                f"{row['recorded_at']:%Y-%m-%d} · {row['attributes']['notes']}",
                                ui.p(root_followup(row, leaves)),
                            ),
                        )
                        for row in owned
                        for photo in gallery()
                        if str(photo["id"]) == row["attributes"]["photo"]
                    ),
                    class_="field-photos",
                )
                if owned
                else ui.p("Attach a root photo to start a root timeline.")
            )
        if kind == "outline":
            saved = records(entries, "outline", plant)

            def comparison(row):
                data = row["attributes"]
                points = " ".join(
                    f"{x * 160:.2f},{y * 160 * data['aspect']:.2f}"
                    for x, y in data["trace"]
                )
                # These coordinate strings are derived exclusively from validated finite numbers.
                drawing = ui.HTML(
                    f'<svg viewBox="0 0 160 {160 * data["aspect"]:.2f}" role="img" aria-label="Saved outline"><polygon points="{points}" fill="#9fc8ac" stroke="#234d3c"/></svg>'
                )
                number = next(
                    (item["number"] for item in leaves if item["id"] == row["leaf_id"]),
                    "—",
                )
                return ui.tags.figure(
                    drawing,
                    ui.tags.figcaption(
                        f"Leaf {number} · {data['length_cm']:.1f} cm tip–sinus · {data['lobe_span_cm']:.1f} cm lobe span · {data['area_cm2']:.0f} cm²"
                    ),
                )

            return (
                ui.div(*(comparison(row) for row in saved[:12]), class_="field-photos")
                if saved
                else ui.p("Save a trace to compare blade shapes.")
            )
        if kind == "model" and leaf:
            measurements, scores, widths = model_rows(leaf)
            included = (
                leaves
                if input.field_incomplete()
                else [
                    item
                    for item in leaves
                    if item["status"] in {"length_stable", "hardened"}
                    and item["final_quality"] == "observed"
                ]
            )
            finished = sum(
                item["status"] in {"length_stable", "hardened"}
                and item["final_quality"] == "observed"
                for item in included
            )
            cycle_values = []
            for item in included:
                if item["final_quality"] == "observed" and item["status"] in {
                    "length_stable",
                    "hardened",
                }:
                    cycle_values.append(float(item["final"]))
                else:
                    cycle_readings = service.get_active_measurements(
                        identity.owner(), item["id"]
                    )
                    if cycle_readings:
                        cycle_values.append(
                            max(float(row["length_in"]) for row in cycle_readings)
                        )
            outcome = f"{median(cycle_values):.2f} in" if cycle_values else "—"
            return ui.div(
                ui.p(
                    f"{len(included)} cycles included · {finished} with confirmed final length. {len(measurements)} current readings for this leaf."
                ),
                ui.p(
                    f"Median maximum blade length across included cycles ({len(cycle_values)} with a reading): {outcome}. Incomplete cycles use their largest measurement to date."
                ),
                ui.h3("Current measurements"),
                table(
                    ["Observed", "Length (in)", "Width (in)", "Quality"],
                    [
                        [
                            row["observed_at"].isoformat(),
                            float(row["length_in"]),
                            row.get("width_in"),
                            row["quality"],
                        ]
                        for row in measurements
                    ],
                ),
                forecast_table(leaf, entries),
                ui.h3("Archived width forecasts"),
                table(
                    [
                        "Issued",
                        "Next width (in)",
                        "Final width (in)",
                        "Paired readings",
                    ],
                    [
                        [
                            row["issued_at"].isoformat(),
                            row["projection"]["next"],
                            row["projection"]["final"],
                            row["projection"]["pairs"],
                        ]
                        for row in widths
                    ],
                )
                if widths
                else ui.p("No archived width forecasts."),
                ui.h3("Forecast errors"),
                table(
                    ["Target", "Predicted", "Observed", "Signed error"],
                    workbench_scores(scores),
                ),
            )
        if kind in {"milestone", "cross", "loss", "passport"}:
            labels = {str(item["id"]): item["display_name"] for item in plants()}
            if kind == "cross":
                owned += [
                    row
                    for row in records(entries, kind)
                    if row["plant_id"] != plant["id"]
                    and row["attributes"].get("seedling") == str(plant["id"])
                ]
            if not owned:
                return ui.p("No records for this selection yet.")
            attachments = (
                {str(photo["id"]): photo for photo in gallery()}
                if kind in {"passport", "milestone"}
                else {}
            )
            return ui.div(
                table(
                    ["Recorded", "Details", "Notes"],
                    [
                        [
                            f"{row['recorded_at']:%Y-%m-%d %H:%M} UTC",
                            entry_details(row["attributes"], labels),
                            row["attributes"].get("notes") or "—",
                        ]
                        for row in owned
                    ],
                ),
                ui.div(
                    *(
                        ui.tags.figure(
                            img(photo),
                            ui.tags.figcaption(f"{row['recorded_at']:%Y-%m-%d}"),
                        )
                        for row in owned
                        if (photo := attachments.get(row["attributes"].get("photo")))
                    ),
                    class_="field-photos",
                ),
            )
        return None

    def format_download():
        return {
            "passport": "leaflab-passport.json",
            "model": "leaflab-workbench.csv",
        }.get(input.field_feature(), "leaflab-growth.png")

    @output
    @render.download_button(filename=format_download)
    def field_download():
        try:
            owner = identity.owner()
        except AuthError:
            raise HTTPException(401, "Sign in to export") from None
        plant, leaf, leaves, entries = context()
        kind = input.field_feature()
        if not plant or kind not in {"card", "yearbook", "passport", "model"}:
            raise HTTPException(400, "Select an exportable view")
        if kind == "passport":
            passport = records(entries, kind, plant)
            values = (
                passport[0]["attributes"]
                if passport and input.field_include_provenance()
                else {}
            )
            summary = "; ".join(
                f"Leaf {item['number']}: {card_detail(item)}"
                for item in leaves[:20]
                if item["final_quality"] == "observed"
                and item["final"]
                and item["status"] != "aborted"
            )
            result = {
                "format": "leaflab-passport-v1",
                "species": plant["species"],
                "summary": summary,
                "provenance": {
                    key: values.get(key, "")
                    for key in ("source", "parentage", "propagation")
                },
            }
            if (
                passport
                and input.field_include_photo()
                and passport[0]["attributes"].get("photo")
                and identity.tokens
            ):
                attached = identifier(passport[0]["attributes"]["photo"], "a photo")
                content = photos.get(
                    owner, identity.tokens["access_token"], attached, True
                )
                if content:
                    result["photo_jpeg"] = base64.b64encode(content).decode("ascii")
            return (json_data(result).encode(),)
        if kind == "model":
            if not leaf:
                raise HTTPException(400, "Select a leaf")
            measurements, scores, widths = model_rows(leaf)
            from io import StringIO

            stream = StringIO(newline="")
            writer = csv.writer(stream)
            writer.writerow(
                [
                    "kind",
                    "time",
                    "length_in",
                    "width_in",
                    "actual_in",
                    "signed_error_in",
                ]
            )
            writer.writerows(
                (
                    "measurement",
                    row["observed_at"].isoformat(),
                    row["length_in"],
                    row.get("width_in"),
                    "",
                    "",
                )
                for row in measurements
            )
            writer.writerows(
                ("forecast_score", time, predicted, "", observed, error)
                for time, predicted, observed, error in workbench_scores(scores)
            )
            writer.writerows(
                (
                    "final_width_forecast",
                    row["issued_at"].isoformat(),
                    "",
                    row["projection"]["final"],
                    "",
                    "",
                )
                for row in widths
            )
            return (stream.getvalue().encode(),)

        def load(photo):
            return (
                photos.get(owner, identity.tokens["access_token"], photo["id"], True)
                if photo and identity.tokens
                else None
            )

        title = FEATURES[kind]
        suffix = plant["species"][:140] if input.field_include_species() else ""
        if kind == "card":
            selected = photos_for_card()
            cards = [
                (
                    f"Leaf {item['number']}",
                    card_detail(item),
                    load(photo) if input.field_include_photos() else None,
                )
                for item, photo, _ in selected
            ]
            calibration = [scale for _, _, scale in selected]
            note = (
                "Calibrated photos share a scale; other photos are individually fitted"
                if any(calibration)
                else "Photos are individually fitted"
            )
            if not input.field_include_photos():
                note = "Photos omitted"
            conditions_note = ""
            if input.field_include_conditions():
                from .db import transaction

                with transaction(service.engine, owner) as conn:
                    conditions = service._records(
                        conn,
                        owner,
                        "care_events",
                        "AND plant_id=:p AND category='growing conditions' ORDER BY starts_at DESC LIMIT 1",
                        p=plant["id"],
                    )
                if conditions:
                    conditions_note = condition_label(conditions[0]["attributes"])
            suffix = " · ".join(filter(None, (suffix, conditions_note)))
            return (
                share_card(
                    title, cards, " · ".join(filter(None, (suffix, note))), calibration
                ),
            )
        count, biggest, blooms, pause = yearbook_data()
        available = sorted(gallery(), key=chronological)
        old, new = (available[0], available[-1]) if available else (None, None)
        return (
            share_card(
                title,
                [
                    (
                        "Earlier",
                        f"{chronological(old):%Y-%m-%d}" if old else "",
                        load(old) if input.field_include_photos() else None,
                    ),
                    (
                        "Latest",
                        f"{chronological(new):%Y-%m-%d}" if new else "",
                        load(new) if input.field_include_photos() else None,
                    ),
                    (
                        f"{count} finished leaves",
                        f"{biggest:.2f} in max · {blooms} blooms · {pause:.0f} d gap",
                        None,
                    ),
                ],
                suffix or "Past 365 days",
            ),
        )


def workbench_scores(scores):
    return [
        [
            row["target"].isoformat()
            if row["target"]
            else row["actual_at"].isoformat(),
            float(row["prediction"]),
            float(row["actual"]),
            float(row["prediction"] - row["actual"]),
        ]
        for row in scores
    ]


def entry_details(sample, labels):
    fields = (
        "stage",
        "title",
        "source",
        "parentage",
        "propagation",
        "transferred_summary",
    )
    parts = [sample[key] for key in fields if sample.get(key)]
    for key, name in (("pollen_parent", "Pollen parent"), ("seedling", "Seedling")):
        if sample.get(key) in labels:
            parts.append(f"{name} · {labels[sample[key]]}")
    return " · ".join(parts)


def root_followup(record, leaves):
    later = [
        item
        for item in leaves
        if item["emergence"] and item["emergence"] >= record["recorded_at"]
    ]
    if not later:
        return "No later emergence recorded."
    item = min(later, key=lambda item: item["emergence"])
    days = (item["emergence"] - record["recorded_at"]) / DAY
    final = (
        f" · {float(item['final']):.2f} in final"
        if item["final_quality"] == "observed" and item["final"]
        else ""
    )
    return f"Next: Leaf {item['number']} · emerged {days:.1f} days later{final}"


def location_for(leaf, moves):
    return next(
        (
            row["attributes"]["title"]
            for row in moves
            if row["plant_id"] == leaf["plant_id"]
            and row["attributes"]["mode"] == "Plant move"
            and row["recorded_at"] <= leaf["emergence"]
        ),
        "—",
    )


def shelf_reading(leaf, moves):
    location = location_for(leaf, moves)
    return next(
        (
            row["attributes"]
            for row in moves
            if row["attributes"]["mode"] == "Shared conditions"
            and row["attributes"]["title"] == location
            and row["recorded_at"] <= leaf["emergence"]
        ),
        {},
    )


def readings(values):
    return (
        " · ".join(
            f"{values[key]:g} {unit}"
            for key, unit in [
                ("temperature_c", "°C"),
                ("humidity", "% RH"),
                ("ppfd", "µmol/m²/s"),
            ]
            if key in values
        )
        or "—"
    )
