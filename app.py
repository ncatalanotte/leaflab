import json
from collections import Counter
from datetime import UTC, datetime
from datetime import date as calendar_date
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import plotly
from htmltools import HTMLDependency
from shiny import App, reactive, render, ui
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException
from starlette.responses import Response

from leaflab.auth import AuthError, Identity
from leaflab.beta import CONSENT_TEXT, CONSENT_VERSION, Beta
from leaflab.blade_profiles import BLADE_PROFILES, BLADE_SHAPE_CHOICES
from leaflab.chop_ui import chop_form
from leaflab.collection_records import (
    VARIEGATION,
    CollectionRecords,
    collection_genus,
    is_monstera,
    label_code,
    size_text,
    species_name,
)
from leaflab.collection_ui import (
    label_preview,
    pot_event_fields,
    pot_inputs,
    pot_values,
    print_labels_panel,
    propagation_panel,
    record_for,
    scan_button,
    scanner_panel,
)
from leaflab.collection_ui import options as record_options
from leaflab.collection_ui import register as register_records
from leaflab.config import Config
from leaflab.db import engine_for
from leaflab.diagnostics import replay_fit, revision_reasons
from leaflab.domain import DomainError, local_time, split_at_damage
from leaflab.field_ui import panel as field_panel
from leaflab.field_ui import register as register_field
from leaflab.forecast_bands import forecast_bands
from leaflab.insights import (
    all_leaves,
    benchmarks,
    condition_label,
    conditions,
    expanding_leaves,
)
from leaflab.leaf_trace import (
    PAINT_LAYERS,
    SHARED_OUTLINE_PREFIX,
    VARIEGATION_COLORS,
    effective_outline,
    latest_outline_source,
    outline_species_key,
    paint_layer_label,
    reviewed_trace,
    selected_paint_color,
)
from leaflab.model import curve, metrics
from leaflab.model_v2 import VERSION as FORECAST_VERSION
from leaflab.photos import Photos
from leaflab.presentation import (
    blade_width_plot,
    comparison_curves,
    comparison_plot,
    date,
    datetime_field,
    elapsed,
    fmt,
    interpolate,
    local_now,
    plot,
    residual_plot,
    residual_values,
    table,
)
from leaflab.scoring import assessment
from leaflab.service import DAY, TABLES, Service, export_csv, json_data
from leaflab.specimen_plate import plate, shared_plate_scale
from leaflab.width import measured_widths

config = Config.load()
service = Service(engine_for(config.database))
collection_records = CollectionRecords(service)
photos = Photos(service.engine, config.auth_url, config.auth_key)
beta = Beta(service.engine, config)
app_ui = ui.page_fluid(
    HTMLDependency(
        "leaflab-plotly",
        plotly.__version__,
        source={"package": "plotly", "subdir": "package_data"},
        script={"src": "plotly.min.js"},
    ),
    ui.tags.link(rel="stylesheet", href="styles.css"),
    ui.tags.script(src="time-input.js", defer=True),
    ui.tags.script(src="charts.js", defer=True),
    ui.tags.script(src="collection.js", defer=True),
    ui.tags.script(src="vendor/zxing-browser-0.1.5.min.js", defer=True),
    ui.tags.script(src="labels.js", defer=True),
    ui.tags.script(src="field-trace.js", defer=True),
    ui.tags.script(src="leaf-outline.js", type="module"),
    ui.tags.script(src="beta-auth.js", defer=True) if config.captcha_site_key else None,
    ui.tags.script(
        src="https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=leafLabTurnstileReady",
        defer=True,
    )
    if config.captcha_site_key
    else None,
    ui.tags.meta(name="viewport", content="width=device-width, initial-scale=1"),
    ui.tags.header(
        ui.tags.button(
            ui.span(class_="brand-icon", aria_hidden="true"),
            ui.span("LeafLab"),
            type="button",
            class_="brand",
            aria_label="LeafLab Collection",
            data_journal_route="collection",
            data_journal_value="",
        ),
        ui.div(
            ui.span("Aroid growth journal", class_="tagline"),
            ui.output_ui("header_tools"),
            class_="masthead-actions",
        ),
        class_="masthead",
    ),
    ui.tags.main(
        ui.output_ui("shell"), ui.output_text("notice", inline=True), class_="workspace"
    ),
    title="LeafLab",
)


def blade_shape_picker(input_id, selected="standard"):
    previews = {
        "standard": (
            "M .5 0 Q 0 0 0 .43 Q 0 .72 .5 1 Q 1 .72 1 .43 Q 1 0 .5 0 Z",
            0.48,
            0,
        ),
        **{
            name: (profile.path, profile.width_ratio, profile.lobe_height)
            for name, profile in BLADE_PROFILES.items()
        },
    }
    return ui.TagList(
        ui.input_select(
            input_id, "Leaf outline", BLADE_SHAPE_CHOICES, selected=selected
        ),
        *(
            ui.panel_conditional(
                f"input.{input_id} === '{name}'",
                ui.Tag(
                    "svg",
                    {
                        "viewBox": f"-0.05 {-lobes - 0.05} {ratio + 0.1} {1.1 + lobes}",
                        "width": 80,
                        "height": 80,
                        "aria-hidden": "true",
                        "class": "blade-shape-preview",
                    },
                    ui.Tag("path", {"d": path, "transform": f"scale({ratio} 1)"}),
                ),
            )
            for name, (path, ratio, lobes) in previews.items()
        ),
    )


LEAF_OPENING_FIELDS = {
    "fenestrations_left": "Left inner fenestrations",
    "fenestrations_right": "Right inner fenestrations",
    "edge_splits_left": "Left edge splits",
    "edge_splits_right": "Right edge splits",
}


def fenestration_fields(prefix, leaf=None):
    leaf = leaf or {}
    return ui.TagList(
        ui.p(
            "Orient the blade with the attachment at the top and tip pointing down. "
            "Inner fenestrations are enclosed holes. Edge splits open to the margin. "
            "Enter 0 when there are none, or leave the count blank if unknown."
        ),
        *(
            ui.input_text(
                f"{prefix}_{key}",
                label,
                value="" if (value := leaf.get(key)) is None else str(value),
            )
            for key, label in LEAF_OPENING_FIELDS.items()
        ),
    )


def variegation_tools(prefix):
    return ui.tags.div(
        ui.tags.label("Variegation color", for_=f"{prefix}-variegation-color"),
        ui.tags.select(
            ui.tags.option("None recorded", value=""),
            *(
                ui.tags.option(label, value=color)
                for label, color in VARIEGATION_COLORS.items()
            ),
            id=f"{prefix}-variegation-color",
            class_="form-select",
            data_paint_color="",
        ),
        ui.tags.label("Variegation brush", for_=f"{prefix}-variegation-tool"),
        ui.tags.select(
            *(
                ui.tags.option(
                    paint_layer_label(style), value=style, data_paint_value=value
                )
                for value, style in PAINT_LAYERS.items()
            ),
            ui.tags.option("Erase", value="erase", data_paint_value=0),
            id=f"{prefix}-variegation-tool",
            class_="form-select",
            data_paint_mode="",
        ),
        hidden=True,
        data_variegation_tools="",
    )


def trace_brush(prefix):
    return ui.TagList(
        ui.tags.label("Brush size", for_=f"{prefix}-outline-brush"),
        ui.tags.input(
            id=f"{prefix}-outline-brush", type="range", min=2, max=42, value=10
        ),
    )


def trace_viewport(prefix, *, saved=False):
    return ui.tags.div(
        ui.div(
            ui.tags.label("Zoom", for_=f"{prefix}-outline-zoom"),
            ui.tags.input(
                id=f"{prefix}-outline-zoom",
                type="range",
                min=100,
                max=400,
                value=100,
                step=25,
                data_trace_zoom="",
            ),
            ui.tags.output(
                "100%", for_=f"{prefix}-outline-zoom", data_trace_zoom_label=""
            ),
            ui.tags.button(
                "Pan image",
                type="button",
                class_="btn",
                aria_pressed="false",
                data_trace_pan="",
            ),
            ui.tags.button(
                "Only show outline",
                type="button",
                class_="btn",
                aria_pressed="false",
                data_trace_preview="",
                disabled=True,
            )
            if not saved
            else None,
            class_="trace-view-tools",
        ),
        ui.tags.div(
            ui.tags.canvas(
                aria_label="Saved blade trace"
                if saved
                else "Leaf photo and trace preview",
            ),
            class_="trace-viewport",
            role="region",
            aria_label="Trace image",
            tabindex=0,
        ),
        data_trace_view="",
        hidden=True,
    )


def leaf_outline_choices(source=None, shared=None):
    choices = {"inherit": "Use the plant default"}
    if source:
        choices["saved_trace"] = f"Saved plant outline · Leaf {source['number']}"
    return {
        **choices,
        **(shared or {}),
        **BLADE_SHAPE_CHOICES,
        "photo": "Trace from photo",
    }


def leaf_outline_picker(prefix):
    return ui.TagList(
        ui.input_select(
            f"{prefix}_leaf_outline",
            "Leaf outline",
            leaf_outline_choices(),
        ),
        ui.panel_conditional(
            f"input.{prefix}_leaf_outline === 'saved_trace' || (input.{prefix}_leaf_outline || '').startsWith('{SHARED_OUTLINE_PREFIX}')",
            ui.p("This copies the saved shape and uses this leaf’s measurements."),
        ),
        ui.panel_conditional(
            f"input.{prefix}_leaf_outline === 'photo'",
            ui.tags.div(
                ui.tags.button(
                    "Choose leaf photo",
                    type="button",
                    class_="btn",
                    data_choose_outline_photo="",
                ),
                ui.tags.span(data_outline_file_host=""),
                ui.p(
                    "The photo stays in your browser. Add points first, then paint or erase any remaining errors. Mark the blade attachment and tip before confirming."
                ),
                ui.tags.label("Trace tool", for_=f"{prefix}-outline-tool"),
                ui.tags.select(
                    *(
                        ui.tags.option(label, value=value)
                        for value, label in (
                            ("keep", "Add a leaf point"),
                            ("remove", "Add a background point"),
                            ("paint", "Paint leaf"),
                            ("erase", "Erase leaf"),
                            ("attachment", "Mark attachment"),
                            ("tip", "Mark tip"),
                        )
                    ),
                    id=f"{prefix}-outline-tool",
                    class_="form-select",
                ),
                variegation_tools(prefix),
                trace_brush(prefix),
                trace_viewport(prefix),
                ui.tags.p(role="status"),
                ui.tags.button(
                    "Confirm outline",
                    type="button",
                    class_="btn",
                    data_confirm_outline="",
                    disabled=True,
                ),
                ui.tags.button(
                    "Reset trace", type="button", class_="btn", data_reset_outline=""
                ),
                ui.tags.button(
                    "Edit outline",
                    type="button",
                    class_="btn",
                    data_edit_outline="",
                    hidden=True,
                ),
                ui.tags.div(
                    ui.tags.p(data_fenestration_hint="", role="status"),
                    ui.tags.button(
                        "Use suggested counts",
                        type="button",
                        class_="btn",
                        data_use_fenestrations="",
                    ),
                    data_fenestration_suggestion="",
                    hidden=True,
                ),
                data_leaf_outline=prefix,
                class_="leaf-outline-editor",
            ),
        ),
    )


