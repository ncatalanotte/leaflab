import os
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from playwright.sync_api import expect

from leaflab.auth import Owner
from leaflab.db import engine_for
from leaflab.field_ui import FEATURES
from leaflab.service import Service

pytestmark = pytest.mark.e2e


def test_mobile_field_tools_use_the_selected_plant(page):
    url = os.environ.get("LEAFLAB_TEST_APP_URL")
    database = os.environ.get("LEAFLAB_TEST_DATABASE_URL")
    if not (url and database):
        pytest.skip("Set both isolated test URLs")
    owner = Owner(UUID("213be940-e02a-4cad-89ab-8e34a25321b4"))
    service = Service(engine_for(database))
    name = f"Field test {uuid4().hex[:8]}"
    plant = service.create_plant(owner, species="Anthurium synthetic", nickname=name)
    leaf = service.start_leaf(
        owner, plant["id"], emergence=datetime.now(UTC) - timedelta(days=8), initial="2"
    )
    service.complete_leaf(owner, leaf["id"], status="length_stable", final="8")
    page.set_viewport_size({"width": 390, "height": 844})
    failures = []
    page.on("pageerror", lambda error: failures.append(error.stack or str(error)))
    page.goto(url)
    page.get_by_label("Email").fill(str(owner.id))
    page.get_by_label("Password").fill("leaflab-test")
    page.get_by_role("button", name="Sign in", exact=True).click()
    genus = page.locator('[data-genus="Anthurium"]')
    expect(genus.locator(":scope > summary")).to_be_visible()
    if not genus.evaluate("(panel) => panel.open"):
        genus.locator(":scope > summary").click()
    genus.locator("summary[data-species-key='anthurium synthetic']").click()
    expect(
        page.get_by_role(
            "group", name=f"{name}, measured blade lengths. Leaf 1, 8.00 inches, final"
        )
    ).to_be_visible()
    specimen = page.locator(".specimen-card").filter(
        has=page.get_by_role("button", name=f"Open {name}", exact=True)
    )
    with page.expect_download() as artwork:
        specimen.get_by_role("button", name="Download illustration").click()
    source = artwork.value.path().read_text()
    assert "8.00 in" in source
    assert "illustrated_leaf" not in source
    specimen.get_by_role("button", name="Open Leaf 1, final", exact=True).press("Enter")
    expect(
        page.get_by_role("heading", name="Growth dashboard", exact=True)
    ).to_be_visible()
    page.locator("#header_tools summary").click()
    page.get_by_role("button", name="Field Lab", exact=True).click()
    for tool, label in FEATURES.items():
        page.get_by_label("Tool", exact=True).select_option(tool)
        expect(page.get_by_role("heading", name=label, exact=True)).to_be_visible()
        expect(page.locator("#field_tool")).not_to_have_class("shiny-output-error")
        expect(page.locator("#field_result")).not_to_have_class("shiny-output-error")
    page.get_by_label("Tool", exact=True).select_option("shelf")
    expect(page.get_by_role("heading", name="Current locations")).to_be_visible()
    page.get_by_label("Tool", exact=True).select_option("model")
    expect(page.get_by_role("heading", name="Current measurements")).to_be_visible()
    page.get_by_label("Tool", exact=True).select_option("milestone")
    expect(page.get_by_role("button", name="Save record")).to_be_visible()
    page.get_by_label("Milestone", exact=True).select_option("Color shift")
    note = f"Synthetic color observation {uuid4().hex[:8]}"
    page.get_by_label("Notes", exact=True).fill(note)
    page.get_by_role("button", name="Save record").click()
    expect(page.locator("#notice")).to_have_text("Field record saved.")
    expect(page.locator("#field_result")).to_contain_text(note)
    page.get_by_label("Tool", exact=True).select_option("card")
    expect(page.locator("#field_result")).to_contain_text("8.00 in")
    with page.expect_download() as capture:
        page.get_by_role("link", name="Download PNG").click()
    assert capture.value.path().read_bytes().startswith(b"\x89PNG\r\n\x1a\n")
    assert not failures


def test_leaf_illustration_scrolls_only_when_wider_than_its_container(page):
    from pathlib import Path

    from leaflab.specimen_plate import plate

    leaves = [
        {
            "id": number,
            "number": number,
            "status": "hardened",
            "final_quality": "observed",
            "final": 10 + number,
            "width": None,
        }
        for number in range(1, 9)
    ]
    css = Path("www/styles.css").read_text()
    page.set_content(f"""<style>{css}</style>
        <main style="width: 300px">
          <section id="fits">{plate(leaves[:3], [], "Small specimen")}</section>
          <section id="scrolls">{plate(leaves, [], "Large specimen")}</section>
        </main>""")
    small = page.locator("#fits .specimen-plate-scroll")
    large = page.locator("#scrolls .specimen-plate-scroll")
    assert small.evaluate("(region) => region.scrollWidth === region.clientWidth")
    assert large.evaluate("(region) => region.scrollWidth > region.clientWidth")
    assert (
        large.evaluate(
            "(region) => {region.scrollLeft = 100; return region.scrollLeft}"
        )
        > 0
    )
    assert large.evaluate("(region) => region.scrollHeight === region.clientHeight")


def test_forecast_legend_labels_do_not_overlap(page):
    from pathlib import Path

    from leaflab.specimen_plate import plate

    leaves = [
        {
            "id": 1,
            "number": 1,
            "status": "length_stable",
            "final_quality": "observed",
            "final": 14,
            "width": None,
        },
        {
            "id": 2,
            "number": 2,
            "status": "length_stable",
            "final_quality": "approximate",
            "final": 14,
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
    ]
    forecast = {
        "bounds": [14, 20.97, 23.16, 26.41, 30.82, 36.10, None],
        "illustrated_end": 49,
        "remaining": True,
    }
    css = Path("www/styles.css").read_text()
    illustration = plate(
        leaves, [{"id": 3, "last_length": 14, "damaged": True}], "Sample", {3: forecast}
    )
    page.set_content(
        f"<style>{css}</style><main style='width:300px'>{illustration}</main>"
    )
    labels = page.locator(".plate-band-label")
    expect(labels).to_have_count(6)
    assert labels.evaluate_all("""labels => labels.every((left, i) => labels.slice(i+1).every(right => {
        const a = left.getBBox(), b = right.getBBox();
        return a.x + a.width <= b.x || b.x + b.width <= a.x ||
               a.y + a.height <= b.y || b.y + b.height <= a.y;
    }))""")
