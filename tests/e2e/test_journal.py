import os
from datetime import datetime, timedelta
from urllib.parse import urljoin
from uuid import uuid4

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def open_details(page, label):
    page.locator("summary").get_by_text(label, exact=True).wait_for()
    page.evaluate(
        """label => {
        // Reactive outputs can replace a disclosure during the same Shiny flush.
        const open = () => {
            const summary = Array.from(document.querySelectorAll('summary'))
                .find(node => node.textContent.trim() === label);
            if (summary) summary.parentElement.open = true;
        };
        open();
        new MutationObserver(open).observe(document.body, {childList: true, subtree: true});
    }""",
        label,
    )


def open_species(summary):
    summary.wait_for(state="attached")
    genus = summary.locator("xpath=ancestor::details[@data-genus]")
    if not genus.evaluate("(panel) => panel.open"):
        genus.locator(":scope > summary").click()
    if not summary.evaluate("(header) => header.parentElement.open"):
        summary.click()


def test_mobile_journal(page):
    url = os.environ.get("LEAFLAB_TEST_APP_URL")
    if not url:
        pytest.skip("Set LEAFLAB_TEST_APP_URL to the isolated loopback app")
    page.set_viewport_size({"width": 390, "height": 844})
    errors = []
    page.on("pageerror", lambda error: errors.append(error.stack or str(error)))
    page.emulate_media(color_scheme="dark")
    page.goto(url)
    expect(page.get_by_role("heading", name="Your growing records")).to_be_visible()
    expect(page.locator("body")).to_have_css("background-color", "rgb(20, 31, 25)")
    page.emulate_media(color_scheme="light")
    expect(page.locator("body")).to_have_css("background-color", "rgb(244, 245, 239)")
    expect(page.locator("#header_tools summary")).to_have_count(0)
    page.get_by_label("Email").fill("213be940-e02a-4cad-89ab-8e34a25321b4")
    page.get_by_label("Password").fill("leaflab-test")
    page.get_by_role("button", name="Sign in", exact=True).click()
    expect(page.get_by_role("heading", name="Collection", exact=True)).to_be_visible()
    expect(page.locator("#plant_select, #leaf_select")).to_have_count(0)
    expect(page.get_by_role("tab")).to_have_count(0)
    expect(
        page.locator(".collection-heading-actions").get_by_role("button", name="Scan")
    ).to_be_visible()
    expect(page.locator("#label-scanner")).to_be_hidden()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(page.locator("#journal_context")).to_be_hidden()
    assert page.locator(".collection-heading").evaluate("""heading =>
        heading.getBoundingClientRect().top -
        document.querySelector('.masthead').getBoundingClientRect().bottom < 40
    """)
    tools = page.locator("#header_tools summary")
    tools.focus()
    tools.press("Enter")
    expect(page.get_by_role("button", name="Sign out")).to_be_visible()
    page.get_by_role("button", name="Sign out").press("Escape")
    expect(tools).to_be_focused()
    expect(page.get_by_role("button", name="Sign out")).to_have_count(0)
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Plant", exact=True).click()
    nickname = f"Browser {uuid4().hex[:8]}"
    page.get_by_label("Scientific name").fill("Anthurium browser test")
    page.get_by_label("Nickname").fill(nickname)
    page.locator("#plant_blade_shape").select_option("clarinervium")
    page.get_by_role("button", name="Add plant").click()
    expect(page.get_by_role("heading", name=nickname)).to_be_visible()
    expect(page.locator("#collection_leaf")).to_be_hidden()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="New leaf", exact=True).click()
    expect(page.locator("#collection_plant")).to_be_hidden()
    old = (datetime.now() - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")
    page.get_by_label("Emergence date and time").fill(old)
    page.get_by_label("Emergence length", exact=True).fill("3.625")
    page.get_by_label("Emergence width (optional)", exact=True).fill("1.5")
    page.locator("#new_leaf_outline").select_option("photo")
    page.get_by_role("button", name="Start leaf", exact=True).click()
    expect(page.locator("#notice")).to_contain_text("Review the trace")
    page.locator("#new_leaf_outline").select_option("veitchii")
    page.get_by_role("button", name="Start leaf", exact=True).click()
    expect(page.locator("#notice")).to_contain_text("Leaf started")
    page.get_by_role("button", name="All plants", exact=True).click()
    open_species(page.locator("summary[data-species-key='anthurium browser test']"))
    page.get_by_role("button", name=f"Open {nickname}", exact=True).click()
    expect(page.get_by_role("heading", name="Active leaves")).to_be_visible()
    page.get_by_role("button", name="Open Leaf 1", exact=True).click()
    page.get_by_role("button", name="Add measurement", exact=True).click()
    expect(page.get_by_role("navigation", name="Journal location")).to_contain_text(
        "Leaf 1"
    )
    page.get_by_label("Blade length", exact=True).fill("4.125")
    page.get_by_label("Blade width (optional)", exact=True).fill("2.125")
    observed = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M")
    page.get_by_label("Observed local date and time").fill(observed)
    page.get_by_role("button", name="Save measurement").click()
    expect(page.locator("#notice")).to_have_text("Measurement saved")
    expect(
        page.get_by_role("heading", name="Next measurement", exact=True)
    ).to_be_visible()
    expect(page.locator(".current-reading .forecast-value")).to_have_text("4.12 in")
    expect(page.locator("#trajectory.js-plotly-plot")).to_be_visible()
    page.emulate_media(color_scheme="dark")
    page.wait_for_function(
        "document.querySelector('#trajectory')._fullLayout?.paper_bgcolor === '#202e26'"
    )
    expect(page.locator(".current-reading")).to_have_css(
        "background-color", "rgb(37, 71, 55)"
    )
    page.emulate_media(color_scheme="light")
    page.wait_for_function(
        "document.querySelector('#trajectory')._fullLayout?.paper_bgcolor === '#fffefa'"
    )
    expect(page.locator("#width_growth.js-plotly-plot")).to_be_visible()
    expect(page.locator("#width_summary")).to_contain_text("2.12 in")
    open_details(page, "Observation log")
    expect(
        page.get_by_role("columnheader", name="Width (in)", exact=True)
    ).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1440, "height": 900})
    expect(
        page.get_by_role("heading", name="Projected final blade length")
    ).to_be_visible()
    page.get_by_role("button", name=nickname, exact=True).click()
    expect(page.get_by_role("heading", name=nickname, exact=True)).to_be_visible()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Hardened leaf", exact=True).click()
    page.locator("#historical_length").fill("30.48")
    page.locator("#historical_width").fill("15.24")
    page.locator("#historical_unit").select_option("cm")
    page.get_by_role("button", name="Save hardened leaf", exact=True).click()
    expect(page.locator("#notice")).to_have_text("Hardened leaf saved.")
    page.get_by_role("button", name="Open Leaf 2", exact=True).click()
    expect(
        page.get_by_role("heading", name="Leaf 2 · Hardened", exact=True)
    ).to_be_visible()
    expect(page.locator(".historical-leaf-dashboard")).to_contain_text("12.00 in")
    expect(page.locator(".historical-leaf-dashboard")).to_contain_text("6.00 in")
    open_details(page, "Leaf status")
    page.get_by_role("button", name="Mark as cut off", exact=True).click()
    expect(
        page.get_by_role("heading", name="Leaf 2 · Cut off", exact=True)
    ).to_be_visible()
    page.get_by_role("button", name="LeafLab Collection", exact=True).click()
    group = page.locator(".species-disclosure").filter(
        has=page.get_by_role(
            "button", name=f"Open {nickname}", exact=True, include_hidden=True
        )
    )
    open_species(group.locator("summary[data-species-key]"))
    specimen = group.locator(".specimen-card").filter(
        has=page.get_by_role("button", name=f"Open {nickname}", exact=True)
    )
    highlight = specimen.locator(".plate-cut-off-row")
    expect(highlight).to_have_count(1)
    expect(highlight).to_have_css("fill", "rgb(255, 240, 179)")
    expect(specimen.locator(".plate-growing-row")).to_have_count(1)
    expect(
        specimen.locator('path[data-length-in="12.0"][data-width-in="6.0"]')
    ).to_have_count(1)
    page.get_by_role("button", name=f"Open {nickname}", exact=True).click()
    cutoff_leaf = page.get_by_role("button", name="Open Leaf 2", exact=True)
    expect(cutoff_leaf).to_contain_text("Cut off")
    cutoff_leaf.click()
    open_details(page, "Leaf status")
    page.get_by_role("button", name="Undo cut-off mark", exact=True).click()
    expect(
        page.get_by_role("heading", name="Leaf 2 · Hardened", exact=True)
    ).to_be_visible()
    open_details(page, "Edit final dimensions")
    page.get_by_label("Clear recorded length and width", exact=True).check()
    expect(page.locator("#edit_historical_length")).to_be_hidden()
    expect(page.locator("#edit_historical_width")).to_be_hidden()
    page.get_by_role("button", name="Save final dimensions", exact=True).click()
    expect(page.locator("#notice")).to_have_text("Final dimensions cleared.")
    expect(page.get_by_text("No dimensions recorded.", exact=True)).to_be_visible()
    page.get_by_role("button", name=nickname, exact=True).click()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Hardened leaf", exact=True).click()
    page.get_by_label("Final blade length", exact=True).fill("10")
    page.get_by_label("Leaf was removed").check()
    expect(page.locator("#historical_length")).to_be_hidden()
    expect(page.locator("#historical_width")).to_be_hidden()
    page.get_by_role("button", name="Save hardened leaf", exact=True).click()
    expect(page.locator("#notice")).to_have_text("Removed leaf saved.")
    page.get_by_role("button", name="Open Leaf 3", exact=True).click()
    expect(page.get_by_role("heading", name="Leaf 3 · Cut off")).to_be_visible()
    expect(page.get_by_text("No dimensions recorded.", exact=True)).to_be_visible()
    page.get_by_role("button", name=nickname, exact=True).click()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="New leaf", exact=True).click()
    page.get_by_label("How are you starting this record?").select_option("unknown")
    expect(page.get_by_label("Emergence date and time", exact=True)).to_be_hidden()
    page.get_by_label("Current blade length", exact=True).fill("5.5")
    page.get_by_label("Current blade width (optional)", exact=True).fill("3.25")
    page.get_by_label("Allow another actively expanding leaf").check()
    page.get_by_role("button", name="Start leaf", exact=True).click()
    expect(page.locator("#notice")).to_contain_text("Leaf started")
    page.get_by_role("button", name="Open Leaf 4", exact=True).click()
    expect(page.locator(".current-reading .forecast-value")).to_have_text("5.50 in")
    expect(page.locator(".current-reading")).to_contain_text("since first measurement")
    expect(page.locator("#width_summary")).to_contain_text("3.25 in")
    page.get_by_role("button", name="LeafLab Collection", exact=True).click()
    expect(page.get_by_role("heading", name="Collection", exact=True)).to_be_visible()
    open_species(group.locator("summary[data-species-key]"))
    placeholder = specimen.locator('[data-cut-off-placeholder="3"]')
    expect(placeholder).to_be_visible()
    expect(placeholder).to_have_css("fill", "rgb(255, 240, 179)")
    expect(specimen.locator('[data-leaf-axis="3"]')).to_have_count(0)
    numbers = specimen.locator("svg text.plate-index").evaluate_all(
        "labels => labels.map(label => label.textContent.match(/^Leaf (\\d+)$/)?.[1])"
        ".filter(Boolean).map(Number)"
    )
    assert numbers == [4, 3, 1]
    expect(specimen.locator('path[data-blade-shape="veitchii"]')).to_have_count(1)
    shaped = specimen.locator(
        'path[data-blade-shape="clarinervium"][data-width-in]'
    ).first
    expect(shaped).to_be_visible()
    assert shaped.evaluate("""blade => {
        const span = Number(blade.dataset.bladeSpan);
        const scale = span / Number(blade.dataset.lengthIn);
        const box = blade.getBBox();
        const transform = blade.transform.baseVal.consolidate().matrix;
        return Math.abs(box.width * transform.a - Number(blade.dataset.widthIn) * scale) < 0.06
            && Math.abs((box.y + box.height) * transform.d - span) < 0.06;
    }""")
    specimen.get_by_role("button", name="Open Leaf 3, cut off", exact=True).click()
    expect(
        page.get_by_role("heading", name="Leaf 3 · Cut off", exact=True)
    ).to_be_visible()
    page.get_by_role("button", name="LeafLab Collection", exact=True).click()
    expect(page.get_by_role("heading", name="Collection", exact=True)).to_be_visible()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Measurement", exact=True).click()
    expect(
        page.get_by_role("heading", name="Add measurement", exact=True)
    ).to_be_visible()
    page.locator("#quick_species").select_option("anthurium browser test")
    page.locator("#quick_plant").select_option(label=nickname)
    page.locator("#quick_leaf").select_option(label="Leaf 4 · Expanding")
    page.locator("#quick_length").fill("6")
    page.locator("#quick_width").fill("3.5")
    page.get_by_role("button", name="Save measurement", exact=True).click()
    expect(page.locator("#notice")).to_have_text("Measurement saved")
    expect(page.get_by_role("heading", name="Growth dashboard")).to_be_visible()
    expect(page.locator(".current-reading .forecast-value")).to_have_text("6.00 in")
    expect(page.locator("#width_summary")).to_contain_text("3.50 in")
    page.locator("#header_tools summary").click()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("heading", name="Your growing records")).to_be_visible()
    expect(page.locator("#header_tools summary")).to_have_count(0)
    assert not errors


