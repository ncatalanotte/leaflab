from uuid import UUID

from shiny import reactive, render, ui

from .collection_records import (
    METHODS,
    POSITIONS,
    POT_EVENT_KINDS,
    ROOTS,
    STAGES,
    VARIEGATION,
    label_code,
    optional_date,
    size_text,
    species_name,
)
from .domain import DomainError


def pot_inputs(prefix, choices, *, unlink=False, selected=""):
    return ui.TagList(
        ui.input_select(
            f"{prefix}_pot",
            "Pot",
            {
                "": "No pot" if unlink else "Assign later",
                **choices,
                "new": "Create a new pot",
            },
            selected=selected,
        ),
        ui.panel_conditional(
            f"input.{prefix}_pot === 'new'",
            ui.input_text(f"{prefix}_pot_name", "Pot label"),
            ui.input_text(f"{prefix}_diameter", "Pot diameter"),
            ui.input_text(f"{prefix}_depth", "Pot depth (optional)"),
            ui.input_select(f"{prefix}_size_unit", "Pot size unit", ["in", "cm"]),
            ui.input_text(f"{prefix}_medium", "Pot substrate (optional)"),
        ),
    )


def pot_values(input, prefix, today):
    def value(suffix):
        return input[f"{prefix}_{suffix}"]()

    selection = value("pot")
    return {
        "selection": selection,
        "on": today,
        "dimensions": {
            "name": value("pot_name"),
            "diameter": value("diameter"),
            "depth": value("depth"),
            "unit": value("size_unit"),
            "medium": value("medium"),
        }
        if selection == "new"
        else None,
    }


def label_preview(prefix, record, scientific, common, lines):
    code = label_code(prefix, record["id"])
    common = (common or "").strip()
    return ui.tags.details(
        ui.tags.summary("Print / Reprint label"),
        ui.div(
            ui.div(
                ui.tags.strong(scientific, class_="label-scientific"),
                ui.tags.em(common, class_="label-common")
                if common and common.casefold() != scientific.casefold()
                else None,
                *(ui.span(line, class_="label-line") for line in lines if line),
                ui.Tag(
                    "svg",
                    {
                        "data-qr-code": code,
                        "role": "img",
                        "aria-label": f"QR code {code}",
                    },
                ),
                ui.tags.code(code, class_="label-code"),
                class_="print-label",
            ),
            ui.tags.label(
                "Label width ",
                ui.tags.select(
                    *(
                        ui.tags.option(
                            f"{width} mm", value=str(width), selected=width == 62
                        )
                        for width in (38, 50, 62, 76)
                    ),
                    data_label_width="",
                    class_="form-select",
                ),
            ),
            ui.tags.button(
                "Print label", type="button", class_="btn primary", data_print_label=""
            ),
            ui.div(
                ui.tags.button(
                    "Add to print queue",
                    type="button",
                    class_="btn",
                    data_add_label_sheet="",
                ),
                ui.tags.button(
                    "Open print queue",
                    type="button",
                    class_="btn",
                    data_journal_route="tool",
                    data_journal_value="Print Labels",
                ),
                ui.p("0 of 4 labels", role="status", data_label_sheet_status=""),
                class_="label-sheet-controls",
            ),
            class_="label-preview",
        ),
    )


def print_labels_panel():
    return ui.nav_panel(
        "Print Labels",
        ui.h1("Print Labels"),
        ui.p(
            "Choose 4 × 6 paper at actual size in the print dialog. Each sheet has four stacked labels."
        ),
        ui.tags.section(
            ui.p("0 of 4 labels", role="status", data_label_sheet_status=""),
            ui.tags.ol(
                *(
                    ui.tags.li(
                        ui.div(
                            ui.tags.strong("Empty slot", data_queue_name=""),
                            ui.tags.code(data_queue_code="", hidden=True),
                        ),
                        ui.tags.button(
                            "Remove",
                            type="button",
                            class_="btn",
                            data_remove_label=str(index),
                            aria_label=f"Remove label {index + 1}",
                            hidden=True,
                        ),
                        data_label_slot=str(index),
                    )
                    for index in range(4)
                ),
                class_="label-queue-list",
            ),
            ui.div(
                ui.tags.button(
                    "Print labels",
                    type="button",
                    class_="btn primary",
                    data_print_label_sheet="",
                    disabled=True,
                ),
                ui.tags.button(
                    "Clear queue",
                    type="button",
                    class_="btn",
                    data_clear_label_sheet="",
                    disabled=True,
                ),
                ui.tags.button(
                    "Back to Collection",
                    type="button",
                    class_="btn",
                    data_journal_route="collection",
                ),
                class_="label-sheet-actions",
            ),
            class_="panel label-sheet-controls",
            id="print-label-queue",
        ),
    )


