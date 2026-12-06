from uuid import uuid4

from shiny import ui

from .collection_records import NODE_VARIEGATION, ROOTS


def chop_form(plant, leaves, pots, today, current_pot):
    def select(label, name, choices):
        return ui.tags.label(
            label,
            ui.tags.select(
                *(ui.tags.option(text, value=value) for value, text in choices),
                name=name,
                class_="form-select",
            ),
        )

    return ui.tags.details(
        ui.tags.summary("Log a Monstera cut"),
        ui.p("Add the pieces in stem order, from the rooted base to the tip."),
        ui.tags.form(
            ui.tags.label(
                "Cut date",
                ui.tags.input(
                    name="cutOn",
                    type="date",
                    value=str(today),
                    max=str(today),
                    required=True,
                    class_="form-control",
                ),
            ),
            ui.tags.div(data_chop_pieces=""),
            ui.tags.template(
                ui.tags.fieldset(
                    ui.tags.legend(data_chop_piece_title=""),
                    select(
                        "Cut position",
                        "position",
                        [(p, p) for p in ("Rooted base", "Mid cut", "Top cut")],
                    ),
                    ui.tags.label(
                        "Label (optional)",
                        ui.tags.input(
                            name="name", maxlength=180, class_="form-control"
                        ),
                    ),
                    select(
                        "Pot at the time of cutting",
                        "pot",
                        [
                            ("", "Unknown or unassigned"),
                            *((str(p["id"]), p["name"]) for p in pots),
                        ],
                    ),
                    select(
                        "Roots at the time of cutting", "roots", [(r, r) for r in ROOTS]
                    ),
                    select(
                        "Air-layered",
                        "airLayer",
                        [("", "Unknown"), ("no", "No"), ("yes", "Yes")],
                    ),
                    ui.tags.label(
                        "Node position (optional)",
                        ui.tags.input(
                            name="node",
                            placeholder="For example, third node below tip",
                            maxlength=180,
                            class_="form-control",
                        ),
                    ),
                    select(
                        "Stem variegation", "stem", [(v, v) for v in NODE_VARIEGATION]
                    ),
                    select(
                        "Growth-point variegation",
                        "growth",
                        [(v, v) for v in NODE_VARIEGATION],
                    ),
                    ui.tags.details(
                        ui.tags.summary("Leaves this piece carried"),
                        *(
                            ui.tags.label(
                                ui.tags.input(
                                    type="checkbox",
                                    name="leaves",
                                    value=str(leaf["id"]),
                                ),
                                f" Leaf {leaf['number']}",
                            )
                            for leaf in leaves
                            if not leaf["cut_off"]
                        ),
                        ui.p("No eligible leaf records.")
                        if not any(not leaf["cut_off"] for leaf in leaves)
                        else None,
                    ),
                    ui.tags.label(
                        "Notes",
                        ui.tags.textarea(
                            name="notes", maxlength=1500, class_="form-control"
                        ),
                    ),
                    ui.tags.button(
                        "Remove piece",
                        type="button",
                        class_="btn",
                        data_remove_chop_piece="",
                    ),
                    class_="chop-piece",
                ),
            ),
            ui.tags.div(
                ui.tags.button(
                    "Add mid cut",
                    type="button",
                    class_="btn",
                    data_add_chop_piece="Mid cut",
                ),
                ui.tags.button(
                    "Add top cut",
                    type="button",
                    class_="btn",
                    data_add_chop_piece="Top cut",
                ),
                ui.tags.button(
                    "Add rooted base",
                    type="button",
                    class_="btn",
                    data_add_chop_piece="Rooted base",
                ),
                ui.tags.button("Save chop", type="submit", class_="btn primary"),
                class_="hero-actions",
            ),
            data_chop_form="",
            data_chop_request=str(uuid4()),
            data_chop_plant=str(plant["id"]),
            data_chop_base_pot=str(current_pot or ""),
        ),
        class_="panel",
    )