def test_reference_scenario_and_scoped_export(page, tmp_path):
    import json
    from pathlib import Path
    from uuid import UUID

    from leaflab.auth import Owner
    from leaflab.db import engine_for
    from leaflab.service import Service
    from scripts.import_seed import import_seed

    url = os.environ.get("LEAFLAB_TEST_APP_URL")
    database = os.environ.get("LEAFLAB_TEST_DATABASE_URL")
    if not url or not database:
        pytest.skip("Set both isolated test URLs")
    owner = Owner(UUID("213be940-e02a-4cad-89ab-8e34a25321b3"))
    fixture = json.loads(Path("fixtures/synthetic/collection.json").read_text())
    engine = engine_for(database)
    import_seed(engine, owner, fixture, dry_run=False)
    journal = Service(engine)
    page.goto(url)
    page.get_by_label("Email").fill(str(owner.id))
    page.get_by_label("Password").fill("leaflab-test")
    page.get_by_role("button", name="Sign in", exact=True).click()
    open_species(page.locator("summary[data-species-key]").first)
    page.get_by_role("button", name="Open North window", exact=True).click()
    page.get_by_role("button", name="Open Leaf 3", exact=True).click()
    expect(page.locator("#trajectory.js-plotly-plot")).to_be_visible()
    open_details(page, "Retry or choose a future target")
    page.locator("#retry.shiny-bound-input").click()
    expect(page.locator("#notice")).to_have_text("Forecast calculation finished")
    open_details(page, "Model diagnostics")
    expect(page.get_by_text("Fitted expansion duration", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="Alternative durations")).to_be_visible()
    expect(page.locator("#trajectory.js-plotly-plot")).to_be_visible()
    expect(page.locator("#residuals.js-plotly-plot")).to_be_visible()
    page.locator("#chart_window").select_option("observed")
    page.wait_for_function("""() => {
        const chart = document.getElementById('trajectory');
        return chart.layout.xaxis.range[1] < 5;
    }""")
    page.locator("#chart_window").select_option("growth")
    page.locator("#residual_mode").select_option("scored")
    expect(page.locator("#residuals")).to_contain_text("No scored forecasts yet.")
    page.locator("#residual_mode").select_option("baseline")
    expect(page.locator("#residuals")).to_contain_text("Frozen multiplier")

    headline = page.locator(".forecast-projection .forecast-value")
    assert "Unavailable" not in headline.inner_text()
    expected = headline.inner_text()
    before = journal.export_owner_data(owner)
    open_details(page, "Explore a scenario")
    page.get_by_label("Explore alternate endpoint and duration").check()
    expect(
        page.locator("#trajectory .legendtext").get_by_text(
            "Explored scenario", exact=True
        )
    ).to_be_visible()
    page.evaluate("""() => {
        Shiny.setInputValue('scenario_length', 18.25, {priority: 'event'});
        Shiny.setInputValue('scenario_duration', 28, {priority: 'event'});
    }""")
    page.wait_for_function("""() => document.getElementById('trajectory').data
        ?.find(trace => trace.name === 'Explored scenario')?.y.at(-1) === 18.25""")
    page.wait_for_function("""() => {
      const trace = document.getElementById('velocity').data?.find(trace => trace.name === 'Scenario velocity');
      if (!trace) return false;
      const integral = trace.y.reduce((sum, rate, i) => sum + rate * trace.width[i], 0);
      return Math.abs(integral - 13.125) < 1e-6;
    }""")
    open_details(page, "Daily forecast")
    expect(
        page.locator(".journal-table").get_by_text("18.25", exact=True).first
    ).to_be_visible()
    page.get_by_role("button", name="Reset to official").click()
    expect(
        page.locator("#trajectory .legendtext").get_by_text(
            "Official projection", exact=True
        )
    ).to_be_visible()
    expect(headline).to_have_text(expected)
    assert before == journal.export_owner_data(owner)
    page.get_by_role("button", name="Leaf history", exact=True).click()
    expect(page.get_by_role("heading", name="History", exact=True)).to_be_visible()
    page.get_by_role("button", name="Back to leaf dashboard", exact=True).click()
    expect(page.get_by_role("heading", name="Growth dashboard")).to_be_visible()
    page.locator("#header_tools summary").click()
    page.get_by_role("button", name="Compare", exact=True).click()
    expect(page.locator("#header_tools details")).not_to_have_attribute("open", "")
    page.locator("#compare_a").select_option(label="North window · Leaf 3")
    page.locator("#compare_b").select_option(label="North window · Leaf 1")
    expect(page.locator("#compare_length")).to_contain_text("North window · Leaf 3")
    expect(page.locator("#compare_length")).to_contain_text("North window · Leaf 1")
    expect(page.get_by_role("heading", name="Species benchmarks")).to_be_visible()
    page.get_by_role("button", name="All plants", exact=True).click()
    active = page.locator("#active_checklist details > summary")
    expect(active).to_contain_text("Active Leafs")
    active.click()
    expect(page.get_by_role("button", name="Open log", exact=True)).to_be_hidden()
    active.click()
    assert page.evaluate("""() => !!(document.querySelector('#active_checklist')
        .compareDocumentPosition(document.querySelector('.species-register')) & Node.DOCUMENT_POSITION_FOLLOWING)""")
    page.get_by_role("button", name="Open log", exact=True).click()
    expect(page.get_by_role("heading", name="Log a measurement")).to_be_visible()
    open_details(page, "Log growing conditions")
    page.get_by_label("Growing medium (optional)").fill("Test bark blend")
    page.get_by_label("Relative humidity in % (optional)").fill("65")
    page.get_by_role("button", name="Save conditions", exact=True).click()
    expect(page.locator("#notice")).to_have_text("Growing conditions saved")
    page.get_by_role("button", name="Back to leaf dashboard", exact=True).click()
    open_details(page, "Growing conditions timeline")
    expect(
        page.get_by_role("cell", name="Test bark blend · 65.0% RH", exact=True).first
    ).to_be_visible()

    page.locator("#header_tools summary").click()
    page.get_by_role("button", name="Settings", exact=True).click()
    link = page.get_by_role("link", name="Export full JSON")
    expect(link).to_be_enabled()
    export_url = urljoin(page.url, link.get_attribute("href"))
    with page.expect_download() as download:
        link.click()
    path = tmp_path / "owner-export.json"
    download.value.save_as(path)
    exported = json.loads(path.read_text())
    assert exported["schema_version"] == 1
    assert {row["owner_id"] for row in exported["plants"]} == {str(owner.id)}
    assert len(exported["measurements"]) == 16
    page.locator("#header_tools summary").click()
    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("button", name="Sign in")).to_be_visible()
    expect(page.get_by_role("link", name="Export full JSON")).to_have_count(0)
    denied = page.request.get(export_url)
    assert denied.status == 401
    engine.dispose()