def scan_button():
    return ui.tags.button(
        ui.Tag(
            "svg",
            {
                "viewBox": "0 0 24 24",
                "width": 18,
                "height": 18,
                "fill": "none",
                "stroke": "currentColor",
                "stroke-width": 1.75,
                "stroke-linejoin": "round",
                "aria-hidden": "true",
                "focusable": "false",
            },
            ui.Tag("path", {"d": "M3 6h4l2-3h6l2 3h4v14H3z"}),
            ui.Tag("circle", {"cx": 12, "cy": 13, "r": 3.5}),
        ),
        "Scan",
        type="button",
        id="collection_scan",
        class_="btn scan-button",
        aria_controls="label-scanner",
        aria_expanded="false",
    )


def pot_event_fields(prefix, today):
    return ui.TagList(
        ui.input_date(f"{prefix}_date", "Date", value=today, max=today),
        ui.input_select(f"{prefix}_kind", "Pot event", POT_EVENT_KINDS),
        ui.input_text_area(f"{prefix}_notes", "Notes"),
    )


def scanner_panel():
    return ui.tags.section(
        ui.tags.button("Use camera", type="button", class_="btn", data_label_camera=""),
        ui.tags.button("Stop camera", type="button", class_="btn", data_label_stop=""),
        ui.tags.video(id="label-video", playsinline=True, muted=True, hidden=True),
        ui.tags.p(id="label-camera-feedback", role="status"),
        ui.input_text("manual_label", "Printed label ID", placeholder="PLT-…"),
        ui.input_action_button("open_label", "Open label"),
        id="label-scanner",
        class_="panel",
        aria_label="Label scanner",
        hidden=True,
    )


def propagation_panel():
    return ui.nav_panel("Propagation", ui.output_ui("propagation_view"))


def options(items, label):
    return {str(row["id"]): label(row) for row in items}


def record_for(items, key):
    return next((row for row in items if str(row["id"]) == key), None)