def server(input, output, session):
    identity = Identity(config, beta.admits)
    pending_code = reactive.value(None)
    signed_in = reactive.value(False)
    revision = reactive.value(0)
    request = reactive.value(uuid4())
    request_payload = reactive.value(None)
    plant_choice = reactive.value("")
    species_choice = reactive.value("")
    pot_choice = reactive.value("")
    prop_choice = reactive.value("")
    leaf_choice = reactive.value("")
    last_uploaded_file = reactive.value(None)
    historical_request = reactive.value((None, uuid4()))
    quick_request = reactive.value(None)
    quick_context = reactive.value(("", "", None))

    session.on_ended(identity.close)

    def invalidate():
        revision.set(revision.get() + 1)

    def action(function, success):
        try:
            function(identity.owner())
        except AuthError:
            signed_in.set(False)
            set_notice("Sign in to continue")
        except (ValueError, KeyError, ZoneInfoNotFoundError) as error:
            set_notice(
                str(error)
                if isinstance(error, DomainError)
                else "Check the form values and retry."
            )
        except SQLAlchemyError:
            set_notice(
                "Database unavailable or the record could not be saved. Your draft is still here. Retry."
            )
        else:
            set_notice(success)
            invalidate()
            return True
        return False

    @render.text
    def notice():
        return message.get()

    message = reactive.value("")

    # All operation feedback shares this value, including login and save outcomes.
    set_notice = message.set

    @reactive.calc
    def profile():
        revision.get()
        return service.profile(identity.owner())

    def zone():
        return profile().get("timezone", config.timezone)

    @reactive.calc
    def plants():
        revision.get()
        records = service.list_plants(identity.owner())
        names = [
            row["nickname"].strip() or species_name(row["species"]) for row in records
        ]
        counts = Counter(name.casefold() for name in names)
        return [
            dict(
                row,
                display_name=f"{name} · {label_code('PLT', row['id'])[-5:]}"
                if counts[name.casefold()] > 1
                else name,
            )
            for row, name in zip(records, names, strict=True)
        ]

    @reactive.calc
    def plant_labels():
        return {row["id"]: row["display_name"] for row in plants()}

    def leaf_label(leaf):
        return f"{plant_labels()[leaf['plant_id']]} · Leaf {leaf['number']}"

    @reactive.calc
    def collection_index():
        revision.get()
        return collection_records.index(identity.owner())

    def today():
        return datetime.now(UTC).astimezone(ZoneInfo(zone())).date()

    def journal_date(value):
        if not value.strip():
            return None
        civil = calendar_date.fromisoformat(value.strip())
        if civil > today():
            raise DomainError("Enter a date at or before today.")
        return local_time(f"{civil.isoformat()}T00:00", zone(), 0)

    @reactive.calc
    def selected_plant():
        options = plants()
        selected = plant_choice.get()
        return selected if any(str(row["id"]) == selected for row in options) else ""

    @reactive.calc
    def variegation_color():
        plant = (
            next((row for row in plants() if str(row["id"]) == selected_plant()), None)
            if signed_in()
            else None
        )
        if not plant or not is_monstera(plant["species"]):
            return None
        return {
            "White variegation": "#f4efd7",
            "Yellow variegation": "#f4d77f",
            "Mint variegation": "#bde5b5",
            "Other variegation": "#f4efd7",
        }.get(plant["variegation"])

    @reactive.effect
    async def update_variegation_brush():
        await session.send_custom_message(
            "leaflab.variegationColor", variegation_color() or ""
        )

    @reactive.calc
    def leaves():
        return (
            service.leaves(identity.owner(), selected_plant())
            if selected_plant()
            else []
        )

    @reactive.calc
    def saved_outline_source():
        return latest_outline_source(leaves())

    @reactive.calc
    def shared_outline_options():
        target = record_for(plants(), selected_plant())
        if not target:
            return {}
        candidates = {
            plant["id"]: plant
            for plant in plants()
            if plant["id"] != target["id"]
            and outline_species_key(plant["species"])
            == outline_species_key(target["species"])
        }
        if not candidates:
            return {}
        # All candidates belong to the signed-in owner. Leave source traces with their plants.
        by_plant = {key: [] for key in candidates}
        for leaf in owned_leaves():
            if leaf["plant_id"] in by_plant:
                by_plant[leaf["plant_id"]].append(leaf)
        return {
            f"{SHARED_OUTLINE_PREFIX}{key}": (
                f"From {plant['display_name']} · Leaf {source['number']}"
            )
            for key, plant in candidates.items()
            if (source := latest_outline_source(by_plant[key]))
        }

    outline_choice_context = reactive.value(None)

    @reactive.effect
    def update_saved_outline_choices():
        if not signed_in():
            outline_choice_context.set(None)
            return
        source = saved_outline_source()
        shared = shared_outline_options()
        context = (
            selected_plant(),
            source["id"] if source else None,
            tuple(shared.items()),
        )
        with reactive.isolate():
            if outline_choice_context.get() == context:
                return
        outline_choice_context.set(context)
        choices = leaf_outline_choices(source, shared)
        for prefix in ("new", "historical"):
            ui.update_select(
                f"{prefix}_leaf_outline", choices=choices, selected="inherit"
            )

    @reactive.calc
    def selected_leaf():
        selected = leaf_choice.get()
        return selected if any(str(row["id"]) == selected for row in leaves()) else ""

    def route_button(
        label, destination, *, value="", class_="btn journal-link", **attrs
    ):
        return ui.tags.button(
            label,
            type="button",
            class_=class_,
            data_journal_route=destination,
            data_journal_value=value,
            **attrs,
        )

    @reactive.effect
    @reactive.event(input.journal_route)
    async def journal_route():
        if not signed_in():
            return
        event = input.journal_route()
        if not isinstance(event, dict):
            return
        destination, value = event.get("destination"), event.get("value")
        if event.get("labelAction"):
            ui.modal_remove()
        if destination == "collection":
            species_choice.set("")
            pot_choice.set("")
            plant_choice.set("")
            leaf_choice.set("")
        elif destination == "species":
            if not any(
                species_name(row["species"]).casefold() == value for row in plants()
            ):
                return
            species_choice.set(value)
            pot_choice.set("")
            plant_choice.set("")
            leaf_choice.set("")
        elif destination in {"pots", "pot", "add_plant_to_pot"}:
            if destination != "pots" and not record_for(
                collection_index()["pots"], value
            ):
                return
            pot_choice.set(value if destination != "pots" else "")
            species_choice.set("")
            plant_choice.set("")
            leaf_choice.set("")
            if destination == "add_plant_to_pot":
                ui.update_navset("navigation", selected="Collection")
                await session.send_custom_message("leaflab.openPlantForm", {})
            else:
                ui.update_navset("navigation", selected="Pots")
            return
        elif destination == "propagation":
            if value and not record_for(collection_index()["propagation"], value):
                return
            prop_choice.set(value or "")
            ui.update_navset("navigation", selected="Propagation")
            return
        elif destination in {"plant", "plant_measurement", "plant_start_leaf"}:
            plant = record_for(plants(), value)
            if not plant or (destination != "plant" and plant["archived"]):
                return
            plant_choice.set(value)
            pot_choice.set("")
            leaf_choice.set("")
            if destination == "plant_measurement":
                eligible = [
                    leaf for leaf in quick_leaves() if str(leaf["plant_id"]) == value
                ]
                expanding = [leaf for leaf in eligible if leaf["status"] == "expanding"]
                choices = expanding or eligible
                selected = str(choices[0]["id"]) if len(choices) == 1 else ""
                quick_context.set((value, selected, uuid4()))
                quick_request.set(None)
                ui.update_navset("navigation", selected="Quick measurement")
                return
            if destination == "plant_start_leaf":
                ui.update_navset("navigation", selected="Collection")
                await session.send_custom_message("leaflab.openNewLeafForm", {})
                return
        elif destination == "illustrated_leaf":
            leaf = record_for(owned_leaves(), value)
            if not leaf:
                return
            species_choice.set(species_name(leaf["species"]).casefold())
            plant_choice.set(str(leaf["plant_id"]))
            pot_choice.set("")
            leaf_choice.set(value)
            ui.update_navset("navigation", selected="Dashboard")
            return
        elif destination in {"leaf", "log_leaf"}:
            if not any(str(row["id"]) == value for row in leaves()):
                return
            leaf_choice.set(value)
            ui.update_navset(
                "navigation",
                selected="Log" if destination == "log_leaf" else "Dashboard",
            )
            return
        elif destination == "tool" and value in (
            "Compare",
            "Field Lab",
            "Settings",
            "Print Labels",
        ):
            ui.update_navset("navigation", selected=value)
            return
        elif destination == "history" and selected_leaf():
            ui.update_navset("navigation", selected="History")
            return
        elif (
            destination in {"cut_off", "undo_cut_off"}
            and value
            and value == selected_leaf()
        ):
            cut_off = destination == "cut_off"
            action(
                lambda owner: service.set_leaf_cut_off(owner, value, cut_off=cut_off),
                "Leaf marked as cut off." if cut_off else "Cut-off mark removed.",
            )
            return
        elif destination == "quick_measurement":
            quick_context.set((selected_plant(), selected_leaf(), uuid4()))
            quick_request.set(None)
            ui.update_navset("navigation", selected="Quick measurement")
            return
        elif destination == "measurement" and selected_leaf():
            ui.update_navset("navigation", selected="Log")
            return
        else:
            return
        ui.update_navset("navigation", selected="Collection")

    @render.ui
    def header_tools():
        if not signed_in():
            return None
        return ui.tags.details(
            ui.tags.summary("Tools"),
            ui.tags.nav(
                route_button("Compare", "tool", value="Compare", class_="btn"),
                route_button("Field Lab", "tool", value="Field Lab", class_="btn"),
                route_button("Propagation", "propagation", class_="btn"),
                route_button("Pots", "pots", class_="btn"),
                route_button(
                    "Print Labels", "tool", value="Print Labels", class_="btn"
                ),
                route_button("Settings", "tool", value="Settings", class_="btn"),
                ui.input_action_button("logout", "Sign out"),
                aria_label="LeafLab tools",
                class_="header-menu-items",
            ),
            class_="header-menu",
        )

    @render.ui
    def journal_context():
        if not signed_in() or not selected_plant():
            return None
        plant = next(row for row in plants() if str(row["id"]) == selected_plant())
        leaf = next(
            (row for row in leaves() if str(row["id"]) == selected_leaf()), None
        )
        return ui.tags.nav(
            route_button("All plants", "collection"),
            ui.span("/", aria_hidden="true"),
            route_button(
                species_name(plant["species"]),
                "species",
                value=species_name(plant["species"]).casefold(),
            ),
            ui.span("/", aria_hidden="true"),
            route_button(plant["display_name"], "plant", value=str(plant["id"])),
            ui.span("/", aria_hidden="true") if leaf else None,
            ui.span(f"Leaf {leaf['number']}", aria_current="page") if leaf else None,
            aria_label="Journal location",
            class_="journal-path",
        )

    @render.ui
    def collection_menu():
        if not signed_in():
            return None
        plant = next(
            (row for row in plants() if str(row["id"]) == selected_plant()), None
        )

        def add_option(label, form):
            return ui.tags.button(
                label,
                type="button",
                class_="btn collection-option",
                data_collection_form=form,
            )

        photo = (
            add_option("Photo", "collection_photo")
            if config.auth_url and plants()
            else None
        )
        return ui.tags.details(
            ui.tags.summary("Add", class_="btn primary"),
            ui.div(
                add_option("Plant", "collection_plant"),
                add_option("New leaf", "collection_leaf")
                if plant and not plant["archived"]
                else None,
                photo if not plant else None,
                route_button(
                    "Measurement", "quick_measurement", class_="btn collection-option"
                ),
                add_option("Hardened leaf", "collection_hardened")
                if plant and not plant["archived"]
                else None,
                photo if plant else None,
                class_="collection-options",
            ),
            id="collection_add",
        )

    @reactive.calc
    def dashboard_data():
        revision.get()
        leaf = selected_leaf()
        archive = input.archive_forecast() if "archive_forecast" in input else ""
        return service.get_dashboard(identity.owner(), leaf, archive) if leaf else None

    def rerun(owner, override=None):
        leaf = selected_leaf()
        preferred = profile().get("preferred_time", "21:30")
        result = service.run_forecast(
            owner, leaf, zone(), str(preferred), target=override
        )
        service.score_forecasts(owner, leaf)
        return result

    @reactive.effect
    @reactive.event(input.login)
    async def sign_in():
        scope = session.http_conn.scope
        peer = (scope.get("client") or ("",))[0]
        try:
            captcha = input.auth_captcha() if "auth_captcha" in input else None
            identity.login(input.email().strip(), input.password(), peer, captcha)
        except AuthError:
            set_notice("Sign-in failed")
        except SQLAlchemyError:
            identity.logout()
            set_notice("Sign-in is temporarily unavailable.")
        else:
            signed_in.set(True)
            set_notice("")
        finally:
            ui.update_text("password", value="")
            if config.captcha_site_key:
                await session.send_custom_message("leaflab.resetCaptcha", {})

    async def request_account_code(is_signup):
        if (
            signed_in()
            or not config.beta_enabled
            or (is_signup and not config.beta_signup)
        ):
            return
        email = input.email().strip()
        password = input.signup_password() if is_signup else None
        if not email or "@" not in email:
            set_notice("Enter your email address above.")
            return
        if password is not None and not 12 <= len(password.encode()) <= 72:
            set_notice("Choose a password between 12 and 72 bytes.")
            return
        try:
            captcha = input.auth_captcha() if "auth_captcha" in input else None
            identity.request_code(email, captcha, password)
        except AuthError as error:
            set_notice(str(error))
        else:
            pending_code.set((email, is_signup))
            set_notice("Enter the code from your email if it arrives.")
        finally:
            if is_signup:
                ui.update_text("signup_password", value="")
            if config.captcha_site_key:
                await session.send_custom_message("leaflab.resetCaptcha", {})

    @reactive.effect
    @reactive.event(input.create_account)
    async def create_account():
        await request_account_code(True)

    @reactive.effect
    @reactive.event(input.recover_account)
    async def recover_account():
        await request_account_code(False)

    @reactive.effect
    @reactive.event(input.resend_account)
    async def resend_account():
        pending = pending_code.get()
        if signed_in() or not pending or not config.beta_enabled:
            return
        email, is_signup = pending
        if is_signup and not config.beta_signup:
            return
        try:
            captcha = input.auth_captcha() if "auth_captcha" in input else None
            identity.request_code(email, captcha, resend_signup=is_signup)
        except AuthError as error:
            set_notice(str(error))
        else:
            set_notice("Code requested again. Use the latest email that arrives.")
        finally:
            if config.captcha_site_key:
                await session.send_custom_message("leaflab.resetCaptcha", {})

    @render.ui
    def account_code_form():
        pending = pending_code.get()
        if not pending or signed_in():
            return None
        email, is_signup = pending
        return ui.TagList(
            ui.p("Code requested for ", email),
            ui.input_text("account_code", "Email code"),
            ui.input_password("reset_password", "New password")
            if not is_signup
            else None,
            ui.input_action_button("confirm_account", "Verify code", class_="primary"),
            ui.input_action_button("resend_account", "Resend code"),
        )

    @reactive.effect
    @reactive.event(input.confirm_account)
    def confirm_account():
        pending = pending_code.get()
        if signed_in() or not pending:
            return
        email, is_signup = pending
        code = input.account_code().strip()
        if not code.isascii() or not code.isdigit() or not 6 <= len(code) <= 10:
            set_notice("Enter the numeric code from your email.")
            return
        password = input.reset_password() if not is_signup else None
        if password is not None and not 12 <= len(password.encode()) <= 72:
            set_notice("Choose a password between 12 and 72 bytes.")
            return
        try:
            identity.confirm_code(email, code, password)
        except AuthError as error:
            set_notice(str(error))
        except SQLAlchemyError:
            identity.logout()
            set_notice(
                "Account setup is temporarily unavailable. Try signing in again."
            )
        else:
            pending_code.set(None)
            signed_in.set(True)
            set_notice("Signed in.")

    @reactive.effect
    @reactive.event(input.logout)
    def sign_out():
        identity.logout()
        signed_in.set(False)
        pending_code.set(None)
        plant_choice.set("")
        species_choice.set("")
        pot_choice.set("")
        prop_choice.set("")
        leaf_choice.set("")
        request.set(uuid4())
        invalidate()
        set_notice("Signed out")

    @render.ui
    def shell():
        if not signed_in():
            form = ui.div(
                ui.h1("Your growing records"),
                ui.p(
                    "Sign in to track leaf expansion and review your forecasts.",
                    class_="login-description",
                ),
                ui.input_text("email", "Email", placeholder="you@example.com"),
                ui.input_password("password", "Password"),
                ui.div(id="auth_challenge", data_sitekey=config.captcha_site_key)
                if config.captcha_site_key
                else None,
                ui.input_action_button("login", "Sign in", class_="primary"),
                ui.tags.details(
                    ui.tags.summary("Create a beta account"),
                    ui.p(
                        "Enter your email above and choose a password of at least 12 characters."
                    ),
                    ui.input_password("signup_password", "Choose a password"),
                    ui.input_action_button("create_account", "Send signup code"),
                )
                if config.beta_signup
                else None,
                ui.tags.details(
                    ui.tags.summary("Forgot password"),
                    ui.p("Enter your email above to request a recovery code."),
                    ui.input_action_button("recover_account", "Send reset code"),
                )
                if config.beta_enabled
                else None,
                ui.tags.details(
                    ui.tags.summary("Privacy and account support"),
                    ui.p(
                        "Your plant journal and uploaded photos are private. You can export your records in Settings."
                    ),
                    ui.p(
                        "Research participation is optional. Each community contribution requires separate confirmation. Withdraw individual contributions in Field Lab or turn off participation in Settings."
                    ),
                    ui.p(
                        "For help or to request account deletion, email ",
                        config.privacy_contact,
                        ".",
                    ),
                )
                if config.privacy_contact
                else None,
                ui.output_ui("account_code_form") if config.beta_enabled else None,
                class_="login-panel",
            )
            return ui.div(
                ui.tags.figure(
                    ui.tags.img(
                        src="leaflab-botanical.webp",
                        alt="Silvery veins on a velvet Anthurium leaf",
                        width="960",
                        height="1200",
                        fetchpriority="high",
                    ),
                    ui.tags.figcaption(
                        ui.tags.em("Anthurium crystallinum"), " · Botanical study"
                    ),
                    class_="login-image",
                ),
                form,
                class_="login-layout",
            )
        return ui.TagList(
            ui.output_ui("journal_context"),
            ui.navset_hidden(
                ui.nav_panel(
                    "Collection",
                    ui.div(
                        ui.output_ui("collection_title"),
                        ui.div(
                            scan_button(),
                            ui.output_ui("collection_menu"),
                            class_="collection-heading-actions",
                        ),
                        class_="collection-heading",
                    ),
                    scanner_panel(),
                    ui.tags.details(
                        ui.tags.summary("Add a photo"),
                        ui.input_select(
                            "photo_plant", "Photo plant", {"": "Choose a plant"}
                        ),
                        ui.input_file(
                            "photo_file",
                            "Choose a photo",
                            accept=["image/*", ".heic", ".heif"],
                        ),
                        ui.input_text("photo_caption", "Caption (optional)"),
                        datetime_field("photo_captured", "Taken at (optional)"),
                        ui.input_select(
                            "photo_leaf", "Attach to a leaf (optional)", {"": "No leaf"}
                        ),
                        ui.input_select(
                            "photo_measurement",
                            "Attach to a measurement (optional)",
                            {"": "No measurement"},
                        ),
                        ui.input_action_button(
                            "upload_photo", "Upload photo", class_="primary"
                        ),
                        id="collection_photo",
                        hidden=True,
                    )
                    if config.auth_url
                    else None,
                    ui.tags.details(
                        ui.tags.summary("Start a leaf"),
                        ui.input_select(
                            "leaf_entry_mode",
                            "How are you starting this record?",
                            {
                                "emergence": "At emergence",
                                "estimated": "Already expanding · estimated emergence",
                                "unknown": "Already expanding · unknown emergence",
                            },
                        ),
                        ui.panel_conditional(
                            "input.leaf_entry_mode === 'emergence'",
                            ui.p(
                                "Day 0 is when the blade fully clears the cataphyll opening. "
                                "Measure blade base to tip, excluding the petiole, without unrolling it."
                            ),
                            datetime_field("emergence_time", "Emergence date and time"),
                            ui.input_select(
                                "emergence_precision",
                                "Time precision",
                                ["exact", "approximate", "date only"],
                            ),
                            ui.input_select(
                                "new_leaf_status",
                                "Initial stage",
                                ["expanding", "pre_emergence"],
                            ),
                            ui.input_text("initial", "Emergence length"),
                            ui.input_text(
                                "initial_width", "Emergence width (optional)"
                            ),
                        ),
                        ui.panel_conditional(
                            "input.leaf_entry_mode === 'estimated'",
                            ui.input_text(
                                "estimated_emergence",
                                "Estimated emergence date (YYYY-MM-DD)",
                            ),
                        ),
                        ui.panel_conditional(
                            "input.leaf_entry_mode === 'estimated' || input.leaf_entry_mode === 'unknown'",
                            ui.p(
                                "These dimensions are saved as a measurement taken now."
                            ),
                            ui.input_text(
                                "current_start_length", "Current blade length"
                            ),
                            ui.input_text(
                                "current_start_width", "Current blade width (optional)"
                            ),
                        ),
                        ui.input_select(
                            "initial_unit", "Emergence measurement unit", ["in", "cm"]
                        ),
                        leaf_outline_picker("new"),
                        ui.tags.details(
                            ui.tags.summary("Fenestration counts"),
                            fenestration_fields("new"),
                            id="new_fenestration_fields",
                        ),
                        ui.input_text_area("leaf_notes", "Context notes"),
                        ui.input_checkbox(
                            "simultaneous", "Allow another actively expanding leaf"
                        ),
                        ui.input_action_button(
                            "start_leaf", "Start leaf", class_="primary"
                        ),
                        id="collection_leaf",
                        hidden=True,
                    ),
                    ui.tags.details(
                        ui.tags.summary("Log a hardened leaf"),
                        leaf_outline_picker("historical"),
                        ui.tags.details(
                            ui.tags.summary("Fenestration counts"),
                            fenestration_fields("historical"),
                            id="historical_fenestration_fields",
                        ),
                        ui.input_checkbox("historical_removed", "Leaf was removed"),
                        ui.panel_conditional(
                            "input.historical_removed",
                            ui.p(
                                "Save a cut-off leaf in the sequence without recording dimensions."
                            ),
                        ),
                        ui.panel_conditional(
                            "!input.historical_removed",
                            ui.input_text("historical_length", "Final blade length"),
                            ui.input_text(
                                "historical_width", "Final blade width (optional)"
                            ),
                            ui.input_select(
                                "historical_unit", "Dimension unit", ["in", "cm"]
                            ),
                            ui.input_select(
                                "historical_quality",
                                "Dimension quality",
                                {"observed": "Measured", "approximate": "Approximate"},
                            ),
                        ),
                        ui.tags.details(
                            ui.tags.summary("Add known dates or notes"),
                            ui.input_text(
                                "historical_emergence", "Emergence date (YYYY-MM-DD)"
                            ),
                            ui.input_text(
                                "historical_stable", "Length stabilized (YYYY-MM-DD)"
                            ),
                            ui.input_text(
                                "historical_hardened", "Hardened on (YYYY-MM-DD)"
                            ),
                            ui.input_text_area("historical_notes", "Historical notes"),
                        ),
                        ui.input_action_button(
                            "save_hardened_leaf", "Save hardened leaf", class_="primary"
                        ),
                        id="collection_hardened",
                        hidden=True,
                    ),
                    ui.output_ui("active_checklist"),
                    ui.output_ui("collection"),
                    ui.tags.details(
                        ui.tags.summary("Add a plant"),
                        ui.input_text("species", "Scientific name"),
                        ui.input_text(
                            "nickname",
                            "Nickname",
                            placeholder="Optional",
                        ),
                        ui.output_ui("setup_pot_form"),
                        ui.input_text("common_name", "Common name"),
                        ui.input_text("cultivar", "Cultivar"),
                        ui.input_text("acquired", "Acquired date (YYYY-MM-DD)"),
                        ui.input_text("plant_medium", "Current medium"),
                        ui.input_select(
                            "plant_variegation", "Variegation", VARIEGATION
                        ),
                        blade_shape_picker("plant_blade_shape"),
                        ui.input_text("nursery_label", "Nursery label (optional)"),
                        ui.input_action_button(
                            "create_plant", "Add plant", class_="primary"
                        ),
                        id="collection_plant",
                        hidden=True,
                    ),
                ),
                ui.nav_panel(
                    "Dashboard",
                    ui.output_ui("dashboard"),
                    ui.div(
                        ui.tags.section(
                            ui.div(
                                ui.h2("Growth trajectory"),
                                ui.output_ui("archive_picker"),
                                class_="chart-heading",
                            ),
                            ui.output_ui("chart_controls"),
                            ui.div(
                                id="trajectory",
                                class_="leaf-chart",
                                aria_label="Leaf growth trajectory",
                            ),
                            class_="analysis-panel",
                        ),
                        ui.tags.section(
                            ui.div(ui.h2("Growth velocity"), class_="chart-heading"),
                            ui.div(
                                id="velocity",
                                class_="leaf-chart",
                                aria_label="Leaf growth velocity",
                            ),
                            class_="analysis-panel",
                        ),
                        class_="chart-grid",
                    ),
                    ui.tags.section(
                        ui.div(
                            ui.h2("Residual analysis"),
                            ui.input_select(
                                "residual_mode",
                                "Comparison",
                                {
                                    "baseline": "Historical baselines",
                                    "scored": "Scored forecasts",
                                },
                            ),
                            class_="chart-heading",
                        ),
                        ui.output_ui("residual_summary"),
                        ui.output_ui("model_diagnostics"),
                        ui.div(
                            id="residuals",
                            class_="leaf-chart",
                            aria_label="Growth residuals",
                        ),
                        class_="analysis-panel residual-panel",
                    ),
                    ui.output_ui("growth_metrics"),
                    ui.tags.section(
                        ui.h2("Blade width"),
                        ui.output_ui("width_summary"),
                        ui.div(
                            id="width_growth",
                            class_="leaf-chart",
                            aria_label="Blade width growth",
                        ),
                        class_="analysis-panel width-panel",
                    ),
                    ui.output_ui("photo_progression") if config.auth_url else None,
                    ui.output_ui("conditions_history"),
                    ui.output_ui("details"),
                    value="Dashboard",
                ),
                ui.nav_panel(
                    "Log", ui.div(ui.output_ui("measurement"), class_="journal-form")
                ),
                ui.nav_panel(
                    "Compare",
                    ui.h1("Compare leaves"),
                    ui.div(
                        ui.input_select("compare_a", "First leaf", {}),
                        ui.input_select("compare_b", "Second leaf", {}),
                        class_="comparison-selectors",
                    ),
                    ui.input_checkbox(
                        "compare_relative",
                        "Express growth relative to emergence size",
                    ),
                    ui.output_ui("comparison_notes"),
                    ui.div(
                        ui.tags.section(
                            ui.h2("Length"),
                            ui.div(id="compare_length", class_="leaf-chart"),
                            class_="analysis-panel",
                        ),
                        ui.tags.section(
                            ui.h2("Growth velocity"),
                            ui.div(id="compare_velocity", class_="leaf-chart"),
                            class_="analysis-panel",
                        ),
                        class_="chart-grid",
                    ),
                    ui.div(
                        ui.tags.section(
                            ui.h2("Width"),
                            ui.div(id="compare_width", class_="leaf-chart"),
                            class_="analysis-panel",
                        ),
                        ui.tags.section(
                            ui.h2("Width velocity"),
                            ui.div(id="compare_width_velocity", class_="leaf-chart"),
                            class_="analysis-panel",
                        ),
                        class_="chart-grid",
                    ),
                    ui.output_ui("species_benchmark"),
                ),
                field_panel(),
                propagation_panel(),
                print_labels_panel(),
                ui.nav_panel("Pots", ui.output_ui("pots_page")),
                ui.nav_panel(
                    "Quick measurement", ui.output_ui("quick_measurement_form")
                ),
                ui.nav_panel("History", ui.output_ui("history")),
                ui.nav_panel(
                    "Settings",
                    ui.h1("Settings"),
                    ui.output_ui("settings_form"),
                    ui.output_ui("research_form"),
                    ui.download_button("download_json", "Export full JSON"),
                    ui.download_button("download_zip", "Export CSV tables"),
                    ui.p(
                        "For account deletion or privacy questions, contact ",
                        config.privacy_contact,
                        ".",
                    )
                    if config.beta_enabled and config.privacy_contact
                    else None,
                ),
                id="navigation",
                selected="Collection",
            ),
        )

    register_records(
        input,
        output,
        session,
        signed_in,
        identity,
        collection_index,
        collection_records,
        plants,
        selected_plant,
        plant_choice,
        leaf_choice,
        species_choice,
        pot_choice,
        prop_choice,
        route_button,
        action,
        set_notice,
        today,
        service,
    )

    def serve_photo(request):
        try:
            owner = identity.owner()
        except AuthError:
            return Response(status_code=401, headers={"Cache-Control": "no-store"})
        try:
            photo = UUID(request.query_params["id"])
            content = (
                photos.get(
                    owner,
                    identity.tokens["access_token"],
                    photo,
                    request.query_params.get("size") != "full",
                )
                if identity.tokens
                else None
            )
        except (ValueError, KeyError, SQLAlchemyError):
            content = None
        return Response(
            content,
            status_code=200 if content else 404,
            media_type="image/jpeg",
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
            },
        )

    photo_route = session.dynamic_route("photo", serve_photo)
    register_field(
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
        bool(config.auth_url),
        beta,
    )

    def photo_image(photo, fallback, *, enlarge=True):
        thumbnail = ui.tags.img(
            src=f"{photo_route}&id={photo['id']}",
            alt=photo["caption"] or fallback,
            loading="lazy",
            class_="plant-photo",
        )
        if not enlarge:
            return thumbnail
        return ui.tags.a(
            thumbnail,
            href=f"{photo_route}&id={photo['id']}&size=full",
            target="_blank",
            rel="noopener noreferrer",
        )

    @render.ui
    def chop_node_photo():
        if not signed_in() or not config.auth_url:
            return None
        piece = record_for(collection_index()["propagation"], prop_choice())
        if not piece or not piece["chop_id"]:
            return None
        saved = photos.node_photos(identity.owner(), piece["id"])
        return ui.tags.details(
            ui.tags.summary("Node photos"),
            ui.div(
                *(photo_image(photo, "Cutting node") for photo in saved),
                class_="photo-gallery",
            ),
            ui.input_file(
                "chop_node_file",
                "Add a node photo",
                accept=["image/jpeg", "image/png", "image/webp"],
                multiple=False,
            ),
            ui.input_action_button("save_chop_node_photo", "Upload node photo"),
        )

    @reactive.effect
    @reactive.event(input.save_chop_node_photo)
    def save_chop_node_photo():
        def operation(owner):
            piece = record_for(collection_index()["propagation"], prop_choice())
            files = input.chop_node_file()
            if not piece or not piece["chop_id"] or not files:
                raise DomainError("Choose a node photo for this cutting.")
            if not identity.tokens:
                raise AuthError("Sign in to continue")
            path = files[0]["datapath"]
            if path == last_uploaded_file.get():
                raise DomainError("Choose another file to upload a new photo.")
            photos.add(
                owner,
                identity.tokens["access_token"],
                piece["parent_plant_id"],
                path,
                propagation=piece["id"],
            )
            last_uploaded_file.set(path)

        action(operation, "Node photo uploaded.")

    @reactive.effect
    def sync_photo_plants():
        if not signed_in() or not config.auth_url:
            return
        options = {"": "Choose a plant"}
        options.update({str(key): label for key, label in plant_labels().items()})
        plant_context = selected_plant()
        with reactive.isolate():
            current = input.photo_plant() if "photo_plant" in input else ""
        ui.update_select(
            "photo_plant",
            choices=options,
            selected=plant_context or (current if current in options else ""),
        )

    @reactive.effect
    @reactive.event(input.photo_plant)
    def sync_photo_leaves():
        owner = identity.owner()
        plant = input.photo_plant()
        choices = {"": "No leaf"}
        if plant:
            choices.update(
                {
                    str(row["id"]): f"Leaf {row['number']}"
                    for row in service.leaves(owner, plant)
                }
            )
        ui.update_select("photo_leaf", choices=choices, selected="")

    @reactive.effect
    @reactive.event(input.photo_leaf)
    def sync_photo_measurements():
        owner = identity.owner()
        leaf = input.photo_leaf()
        choices = {"": "No measurement"}
        if leaf:
            choices.update(
                {
                    str(row["id"]): date(row["observed_at"], zone())
                    for row in service.get_active_measurements(owner, leaf)
                }
            )
        ui.update_select("photo_measurement", choices=choices, selected="")

    @render.ui
    def plant_photos():
        if not signed_in() or not config.auth_url or not selected_plant():
            return None
        owner = identity.owner()
        plant = next(item for item in plants() if str(item["id"]) == selected_plant())
        gallery = photos.gallery(owner, plant["id"])
        return (
            ui.div(
                *(
                    ui.tags.figure(
                        photo_image(item, f"Photo of {plant['display_name']}"),
                        ui.tags.figcaption(
                            item["caption"] or date(item["created_at"], zone())
                        ),
                    )
                    for item in gallery
                ),
                class_="photos-gallery",
            )
            if gallery
            else None
        )

    @reactive.effect
    @reactive.event(input.upload_photo)
    def upload_photo():
        def operation(owner):
            files = input.photo_file()
            if not files or not input.photo_plant():
                raise DomainError("Choose a plant and a photo first.")
            if not identity.tokens:
                raise AuthError("Sign in to continue")
            leaf = input.photo_leaf()
            measurement = input.photo_measurement() if leaf else None
            path = files[0]["datapath"]
            if path == last_uploaded_file.get():
                raise DomainError("Choose another file to upload a new photo.")
            captured = (
                local_time(input.photo_captured(), zone())
                if input.photo_captured()
                else None
            )
            if captured and captured > datetime.now(UTC):
                raise DomainError("The photo date cannot be in the future.")
            photos.add(
                owner,
                identity.tokens["access_token"],
                input.photo_plant(),
                path,
                input.photo_caption(),
                leaf=leaf or None,
                measurement=measurement or None,
                captured_at=captured,
            )
            last_uploaded_file.set(path)
            ui.update_text("photo_caption", value="")

        action(operation, "Photo uploaded")

    @reactive.calc
    def owned_leaves():
        revision.get()
        return all_leaves(service.engine, identity.owner())

    @reactive.effect
    @reactive.event(input.save_monstera_chop)
    def save_monstera_chop():
        def operation(owner):
            payload = input.save_monstera_chop()
            if (
                not isinstance(payload, dict)
                or payload.get("plant") != selected_plant()
            ):
                raise DomainError("Open the mother plant before saving a chop.")
            cut_on = journal_date(str(payload.get("cutOn") or ""))
            if cut_on is None:
                raise DomainError("Enter the cut date.")
            collection_records.create_chop(
                owner,
                selected_plant(),
                cut_on.astimezone(ZoneInfo(zone())).date(),
                payload.get("pieces"),
                payload.get("request"),
            )

        action(operation, "Chop saved. Open each piece for its label and milestones.")

    def chop_history(plant, data):
        events = [
            event for event in data["chops"] if event["parent_plant_id"] == plant["id"]
        ]
        if not events:
            return None
        all_leaves = owned_leaves()
        readings = {item["id"]: item for item in blade_readings()}
        leaves_by_id = {item["id"]: item for item in all_leaves}
        inherited = {}
        for link in data["propagation_leaves"]:
            if leaf := leaves_by_id.get(link["leaf_id"]):
                inherited.setdefault(link["propagation_id"], []).append(leaf)

        def outcome(leaf):
            current = readings.get(leaf["id"], {})
            length, width = (
                leaf["final"] or current.get("last_length"),
                leaf["width"] or current.get("last_width"),
            )
            trace = effective_outline(leaf)[1] or {}
            variegation = trace.get("variegation")
            styles = [
                paint_layer_label(style)
                for style in PAINT_LAYERS.values()
                if variegation and style in variegation
            ]
            left, right, edge_left, edge_right = (
                leaf[key] if leaf[key] is not None else "—"
                for key in LEAF_OPENING_FIELDS
            )
            return ui.tags.li(
                route_button(
                    f"Leaf {leaf['number']}", "illustrated_leaf", value=str(leaf["id"])
                ),
                ui.div(
                    f"{fmt(length, ' in')} × {fmt(width, ' in')} · "
                    f"Inner fenestrations L {left} / R {right} · Edge splits L {edge_left} / R {edge_right}",
                ),
                ui.div("Painted variegation · " + " and ".join(styles))
                if styles
                else None,
            )

        def piece_card(piece, event, next_cut):
            base = piece["position"] == "Rooted base"
            specimen = plant["id"] if base else piece["resulting_plant_id"]

            def after_cut(leaf, cut):
                if leaf["emergence"]:
                    day = leaf["emergence"].astimezone(ZoneInfo(zone())).date()
                    if day != cut["cut_on"]:
                        return day > cut["cut_on"]
                return leaf["number"] > cut["base_leaf_number"]

            new = [
                leaf
                for leaf in all_leaves
                if specimen
                and leaf["plant_id"] == specimen
                and (
                    not base
                    or (
                        after_cut(leaf, event)
                        and (not next_cut or not after_cut(leaf, next_cut))
                    )
                )
            ]
            original = sorted(
                inherited.get(piece["id"], []), key=lambda leaf: leaf["number"]
            )
            new.sort(key=lambda leaf: leaf["number"])
            return ui.tags.article(
                ui.h3(piece["name"]),
                ui.p(f"{piece['position']} · {piece['stage']}"),
                route_button(
                    "Open cutting record", "propagation", value=str(piece["id"])
                ),
                route_button("Open plant journal", "plant", value=str(specimen))
                if specimen and not base
                else None,
                ui.h4("Inherited leaves") if original else None,
                ui.tags.ul(
                    *(
                        ui.tags.li(
                            route_button(
                                f"Leaf {leaf['number']}",
                                "illustrated_leaf",
                                value=str(leaf["id"]),
                            )
                        )
                        for leaf in original
                    )
                )
                if original
                else None,
                ui.h4("First new leaves"),
                ui.tags.ol(*(outcome(leaf) for leaf in new[:3]))
                if new
                else ui.p(
                    "No new leaves recorded."
                    if specimen
                    else "Start its plant journal to record new leaves."
                ),
                class_="panel",
            )

        events.sort(
            key=lambda event: (event["cut_on"], event["created_at"]), reverse=True
        )
        return ui.tags.section(
            ui.h2("Monstera chop history"),
            *(
                ui.tags.details(
                    ui.tags.summary(f"Cut on {event['cut_on']:%b %d, %Y}"),
                    ui.div(
                        *(
                            piece_card(
                                piece, event, events[index - 1] if index else None
                            )
                            for piece in sorted(
                                (
                                    piece
                                    for piece in data["propagation"]
                                    if piece["chop_id"] == event["id"]
                                ),
                                key=lambda piece: piece["stem_order"],
                            )
                        ),
                        class_="chop-comparison",
                    ),
                    open=index == 0,
                    class_="panel",
                )
                for index, event in enumerate(events)
            ),
        )

    @reactive.calc
    def blade_readings():
        revision.get()
        return expanding_leaves(service.engine, identity.owner(), include_cut_off=True)

    @reactive.calc
    def active_items():
        return [item for item in blade_readings() if not item["cut_off"]]

    @render.ui
    def active_checklist():
        if not signed_in():
            return None
        items = active_items()
        if selected_plant() or not items:
            return None
        return ui.tags.details(
            ui.tags.summary(
                ui.span("Active Leafs", class_="genus-name"),
                ui.span(f"{len(items)} active", class_="plant-phase"),
            ),
            ui.div(
                *(
                    ui.div(
                        ui.div(
                            ui.tags.strong(leaf_label(item)),
                            ui.p(
                                f"Last reading {fmt(item['last_length'], ' in')}"
                                + (
                                    f" × {fmt(item['last_width'], ' in')}"
                                    if item["last_width"]
                                    else ""
                                )
                                + f" · {date(item['last_at'], zone())}"
                                if item["last_at"]
                                else "No measurements yet"
                            ),
                        ),
                        ui.span(item["attention"], class_="phase-label"),
                        ui.tags.button(
                            "Open log",
                            type="button",
                            class_="btn",
                            data_log_leaf=str(item["id"]),
                        ),
                        class_="checklist-row",
                    )
                    for item in items
                )
            ),
            class_="genus-disclosure analysis-panel checklist-panel",
            open=True,
        )

    @reactive.effect
    @reactive.event(input.checklist_log)
    def checklist_log():
        if not signed_in():
            return
        item = next(
            (row for row in active_items() if str(row["id"]) == input.checklist_log()),
            None,
        )
        if item:
            plant_choice.set(str(item["plant_id"]))
            leaf_choice.set(str(item["id"]))
            ui.update_navset("navigation", selected="Log")

    @reactive.effect
    def sync_comparison_options():
        if not signed_in():
            return
        items = owned_leaves()
        choices = {str(item["id"]): leaf_label(item) for item in items}
        keys = list(choices)
        for name, default in (
            ("compare_a", keys[-1] if keys else ""),
            ("compare_b", keys[-2] if len(keys) > 1 else ""),
        ):
            with reactive.isolate():
                current = input[name]() if name in input else ""
            ui.update_select(
                name,
                choices={"": "Select a leaf", **choices},
                selected=current if current in choices else default,
            )

    @reactive.calc
    def comparison_data():
        if not signed_in():
            return ()
        owner = identity.owner()
        items = {str(item["id"]): item for item in owned_leaves()}
        selected = dict.fromkeys((input.compare_a(), input.compare_b()))
        return tuple(
            (
                leaf_label(items[key]),
                items[key],
                service.get_active_measurements(owner, key),
            )
            for key in selected
            if key in items
        )

    @reactive.effect
    async def update_comparison():
        if not signed_in():
            await session.send_custom_message("leaflab.compare", {"charts": None})
            return
        series = comparison_data()
        relative = bool(input.compare_relative())
        charts = {
            name: json.loads(
                comparison_plot(
                    series
                    if width
                    else [
                        (label, leaf, split_at_damage(readings)[0])
                        for label, leaf, readings in series
                    ],
                    relative,
                    velocity,
                    width=width,
                ).to_json()
            )
            for name, velocity, width in (
                ("compare_length", False, False),
                ("compare_velocity", True, False),
                ("compare_width", False, True),
                ("compare_width_velocity", True, True),
            )
        }
        await session.send_custom_message("leaflab.compare", {"charts": charts})

    @render.ui
    def comparison_notes():
        if not signed_in():
            return None
        series = comparison_data()
        notes = []
        if len(series) < 2:
            notes.append("Select two different leaves to compare their growth.")
        for label, leaf, measurements in series:
            if not measurements:
                notes.append(f"{label} has no measurements.")
            elif not leaf["emergence"]:
                notes.append(
                    f"{label} uses the first observation as day zero because emergence is unknown."
                )
            if (
                input.compare_relative()
                and measurements
                and measurements[0]["observed_at"] != leaf["emergence"]
            ):
                notes.append(
                    f"{label} needs a day-zero measurement for relative growth."
                )
            widths = measured_widths(measurements)
            if (
                input.compare_relative()
                and widths
                and widths[0]["observed_at"] != leaf["emergence"]
            ):
                notes.append(f"{label} needs a day-zero width for relative width.")
        finals = [
            (
                label,
                fmt(leaf["final"]),
                fmt(leaf["width"]),
                leaf["final_quality"] or "—",
            )
            for label, leaf, _ in series
            if leaf["final"] is not None
            and leaf["status"] in {"hardened", "length_stable"}
        ]
        return ui.TagList(
            ui.p(" ".join(notes), class_="analysis-note") if notes else None,
            table(["Leaf", "Final length (in)", "Final width (in)", "Quality"], finals)
            if finals
            else None,
        )

    @render.ui
    def species_benchmark():
        if not signed_in():
            return None
        series = comparison_data()
        species = sorted({leaf["species"] for _, leaf, _ in series})
        if not species:
            return None
        identity.owner()
        entries = {
            row["species"].lower(): row
            for name in species
            for row in benchmarks(service.engine, name)
        }
        return ui.tags.section(
            ui.h2("Species benchmarks"),
            ui.p(
                "Final dimensions across opted-in, completed cycles. Each grower contributes one median per species and dimension.",
                class_="analysis-note",
            ),
            *(
                ui.p(
                    name,
                    " · At least 10 opted-in growers with qualifying cycles are needed.",
                )
                if name.lower() not in entries
                else table(
                    [
                        "Species",
                        "Growers",
                        "Leaves",
                        "Median (in)",
                        "Middle 50% (in)",
                        "Refreshed",
                    ],
                    [
                        (
                            name,
                            info["growers"],
                            info["leaves"],
                            fmt(info["median"]),
                            f"{fmt(info['p25'])}–{fmt(info['p75'])}",
                            date(info["refreshed_at"], zone()),
                        )
                    ],
                )
                for name in species
                for info in [entries.get(name.lower())]
            ),
            *(
                table(
                    [
                        "Species",
                        "Width growers",
                        "Leaves",
                        "Median width (in)",
                        "Middle 50% (in)",
                    ],
                    [
                        (
                            row["species"],
                            row["width_growers"],
                            row["width_leaves"],
                            fmt(row["width_median"]),
                            f"{fmt(row['width_p25'])}–{fmt(row['width_p75'])}",
                        )
                    ],
                )
                if row["width_growers"]
                else ui.p(
                    f"{row['species']} · Width benchmark needs 10 opted-in growers with recorded final widths."
                )
                for row in entries.values()
            ),
            *(
                ui.p(
                    f"{label} · {fmt(leaf['final'], ' in')} confirmed, "
                    f"{float(leaf['final']) - info['median']:+.2f} in vs species median."
                    if leaf["final"] is not None
                    and leaf["stable_at"]
                    and leaf["status"] in {"length_stable", "hardened"}
                    else f"{label} · No confirmed final length for comparison.",
                    class_="analysis-note",
                )
                for label, leaf, _ in series
                if (info := entries.get(leaf["species"].lower()))
            ),
            class_="analysis-panel benchmark-panel",
        )

    @render.ui
    def photo_progression():
        if not signed_in() or not config.auth_url or not selected_leaf():
            return None
        owner = identity.owner()
        records = [
            item
            for item in photos.gallery(owner, selected_plant())
            if str(item["leaf_id"]) == selected_leaf()
        ]
        if not records:
            return None
        timeline = sorted(
            records,
            key=lambda item: (
                item["captured_at"] or item["observed_at"] or item["created_at"]
            ),
        )
        cards = []
        for item in timeline:
            at = item["captured_at"] or item["observed_at"] or item["created_at"]
            timing = (
                "Captured"
                if item["captured_at"]
                else "Measurement date"
                if item["observed_at"]
                else "Uploaded"
            )
            day = (
                f"Day {(at - item['emergence']) / DAY:.2f} · "
                if item["emergence"] and timing != "Uploaded"
                else ""
            )
            cards.append(
                ui.tags.figure(
                    photo_image(item, "Leaf progression photo"),
                    ui.tags.figcaption(
                        ui.tags.strong(f"{day}{timing} {date(at, zone())}"),
                        ui.span(f"Linked length {fmt(item['length_in'], ' in')}")
                        if item["length_in"] is not None
                        else None,
                        ui.span(f"Linked width {fmt(item['width_in'], ' in')}")
                        if item["width_in"] is not None
                        else None,
                        ui.span(item["caption"]) if item["caption"] else None,
                    ),
                )
            )
        return ui.tags.section(
            ui.h2("Photo progression"),
            ui.div(*cards, class_="photos-gallery progression-gallery"),
            class_="analysis-panel progression-panel",
        )

    def conditions_form(local_zone):
        return ui.tags.details(
            ui.tags.summary("Log growing conditions"),
            datetime_field(
                "condition_time", "Effective date and time", local_now(local_zone)
            ),
            ui.input_text("condition_medium", "Growing medium (optional)"),
            ui.input_text("condition_temperature", "Temperature in °C (optional)"),
            ui.input_text("condition_humidity", "Relative humidity in % (optional)"),
            ui.input_text("condition_ppfd", "Light intensity in µmol/m²/s (optional)"),
            ui.input_text("condition_light_hours", "Light hours per day (optional)"),
            ui.input_action_button("save_conditions", "Save conditions"),
        )

    @reactive.effect
    @reactive.event(input.save_conditions)
    def save_conditions():
        def operation(owner):
            plant = selected_plant()
            if not plant:
                raise DomainError("Select a plant.")
            at = local_time(input.condition_time(), zone())
            if at > datetime.now(UTC):
                raise DomainError(
                    "Conditions must have an effective time at or before now."
                )
            service.log_care_event(
                owner,
                plant,
                category="growing conditions",
                starts_at=at,
                attributes=conditions(
                    input.condition_medium(),
                    input.condition_temperature(),
                    input.condition_humidity(),
                    input.condition_ppfd(),
                    input.condition_light_hours(),
                ),
            )

        action(operation, "Growing conditions saved")

    @render.ui
    def conditions_history():
        if not signed_in():
            return None
        identity.owner()
        data = dashboard_data()
        if not data:
            return None
        items = [
            (date(row["starts_at"], zone()), condition_label(row["attributes"]))
            for row in data["care"]
            if row["category"] == "growing conditions"
        ]
        if items:
            return ui.tags.details(
                ui.tags.summary("Growing conditions timeline"),
                table(["Effective time", "Conditions"], items),
            )

    @render.ui
    def collection_title():
        if not signed_in():
            return None
        plant = next(
            (row for row in plants() if str(row["id"]) == selected_plant()), None
        )
        if not plant:
            return ui.h1("Collection")
        return ui.TagList(
            ui.h1(plant["display_name"]),
            ui.p(ui.tags.em(plant["species"]), class_="plant-species"),
        )

    def observed_variegation(plant):
        value = plant["variegation"]
        return value if value not in {"Unknown", "None observed"} else None

    @render.ui
    def pots_page():
        if not signed_in():
            return None
        data = collection_index()
        occupancy = data["occupancy"]
        pot = record_for(data["pots"], pot_choice())
        if not pot:
            return ui.TagList(
                ui.h1("Pots"),
                ui.div(
                    *(
                        route_button(
                            f"{row['name']} · {size_text(row)}",
                            "pot",
                            value=str(row["id"]),
                            class_="leaf-record",
                        )
                        for row in data["pots"]
                    ),
                    class_="leaf-records",
                )
                if data["pots"]
                else ui.p("No pots recorded. Add a pot when setting up a plant."),
            )
        occupants = [row for row in plants() if occupancy.get(row["id"]) == pot["id"]]
        events = [row for row in data["pot_events"] if row["pot_id"] == pot["id"]]
        return ui.TagList(
            ui.div(
                ui.h1(pot["name"]),
                route_button("All pots", "pots"),
                class_="page-heading",
            ),
            ui.p(size_text(pot), " · ", pot["medium"] or "Substrate unrecorded"),
            label_preview(
                "POT",
                pot,
                pot["name"],
                None,
                [f"Occupants · {', '.join(row['display_name'] for row in occupants)}"]
                if occupants
                else [],
            ),
            ui.tags.details(
                ui.tags.summary("Edit pot size"),
                ui.input_text("edited_pot_diameter", "Diameter"),
                ui.input_text("edited_pot_depth", "Depth (optional)"),
                ui.input_select("edited_pot_unit", "Unit", ["in", "cm"]),
                ui.input_action_button("save_pot_size", "Save pot size"),
            ),
            route_button(
                "Add plant to this pot",
                "add_plant_to_pot",
                value=str(pot["id"]),
                class_="btn primary",
            ),
            ui.h2("Current occupants"),
            ui.div(
                *(
                    route_button(
                        row["display_name"],
                        "plant",
                        value=str(row["id"]),
                    )
                    for row in occupants
                )
            )
            if occupants
            else ui.p("No plants currently assigned."),
            ui.tags.details(
                ui.tags.summary("Log a shared pot event"),
                pot_event_fields("pot_event", today()),
                ui.input_action_button("save_pot_event", "Save pot event"),
            ),
            table(
                ["Date", "Pot event", "Notes"],
                [(row["event_on"], row["kind"], row["notes"]) for row in events],
            )
            if events
            else None,
        )

    @render.ui
    def collection():
        if not signed_in():
            return None
        owner = identity.owner()
        plant = next(
            (row for row in plants() if str(row["id"]) == selected_plant()), None
        )
        data = collection_index()
        pot_map = {row["id"]: row for row in data["pots"]}
        occupancy = data["occupancy"]
        if plant:
            movements = [
                row for row in data["pot_moves"] if row["plant_id"] == plant["id"]
            ]

            def pot_at_emergence(leaf):
                if not leaf["emergence"]:
                    return None
                emerged = leaf["emergence"].astimezone(ZoneInfo(zone())).date()
                candidates = (move for move in movements if move["moved_on"] <= emerged)
                entry = max(
                    candidates,
                    key=lambda move: (move["moved_on"], move["created_at"]),
                    default=None,
                )
                if entry:
                    return pot_map.get(entry["pot_id"])
                return (
                    pot_map.get(plant["initial_pot_id"])
                    if plant["initial_pot_on"] and plant["initial_pot_on"] <= emerged
                    else None
                )

            active = []
            earlier = []
            active_status = {"expanding", "pre_emergence"}
            for leaf in leaves():
                group = (
                    active
                    if leaf["status"] in active_status and not leaf["cut_off"]
                    else earlier
                )
                emergence_pot = pot_at_emergence(leaf)
                group.append(
                    route_button(
                        ui.TagList(
                            ui.span(
                                f"Leaf {leaf['number']}", class_="leaf-record-title"
                            ),
                            ui.span(
                                "Cut off"
                                if leaf["cut_off"]
                                else leaf["status"].replace("_", " ").capitalize(),
                                class_="plant-phase leaf-cut-off"
                                if leaf["cut_off"]
                                else "plant-phase",
                            ),
                            ui.span(
                                ui.span(
                                    date(leaf["emergence"], zone(), leaf["precision"])
                                )
                                if leaf["emergence"]
                                else "Emergence unrecorded",
                                ui.span(
                                    f" · {emergence_pot['name']} ({size_text(emergence_pot)})"
                                )
                                if emergence_pot
                                else None,
                                class_="leaf-record-date",
                            ),
                            ui.span("›", class_="record-arrow", aria_hidden="true"),
                        ),
                        "leaf",
                        value=str(leaf["id"]),
                        class_="leaf-record",
                        aria_label=f"Open Leaf {leaf['number']}",
                    )
                )
            pot = pot_map.get(occupancy.get(plant["id"]))
            provenance = next(
                (
                    row
                    for row in data["propagation"]
                    if row["resulting_plant_id"] == plant["id"]
                ),
                None,
            )
            related = [
                row
                for row in data["propagation"]
                if row["parent_plant_id"] == plant["id"]
            ]
            label_source = provenance or plant
            provenance_leaves = [
                row
                for row in data["propagation_leaves"]
                if provenance and row["propagation_id"] == provenance["id"]
            ]
            source_plant = next(
                (
                    row
                    for row in plants()
                    if provenance and row["id"] == provenance["parent_plant_id"]
                ),
                None,
            )
            measured_on = plant["acquired"]
            variegation = observed_variegation(plant)
            return ui.TagList(
                ui.div(
                    ui.span(variegation, class_="phase-label") if variegation else None,
                    route_button(
                        f"{pot['name']} · {size_text(pot)}", "pot", value=str(pot["id"])
                    )
                    if pot
                    else ui.span("No pot assigned"),
                    route_button(
                        "Log measurement",
                        "log_leaf",
                        value=active[0].attrs["data-journal-value"],
                        class_="btn primary",
                    )
                    if len(active) == 1
                    else None,
                    ui.tags.button(
                        "Start new leaf",
                        type="button",
                        class_="btn",
                        data_collection_form="collection_leaf",
                    )
                    if not plant["archived"]
                    else None,
                    class_="leaf-dashboard-actions",
                ),
                ui.p(
                    ui.tags.code(
                        label_code("PRO" if provenance else "PLT", label_source["id"])
                    ),
                    class_="analysis-note",
                ),
                label_preview(
                    "PRO" if provenance else "PLT",
                    label_source,
                    species_name(plant["species"]),
                    plant["common_name"],
                    [
                        plant["display_name"],
                        plant["cultivar"],
                        variegation,
                        f"Acquired {measured_on:%b %d, %Y}" if measured_on else None,
                        f"Nursery · {plant['nursery_label'].strip()}"
                        if (plant["nursery_label"] or "").strip()
                        else None,
                        " · ".join(
                            filter(
                                None,
                                [
                                    provenance["method"],
                                    provenance["position"],
                                    "Air-layered"
                                    if provenance["air_layered"]
                                    else None,
                                    f"Started {provenance['started_on']:%b %d, %Y}",
                                ],
                            )
                        )
                        if provenance
                        else None,
                        f"Parent {source_plant['display_name']}"
                        if source_plant
                        else None,
                    ],
                ),
                ui.tags.details(
                    ui.tags.summary("Edit plant identification"),
                    ui.input_text(
                        "edit_species",
                        "Scientific name",
                        value=species_name(plant["species"]),
                    ),
                    ui.input_text(
                        "edit_nickname", "Nickname (optional)", value=plant["nickname"]
                    ),
                    ui.input_text(
                        "edit_common", "Common name", value=plant["common_name"] or ""
                    ),
                    ui.input_text(
                        "edit_cultivar", "Cultivar", value=plant["cultivar"] or ""
                    ),
                    ui.input_select(
                        "edit_variegation",
                        "Variegation",
                        VARIEGATION,
                        selected=plant["variegation"],
                    ),
                    ui.input_text(
                        "edit_nursery",
                        "Nursery label",
                        value=plant["nursery_label"] or "",
                    ),
                    ui.input_action_button(
                        "save_plant_identity", "Save identification"
                    ),
                ),
                plant_outline_control(plant),
                ui.tags.details(
                    ui.tags.summary("Pot and move history"),
                    ui.p(
                        "Initial placement · ",
                        pot_map[plant["initial_pot_id"]]["name"],
                        f" · {plant['initial_pot_on']:%b %d, %Y}"
                        if plant["initial_pot_on"]
                        else " · date not recorded",
                    )
                    if plant["initial_pot_id"]
                    else None,
                    pot_inputs(
                        "move",
                        record_options(
                            data["pots"],
                            lambda row: f"{row['name']} · {size_text(row)}",
                        ),
                        unlink=True,
                    ),
                    ui.input_date("move_date", "Moved on", value=today()),
                    ui.input_action_button("save_pot_move", "Record pot move"),
                    table(
                        ["Date", "Pot"],
                        [
                            (
                                move["moved_on"],
                                pot_map[move["pot_id"]]["name"]
                                if move["pot_id"]
                                else "No pot",
                            )
                            for move in sorted(
                                movements, key=lambda row: row["moved_on"], reverse=True
                            )
                        ],
                    )
                    if movements
                    else None,
                ),
                route_button(
                    f"Origin · {provenance['name']}",
                    "propagation",
                    value=str(provenance["id"]),
                )
                if provenance
                else None,
                ui.p(
                    f"Leaves present before propagation: {len(provenance_leaves)}. Their original measurements remain with the parent record."
                )
                if provenance_leaves
                else None,
                ui.div(
                    *(
                        route_button(
                            f"Propagated · {row['name']}",
                            "propagation",
                            value=str(row["id"]),
                        )
                        for row in related
                    )
                ),
                chop_form(
                    plant, leaves(), data["pots"], today(), pot["id"] if pot else None
                )
                if is_monstera(plant["species"]) and not plant["archived"]
                else None,
                chop_history(plant, data),
                ui.tags.section(
                    ui.h2("Active leaves"),
                    ui.div(*active, class_="leaf-records")
                    if active
                    else ui.p("No active leaves. Use Add → New leaf to begin a record.")
                    if not plant["archived"]
                    else ui.p("No active leaves."),
                    class_="leaf-index",
                ),
                ui.tags.section(
                    ui.h2("Earlier leaves"),
                    ui.div(*earlier, class_="leaf-records"),
                    class_="leaf-index",
                )
                if earlier
                else None,
                ui.tags.details(
                    ui.tags.summary("Plant photo gallery"), ui.output_ui("plant_photos")
                )
                if config.auth_url
                else None,
                ui.input_action_button(
                    "archive",
                    "Reactivate plant" if plant["archived"] else "Archive plant",
                ),
            )
        species_groups = {}
        for item in plants():
            name = species_name(item["species"])
            species_groups.setdefault(name.casefold(), (name, []))[1].append(item)
        genera = {}
        for key, (name, specimens) in species_groups.items():
            genus = next(
                (
                    label
                    for item in specimens
                    if (label := collection_genus(name, item["nickname"]))
                    != "Other plants"
                ),
                "Other plants",
            )
            genera.setdefault(genus, []).append((key, name, specimens))
        covers = photos.latest(owner) if config.auth_url else {}
        by_plant = {}
        for leaf in owned_leaves():
            by_plant.setdefault(leaf["plant_id"], []).append(leaf)
        readings_by_plant = {}
        for reading in blade_readings():
            readings_by_plant.setdefault(reading["plant_id"], []).append(reading)

        def specimen_cards(specimens):
            species_scale = (
                shared_plate_scale(
                    (
                        by_plant.get(item["id"], []),
                        readings_by_plant.get(item["id"], []),
                        item["blade_shape"],
                    )
                    for item in specimens
                )
                if len(specimens) > 1
                else None
            )
            cards = []
            for item in specimens:
                key = item["id"]
                plant_leaves = by_plant.get(key, [])
                plant_pot = pot_map.get(occupancy.get(key))
                card_name = item["display_name"]
                blade_observations = readings_by_plant.get(key, [])
                active_dashboards = {
                    row["number"]: service.get_dashboard(owner, row["id"])
                    for row in blade_observations
                    if row["last_length"] and not row["cut_off"]
                }
                cards.append(
                    ui.tags.article(
                        ui.div(
                            ui.h3(
                                route_button(
                                    card_name,
                                    "plant",
                                    value=str(key),
                                    aria_label=f"Open {card_name}",
                                    class_="btn journal-link",
                                )
                            ),
                            ui.p(
                                " · ".join(
                                    filter(
                                        None,
                                        (
                                            observed_variegation(item),
                                            plant_pot["name"]
                                            if plant_pot
                                            else "No pot assigned",
                                            "Archived" if item["archived"] else None,
                                        ),
                                    )
                                ),
                                class_="plant-species",
                            ),
                            ui.div(
                                photo_image(
                                    covers[key],
                                    f"Latest photo of {item['display_name']}",
                                )
                                if key in covers
                                else None,
                                plate(
                                    plant_leaves,
                                    blade_observations,
                                    card_name,
                                    {
                                        number: forecast_bands(data)
                                        for number, data in active_dashboards.items()
                                    },
                                    {
                                        number: forecast_bands(data, width=True)
                                        for number, data in active_dashboards.items()
                                    },
                                    blade_shape=item["blade_shape"],
                                    interactive=True,
                                    species_scale=species_scale,
                                ),
                                class_="specimen-visuals" if key in covers else "",
                            ),
                            class_="specimen-body",
                        ),
                        class_="specimen-card",
                    )
                )
            return ui.div(*cards, class_="species-specimens")

        def plant_count(count):
            return ui.span(
                f"{count} {'plant' if count == 1 else 'plants'}", class_="plant-phase"
            )

        def species_panel(key, name, specimens):
            return ui.tags.details(
                ui.tags.summary(
                    ui.span(ui.tags.em(name), class_="leaf-record-title"),
                    plant_count(len(specimens)),
                    data_species_key=key,
                ),
                specimen_cards(specimens),
                open=species_choice() == key,
                class_="species-disclosure",
            )

        def genus_panel(genus, groups):
            return ui.tags.details(
                ui.tags.summary(
                    ui.span(genus, class_="genus-name"),
                    plant_count(sum(len(specimens) for _, _, specimens in groups)),
                ),
                ui.div(
                    *(
                        species_panel(*group)
                        for group in sorted(
                            groups,
                            key=lambda group: (
                                group[0].partition(" ")[2] or group[0],
                                group[0],
                            ),
                        )
                    ),
                    class_="genus-species",
                ),
                open=len(genera) == 1
                or any(species_choice() == key for key, _, _ in groups),
                class_="genus-disclosure",
                data_genus=genus,
            )

        return (
            ui.div(
                *(
                    genus_panel(genus, groups)
                    for genus, groups in sorted(
                        genera.items(),
                        key=lambda entry: (entry[0] == "Other plants", entry[0]),
                    )
                ),
                class_="species-register",
            )
            if genera
            else ui.p("Add a plant to start tracking its leaves.")
        )

    @reactive.effect
    @reactive.event(input.create_plant)
    async def add_plant():
        def operation(owner):
            row = service.create_plant(
                owner,
                species=species_name(input.species()),
                nickname=input.nickname(),
                common_name=input.common_name(),
                cultivar=input.cultivar(),
                acquired=calendar_date.fromisoformat(input.acquired())
                if input.acquired()
                else None,
                medium=input.plant_medium(),
                variegation=input.plant_variegation(),
                nursery_label=input.nursery_label(),
                blade_shape=input.plant_blade_shape(),
                pot_setup=pot_values(input, "setup", today())
                if "setup_pot" in input and input.setup_pot()
                else None,
            )
            plant_choice.set(str(row["id"]))
            species_choice.set(species_name(row["species"]).casefold())
            pot_choice.set("")
            leaf_choice.set("")

        if action(operation, "Plant added. Its label is ready to print."):
            for field in (
                "nickname",
                "common_name",
                "cultivar",
                "acquired",
                "plant_medium",
                "nursery_label",
            ):
                ui.update_text(field, value="")
            ui.update_select("plant_variegation", selected="Unknown")
            ui.update_select("plant_blade_shape", selected="standard")
            await session.send_custom_message("leaflab.closePlantForm", {})

    def plant_outline_control(plant):
        source = saved_outline_source()
        choices = {**BLADE_SHAPE_CHOICES, **shared_outline_options()}
        if source:
            choices["saved_trace"] = f"Latest saved trace · Leaf {source['number']}"
        source_plant = plant["outline_source_plant_id"]
        default = (
            "saved_trace"
            if not source_plant
            else f"{SHARED_OUTLINE_PREFIX}{source_plant}"
        )
        if not plant["reuse_blade_trace"] or default not in choices:
            default = plant["blade_shape"]
        return ui.tags.details(
            ui.tags.summary("Plant default outline"),
            ui.p("New leaves use this outline unless you choose a different one."),
            ui.input_select(
                "plant_default_outline", "Default outline", choices, selected=default
            ),
            ui.input_action_button("save_plant_outline", "Save plant default"),
        )

    @reactive.effect
    @reactive.event(input.save_plant_outline)
    def save_plant_outline():
        action(
            lambda owner: service.set_plant_outline(
                owner, selected_plant(), input.plant_default_outline()
            ),
            "Plant default outline saved.",
        )

    @reactive.effect
    @reactive.event(input.save_plant_identity)
    def save_plant_identity():
        def operation(owner):
            scientific = species_name(input.edit_species())
            collection_records.identify(
                owner,
                selected_plant(),
                scientific=scientific,
                nickname=input.edit_nickname(),
                common_name=input.edit_common(),
                cultivar=input.edit_cultivar(),
                variegation=input.edit_variegation(),
                nursery_label=input.edit_nursery(),
            )
            species_choice.set(scientific.casefold())

        action(operation, "Plant identification updated.")

    @reactive.effect
    @reactive.event(input.archive)
    def archive():
        def operation(owner):
            plant = next(
                (row for row in plants() if str(row["id"]) == selected_plant()), None
            )
            if not plant:
                raise DomainError("Select a plant")
            service.archive_plant(owner, plant["id"], not plant["archived"])

        action(operation, "Plant archive status updated")

    def reviewed_leaf_outline(prefix):
        outline = input[f"{prefix}_leaf_outline"]()
        if outline == "saved_trace" or outline.startswith(SHARED_OUTLINE_PREFIX):
            return outline, None
        if outline not in {"inherit", "photo", *BLADE_SHAPE_CHOICES}:
            raise DomainError("Choose a leaf outline.")
        trace_id = f"{prefix}_confirmed_leaf_trace"
        payload = input[trace_id]() if trace_id in input else None
        trace = (
            reviewed_trace(payload, variegation_color=selected_paint_color(payload))
            if outline == "photo"
            else None
        )
        return None if outline == "inherit" else outline, json_data(
            trace
        ) if trace else None

    @reactive.effect
    @reactive.event(input.start_leaf)
    async def add_leaf():
        def operation(owner):
            mode = input.leaf_entry_mode()
            if mode == "emergence":
                emergence = (
                    local_time(input.emergence_time(), zone())
                    if input.emergence_time()
                    else None
                )
                initial, width = input.initial(), input.initial_width()
                observed_at = None
                precision, status = input.emergence_precision(), input.new_leaf_status()
            else:
                emergence = (
                    journal_date(input.estimated_emergence())
                    if mode == "estimated"
                    else None
                )
                if mode == "estimated" and emergence is None:
                    raise DomainError(
                        "Enter an estimated date or choose unknown emergence."
                    )
                initial, width = (
                    input.current_start_length(),
                    input.current_start_width(),
                )
                if not initial.strip():
                    raise DomainError("Enter the current blade length.")
                observed_at = datetime.now(UTC)
                precision, status = (
                    "approximate" if emergence else "exact",
                    "expanding",
                )
            outline, trace = reviewed_leaf_outline("new")
            row = service.start_leaf(
                owner,
                selected_plant(),
                emergence=emergence,
                initial=initial,
                initial_observed_at=observed_at,
                initial_width=width,
                initial_unit=input.initial_unit(),
                precision=precision,
                status=status,
                blade_shape=outline,
                blade_trace=trace,
                **{key: input[f"new_{key}"]() for key in LEAF_OPENING_FIELDS},
                notes=input.leaf_notes(),
                override=input.simultaneous(),
            )
            leaf_choice.set(str(row["id"]))
            if initial:
                try:
                    service.run_forecast(
                        owner,
                        row["id"],
                        zone(),
                        str(profile().get("preferred_time", "21:30")),
                    )
                except (SQLAlchemyError, ValueError, ArithmeticError, RuntimeError):
                    return False
            return True

        if action(
            operation,
            "Leaf started. If the forecast is unavailable, retry from Dashboard.",
        ):
            ui.update_select("new_leaf_outline", selected="inherit")
            for key in LEAF_OPENING_FIELDS:
                ui.update_text(f"new_{key}", value="")
            await session.send_custom_message("leaflab.closeLeafForm", {})

    @reactive.effect
    @reactive.event(input.save_hardened_leaf)
    async def save_hardened_leaf():
        def operation(owner):
            target_plant = selected_plant()
            removed = input.historical_removed()
            outline, trace = reviewed_leaf_outline("historical")
            values = dict(
                cut_off=removed,
                blade_shape=outline,
                blade_trace=trace,
                length=None if removed else input.historical_length(),
                width=None if removed else input.historical_width(),
                unit=input.historical_unit(),
                quality=input.historical_quality(),
                emergence=journal_date(input.historical_emergence()),
                stable_at=journal_date(input.historical_stable()),
                hardened_at=journal_date(input.historical_hardened()),
                notes=input.historical_notes(),
                **{key: input[f"historical_{key}"]() for key in LEAF_OPENING_FIELDS},
            )
            fingerprint = (target_plant, input.historical_form(), *values.values())
            previous, request_id = historical_request.get()
            if previous != fingerprint:
                request_id = uuid4()
                historical_request.set((fingerprint, request_id))
            row = service.log_hardened_leaf(
                owner, target_plant, request_id=request_id, **values
            )
            leaf_choice.set(str(row["id"]))

        notice = (
            "Removed leaf saved."
            if input.historical_removed()
            else "Hardened leaf saved."
        )
        if action(operation, notice):
            ui.update_checkbox("historical_removed", value=False)
            ui.update_select("historical_leaf_outline", selected="inherit")
            for name in (
                "length",
                "width",
                "emergence",
                "stable",
                "hardened",
                *LEAF_OPENING_FIELDS,
            ):
                ui.update_text(f"historical_{name}", value="")
            ui.update_text_area("historical_notes", value="")
            await session.send_custom_message("leaflab.closeHistoricalForm", {})

    @reactive.effect
    @reactive.event(input.update_hardened_dimensions)
    def update_hardened_dimensions():
        clear = input.edit_historical_clear()
        action(
            lambda owner: service.correct_hardened_dimensions(
                owner,
                selected_leaf(),
                length=input.edit_historical_length(),
                width=input.edit_historical_width(),
                unit=input.edit_historical_unit(),
                quality=input.edit_historical_quality(),
                clear=clear,
            ),
            "Final dimensions cleared." if clear else "Final dimensions saved.",
        )

    def care_form(local_zone, has_leaf):
        categories = [
            "medium change",
            "repot",
            "drought",
            "fertilizer change",
            "pest issue",
            "humidity change",
            "lighting change",
            "temperature",
            "other",
        ]
        return ui.tags.details(
            ui.tags.summary("Log a care event"),
            ui.input_select("category", "Category", categories),
            datetime_field("care_start", "Starts", local_now(local_zone)),
            datetime_field("care_end", "Ends (optional)"),
            ui.input_select(
                "care_precision", "Precision", ["exact", "approximate", "date only"]
            ),
            ui.input_text("severity", "Severity or quality"),
            ui.input_text("attribute_value", "Measurement value (optional)"),
            ui.input_text("attribute_unit", "Measurement unit (optional)"),
            ui.input_text_area("care_notes", "Notes"),
            ui.input_checkbox("care_leaf", "Link to this leaf") if has_leaf else None,
            ui.input_action_button("care", "Save care event"),
        )

    @render.ui
    def measurement():
        if not signed_in():
            return None
        identity.owner()
        if not selected_leaf():
            return ui.TagList(
                ui.p("Start or select a leaf to log measurements."),
                care_form(zone(), False) if selected_plant() else None,
                conditions_form(zone()) if selected_plant() else None,
            )
        selected = next(row for row in leaves() if str(row["id"]) == selected_leaf())
        local_zone = zone()
        return ui.TagList(
            ui.h1("Log a measurement"),
            ui.p(f"Leaf {selected['number']}", class_="phase-label"),
            route_button("Back to leaf dashboard", "leaf", value=str(selected["id"])),
            ui.div(
                ui.input_text("length", "Blade length", placeholder="6 1/4"),
                ui.input_text(
                    "observation_width", "Blade width (optional)", placeholder="3 1/2"
                ),
                ui.input_select(
                    "unit",
                    "Unit",
                    ["in", "cm"],
                    selected=profile().get("preferred_unit", "in"),
                ),
                class_="form-row",
            ),
            ui.p(
                "Measure across the widest part of the blade. Use the same unit for length and width.",
                class_="analysis-note",
            ),
            datetime_field(
                "observed", "Observed local date and time", local_now(local_zone)
            ),
            ui.tags.details(
                ui.tags.summary("Quality, notes, or correction"),
                ui.input_select(
                    "fold",
                    "If time occurs twice",
                    {"": "Choose when needed", "0": "Earlier", "1": "Later"},
                ),
                ui.input_select(
                    "precision", "Time precision", ["exact", "approximate", "date only"]
                ),
                ui.input_select(
                    "quality", "Measurement quality", ["observed", "approximate"]
                ),
                ui.input_select(
                    "blade",
                    "Blade state",
                    ["unknown", "rolled", "unfurling", "open", "firm"],
                ),
                ui.input_text_area("measurement_notes", "Notes"),
                ui.input_checkbox(
                    "replace", "Replace the observation at this timestamp"
                ),
                ui.p(
                    "To add width to an existing reading, enter its timestamp, select Replace, and leave length blank."
                ),
                ui.input_checkbox(
                    "clear_width", "Remove width from the observation being replaced"
                ),
                ui.input_checkbox(
                    "confirm", "Confirm large length or legitimate decrease"
                ),
                ui.input_action_button("undo", "Undo observation at this timestamp"),
            ),
            ui.input_checkbox(
                "tip_broken", "Tip broke off (measure the remaining blade)"
            ),
            ui.input_action_button("save", "Save measurement", class_="primary"),
            conditions_form(local_zone),
            ui.tags.details(
                ui.tags.summary("Correct emergence"),
                datetime_field(
                    "corrected_emergence", "Corrected emergence date and time"
                ),
                ui.input_select(
                    "corrected_precision",
                    "Emergence time precision",
                    ["exact", "approximate", "date only"],
                ),
                ui.input_action_button("correct_emergence", "Update emergence"),
            ),
            ui.tags.details(
                ui.tags.summary("Record length stability, hardening, or stress"),
                ui.input_select(
                    "status",
                    "Lifecycle stage",
                    [
                        "pre_emergence",
                        "expanding",
                        "length_stable",
                        "hardened",
                        "aborted",
                    ],
                    selected=selected["status"],
                ),
                datetime_field(
                    "lifecycle_at", "Effective date and time", local_now(local_zone)
                ),
                ui.input_text("final", "Confirmed final length (in)"),
                ui.input_text("width", "Final blade width (optional)"),
                ui.input_select(
                    "final_width_unit",
                    "Final width unit",
                    ["in", "cm"],
                    selected=profile().get("preferred_unit", "in"),
                ),
                ui.input_checkbox(
                    "stressed",
                    "Stressed or transition-affected",
                    value=selected["stressed"],
                ),
                ui.input_checkbox(
                    "exclude",
                    "Exclude this leaf from reference selection",
                    value=not selected["reference_eligible"],
                ),
                ui.input_text(
                    "eligibility",
                    "Reason to include a stressed leaf",
                    value=selected["eligibility_reason"] or "",
                ),
                ui.input_action_button("complete", "Save lifecycle"),
                ui.input_action_button("confirm_width", "Save final width only")
                if selected["status"] in {"length_stable", "hardened"}
                else None,
            ),
            care_form(local_zone, True),
        )

    @reactive.calc
    def quick_leaves():
        return [
            leaf
            for leaf in owned_leaves()
            if not leaf["archived"]
            and not leaf["cut_off"]
            and leaf["status"] in {"expanding", "length_stable", "hardened"}
        ]

    @render.ui
    def quick_measurement_form():
        if not signed_in():
            return None
        plant_id, _, _ = quick_context.get()
        plant = record_for(plants(), plant_id)
        species = {
            species_name(row["species"]).casefold(): species_name(row["species"])
            for row in quick_leaves()
        }
        default = species_name(plant["species"]).casefold() if plant else ""
        return ui.div(
            ui.h1("Add measurement"),
            ui.p("The measurement uses the current time."),
            ui.input_select(
                "quick_species",
                "Species",
                {"": "Choose a species", **dict(sorted(species.items()))},
                selected=default if default in species else "",
            ),
            ui.output_ui("quick_plant_picker"),
            ui.output_ui("quick_leaf_picker"),
            ui.div(
                ui.input_text("quick_length", "Blade length"),
                ui.input_text("quick_width", "Blade width (optional)"),
                ui.input_select(
                    "quick_unit",
                    "Unit",
                    ["in", "cm"],
                    selected=profile().get("preferred_unit", "in"),
                ),
                class_="form-row",
            ),
            ui.tags.details(
                ui.tags.summary("Confirm an unusual measurement"),
                ui.input_checkbox(
                    "quick_confirm", "Confirm unusual length or decrease"
                ),
            ),
            ui.input_action_button("quick_save", "Save measurement", class_="primary"),
            class_="journal-form",
        )

    @render.ui
    def quick_plant_picker():
        if not signed_in():
            return None
        plant_id, _, _ = quick_context.get()
        species = input.quick_species()
        eligible = {
            leaf["plant_id"]
            for leaf in quick_leaves()
            if species_name(leaf["species"]).casefold() == species
        }
        choices = {
            str(key): name for key, name in plant_labels().items() if key in eligible
        }
        return ui.input_select(
            "quick_plant",
            "Plant",
            {"": "Choose a plant", **choices},
            selected=plant_id if plant_id in choices else "",
        )

    @render.ui
    def quick_leaf_picker():
        if not signed_in():
            return None
        _, leaf_id, _ = quick_context.get()
        species, plant_id = input.quick_species(), input.quick_plant()
        candidates = [
            leaf
            for leaf in quick_leaves()
            if str(leaf["plant_id"]) == plant_id
            and species_name(leaf["species"]).casefold() == species
        ]
        choices = {
            str(
                leaf["id"]
            ): f"Leaf {leaf['number']} · {leaf['status'].replace('_', ' ').capitalize()}"
            for leaf in sorted(
                candidates, key=lambda leaf: leaf["number"], reverse=True
            )
        }
        return ui.input_select(
            "quick_leaf",
            "Leaf",
            {"": "Choose a leaf", **choices},
            selected=leaf_id if leaf_id in choices else "",
        )

    @reactive.effect
    @reactive.event(input.quick_save)
    def save_quick_measurement():
        if not signed_in():
            return
        try:
            owner = identity.owner()
            leaf = record_for(quick_leaves(), input.quick_leaf())
            if (
                not leaf
                or str(leaf["plant_id"]) != input.quick_plant()
                or species_name(leaf["species"]).casefold() != input.quick_species()
            ):
                raise DomainError(
                    "Choose a species, plant, and leaf for this measurement."
                )
            original, width, unit = (
                input.quick_length(),
                input.quick_width(),
                input.quick_unit(),
            )
            payload = (leaf["id"], original, width, unit)
            saved_request = quick_request.get()
            if not saved_request or saved_request[0] != payload:
                saved_request = payload, uuid4(), datetime.now(UTC)
                quick_request.set(saved_request)
            service.save_measurement(
                owner,
                leaf["id"],
                observed_at=saved_request[2],
                original=original,
                width=width,
                unit=unit,
                request_id=saved_request[1],
                confirm=input.quick_confirm(),
            )
        except (AuthError, DomainError) as error:
            set_notice(str(error))
            return
        except SQLAlchemyError:
            set_notice(
                "Measurement unsaved. Check the connection and retry. Your draft is still here."
            )
            return
        species_choice.set(species_name(leaf["species"]).casefold())
        plant_choice.set(str(leaf["plant_id"]))
        leaf_choice.set(str(leaf["id"]))
        pot_choice.set("")
        finish_measurement(owner, "Measurement saved")

    def finish_measurement(owner, success):
        invalidate()
        try:
            rerun(owner)
        except (SQLAlchemyError, ValueError, ArithmeticError, RuntimeError):
            set_notice("Measurement saved. Forecast unavailable. Retry from Dashboard.")
        else:
            set_notice(success)
        ui.update_navset("navigation", selected="Dashboard")

    @reactive.effect
    @reactive.event(input.save, input.undo)
    def observation():
        undo = input.undo() and input.undo() != undo_count.get()
        undo_count.set(input.undo())
        try:
            owner = identity.owner()
            observed = local_time(
                input.observed(), zone(), int(input.fold()) if input.fold() else None
            )
            original, unit = input.length(), input.unit()
            width = input.observation_width() if not undo else None
            clear_width = bool(input.clear_width()) and not undo
            if undo:
                existing = next(
                    (
                        row
                        for row in service.get_active_measurements(
                            owner, selected_leaf()
                        )
                        if row["observed_at"] == observed
                    ),
                    None,
                )
                if not existing:
                    raise DomainError(
                        "There is no current observation at this timestamp"
                    )
                original, unit = existing["original"], existing["unit"]
            blade_state = "tip broken" if input.tip_broken() else input.blade()
            fingerprint = (
                selected_leaf(),
                observed,
                original,
                unit,
                width,
                clear_width,
                input.precision(),
                input.quality(),
                blade_state,
                input.measurement_notes(),
                bool(undo),
                input.replace(),
            )
            if request_payload.get() != fingerprint:
                request.set(uuid4())
                request_payload.set(fingerprint)
            service.save_measurement(
                owner,
                selected_leaf(),
                observed_at=observed,
                original=original,
                unit=unit,
                width=width,
                clear_width=clear_width,
                request_id=request.get(),
                precision=input.precision(),
                quality=input.quality(),
                blade_state=blade_state,
                notes=input.measurement_notes(),
                replace=input.replace() or undo,
                confirm=input.confirm(),
                void=bool(undo),
            )
        except (AuthError, DomainError) as error:
            set_notice(str(error))
            return
        except SQLAlchemyError:
            set_notice(
                "Measurement unsaved. Check the connection and retry. Your draft is still here."
            )
            return
        ui.update_text("length", value="")
        ui.update_text("observation_width", value="")
        ui.update_checkbox("clear_width", value=False)
        finish_measurement(
            owner,
            "Observation withdrawn"
            if undo
            else "Damaged length saved. See the Dashboard for the remaining-blade forecast."
            if blade_state == "tip broken"
            else "Measurement saved",
        )

    undo_count = reactive.value(0)

    @reactive.effect
    @reactive.event(input.correct_emergence)
    def correct_emergence():
        def operation(owner):
            effective = (
                local_time(input.corrected_emergence(), zone())
                if input.corrected_emergence()
                else None
            )
            service.correct_emergence(
                owner, selected_leaf(), effective, input.corrected_precision()
            )
            try:
                rerun(owner)
            except (SQLAlchemyError, ValueError, ArithmeticError, RuntimeError):
                pass

        action(
            operation,
            "Emergence updated. Retry from Dashboard if the forecast is unavailable.",
        )

    @reactive.effect
    @reactive.event(input.confirm_width)
    def confirm_width():
        action(
            lambda owner: service.confirm_width(
                owner, selected_leaf(), input.width(), input.final_width_unit()
            ),
            "Final width saved.",
        )

    @reactive.effect
    @reactive.event(input.complete)
    def complete():
        def operation(owner):
            service.complete_leaf(
                owner,
                selected_leaf(),
                status=input.status(),
                final=input.final(),
                width=input.width(),
                width_unit=input.final_width_unit(),
                at=local_time(input.lifecycle_at(), zone()),
                stressed=input.stressed(),
                eligible=not input.exclude()
                and (not input.stressed() or bool(input.eligibility().strip())),
                reason=input.eligibility().strip() or None,
            )
            try:
                rerun(owner)
            except (SQLAlchemyError, ValueError, ArithmeticError, RuntimeError):
                pass

        action(
            operation,
            "Lifecycle saved. Retry from Dashboard if the forecast is unavailable.",
        )

    @reactive.effect
    @reactive.event(input.care)
    def care():
        action(
            lambda owner: service.log_care_event(
                owner,
                selected_plant(),
                leaf=selected_leaf() if selected_leaf() and input.care_leaf() else None,
                category=input.category(),
                starts_at=local_time(input.care_start(), zone()),
                ends_at=local_time(input.care_end(), zone())
                if input.care_end()
                else None,
                precision=input.care_precision(),
                notes=input.care_notes(),
                severity=input.severity(),
                attributes={
                    "value": input.attribute_value(),
                    "unit": input.attribute_unit(),
                }
                if input.attribute_value()
                else None,
            ),
            "Care event saved",
        )

    @render.ui
    def research_form():
        if not signed_in():
            return None
        revision.get()
        choice = beta.choice(identity.owner())
        opted_in = bool(
            choice and choice["version"] == CONSENT_VERSION and choice["opted_in"]
        )
        return ui.tags.details(
            ui.tags.summary("Contribute to growth research"),
            ui.p(CONSENT_TEXT),
            ui.p(
                "Field Lab group results require a separate confirmation for each leaf. Turning off this preference removes your entries from those group results. You can also withdraw individual entries in Field Lab."
            ),
            ui.input_checkbox(
                "research_opt_in", "Contribute my measurements", value=opted_in
            ),
            ui.input_action_button("research_save", "Save research preference"),
        )

    @reactive.effect
    @reactive.event(input.research_save)
    def save_research_choice():
        if signed_in():
            action(
                lambda owner: beta.choose(owner, input.research_opt_in()),
                "Research preference saved.",
            )

    @render.ui
    def settings_form():
        if not signed_in():
            return None
        identity.owner()
        values = profile()
        return ui.TagList(
            ui.input_text(
                "timezone", "Time zone", values.get("timezone", config.timezone)
            ),
            ui.input_text(
                "preferred",
                "Preferred measurement time (24-hour)",
                str(values.get("preferred_time", "21:30"))[:5],
            ),
            ui.input_select(
                "preferred_unit",
                "Preferred entry unit",
                ["in", "cm"],
                selected=values.get("preferred_unit", "in"),
            ),
            ui.input_action_button("preferences", "Save settings"),
        )

    @reactive.effect
    @reactive.event(input.preferences)
    def preferences():
        action(
            lambda owner: service.settings(
                owner, input.timezone(), input.preferred(), input.preferred_unit()
            ),
            "Settings saved",
        )

    @reactive.effect
    @reactive.event(input.retry)
    def retry():
        action(
            lambda owner: rerun(
                owner,
                local_time(input.next_target(), zone())
                if input.next_target()
                else None,
            ),
            "Forecast calculation finished",
        )

    @render.ui
    def archive_picker():
        if not signed_in():
            return None
        owner = identity.owner()
        revision.get()
        leaf = selected_leaf()
        if not leaf:
            return None
        history = service.get_forecast_history(owner, leaf)
        local_zone = zone()
        options = {"": "Current observations and forecast"}
        options.update(
            {
                str(row["id"]): (
                    f"Legacy · cutoff {date(row['cutoff'], local_zone)}"
                    if row["status"] == "legacy"
                    else f"{date(row['issued_at'], local_zone)} · {row['status']}"
                )
                for row in history
                if row["kind"] == "official"
            }
        )
        if len(options) > 1:
            return ui.input_select("archive_forecast", "Forecast snapshot", options)

    @reactive.effect
    @reactive.event(input.save_fenestration_counts)
    def save_fenestration_counts():
        action(
            lambda owner: service.set_leaf_fenestrations(
                owner,
                selected_leaf(),
                left=input.edit_fenestrations_left(),
                right=input.edit_fenestrations_right(),
                edge_left=input.edit_edge_splits_left(),
                edge_right=input.edit_edge_splits_right(),
            ),
            "Fenestration counts saved.",
        )

    @reactive.effect
    @reactive.event(input.edit_confirmed_leaf_trace)
    def save_trace_variegation():
        payload = input.edit_confirmed_leaf_trace()
        if not isinstance(payload, dict) or payload.get("leaf") != selected_leaf():
            return
        action(
            lambda owner: service.paint_leaf_trace(owner, selected_leaf(), payload),
            "Leaf variegation saved.",
        )

    def edit_leaf_outline_control(leaf):
        choices = {
            "original": "Original outline",
            "inherit": "Use the current plant default",
            **BLADE_SHAPE_CHOICES,
        }
        choices.update(shared_outline_options())
        original = leaf["blade_shape"]
        original_label = (
            "Photo trace"
            if original == "photo"
            else BLADE_SHAPE_CHOICES.get(original, "Plant outline")
        )
        choices["original"] = f"Original outline · {original_label}"
        if source := saved_outline_source():
            choices["saved_trace"] = f"Saved plant outline · Leaf {source['number']}"
        shape, trace = effective_outline(leaf)
        label = (
            "Photo trace" if trace else BLADE_SHAPE_CHOICES.get(shape, "Plant outline")
        )
        override = leaf["outline_override"]
        if override:
            choices["current"] = f"Keep current outline · {label}"
        selection = "current" if override else "original"
        return ui.tags.details(
            ui.tags.summary(f"Edit leaf outline · {label}"),
            ui.input_select(
                "edit_leaf_outline",
                "Outline for this leaf",
                choices,
                selected=selection if selection in choices else "original",
            ),
            ui.input_action_button("save_leaf_outline", "Save leaf outline"),
        )

    @reactive.effect
    @reactive.event(input.save_leaf_outline)
    def save_leaf_outline():
        action(
            lambda owner: service.set_leaf_outline(
                owner, selected_leaf(), input.edit_leaf_outline()
            ),
            "Leaf outline saved.",
        )

    def trace_variegation_control(leaf):
        trace = effective_outline(leaf)[1]
        if not trace:
            return None
        return ui.tags.details(
            ui.tags.summary("Edit traced variegation"),
            ui.p("Choose a color and paint the visible patches on the saved outline."),
            ui.tags.div(
                variegation_tools("edit"),
                trace_brush("edit"),
                trace_viewport("edit", saved=True),
                ui.tags.p(role="status"),
                ui.tags.button(
                    "Save variegation",
                    type="button",
                    class_="btn primary",
                    data_confirm_outline="",
                ),
                data_saved_trace=json_data(trace),
                data_leaf_id=str(leaf["id"]),
                data_leaf_outline="edit",
                class_="leaf-outline-editor",
            ),
        )

    def fenestration_control(leaf):
        left, right, edge_left, edge_right = (
            leaf[key] if leaf[key] is not None else "—" for key in LEAF_OPENING_FIELDS
        )
        return ui.tags.details(
            ui.tags.summary(
                f"Fenestration counts · Inner L {left} / R {right} · Edge L {edge_left} / R {edge_right}"
            ),
            fenestration_fields("edit", leaf),
            ui.input_action_button("save_fenestration_counts", "Save counts"),
        )

    def cut_off_control(leaf):
        cut_off = leaf["cut_off"]
        return ui.tags.details(
            ui.tags.summary("Leaf status"),
            ui.p("Cut-off leaves appear in yellow in the Collection illustration."),
            route_button(
                "Undo cut-off mark" if cut_off else "Mark as cut off",
                "undo_cut_off" if cut_off else "cut_off",
                value=str(leaf["id"]),
                class_="btn",
            ),
        )

    @reactive.calc
    def dashboard_sections():
        if not signed_in():
            return None, None
        try:
            identity.owner()
            data = dashboard_data()
        except (AuthError, SQLAlchemyError):
            return ui.p(
                "Dashboard unavailable. Reconnect or sign in again.",
                class_="dashboard-empty",
            ), None
        if not data:
            return ui.div(
                ui.h1("Growth dashboard"),
                ui.p("Choose a plant and open a leaf from Collection."),
                class_="panel dashboard-empty",
            ), None
        leaf = data["leaf"]
        if (
            leaf["status"] == "hardened"
            and not data["actual"]
            and not data["damaged_measurements"]
            and not data["current"]
        ):
            return ui.div(
                ui.div(
                    ui.h1(
                        f"Leaf {leaf['number']} · {'Cut off' if leaf['cut_off'] else 'Hardened'}"
                    ),
                    route_button("Leaf history", "history"),
                    class_="page-heading",
                ),
                ui.div(
                    ui.tags.article(
                        ui.h2("Recorded final blade length"),
                        ui.div(fmt(leaf["final"], " in"), class_="forecast-value"),
                        ui.p("Approximate measurement")
                        if leaf["final_quality"] == "approximate"
                        else None,
                        class_="forecast current-reading",
                    ),
                    ui.tags.article(
                        ui.h2("Final blade width"),
                        ui.div(
                            fmt(leaf["width"], " in")
                            if leaf["width"] is not None
                            else "—",
                            class_="forecast-value",
                        ),
                        class_="forecast",
                    ),
                    class_="headlines",
                )
                if leaf["final"] is not None
                else ui.p("No dimensions recorded."),
                ui.p(f"Hardened {date(leaf['hardened_at'], zone(), 'date only')}")
                if leaf["hardened_at"]
                else None,
                ui.p(leaf["notes"]) if leaf["notes"] else None,
                ui.tags.details(
                    ui.tags.summary("Edit final dimensions"),
                    ui.input_checkbox(
                        "edit_historical_clear", "Clear recorded length and width"
                    ),
                    ui.panel_conditional(
                        "!input.edit_historical_clear",
                        ui.input_text(
                            "edit_historical_length",
                            "Final blade length",
                            value=str(leaf["final"] or ""),
                        ),
                        ui.input_text(
                            "edit_historical_width",
                            "Final blade width (optional)",
                            value=str(leaf["width"] or ""),
                        ),
                        ui.input_select(
                            "edit_historical_unit", "Dimension unit", ["in", "cm"]
                        ),
                        ui.input_select(
                            "edit_historical_quality",
                            "Dimension quality",
                            {"observed": "Measured", "approximate": "Approximate"},
                            selected=leaf["final_quality"] or "observed",
                        ),
                    ),
                    ui.input_action_button(
                        "update_hardened_dimensions",
                        "Save final dimensions",
                        class_="primary",
                    ),
                )
                if not leaf["cut_off"] or leaf["final"] is not None
                else None,
                edit_leaf_outline_control(leaf),
                trace_variegation_control(leaf),
                fenestration_control(leaf),
                cut_off_control(leaf),
                class_="historical-leaf-dashboard",
            ), None
        origin, initial, observed = elapsed(data)
        latest = observed[-1] if observed else None
        current = data["current"] or {}
        official = current.get("endpoint")
        target = current.get("next_length")
        archived = "archive_forecast" in input and bool(input.archive_forecast())
        if archived and current:
            issue_quality = data["run"]["snapshot"].get("issuance_precision", "exact")
            archive_note = ui.p(
                f"Archived forecast · {current['status']} · issuance {issue_quality}",
                class_="eyebrow",
            )
        else:
            archive_note = None
        diagnostic = data["run"]["diagnostics"] if data["run"] else {}
        previous = next(
            (
                row
                for row in data["history"]
                if row["kind"] == "official"
                and row["id"] != current.get("id")
                and (
                    not archived
                    or row["cutoff"] <= current.get("cutoff", row["cutoff"])
                )
                and row["endpoint"] is not None
            ),
            None,
        )
        delta = (
            official - previous["endpoint"]
            if official is not None and previous
            else None
        )
        reference = data["reference"]
        rate = latest["rate"] if latest else None
        last_rate = observed[-2]["rate"] if len(observed) > 1 else None
        velocity_change = (
            rate - last_rate if rate is not None and last_rate is not None else None
        )
        stable_hint = any(
            1 <= (b["observed_at"] - a["observed_at"]) / DAY <= 2
            and abs(b["length_in"] - a["length_in"]) <= 0.0625
            for a in data["actual"][:-1]
            for b in data["actual"][-1:]
        )
        specimen = next(
            (item for item in plants() if str(item["id"]) == selected_plant()), None
        )
        damage = data["damaged_measurements"]
        remaining = damage[-1] if damage else None
        damaged_projection = data["remaining_forecast"]
        pre_break = data["pre_break"]
        damage_cards = (
            (
                ui.tags.article(
                    ui.h2("Projected final remaining length"),
                    ui.div(
                        fmt(damaged_projection["endpoint"], " in"),
                        class_="forecast-value",
                    ),
                    ui.p(damaged_projection["status"]),
                    ui.p(
                        f"Started at {damaged_projection['start_length']:.2f} in · "
                        f"{damaged_projection['followups']} follow-up readings"
                    ),
                    class_="forecast forecast-projection",
                ),
                ui.tags.article(
                    ui.h2("Intact forecast before the break"),
                    ui.div(
                        fmt(pre_break["endpoint"], " in") if pre_break else "—",
                        class_="forecast-value",
                    ),
                    ui.p(
                        date(pre_break["issued_at"], zone())
                        if pre_break
                        else "No intact endpoint forecast was issued before the break."
                    ),
                    ui.p(
                        "Open Forecast snapshot to review earlier forecasts and their curves."
                    ),
                    class_="forecast forecast-next",
                ),
            )
            if damaged_projection and not archived
            else ()
        )
        overview = ui.TagList(
            ui.div(
                ui.div(
                    ui.h1("Growth dashboard"),
                    ui.p(
                        specimen["display_name"],
                        " · ",
                        ui.tags.em(specimen["species"]),
                        class_="specimen-context",
                    )
                    if specimen
                    else None,
                ),
                ui.div(
                    ui.span(
                        f"Leaf {leaf['number']} · {'Cut off' if leaf['cut_off'] else leaf['status'].replace('_', ' ').capitalize()}",
                        class_="phase-label leaf-cut-off"
                        if leaf["cut_off"]
                        else "phase-label",
                    ),
                    route_button(
                        "Add measurement", "measurement", class_="btn primary"
                    ),
                    route_button("Leaf history", "history"),
                    class_="leaf-dashboard-actions",
                ),
                class_="page-heading",
            ),
            ui.div(
                ui.tags.article(
                    ui.h2(
                        "Last measured length"
                        if leaf["cut_off"]
                        else "Remaining blade length"
                        if remaining
                        else "Current length"
                    ),
                    ui.div(
                        fmt(float(remaining["length_in"]), " in")
                        if remaining
                        else fmt(latest["length"], " in")
                        if latest
                        else "—",
                        class_="forecast-value",
                    ),
                    ui.p(
                        date(remaining["observed_at"], zone())
                        if remaining
                        else date(data["actual"][-1]["observed_at"], zone())
                        if latest
                        else "No observations"
                    ),
                    ui.p("Tip damage")
                    if remaining
                    else ui.p(
                        f"Day {latest['day']:.3f}"
                        + (
                            " since first measurement"
                            if not leaf["emergence"]
                            else " since estimated emergence"
                            if leaf["precision"] == "approximate"
                            else ""
                        )
                        + f" · {data['actual'][-1]['precision']}"
                    )
                    if latest
                    else None,
                    class_="forecast current-reading",
                ),
                *damage_cards,
                *(
                    (
                        ui.tags.article(
                            ui.h2("Projected final blade length"),
                            archive_note,
                            ui.p(
                                "Tip damage recorded. The archived intact forecast describes the original blade. The live Dashboard shows the remaining-blade projection.",
                                class_="analysis-note",
                            )
                            if data["damaged_measurements"]
                            else None,
                            ui.div(fmt(official, " in"), class_="forecast-value"),
                            ui.p(
                                diagnostic.get(
                                    "diagnostic",
                                    "Forecast paused"
                                    if remaining
                                    else "Save an observation or retry the forecast.",
                                )
                                if official is None
                                else f"{current['confidence'].capitalize()} confidence"
                            ),
                            ui.p(
                                "Scenario range (in) ",
                                fmt(current["lower_bound"]),
                                "–",
                                fmt(current["upper_bound"]),
                            )
                            if current.get("lower_bound") is not None
                            else None,
                            ui.p(
                                f"Previous {fmt(previous['endpoint'], ' in')} · {float(delta):+.2f} in "
                                f"({float(delta / previous['endpoint'] * 100):+.1f}%)"
                            )
                            if delta is not None
                            else None,
                            ui.p(
                                "Projected multiplier ",
                                fmt(float(official) / initial, "×"),
                            )
                            if initial and official
                            else None,
                            class_="forecast forecast-projection",
                        ),
                        ui.tags.article(
                            ui.h2("Next measurement"),
                            ui.div(fmt(target, " in"), class_="forecast-value"),
                            ui.p(
                                date(current.get("target"), zone())
                                if target is not None
                                else "Insufficient observations"
                            ),
                            ui.p(
                                "Expected gain ",
                                fmt(float(target) - latest["length"], " in"),
                            )
                            if latest and target is not None
                            else None,
                            ui.p(
                                "Strict +24h from latest ",
                                fmt(diagnostic["plus_24"], " in"),
                            )
                            if diagnostic.get("plus_24") is not None
                            else None,
                            class_="forecast forecast-next",
                        ),
                    )
                    if not damage_cards and (not leaf["cut_off"] or archived)
                    else ()
                ),
                class_="headlines",
            ),
            edit_leaf_outline_control(leaf),
            trace_variegation_control(leaf),
            fenestration_control(leaf),
            cut_off_control(leaf),
        )
        metrics_view = ui.TagList(
            ui.div(
                ui.h2("Growth metrics"),
                ui.div(
                    *[
                        ui.div(ui.span(label), ui.tags.strong(value))
                        for label, value in (
                            (
                                "Last gain",
                                fmt(latest["gain"], " in") if latest else "—",
                            ),
                            (
                                "Last gain %",
                                fmt(latest["gain_pct"], "%") if latest else "—",
                            ),
                            ("24h velocity", fmt(rate, " in/day")),
                            ("Velocity change", fmt(velocity_change, " in/day")),
                            (
                                "Velocity change %",
                                fmt(velocity_change / last_rate * 100, "%")
                                if velocity_change is not None and last_rate
                                else "—",
                            ),
                            (
                                "Expansion",
                                fmt(latest["multiplier"], "×") if latest else "—",
                            ),
                            (
                                "Expansion gain %",
                                fmt((latest["multiplier"] - 1) * 100, "%")
                                if latest and latest["multiplier"]
                                else "—",
                            ),
                            (
                                "Average velocity",
                                fmt(latest["mean"], " in/day") if latest else "—",
                            ),
                            (
                                "Peak observed rate",
                                fmt(
                                    max(
                                        (
                                            row["rate"]
                                            for row in observed
                                            if row["rate"] is not None
                                        ),
                                        default=None,
                                    ),
                                    " in/day",
                                ),
                            ),
                            (
                                "Projected size-up",
                                fmt(100 * (official / reference["final"] - 1), "%")
                                if official and reference
                                else "—",
                            ),
                            (
                                "Projected plateau",
                                f"Day {current['plateau']:.2f} · {date(origin + current['plateau'] * DAY, zone())}"
                                if origin and current.get("plateau") is not None
                                else "—",
                            ),
                            (
                                "Current phase",
                                "Cut off"
                                if leaf["cut_off"]
                                else leaf["status"].replace("_", " "),
                            ),
                        )
                    ],
                    class_="metrics",
                ),
                ui.p(
                    "Recent measurements suggest stable length. Confirm the lifecycle change in Log."
                )
                if stable_hint and leaf["status"] == "expanding" and not leaf["cut_off"]
                else None,
                class_="panel metrics-panel",
            ),
            ui.tags.details(
                ui.tags.summary("Retry or choose a future target"),
                datetime_field("next_target", "Future local target (optional)"),
                ui.input_action_button("retry", "Calculate forecast"),
            )
            if not leaf["cut_off"]
            else None,
        )

        return overview, metrics_view

    @render.ui
    def dashboard():
        return dashboard_sections()[0]

    @render.ui
    def growth_metrics():
        return dashboard_sections()[1]

    @render.ui
    def chart_controls():
        if not signed_in():
            return None
        identity.owner()
        data = dashboard_data()
        if not data or not data["actual"]:
            return None
        current = data["current"]
        original = (
            float(current["endpoint"]) if current and current["endpoint"] else None
        )
        return ui.TagList(
            ui.input_select(
                "chart_window",
                "Time window",
                {
                    "growth": "Growth cycle",
                    "observed": "Observed window",
                    "full": "All time points",
                },
            ),
            ui.input_checkbox("care_overlay", "Show care events"),
            ui.input_checkbox("normalized", "Normalize to emergence length"),
            ui.p(
                "Open diamonds indicate approximate observations.",
                class_="analysis-note observed-key",
            ),
            ui.tags.details(
                ui.tags.summary("Explore a scenario"),
                ui.p(
                    "Scenario range is a set of alternatives, not a confidence interval."
                ),
                ui.input_checkbox(
                    "scenario", "Explore alternate endpoint and duration"
                ),
                ui.input_slider(
                    "scenario_length",
                    "Final length (in)",
                    0.0625,
                    max(100, (original or 1) * 2),
                    original or 1,
                    step=0.0625,
                ),
                ui.input_slider(
                    "scenario_duration",
                    "Plateau day",
                    1,
                    180,
                    min(180, max(1, current["plateau"] or 25)) if current else 25,
                ),
                ui.input_action_button("reset_scenario", "Reset to official"),
            )
            if original
            else None,
        )

    @reactive.effect
    @reactive.event(input.reset_scenario)
    def reset_scenario():
        ui.update_checkbox("scenario", value=False)
        data = dashboard_data()
        if data and data["current"]:
            ui.update_slider(
                "scenario_length", value=float(data["current"]["endpoint"])
            )
            ui.update_slider("scenario_duration", value=data["current"]["plateau"])

    @reactive.calc
    def alternate():
        data = dashboard_data()
        if (
            not data
            or not data["current"]
            or not data["current"]["endpoint"]
            or not input.scenario()
        ):
            return None
        origin, _initial, observed = elapsed(data)
        latest = observed[-1]
        target = (data["current"]["target"] - origin) / DAY
        endpoint = max(latest["length"], input.scenario_length())
        plateau = max(latest["day"] + 0.25, input.scenario_duration())
        next_length = min(
            endpoint, max(latest["length"], float(data["current"]["next_length"]))
        )
        return curve(
            latest["day"], latest["length"], target, next_length, plateau, endpoint
        )

    @reactive.effect
    async def update_charts():
        if not signed_in():
            await session.send_custom_message("leaflab.charts", {"charts": None})
            return
        try:
            identity.owner()
            data = dashboard_data()
        except (AuthError, SQLAlchemyError):
            await session.send_custom_message("leaflab.charts", {"charts": None})
            return
        if not data or not data["actual"]:
            await session.send_custom_message("leaflab.charts", {"charts": None})
            return
        scenario = alternate()
        local_zone = zone()
        normalize = bool(input.normalized()) and bool(elapsed(data)[1])
        window = input.chart_window()
        mode = input.residual_mode()
        charts = {
            "trajectory": plot(
                data,
                local_zone,
                scenario,
                normalize,
                care=bool(input.care_overlay()),
                view=window,
            ),
            "velocity": plot(data, local_zone, scenario, velocity=True, view=window),
            "residuals": residual_plot(data, mode),
            "width_growth": blade_width_plot(data),
        }
        snapshot = (data["current"] or {}).get("id")
        for name, chart in charts.items():
            axis_mode = mode if name == "residuals" else window
            chart.update_layout(
                uirevision=f"{data['leaf']['id']}:{snapshot}:{axis_mode}:{normalize}"
            )
        await session.send_custom_message(
            "leaflab.charts",
            {
                "charts": {
                    name: json.loads(chart.to_json()) for name, chart in charts.items()
                }
            },
        )

    @render.ui
    def width_summary():
        if not signed_in():
            return None
        data = dashboard_data()
        if not data:
            return None
        widths = measured_widths(data["actual"] + data["damaged_measurements"])
        latest = widths[-1] if widths else None
        run = data["run"]
        projection = run["diagnostics"].get("width_projection") if run else None
        leaf = data["leaf"]
        values = []
        if latest:
            values.extend(
                [
                    ("Latest measured width", fmt(latest["width_in"], " in")),
                    (
                        "Measured width / length",
                        fmt(100 * latest["width_in"] / latest["length_in"], "%"),
                    ),
                ]
            )
        if len(widths) > 1:
            days = (latest["observed_at"] - widths[-2]["observed_at"]) / DAY
            if days > 0:
                values.append(
                    (
                        "Latest width velocity",
                        fmt(
                            float(latest["width_in"] - widths[-2]["width_in"]) / days,
                            " in/day",
                            3,
                        ),
                    )
                )
        if leaf["width"] is not None and leaf["status"] in {
            "length_stable",
            "hardened",
        }:
            values.append(("Confirmed final width", fmt(leaf["width"], " in")))
        if projection:
            values.append(("Projected final width", fmt(projection["final"], " in")))
            if projection["next"] is not None:
                values.append(("Projected next width", fmt(projection["next"], " in")))
        return ui.TagList(
            table(["Width metric", "Value"], values) if values else None,
            ui.p(
                f"Projection uses {projection['pairs']} paired readings from this leaf."
            )
            if projection
            else ui.p(
                "Width forecasts require three paired readings and an intact length forecast. Width readings are retained after tip damage."
            ),
        )

    @render.ui
    def model_diagnostics():
        if not signed_in():
            return None
        data = dashboard_data()
        if not data or not data["run"]:
            return None
        run, previous = data["run"], data["previous_run"]
        fit, prior_fit = replay_fit(run), replay_fit(previous)
        current = data["current"]
        reasons = revision_reasons(run, previous, fit, prior_fit)
        fields = [
            ("Model", f"{run['version']} · {run['code_version']}"),
            ("Issued", date(run["issued_at"], zone())),
            (
                "Reference",
                (run["snapshot"].get("reference") or {}).get("specimen", "—"),
            ),
            ("Issued endpoint", fmt(current["endpoint"], " in")),
            ("Issued plateau", fmt(current["plateau"], " days")),
            ("Confidence label", current["confidence"]),
        ]
        diagnostics = []
        if fit:
            lo, hi = fit["bounds"]
            active = [
                f"{parameter} at the {'lower' if side < 0 else 'upper'} bound"
                for parameter, side in zip(("Endpoint", "Duration"), fit["active_mask"])
                if side
            ]
            fields.extend(
                [
                    ("Fitted endpoint", fmt(fit["fitted"], " in", 4)),
                    (
                        "Fitted expansion duration",
                        fmt(fit["duration"], " days", 4)
                        + (" · optimized" if fit["unlocked"] else " · fixed"),
                    ),
                    ("Baseline prior", fmt(fit["baseline"], " in", 4)),
                    ("Square prior", fmt(fit["allometry"], " in", 4)),
                    ("Combined prior", fmt(fit["prior"], " in", 4)),
                    (
                        "Fit / prior blend",
                        f"{fit['weight']:.2%} / {1 - fit['weight']:.2%}",
                    ),
                    (
                        "Endpoint after blend, before rounding",
                        fmt(fit["blended"], " in", 4),
                    ),
                    (
                        "Next-length velocity blend",
                        f"{fit['recent_velocity_weight']:.0%} recent / {1 - fit['recent_velocity_weight']:.0%} reference when both slopes are available before plateau",
                    ),
                    ("Endpoint rounding increment", fmt(fit["quantum"], " in", 4)),
                    ("Endpoint bounds", f"{lo[0]:.6f} to {hi[0]:.4f} in"),
                    ("Duration bounds", f"{lo[1]:.4f} to {hi[1]:.4f} days"),
                    (
                        "Bound status",
                        ", ".join(active) or "No fitted parameter at a bound",
                    ),
                    ("Soft-L1 objective", fmt(fit["cost"], digits=4)),
                ]
            )
            if "duration_scale" in fit:
                fields.extend(
                    [
                        ("Fit status", fit["status"]),
                        ("Duration information", f"{fit['duration_information']:.2%}"),
                        (
                            "Duration regularization",
                            f"{fit['duration_anchor']:.3f} day anchor · {fit['duration_scale']:.3f} day scale",
                        ),
                    ]
                )
            diagnostics = [
                ui.h4("Observation fit residuals"),
                table(
                    ["Day", "Observed (in)", "Fitted (in)", "Observed − fitted (in)"],
                    [
                        [
                            f"{day:.3f}",
                            f"{actual:.4f}",
                            f"{modeled:.4f}",
                            f"{actual - modeled:+.4f}",
                        ]
                        for day, actual, modeled in fit["residuals"]
                    ],
                ),
                ui.h4("Alternative durations"),
                ui.p(
                    "Each row refits the endpoint with duration held at the stated value. These are sensitivity checks. Use Explore a scenario to plot a chosen pair."
                ),
                table(
                    [
                        "Fixed duration (days)",
                        "Fitted endpoint (in)",
                        "Soft-L1 objective",
                    ],
                    [
                        [f"{duration:.3f}", f"{final:.4f}", f"{cost:.4f}"]
                        for duration, final, cost in fit["scenarios"]
                    ],
                ),
            ]
        return ui.tags.details(
            ui.tags.summary("Model diagnostics"),
            ui.p(
                "Fit diagnostics saved at forecast issuance."
                if run["version"] == FORECAST_VERSION
                else "Replayed from the archived inputs and checked against the stored pre-rounding endpoint."
            )
            if fit
            else ui.p(
                "This archive has no reproducible reference fit. Issued values are shown below."
            ),
            table(["Parameter", "Value"], fields),
            ui.h4("Changes since the preceding forecast"),
            ui.tags.ul(*(ui.tags.li(reason) for reason in reasons)),
            *diagnostics,
            class_="analysis-panel",
        )

    @render.ui
    def residual_summary():
        if not signed_in():
            return None
        identity.owner()
        data = dashboard_data()
        if not data or not data["actual"]:
            return None
        mode = input.residual_mode()
        if mode == "scored":
            statistics = assessment(data["scores"], data["actual"])
            explanation = "Observed length minus the prediction aligned to its observation time when available."
            indicators = (
                [
                    ("n", statistics["count"]),
                    ("MAE", fmt(statistics["mae"], " in", 4)),
                    ("RMSE", fmt(statistics["rmse"], " in", 4)),
                    ("Bias", fmt(statistics["bias"], " in", 4)),
                ]
                if statistics
                else []
            )
        else:
            explanation = "Observed length minus the reference or frozen baseline at the same elapsed day."
            indicators = [
                ("Observations", len(data["actual"])),
                ("Reference anchors", len(data["anchors"])),
            ]
        return ui.TagList(
            ui.p(explanation, class_="analysis-note"),
            ui.div(
                *(
                    ui.div(ui.span(label), ui.tags.strong(value))
                    for label, value in indicators
                ),
                class_="analysis-stats",
            )
            if indicators
            else None,
        )

    @render.ui
    def details():
        if not signed_in():
            return None
        identity.owner()
        data = dashboard_data()
        if not data or not data["actual"]:
            return None
        origin, initial, observed = elapsed(data)
        curves = comparison_curves(data)
        daily = alternate() or curves["official"]
        latest = observed[-1]
        reference = data["reference"]
        ref_final = float(reference["final"]) if reference else None
        diag = data["run"]["diagnostics"] if data["run"] else {}
        comparison = [
            ("Historical reference", ref_final, "historical"),
            ("Relative curve diagnostic", diag.get("relative"), None),
        ]
        comparison.extend(
            (row["kind"].replace("_", " "), float(row["endpoint"]), row["kind"])
            for row in data["history"]
            if row["endpoint"]
            and (row["kind"].startswith("baseline") or row == data["current"])
        )
        comparisons = []
        for label, final, kind in comparison:
            if final is None:
                continue
            aligned = interpolate(curves[kind], latest["day"]) if kind else None
            comparisons.append(
                (
                    label,
                    fmt(final),
                    fmt(100 * latest["length"] / final, "%"),
                    fmt(final / initial, "×") if initial else "—",
                    fmt((final / ref_final - 1) * 100, "%") if ref_final else "—",
                    fmt(latest["length"] - aligned) if aligned is not None else "—",
                )
            )
        evidence = interpolate(curves["historical"], latest["day"])
        assessment_text = [
            f"Latest measured velocity {fmt(latest['rate'], ' in/day', 4)}.",
            f"At Day {latest['day']:.3f}, observed length differs from reference by "
            f"{latest['length'] - evidence:+.3f} in."
            if evidence is not None
            else "No time-aligned reference.",
            f"Forecast confidence {data['current']['confidence']}."
            if data["current"]
            else "No current forecast.",
        ]
        residual_rows = [
            (
                label,
                fmt(day, digits=3),
                fmt(actual, digits=4),
                fmt(expected, digits=4),
                f"{actual - expected:+.4f}",
            )
            for label, values in residual_values(data, input.residual_mode()).items()
            for day, actual, expected in values
        ]
        return ui.TagList(
            ui.p(" ".join(assessment_text)),
            ui.tags.details(
                ui.tags.summary("Residual values"),
                table(
                    [
                        "Comparison",
                        "Elapsed day",
                        "Observed (in)",
                        "Expected (in)",
                        "Residual (in)",
                    ],
                    residual_rows,
                )
                if residual_rows
                else ui.p("No comparable observations in this view."),
            ),
            ui.tags.details(
                ui.tags.summary("Daily forecast"),
                table(
                    [
                        "Day",
                        "Local time",
                        "Reference (in)",
                        "Frozen multiplier",
                        "Frozen square",
                        "Length (in)",
                        "Gain (in)",
                        "% of target",
                    ],
                    [
                        (
                            fmt(x, digits=3),
                            date(origin + x * DAY, zone()),
                            fmt(interpolate(curves["historical"], x)),
                            fmt(interpolate(curves["baseline_constant"], x)),
                            fmt(interpolate(curves["baseline_square"], x)),
                            fmt(y),
                            fmt(y - daily[i - 1][1]) if i else "—",
                            fmt(100 * y / daily[-1][1], "%"),
                        )
                        for i, (x, y) in enumerate(daily)
                    ],
                ),
            ),
            ui.tags.details(
                ui.tags.summary("Damaged blade readings"),
                table(
                    ["Time", "Remaining length (in)", "Width (in)", "Notes"],
                    [
                        [
                            date(row["observed_at"], zone(), row["precision"]),
                            fmt(float(row["length_in"])),
                            fmt(row.get("width_in")),
                            row["notes"] or "—",
                        ]
                        for row in data["damaged_measurements"]
                    ],
                ),
            )
            if data["damaged_measurements"]
            else None,
            ui.tags.details(
                ui.tags.summary("Observation log"),
                table(
                    [
                        "Time",
                        "Day",
                        "Length (in)",
                        "Width (in)",
                        "Gain",
                        "Hours",
                        "In/day",
                        "Multiplier",
                        "Quality",
                    ],
                    [
                        (
                            date(row["observed_at"], zone(), row["precision"]),
                            fmt(metric["day"], digits=3),
                            fmt(metric["length"]),
                            fmt(row.get("width_in")),
                            fmt(metric["gain"]),
                            fmt(metric["hours"]),
                            fmt(metric["rate"], digits=4),
                            fmt(metric["multiplier"], "×"),
                            row["quality"] + " · " + row["precision"],
                        )
                        for row, metric in zip(data["actual"], observed)
                    ],
                ),
            ),
            ui.tags.details(
                ui.tags.summary("Compare forecast endpoints"),
                table(
                    [
                        "Forecast",
                        "Final (in)",
                        "Progress",
                        "Multiplier",
                        "Size-up",
                        "Residual (in)",
                    ],
                    comparisons,
                ),
            ),
        )

    @render.ui
    def history():
        if not signed_in():
            return None
        identity.owner()
        data = dashboard_data()
        if not data:
            return ui.p("Select a leaf to view history.")
        summary = assessment(data["scores"], data["actual"])
        owner = identity.owner()
        generations = []
        for leaf in leaves():
            actual = service.get_active_measurements(owner, leaf["id"])
            initial = (
                float(actual[0]["length_in"])
                if actual and actual[0]["observed_at"] == leaf["emergence"]
                else None
            )
            final = float(leaf["final"]) if leaf["final"] else None
            origin = leaf["emergence"] or (actual[0]["observed_at"] if actual else None)
            duration = (
                (leaf["stable_at"] - leaf["emergence"]) / DAY
                if leaf["emergence"] and leaf["stable_at"]
                else None
            )
            measured = metrics(
                [(row["observed_at"] - origin) / DAY for row in actual],
                [float(row["length_in"]) for row in actual],
                initial,
            )
            peak = max(
                (row["rate"] for row in measured if row["rate"] is not None),
                default=None,
            )
            generations.append(
                (
                    leaf["number"],
                    "Cut off" if leaf["cut_off"] else leaf["status"],
                    date(leaf["emergence"], zone()),
                    fmt(initial),
                    fmt(final),
                    fmt(leaf["width"]),
                    fmt(final / initial, "×") if final and initial else "—",
                    fmt(duration),
                    fmt(peak),
                    leaf["medium"],
                    "Stressed · " + (leaf["notes"] or "")
                    if leaf["stressed"]
                    else leaf["notes"],
                )
            )
        superseded = {row["supersedes"] for row in data["scores"]}
        latest_measurements = {
            str(row["id"])
            for row in service.get_active_measurements(owner, selected_leaf())
        }
        visible_scores = [
            row
            for row in data["scores"]
            if row["id"] not in superseded
            and (
                row["measurement_id"] is None
                or str(row["measurement_id"]) in latest_measurements
            )
        ]
        return ui.TagList(
            ui.div(
                ui.h1("History"),
                route_button("Back to leaf dashboard", "leaf", value=selected_leaf()),
                class_="page-heading",
            ),
            ui.h2("Forecast performance"),
            ui.p(
                f"{summary['count']} matched target(s) · MAE {summary['mae']:.3f} in · "
                f"RMSE {summary['rmse']:.3f} in · Bias {summary['bias']:+.3f} in"
            )
            if summary
            else ui.p("No eligible matched predictions yet."),
            table(
                [
                    "Target",
                    "Actual time",
                    "Original prediction",
                    "Aligned",
                    "Actual",
                    "Original error",
                    "Aligned error",
                    "Error %",
                    "Issuance stage",
                    "Days before confirmed plateau",
                ],
                [
                    (
                        date(row["target"], zone())
                        if row["target"]
                        else "Confirmed final",
                        date(row["actual_at"], zone()),
                        fmt(row["prediction"]),
                        fmt(row["aligned"]),
                        fmt(row["actual"]),
                        fmt(row["actual"] - row["prediction"]),
                        fmt(row["actual"] - row["aligned"]) if row["aligned"] else "—",
                        fmt(
                            100
                            * (
                                row["actual"] / (row["aligned"] or row["prediction"])
                                - 1
                            ),
                            "%",
                        ),
                        row.get("stage"),
                        fmt(row["days_before_plateau"])
                        if "days_before_plateau" in row
                        else "—",
                    )
                    for row in visible_scores
                ],
            ),
            ui.h2("Forecast archive"),
            table(
                ["Issued", "Kind", "Final", "Next", "Target", "Status"],
                [
                    (
                        date(row["issued_at"], zone()),
                        row["kind"],
                        fmt(row["endpoint"]),
                        fmt(row["next_length"]),
                        date(row["target"], zone()),
                        row["status"],
                    )
                    for row in data["history"]
                ],
            ),
            ui.h2("Final-width forecast performance"),
            table(
                ["Issued", "Projected width (in)", "Final width (in)", "Error (in)"],
                [
                    (
                        date(row["issued_at"], zone()),
                        fmt(fit["final"]),
                        fmt(data["leaf"]["width"]),
                        fmt(fit["final"] - float(data["leaf"]["width"])),
                    )
                    for row in data["width_history"]
                    for fit in [row["projection"]]
                    if data["leaf"]["width"] is not None
                    and data["leaf"]["stable_at"]
                    and row["issued_at"] < data["leaf"]["stable_at"]
                    and (
                        not data["damaged_measurements"]
                        or data["damaged_measurements"][0]["observed_at"]
                        > data["leaf"]["stable_at"]
                    )
                ],
            )
            if data["width_history"]
            else ui.p("No archived width projections."),
            ui.h2("Leaf generations"),
            table(
                [
                    "Leaf",
                    "Stage",
                    "Emergence",
                    "Initial (in)",
                    "Final length (in)",
                    "Final width (in)",
                    "Expansion",
                    "Duration (days)",
                    "Peak (in/day)",
                    "Medium",
                    "Context",
                ],
                generations,
            ),
            ui.h2("Care events"),
            table(
                ["Start", "End", "Category", "Precision", "Notes"],
                [
                    (
                        date(row["starts_at"], zone(), row["precision"]),
                        date(row["ends_at"], zone(), row["precision"]),
                        row["category"],
                        row["precision"],
                        row["notes"],
                    )
                    for row in data["care"]
                ],
            ),
        )

    def authorized_export():
        try:
            owner = identity.owner()
        except AuthError:
            raise HTTPException(401, "Sign in to export") from None
        try:
            return service.export_owner_data(owner)
        except SQLAlchemyError:
            raise HTTPException(503, "Export temporarily unavailable") from None

    @output(suspend_when_hidden=False)
    @render.download_button(filename="leaflab.json", media_type="application/json")
    def download_json():
        return (json_data(authorized_export()),)

    @output(suspend_when_hidden=False)
    @render.download_button(filename="leaflab-csv.zip", media_type="application/zip")
    def download_zip():
        from io import BytesIO
        from zipfile import ZIP_DEFLATED, ZipFile

        values = authorized_export()
        stream = BytesIO()
        with ZipFile(stream, "w", ZIP_DEFLATED) as archive:
            for name in TABLES:
                archive.writestr(name + ".csv", export_csv(values[name]))
        return (stream.getvalue(),)


app = App(app_ui, server, static_assets=Path(__file__).parent / "www")

app.sanitize_errors = True
app.sanitize_error_msg = (
    "This view is unavailable. Check the connection or sign in again."
)