def test_printable_label_roundtrips_through_collection_lookup(page):
    url = os.environ.get("LEAFLAB_TEST_APP_URL")
    if not url:
        pytest.skip("Set LEAFLAB_TEST_APP_URL to the isolated loopback app")
    page.goto(url)
    page.get_by_label("Email").fill("213be940-e02a-4cad-89ab-8e34a25321b4")
    page.get_by_label("Password").fill("leaflab-test")
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Plant", exact=True).click()
    name = f"Barcode {uuid4().hex[:8]}"
    page.get_by_label("Scientific name", exact=True).fill("Alocasia macrorrhizos")
    page.get_by_label("Common name", exact=True).fill("Giant taro")
    page.get_by_label("Nursery label (optional)", exact=True).fill("Test Nursery")
    page.get_by_label("Nickname", exact=True).fill(name)
    page.get_by_label("Pot", exact=True).select_option("new")
    page.get_by_label("Variegation", exact=True).select_option("None observed")
    page.get_by_label("Pot label", exact=True).fill("Test shared pot")
    page.get_by_label("Pot diameter", exact=True).fill("6")
    page.get_by_role("button", name="Add plant", exact=True).click()
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
    page.get_by_text("Print / Reprint label", exact=True).click()
    label = page.locator(".print-label")
    expect(label.locator("strong")).to_have_text("Alocasia macrorrhizos")
    expect(label.locator("em")).to_have_text("Giant taro")
    expect(label.get_by_text("Nursery · Test Nursery", exact=True)).to_be_visible()
    expect(label.get_by_text("None observed", exact=True)).to_have_count(0)
    expect(label.locator("svg[data-qr-code] rect").nth(1)).to_be_attached()
    code = label.locator(".label-code").inner_text()
    assert (
        label.locator("svg").evaluate("""async svg => {
        const source = new XMLSerializer().serializeToString(svg);
        const url = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(source);
        const reader = new ZXingBrowser.BrowserQRCodeReader();
        return (await reader.decodeFromImageUrl(url)).getText();
    }""")
        == code
    )
    page.get_by_role("button", name="Add to print queue", exact=True).click()
    expect(page.locator(".label-preview [data-label-sheet-status]")).to_have_text(
        "1 of 4 labels"
    )
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Hardened leaf", exact=True).click()
    page.locator("#historical_length").fill("6")
    page.get_by_role("button", name="Save hardened leaf", exact=True).click()
    expect(page.get_by_role("button", name="Open Leaf 1", exact=True)).to_be_visible()
    page.get_by_role("button", name="All plants", exact=True).click()
    scan = page.get_by_role("button", name="Scan", exact=True)
    expect(scan).to_have_attribute("aria-expanded", "false")
    page.evaluate("""() => {
        window.scannerStops = 0;
        ZXingBrowser.BrowserMultiFormatReader.prototype.decodeFromVideoDevice = async () => ({
            stop: () => window.scannerStops++
        });
    }""")
    scan.click()
    expect(scan).to_have_attribute("aria-expanded", "true")
    expect(page.locator("#label-video")).to_be_visible()
    page.get_by_role("button", name="Use camera").press("Escape")
    expect(scan).to_be_focused()
    expect(page.locator("#label-scanner")).to_be_hidden()
    assert page.evaluate("window.scannerStops") == 1
    page.evaluate("""() => {
        ZXingBrowser.BrowserMultiFormatReader.prototype.decodeFromVideoDevice = async () => {
            throw new DOMException('Camera denied', 'NotAllowedError');
        };
    }""")
    scan.click()
    expect(page.locator("#label-camera-feedback")).to_contain_text("Camera unavailable")
    page.get_by_label("Printed label ID").fill(code)
    page.get_by_role("button", name="Open label", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name=name, exact=True)).to_be_visible()
    expect(dialog.get_by_role("button", name="Start a leaf")).to_be_visible()
    dialog.get_by_role("button", name="Add measurement", exact=True).click()
    expect(
        page.get_by_role("heading", name="Add measurement", exact=True)
    ).to_be_visible()
    expect(page.locator("#quick_plant option:checked")).to_have_text(name)
    expect(page.locator("#quick_leaf option:checked")).to_have_text("Leaf 1 · Hardened")
    page.get_by_role("button", name="All plants", exact=True).click()
    expect(scan).to_have_attribute("aria-expanded", "false")
    page.evaluate(
        """code => {
        ZXingBrowser.BrowserMultiFormatReader.prototype.decodeFromVideoDevice = async (_device, _video, onResult) => {
            const controls = { stop() {} };
            setTimeout(() => onResult({getText: () => code}, undefined, controls), 0);
            return controls;
        };
    }""",
        code,
    )
    scan.click()
    expect(dialog.get_by_role("heading", name=name, exact=True)).to_be_visible()
    dialog.get_by_role("button", name="View plant", exact=True).click()
    expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
    page.evaluate("""() => {
        ZXingBrowser.BrowserMultiFormatReader.prototype.decodeFromVideoDevice = async () => {
            throw new DOMException('Camera denied', 'NotAllowedError');
        };
    }""")
    page.locator("#header_tools summary").click()
    page.get_by_role("button", name="Propagation", exact=True).click()
    page.get_by_text("Start propagation", exact=True).click()
    page.get_by_label("Propagation label", exact=True).fill("Synthetic corm batch")
    page.get_by_label("Quantity", exact=True).fill("2")
    page.get_by_role("button", name="Save propagation", exact=True).click()
    expect(
        page.get_by_role("heading", name="Synthetic corm batch", exact=True)
    ).to_be_visible()
    page.get_by_text("Split an individual from this batch", exact=True).click()
    page.get_by_role("button", name="Create individual", exact=True).click()
    expect(
        page.get_by_role("heading", name="Synthetic corm batch 1", exact=True)
    ).to_be_visible()
    expect(page.locator("#propagation_view .label-code")).to_contain_text("PRO-")
    page.get_by_role("button", name="LeafLab Collection", exact=True).click()
    expect(page.get_by_role("heading", name="Collection", exact=True)).to_be_visible()
    scan.click()
    page.get_by_label("Printed label ID").fill(code)
    page.get_by_role("button", name="Open label", exact=True).click()
    dialog.get_by_role("button", name="View plant", exact=True).click()
    page.get_by_role("button", name="Test shared pot · Ø 15.24 cm", exact=True).click()
    expect(
        page.locator("#pots_page").get_by_role(
            "heading", name="Test shared pot", exact=True
        )
    ).to_be_visible()
    pot_page = page.locator("#pots_page")
    expect(pot_page.get_by_role("button", name=name, exact=True)).to_be_visible()
    pot_page.get_by_text("Print / Reprint label", exact=True).click()
    pot_label = pot_page.locator(".print-label")
    expect(pot_label.locator(".label-scientific")).to_have_text("Test shared pot")
    expect(pot_label.locator(".label-common")).to_have_count(0)
    expect(pot_label.locator(".label-line")).to_have_text(f"Occupants · {name}")
    expect(pot_label.locator("svg[data-qr-code]")).to_have_count(1)
    expect(pot_label.locator(".label-code")).to_contain_text("POT-")
    pot_code = pot_label.locator(".label-code").inner_text()
    page.get_by_role("button", name="LeafLab Collection", exact=True).click()
    expect(page.get_by_role("heading", name="Collection", exact=True)).to_be_visible()
    for event in ("Watered", "Repotted"):
        if event == "Repotted":
            page.get_by_role("button", name="LeafLab Collection", exact=True).click()
            expect(
                page.get_by_role("heading", name="Collection", exact=True)
            ).to_be_visible()
        scan.click()
        page.get_by_label("Printed label ID").fill(pot_code)
        page.get_by_role("button", name="Open label", exact=True).click()
        expect(
            dialog.get_by_role("heading", name="Test shared pot", exact=True)
        ).to_be_visible()
        expect(
            dialog.get_by_role("button", name="View plant", exact=True)
        ).to_have_count(0)
        dialog.get_by_label("Pot event", exact=True).select_option(event)
        dialog.get_by_role("button", name="Save pot event", exact=True).click()
        expect(page.locator("#notice")).to_have_text("Pot event recorded.")
        expect(pot_page.get_by_role("cell", name=event, exact=True)).to_be_visible()
    pot_page.get_by_text("Print / Reprint label", exact=True).click()
    expect(pot_page.locator("[data-label-sheet-status]")).to_have_text("1 of 4 labels")
    for _ in range(3):
        pot_page.get_by_role("button", name="Add to print queue", exact=True).click()
    expect(
        pot_page.get_by_role("button", name="Add to print queue", exact=True)
    ).to_be_disabled()
    pot_page.get_by_role("button", name="Open print queue", exact=True).click()
    queue = page.locator("#print-label-queue")
    expect(page.get_by_role("heading", name="Print Labels", exact=True)).to_be_visible()
    expect(queue.locator("[data-label-sheet-status]")).to_have_text("4 of 4 labels")
    expect(queue.locator("[data-label-slot]").first).to_contain_text(code)
    queue.get_by_role("button", name="Remove label 3", exact=True).click()
    expect(queue.locator("[data-label-slot]").last).to_contain_text("Empty slot")
    page.evaluate("""() => {
        const frame = document.createElement("iframe");
        frame.title = "Captured sheet";
        frame.style = "position:absolute;left:-1000px;width:384px;height:576px";
        document.body.append(frame);
        const doc = frame.contentDocument;
        window.open = () => ({document:doc, focus() {}, print() {}});
    }""")
    queue.get_by_role("button", name="Print labels", exact=True).click()
    document = page.frame_locator('iframe[title="Captured sheet"]')
    slots = document.locator(".label-slot")
    expect(slots).to_have_count(4)
    expect(
        slots.nth(0).get_by_text("Nursery · Test Nursery", exact=True)
    ).to_have_count(1)
    expect(slots.nth(2).get_by_text("Test shared pot", exact=True)).to_have_count(1)
    expect(slots.nth(3).locator("[data-qr-code]")).to_have_count(0)
    assert slots.evaluate_all(
        "nodes => nodes.map(n => n.getAttribute('transform'))"
    ) == [f"translate(0 {i * 108})" for i in range(4)]
    assert (
        slots.locator("[data-qr-code]").evaluate_all(
            "nodes => nodes.map(n => [n.getAttribute('x'), n.getAttribute('width')])"
        )
        == [["216", "62"]] * 3
    )
    assert document.locator("style").evaluate(
        "(node) => node.textContent.includes('size: 4in 6in')"
    )
    queue.get_by_role("button", name="Clear queue", exact=True).click()
    expect(queue.locator("[data-label-sheet-status]")).to_have_text("0 of 4 labels")
    page.locator("#header_tools summary").click()
    page.get_by_role("button", name="Pots", exact=True).click()
    expect(pot_page.get_by_role("heading", name="Pots", exact=True)).to_be_visible()
    pot_page.get_by_role(
        "button", name="Test shared pot · Ø 15.24 cm", exact=True
    ).first.click()
    page.get_by_role("button", name="Add plant to this pot", exact=True).click()
    expect(
        page.get_by_label("Pot", exact=True).locator("option:checked")
    ).to_contain_text("Test shared pot")
    expect(page.get_by_label("Accession ID", exact=True)).to_have_count(0)
    page.get_by_label("Scientific name", exact=True).fill("Alocasia macrorrhizos")
    page.get_by_label("Nickname", exact=True).fill("")
    page.get_by_role("button", name="Add plant", exact=True).click()
    expect(page.locator("#notice")).to_have_text(
        "Plant added. Its label is ready to print."
    )
    expect(page.locator("#collection_title h1")).to_contain_text(
        "Alocasia macrorrhizos"
    )
    expect(page.locator("#collection .analysis-note code")).to_contain_text("PLT-")
    page.locator("#header_tools summary").click()
    page.get_by_role("button", name="Pots", exact=True).click()
    expect(page.get_by_role("heading", name="Pots", exact=True)).to_be_visible()
    expect(
        page.locator("#pots_page")
        .get_by_role("button", name="Test shared pot · Ø 15.24 cm", exact=True)
        .first
    ).to_be_visible()