def register(
    input,
    output,
    session,
    signed_in,
    identity,
    index,
    records,
    plants,
    selected_plant,
    plant_choice,
    leaf_choice,
    species_choice,
    pot_choice,
    prop_choice,
    route_button,
    action,
    notice,
    today,
    service,
):
    def pots():
        return options(index()["pots"], lambda row: f"{row['name']} · {size_text(row)}")

    @output
    @render.ui
    def setup_pot_form():
        if not signed_in():
            return None
        data = index()
        existing = {}
        for pot in data["pots"]:
            names = [
                plant["display_name"]
                for plant in plants()
                if data["occupancy"].get(plant["id"]) == pot["id"]
            ]
            existing[str(pot["id"])] = (
                f"{pot['name']} · {', '.join(names) if names else 'Empty'} · {size_text(pot)}"
            )
        default = pot_choice()
        if not default and selected_plant():
            default = str(data["occupancy"].get(UUID(selected_plant()), ""))
        return ui.tags.fieldset(
            ui.tags.legend("Where is this plant potted?"),
            ui.p(
                "Choose an existing pot to share it with another plant, or create a new one.",
                class_="analysis-note",
            ),
            pot_inputs(
                "setup", existing, selected=default if default in existing else ""
            ),
            class_="pot-setup",
        )

    scanned_pot = reactive.value("")

    def show_pot(key):
        plant_choice.set("")
        leaf_choice.set("")
        pot_choice.set(key)
        ui.update_navset("navigation", selected="Pots")

    async def resolve(raw):
        match = records.resolve(identity.owner(), raw)
        if not match:
            notice("That label was not found in your collection.")
            return
        prefix, row = match
        if prefix == "PRO" and row["resulting_plant_id"]:
            prefix = "PLT"
            row = {"id": row["resulting_plant_id"]}
        key = str(row["id"])
        await session.send_custom_message("leaflab.closeScanner", {})
        if prefix == "POT":
            scanned_pot.set(key)
            ui.modal_show(
                ui.modal(
                    ui.p("Log one event for this pot and the plants it holds."),
                    pot_event_fields("scanned_pot_event", today()),
                    title=row["name"],
                    footer=ui.TagList(
                        ui.modal_button("Cancel"),
                        route_button(
                            "View pot", "pot", value=key, data_label_action=""
                        ),
                        ui.input_action_button(
                            "save_scanned_pot_event", "Save pot event", class_="primary"
                        ),
                    ),
                    easy_close=True,
                )
            )
        elif prefix == "PLT":
            plant = record_for(plants(), key)
            if not plant:
                return
            eligible = not plant["archived"] and any(
                not leaf["cut_off"]
                and leaf["status"] in {"expanding", "length_stable", "hardened"}
                for leaf in service.leaves(identity.owner(), key)
            )
            ui.modal_show(
                ui.modal(
                    ui.div(
                        route_button(
                            "View plant", "plant", value=key, data_label_action=""
                        ),
                        route_button(
                            "Add measurement",
                            "plant_measurement",
                            value=key,
                            data_label_action="",
                        )
                        if eligible
                        else None,
                        route_button(
                            "Start a leaf",
                            "plant_start_leaf",
                            value=key,
                            data_label_action="",
                        )
                        if not plant["archived"]
                        else None,
                        class_="leaf-dashboard-actions",
                    ),
                    title=plant["display_name"],
                    footer=ui.modal_button("Close"),
                    easy_close=True,
                )
            )
        else:
            prop_choice.set(key)
            ui.update_navset("navigation", selected="Propagation")
            notice("Label opened.")

    @reactive.effect
    @reactive.event(input.save_scanned_pot_event)
    def save_scanned_pot():
        key = scanned_pot.get()
        if not key:
            return
        if action(
            lambda owner: records.add_pot_event(
                owner,
                key,
                optional_date(input.scanned_pot_event_date()) or today(),
                input.scanned_pot_event_kind(),
                input.scanned_pot_event_notes(),
            ),
            "Pot event recorded.",
        ):
            scanned_pot.set("")
            ui.modal_remove()
            show_pot(key)

    @reactive.effect
    @reactive.event(input.camera_label)
    async def scanned():
        if signed_in():
            await resolve(input.camera_label())

    @reactive.effect
    @reactive.event(input.open_label)
    async def typed():
        if signed_in():
            await resolve(input.manual_label())

    @reactive.effect
    @reactive.event(input.save_pot_move)
    def move():
        action(
            lambda owner: records.move(
                owner,
                selected_plant(),
                **pot_values(
                    input, "move", optional_date(input.move_date()) or today()
                ),
            ),
            "Pot move recorded.",
        )

    @reactive.effect
    @reactive.event(input.save_pot_size)
    def save_pot_size():
        action(
            lambda owner: records.update_pot_size(
                owner,
                pot_choice(),
                input.edited_pot_diameter(),
                input.edited_pot_depth(),
                input.edited_pot_unit(),
            ),
            "Pot size saved.",
        )

    @reactive.effect
    @reactive.event(input.save_pot_event)
    def pot_event():
        action(
            lambda owner: records.add_pot_event(
                owner,
                pot_choice(),
                optional_date(input.pot_event_date()) or today(),
                input.pot_event_kind(),
                input.pot_event_notes(),
            ),
            "Pot event recorded.",
        )

    @output
    @render.ui
    def propagation_view():
        if not signed_in():
            return None
        data = index()
        rows = data["propagation"]
        selected = record_for(rows, prop_choice())
        people = options(plants(), lambda row: row["display_name"])
        if not selected:
            return ui.TagList(
                ui.h1("Propagation"),
                ui.tags.details(
                    ui.tags.summary("Start propagation"),
                    ui.input_text("prop_name", "Propagation label"),
                    ui.input_select(
                        "prop_parent",
                        "Parent plant",
                        {"": "Unknown or external", **people},
                        selected=selected_plant(),
                    ),
                    ui.input_text(
                        "prop_species", "Scientific name if parent is unknown"
                    ),
                    ui.input_text("prop_common", "Common name (optional)"),
                    ui.input_select("prop_method", "Method", METHODS),
                    ui.input_numeric("prop_quantity", "Quantity", 1, min=1, max=500),
                    ui.input_date("prop_start", "Started or collected", value=today()),
                    ui.input_select(
                        "prop_pot", "Container", {"": "Unassigned", **pots()}
                    ),
                    ui.panel_conditional(
                        "input.prop_method === 'Cutting'",
                        ui.input_select("prop_position", "Cut position", POSITIONS),
                        ui.input_select(
                            "prop_layer", "Air-layered", ["Unknown", "No", "Yes"]
                        ),
                        ui.input_select("prop_roots", "Roots when separated", ROOTS),
                    ),
                    ui.input_select("prop_stage", "Stage", STAGES),
                    ui.output_ui("inherited_choices"),
                    ui.input_text_area("prop_notes", "Notes"),
                    ui.input_action_button(
                        "prop_create", "Save propagation", class_="primary"
                    ),
                ),
                ui.div(
                    *(
                        route_button(
                            ui.TagList(
                                ui.span(row["name"], class_="leaf-record-title"),
                                ui.span(row["method"], class_="plant-phase"),
                                ui.span(
                                    f"{row['quantity']} · {row['stage']}",
                                    class_="leaf-record-date",
                                ),
                            ),
                            "propagation",
                            value=str(row["id"]),
                            class_="leaf-record",
                        )
                        for row in rows
                    ),
                    class_="leaf-records",
                ),
            )
        attributes = [
            selected["method"],
            selected["position"],
            "Air-layered"
            if selected["air_layered"]
            else "Not air-layered"
            if selected["air_layered"] is False
            else None,
            selected["root_state"],
            f"Started {selected['started_on']:%b %d, %Y}",
        ]
        parent = record_for(plants(), str(selected["parent_plant_id"]))
        batch = record_for(rows, str(selected["batch_id"]))
        children = [row for row in rows if row["batch_id"] == selected["id"]]
        return ui.TagList(
            route_button("All propagation", "propagation"),
            ui.h1(selected["name"]),
            ui.p(ui.tags.em(selected["species"])),
            ui.p(" · ".join(str(value) for value in attributes if value)),
            ui.div(
                ui.p(f"Node position · {selected['node_position'] or 'Unknown'}"),
                ui.p(f"Stem variegation · {selected['stem_variegation']}"),
                ui.p(
                    f"Growth-point variegation · {selected['growth_point_variegation']}"
                ),
                ui.output_ui("chop_node_photo"),
                class_="panel",
            )
            if selected["chop_id"]
            else None,
            route_button(
                f"Parent · {parent['display_name']}", "plant", value=str(parent["id"])
            )
            if parent
            else None,
            route_button(
                f"Batch · {batch['name']}", "propagation", value=str(batch["id"])
            )
            if batch
            else None,
            label_preview(
                "PRO",
                selected,
                species_name(selected["species"]),
                selected["common_name"],
                [
                    selected["name"],
                    " · ".join(value for value in attributes if value),
                    f"Parent {label_code('PLT', parent['id'])} · {parent['display_name']}"
                    if parent
                    else None,
                    f"Separated {selected['separated_on']:%b %d, %Y}"
                    if selected["separated_on"]
                    else None,
                ],
            ),
            ui.tags.details(
                ui.tags.summary("Update propagation"),
                ui.input_select(
                    "prop_update_stage", "Stage", STAGES, selected=selected["stage"]
                ),
                ui.input_text(
                    "prop_separated",
                    "Separated on (YYYY-MM-DD)",
                    value=str(selected["separated_on"] or ""),
                ),
                ui.input_text(
                    "prop_rooted",
                    "Roots first seen (YYYY-MM-DD)",
                    value=str(selected["rooted_on"] or ""),
                ),
                ui.input_text(
                    "prop_first_leaf",
                    "First new leaf (YYYY-MM-DD)",
                    value=str(selected["first_leaf_on"] or ""),
                ),
                ui.input_action_button("prop_update", "Save milestones"),
            )
            if selected["chop_id"] or not selected["resulting_plant_id"]
            else None,
            ui.tags.details(
                ui.tags.summary("Split an individual from this batch"),
                ui.input_text(
                    "split_name",
                    "Individual label",
                    value=f"{selected['name']} {len(children) + 1}",
                ),
                ui.input_action_button("split_prop", "Create individual"),
            )
            if selected["quantity"] > len(children) and selected["quantity"] > 1
            else None,
            ui.div(
                *(
                    route_button(row["name"], "propagation", value=str(row["id"]))
                    for row in children
                )
            ),
            route_button(
                "Open plant journal", "plant", value=str(selected["resulting_plant_id"])
            )
            if selected["resulting_plant_id"]
            else ui.tags.details(
                ui.tags.summary("Start plant journal"),
                ui.input_text("promote_name", "Nickname (optional)"),
                ui.input_select("promote_variegation", "Variegation", VARIEGATION),
                ui.input_action_button("promote_prop", "Start plant journal"),
            )
            if selected["quantity"] == 1
            and selected["stage"] not in {"Failed", "Lost", "Air layer attached"}
            and not (selected["position"] == "Rooted base" and parent)
            else None,
            ui.p(selected["notes"]) if selected["notes"] else None,
        )

    @output
    @render.ui
    def inherited_choices():
        if not signed_in() or "prop_parent" not in input or not input.prop_parent():
            return None
        leaves = service.leaves(identity.owner(), input.prop_parent())
        return ui.input_selectize(
            "prop_inherited",
            "Leaves present at separation",
            options(leaves, lambda row: f"Leaf {row['number']}"),
            multiple=True,
        )

    @reactive.effect
    @reactive.event(input.prop_create)
    def create():
        def operation(owner):
            amount = input.prop_quantity()
            if amount is None or amount != int(amount):
                raise DomainError("Enter a whole quantity.")
            cutting = input.prop_method() == "Cutting"
            row = records.create_propagation(
                owner,
                method=input.prop_method(),
                name=input.prop_name(),
                scientific=input.prop_species(),
                common_name=input.prop_common(),
                quantity=int(amount),
                on=optional_date(input.prop_start()) or today(),
                parent=input.prop_parent(),
                pot=input.prop_pot(),
                stage=input.prop_stage(),
                notes=input.prop_notes(),
                position=input.prop_position() if cutting else None,
                air_layered={"Yes": True, "No": False}.get(input.prop_layer())
                if cutting
                else None,
                root_state=input.prop_roots() if cutting else None,
                inherited=input.prop_inherited()
                if input.prop_parent() and "prop_inherited" in input
                else (),
            )
            prop_choice.set(str(row["id"]))

        action(operation, "Propagation saved. Its label is ready to print.")

    @reactive.effect
    @reactive.event(input.prop_update)
    def update():
        action(
            lambda owner: records.update_propagation(
                owner,
                prop_choice(),
                input.prop_update_stage(),
                optional_date(input.prop_separated()),
                optional_date(input.prop_rooted()),
                optional_date(input.prop_first_leaf()),
            ),
            "Propagation updated.",
        )

    @reactive.effect
    @reactive.event(input.split_prop)
    def split():
        def operation(owner):
            row = records.split(owner, prop_choice(), input.split_name(), today())
            prop_choice.set(str(row["id"]))

        action(operation, "Individual created. Its label is ready to print.")

    @reactive.effect
    @reactive.event(input.promote_prop)
    def promote():
        def operation(owner):
            key = records.promote(
                owner,
                prop_choice(),
                input.promote_name(),
                input.promote_variegation(),
                today(),
            )
            plant_choice.set(str(key))
            leaf_choice.set("")
            species_choice.set("")
            pot_choice.set("")
            ui.update_navset("navigation", selected="Collection")

        action(operation, "Plant journal started. The propagation barcode still works.")