def upload_synthetic_trace(page, form):
    # Use a local synthetic photo with an isolated blade.
    with page.expect_file_chooser() as picker:
        form.get_by_role("button", name="Choose leaf photo").click()
    image = page.evaluate("""() => {
        const canvas = document.createElement('canvas');
        canvas.width = canvas.height = 120;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#f0ead9';
        ctx.fillRect(0, 0, 120, 120);
        ctx.fillStyle = '#386632';
        ctx.beginPath();
        ctx.arc(60, 60, 32, 0, 2 * Math.PI);
        ctx.fill();
        return Array.from(atob(canvas.toDataURL().split(',')[1]), c => c.charCodeAt(0));
    }""")
    picker.value.set_files(
        {"name": "leaf.png", "mimeType": "image/png", "buffer": bytes(image)}
    )
    canvas = form.locator("[data-leaf-outline] canvas")
    expect(canvas).to_be_visible()
    return canvas


@pytest.mark.browser_context_args(has_touch=True)
def test_paint_variegated_monstera_trace(page):
    url = os.environ.get("LEAFLAB_TEST_APP_URL")
    if not url:
        pytest.skip("Set LEAFLAB_TEST_APP_URL to the isolated loopback app")
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(url)
    page.get_by_label("Email").fill("213be940-e02a-4cad-89ab-8e34a25321b4")
    page.get_by_label("Password").fill("leaflab-test")
    page.get_by_role("button", name="Sign in", exact=True).click()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Plant", exact=True).click()
    page.get_by_label("Scientific name").fill("Monstera deliciosa")
    nickname = f"Paint test {uuid4().hex[:8]}"
    page.get_by_label("Nickname").fill(nickname)
    page.locator("#plant_variegation").select_option("Unknown")
    page.get_by_role("button", name="Add plant").click()
    expect(page.get_by_role("heading", name=nickname, exact=True)).to_be_visible()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="New leaf", exact=True).click()
    page.locator("#new_leaf_outline").select_option("photo")
    new_form = page.locator("#collection_leaf")
    canvas = upload_synthetic_trace(page, new_form)
    mode = new_form.get_by_label("Trace tool")
    size = new_form.get_by_label("Brush size")
    canvas.tap(position={"x": 60, "y": 60})
    expect(new_form.locator("[role=status]").first).to_contain_text(
        "Review the red outline"
    )
    expect(page.get_by_role("heading", name=nickname, exact=True)).to_be_visible()
    zoom = new_form.get_by_label("Zoom")
    width = canvas.bounding_box()["width"]
    zoom.fill("200")
    assert canvas.bounding_box()["width"] == pytest.approx(2 * width)
    pan = new_form.get_by_role("button", name="Pan image")
    pan.click()
    expect(pan).to_have_attribute("aria-pressed", "true")
    pan.click()
    zoom.fill("100")
    preview = new_form.get_by_role("button", name="Only show outline")
    preview.click()
    assert (
        canvas.evaluate("(c) => c.getContext('2d').getImageData(0,0,1,1).data[3]") == 0
    )
    expect(new_form.get_by_role("button", name="Show photo")).to_have_attribute(
        "aria-pressed", "true"
    )
    new_form.get_by_role("button", name="Show photo").click()
    assert (
        canvas.evaluate("(c) => c.getContext('2d').getImageData(0,0,1,1).data[3]")
        == 255
    )
    size.fill("3")
    mode.select_option("erase")
    for x, y in ((48, 58), (72, 58), (72, 74)):
        canvas.click(position={"x": x, "y": y})
    for tool, y in (("attachment", 30), ("tip", 90)):
        mode.select_option(tool)
        canvas.click(position={"x": 60, "y": y})
    page.get_by_role("button", name="Confirm outline").click()
    expect(new_form.locator("[data-fenestration-hint]")).to_contain_text(
        "1 left and 2 right"
    )
    page.get_by_role("button", name="Use suggested counts").click()
    expect(page.locator("#new_fenestrations_left")).to_have_value("1")
    expect(page.locator("#new_fenestrations_right")).to_have_value("2")
    new_form.get_by_label("Left inner fenestrations").fill("0")
    new_form.get_by_label("Left edge splits").fill("3")
    new_form.get_by_label("Right edge splits").fill("0")
    size.fill("10")
    new_form.get_by_label("Variegation color").select_option("#f4d77f")
    brushes = new_form.get_by_label("Variegation brush")
    expect(brushes).to_be_visible()
    canvas.click(position={"x": 60, "y": 47})
    brushes.select_option("speckled")
    canvas.click(position={"x": 60, "y": 69})
    for density in (10, 25, 50, 75, 95):
        expect(brushes.locator(f'option[value="speckled_{density}"]')).to_have_text(
            f"{density}% speckled"
        )
    size.fill("5")
    brushes.select_option("speckled_75")
    canvas.click(position={"x": 82, "y": 61})
    brushes.select_option("erase")
    canvas.click(position={"x": 30, "y": 69})
    page.get_by_role("button", name="Confirm variegation").click()
    page.get_by_role("button", name="Start leaf", exact=True).click()
    expect(page.locator("#notice")).to_contain_text("Leaf started")
    page.get_by_role("button", name="All plants", exact=True).click()
    open_species(
        page.locator(
            '[data-genus="Monstera"] summary[data-species-key="monstera deliciosa"]'
        )
    )
    card = page.locator(".specimen-card").filter(
        has=page.get_by_role("button", name=f"Open {nickname}", exact=True)
    )
    expect(card.locator('path[data-variegation="solid"]')).to_have_attribute(
        "fill", "#f4d77f"
    )
    expect(card.locator('path[data-variegation="speckled"]')).to_be_visible()
    expect(card.locator('path[data-variegation="speckled_75"]')).to_be_visible()
    card.get_by_role("button", name="Open Leaf 1, photo outline", exact=True).click()
    counts = page.locator("summary").get_by_text(
        "Fenestration counts · Inner L 0 / R 2 · Edge L 3 / R 0", exact=True
    )
    counts.click()
    expect(page.locator("#edit_edge_splits_left")).to_have_value("3")
    expect(page.locator("#edit_edge_splits_right")).to_have_value("0")
    page.locator("#edit_fenestrations_right").fill("")
    page.get_by_role("button", name="Save counts").click()
    expect(page.locator("#notice")).to_have_text("Fenestration counts saved.")
    expect(
        page.get_by_text(
            "Fenestration counts · Inner L 0 / R — · Edge L 3 / R 0", exact=True
        )
    ).to_be_visible()

    page.get_by_text("Edit traced variegation", exact=True).click()
    editor = page.locator('[data-leaf-outline="edit"]')
    expect(editor.locator("canvas")).to_be_visible()
    editor.get_by_label("Variegation color").select_option("#bde5b5")
    editor.get_by_role("button", name="Save variegation").click()
    expect(page.locator("#notice")).to_have_text("Leaf variegation saved.")

    page.get_by_role("button", name="LeafLab Collection", exact=True).click()
    open_species(
        page.locator(
            '[data-genus="Monstera"] summary[data-species-key="monstera deliciosa"]'
        )
    )
    expect(card.locator('path[data-variegation="solid"]')).to_have_attribute(
        "fill", "#bde5b5"
    )
    expect(card.locator('path[data-variegation="speckled_75"]')).to_be_visible()
    page.get_by_role("button", name=f"Open {nickname}", exact=True).click()
    expect(page.get_by_role("heading", name=nickname, exact=True)).to_be_visible()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Hardened leaf", exact=True).click()
    form = page.locator("#collection_hardened")
    form.locator("#historical_leaf_outline").select_option("photo")
    canvas = upload_synthetic_trace(page, form)
    form.get_by_label("Trace tool").select_option("paint")
    form.get_by_label("Brush size").fill("30")
    canvas.click(position={"x": 60, "y": 60})
    for tool, y in (("attachment", 32), ("tip", 88)):
        form.get_by_label("Trace tool").select_option(tool)
        canvas.click(position={"x": 60, "y": y})
    form.get_by_role("button", name="Confirm outline").click()
    form.get_by_label("Variegation color").select_option("#f4efd7")
    canvas.click(position={"x": 60, "y": 60})
    form.get_by_role("button", name="Confirm variegation").click()
    form.get_by_label("Final blade length").fill("8")
    form.get_by_label("Final blade width").fill("5")
    form.get_by_role("button", name="Save hardened leaf").click()
    expect(page.locator("#notice")).to_have_text("Hardened leaf saved.")

    expect(form.locator('option[value="saved_trace"]')).to_have_text(
        "Saved plant outline · Leaf 2"
    )
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Hardened leaf", exact=True).click()
    form.locator("#historical_leaf_outline").select_option("saved_trace")
    page.get_by_text("Plant default outline", exact=True).click()
    page.get_by_label("Default outline", exact=True).select_option("saved_trace")
    page.get_by_role("button", name="Save plant default").click()
    expect(page.locator("#notice")).to_have_text("Plant default outline saved.")
    form.locator("#historical_leaf_outline").select_option("inherit")
    form.get_by_label("Final blade length").fill("10")
    form.get_by_label("Final blade width").fill("6")
    form.get_by_role("button", name="Save hardened leaf").click()
    expect(page.locator("#notice")).to_have_text("Hardened leaf saved.")
    expect(page.get_by_role("button", name="Open Leaf 3", exact=True)).to_be_visible()
    expect(form.locator('option[value="saved_trace"]')).to_have_text(
        "Saved plant outline · Leaf 2"
    )

    page.get_by_role("button", name="Open Leaf 3", exact=True).click()
    page.get_by_text("Edit leaf outline · Photo trace", exact=True).click()
    page.get_by_label("Outline for this leaf").select_option("veitchii")
    page.get_by_role("button", name="Save leaf outline").click()
    expect(page.locator("#notice")).to_have_text("Leaf outline saved.")
    expect(
        page.get_by_text("Edit leaf outline · Anthurium veitchii", exact=True)
    ).to_be_visible()
    expect(page.get_by_text("10.00 in", exact=True)).to_be_visible()
    expect(page.get_by_text("6.00 in", exact=True)).to_be_visible()
    page.get_by_role("button", name=nickname, exact=True).click()
    open_details(page, "Log a Monstera cut")
    chop = page.locator("[data-chop-form]")
    pieces = chop.locator(".chop-piece")
    expect(pieces).to_have_count(2)
    chop.get_by_role("button", name="Add mid cut").click()
    expect(pieces).to_have_count(3)
    pieces.nth(1).get_by_label("Label (optional)").fill("Test mid cut")
    pieces.nth(1).get_by_label("Node position (optional)").fill("Third node below tip")
    pieces.nth(1).get_by_label("Stem variegation").select_option("Sectoral")
    pieces.nth(2).get_by_label("Air-layered").select_option("yes")
    pieces.nth(2).get_by_text("Leaves this piece carried", exact=True).click()
    pieces.nth(2).get_by_role("checkbox", name="Leaf 2").check()
    chop.get_by_role("button", name="Save chop").click()
    expect(page.locator("#notice")).to_contain_text("Chop saved.")
    history = page.locator(".chop-comparison")
    expect(history.get_by_role("heading", name="Test mid cut")).to_be_visible()
    expect(history.get_by_role("heading", name="Inherited leaves")).to_be_visible()
    history.get_by_role("button", name="Open cutting record").nth(1).click()
    expect(page.get_by_text("Stem variegation · Sectoral")).to_be_visible()

    page.get_by_role("button", name="LeafLab Collection", exact=True).click()
    expect(page.get_by_role("heading", name="Collection", exact=True)).to_be_visible()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Plant", exact=True).click()
    page.get_by_label("Scientific name").fill("Monstera deliciosa")
    recipient = f"Shared shape {uuid4().hex[:8]}"
    page.get_by_label("Nickname", exact=True).fill(recipient)
    page.get_by_role("button", name="Add plant").click()
    expect(page.get_by_role("heading", name=recipient, exact=True)).to_be_visible()
    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="New leaf", exact=True).click()
    choices = page.locator("#new_leaf_outline").locator("option")
    expect(choices.get_by_text(f"From {nickname} · Leaf 2", exact=True)).to_have_count(
        1
    )

    page.locator("#collection_add summary").click()
    page.get_by_role("button", name="Hardened leaf", exact=True).click()
    page.locator("#historical_length").fill("4")
    page.get_by_role("button", name="Save hardened leaf", exact=True).click()
    expect(page.get_by_role("button", name="Open Leaf 1", exact=True)).to_be_visible()
    page.get_by_role("button", name="All plants", exact=True).click()
    open_species(
        page.locator(
            '[data-genus="Monstera"] summary[data-species-key="monstera deliciosa"]'
        )
    )
    larger = page.locator(".specimen-card").filter(
        has=page.get_by_role("button", name=f"Open {nickname}", exact=True)
    )
    smaller = page.locator(".specimen-card").filter(
        has=page.get_by_role("button", name=f"Open {recipient}", exact=True)
    )
    for width in (390, 1440):
        page.set_viewport_size({"width": width, "height": 844})
        spans = [
            card.locator(".plate-leaf-target").count() for card in (larger, smaller)
        ]
        assert spans[0] > spans[1]
        for card in (larger, smaller):
            expect(card.locator(".plate-ruler")).to_be_visible()
        ruler_height = [
            card.locator(".plate-ruler").evaluate(
                "node => node.getBoundingClientRect().height"
            )
            for card in (larger, smaller)
        ]
        assert ruler_height[0] == pytest.approx(ruler_height[1], abs=0.1)
