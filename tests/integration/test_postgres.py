import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4, uuid5

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from leaflab.auth import Owner
from leaflab.db import engine_for, transaction
from leaflab.domain import DomainError
from leaflab.service import Service
from scripts.import_seed import import_seed

pytestmark = pytest.mark.integration


@pytest.fixture
def service():
    url = os.environ.get("LEAFLAB_TEST_DATABASE_URL")
    if not url:
        pytest.skip(
            "Set LEAFLAB_TEST_DATABASE_URL to the isolated runtime PostgreSQL role"
        )
    engine = engine_for(url)
    yield Service(engine)
    engine.dispose()


def test_rls_and_owner_exports(service):
    first, second = Owner(uuid4()), Owner(uuid4())
    plant = service.create_plant(first, species="A. test", nickname="Owner one")
    assert service.list_plants(second) == []
    assert len(service.export_owner_data(first)["plants"]) == 1
    assert service.export_owner_data(second)["plants"] == []
    with pytest.raises(DomainError):
        service.start_leaf(second, plant["id"])
    with transaction(service.engine, second) as conn:
        assert (
            conn.execute(
                text("UPDATE leaflab.plants SET nickname='Other' WHERE id=:p"),
                {"p": plant["id"]},
            ).rowcount
            == 0
        )
    with service.engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM leaflab.plants")).scalar() == 0
    with pytest.raises(IntegrityError):
        service.log_care_event(
            second, plant["id"], category="repot", starts_at=datetime.now(UTC)
        )


def test_import_revision_immutability_and_forecasts(service):
    owner = Owner(uuid4())
    seed = json.loads(Path("fixtures/synthetic/collection.json").read_text())
    assert import_seed(service.engine, owner, seed)["measurements"] == 16
    assert service.list_plants(owner) == []
    assert import_seed(service.engine, owner, seed, False)["measurements"] == 16
    assert import_seed(service.engine, owner, seed, False)["measurements"] == 0
    assert [
        len(service.get_active_measurements(owner, uuid5(owner.id, name)))
        for name in ("ref", "summary", "active")
    ] == [11, 0, 5]
    leaf = uuid5(owner.id, "active")
    first = service.run_forecast(owner, leaf, "America/Denver")
    assert service.run_forecast(owner, leaf, "America/Denver")["id"] == first["id"]
    assert first["endpoint"] is not None
    before = service.export_owner_data(owner)
    observation = service.get_active_measurements(owner, leaf)[-1]
    request = uuid4()
    payload = dict(
        observed_at=observation["observed_at"],
        original="5.1875",
        unit="in",
        request_id=request,
        replace=True,
    )
    replacement = service.save_measurement(owner, leaf, **payload)
    assert service.save_measurement(owner, leaf, **payload)["id"] == replacement["id"]
    assert replacement["supersedes"] == observation["id"]
    assert service.get_dashboard(owner, leaf)["current"] is None
    for reading in service.get_active_measurements(owner, leaf)[-3:]:
        service.save_measurement(
            owner,
            leaf,
            observed_at=reading["observed_at"],
            original="",
            unit="in",
            width="2",
            replace=True,
            request_id=uuid4(),
        )
    second = service.run_forecast(owner, leaf, "America/Denver")
    assert second["id"] != first["id"]
    assert (
        service.get_dashboard(owner, leaf)["run"]["diagnostics"]["width_projection"][
            "pairs"
        ]
        == 3
    )
    assert (
        service.get_dashboard(owner, leaf, str(first["id"]))["run"]["diagnostics"][
            "width_projection"
        ]
        is None
    )
    after = service.export_owner_data(owner)
    assert all(row in after["forecasts"] for row in before["forecasts"])
    assert all(row in after["model_runs"] for row in before["model_runs"])
    assert (
        len([row for row in after["forecasts"] if row["kind"].startswith("baseline")])
        == 1
    )


def test_concurrent_save_and_lifecycle(service):
    owner = Owner(uuid4())
    origin = datetime.now(UTC) - timedelta(days=4)
    plant = service.create_plant(owner, species="A. test", nickname="Concurrency")
    leaf = service.start_leaf(owner, plant["id"], emergence=origin, initial="3.625")[
        "id"
    ]

    def write(index):
        values = dict(
            observed_at=origin + timedelta(days=index),
            original=str(4 + index / 8),
            unit="in",
            request_id=uuid4(),
        )
        return service.save_measurement(owner, leaf, **values)

    with ThreadPoolExecutor(max_workers=3) as pool:
        assert len(list(pool.map(write, [1, 2, 3]))) == 3
    assert len(service.get_active_measurements(owner, leaf)) == 4
    record = service.run_forecast(owner, leaf, "America/Denver")
    assert record["endpoint"] is None and record["next_length"] is not None
    assert (
        service.complete_leaf(owner, leaf, status="length_stable", final="4.375")[
            "hardened_at"
        ]
        is None
    )
    assert (
        service.complete_leaf(owner, leaf, status="hardened")["hardened_at"] is not None
    )


def test_forecast_failure_does_not_rollback_measurement(service, monkeypatch):
    owner = Owner(uuid4())
    origin = datetime.now(UTC) - timedelta(days=3)
    plant = service.create_plant(owner, species="A. test", nickname="Recovery")
    leaf = service.start_leaf(owner, plant["id"], emergence=origin, initial="2.375")[
        "id"
    ]
    payload = dict(
        observed_at=origin + timedelta(days=1),
        original="2.875",
        unit="in",
        request_id=uuid4(),
    )
    measurement = service.save_measurement(owner, leaf, **payload)

    def fail(*args, **kwargs):
        raise RuntimeError("Synthetic model failure")

    with monkeypatch.context() as patch:
        patch.setattr("leaflab.service.forecast", fail)
        with pytest.raises(RuntimeError, match="Synthetic model failure"):
            service.run_forecast(owner, leaf, "America/Denver")
    assert service.get_active_measurements(owner, leaf)[-1]["id"] == measurement["id"]
    assert service.get_forecast_history(owner, leaf) == []
    retried = service.run_forecast(owner, leaf, "America/Denver")
    assert service.run_forecast(owner, leaf, "America/Denver")["id"] == retried["id"]
    assert service.save_measurement(owner, leaf, **payload)["id"] == measurement["id"]


def test_latest_photo_is_scoped_to_owner_and_plant(service):
    from leaflab.db import insert
    from leaflab.photos import Photos

    owner, other = Owner(uuid4()), Owner(uuid4())
    plant = service.create_plant(owner, species="A. test", nickname="Photo plant")
    second = service.create_plant(owner, species="A. test", nickname="Second plant")
    images = Photos(service.engine, "", "")
    older, latest, independent = uuid4(), uuid4(), uuid4()
    with transaction(service.engine, owner) as conn:
        for photo, item in [(older, plant), (latest, plant), (independent, second)]:
            insert(conn, "photos", id=photo, owner_id=owner.id, plant_id=item["id"])
    covers = images.latest(owner)
    assert covers[plant["id"]]["id"] == latest
    assert covers[second["id"]]["id"] == independent
    assert [row["id"] for row in images.gallery(owner, plant["id"])] == [latest, older]
    assert images.latest(other) == {}
    assert images.gallery(other, plant["id"]) == []


def test_beta_capacity_and_research_scope(service):
    from dataclasses import replace

    from leaflab.beta import CONSENT_VERSION, Beta
    from leaflab.config import Config

    config = Config(
        "",
        "",
        "",
        frozenset(),
        "America/Denver",
        False,
        beta_enabled=True,
        beta_signup=True,
        beta_capacity=2,
    )
    beta = Beta(service.engine, config)
    first, second, third = Owner(uuid4()), Owner(uuid4()), Owner(uuid4())
    assert beta.admits(first.id)
    assert beta.admits(first.id)
    assert beta.admits(second.id)
    assert not beta.admits(third.id)
    paused = Beta(service.engine, replace(config, beta_signup=False))
    assert paused.admits(first.id)
    assert not paused.admits(third.id)
    assert beta.choice(first) is None
    beta.choose(first, True)
    assert beta.choice(first) == {"version": CONSENT_VERSION, "opted_in": True}
    assert beta.choice(second) is None
    beta.choose(first, False)
    assert beta.choice(first)["opted_in"] is False


def test_research_extract_uses_only_current_consent_and_structured_fields(service):
    import os

    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from leaflab.beta import Beta
    from scripts.export_research import export_rows
    from scripts.purge_beta_owner import purge_rows

    url = os.environ.get("MIGRATION_DATABASE_URL")
    if not url:
        pytest.skip("Migration test database is required")
    admin = create_engine(make_url(url).set(drivername="postgresql+psycopg"))
    first, second = Owner(uuid4()), Owner(uuid4())
    for owner in (first, second):
        plant = service.create_plant(
            owner, species="Anthurium warocqueanum", nickname="Private label"
        )
        service.start_leaf(
            owner,
            plant["id"],
            emergence=datetime.now(UTC) - timedelta(days=2),
            initial="3.25",
            notes="Private journal context",
        )
    beta = Beta(service.engine, None)
    beta.choose(first, True)
    with admin.connect() as conn:
        extracted = list(export_rows(conn, b"local testing only" * 4))
    assert len(extracted) == 1
    assert extracted[0]["length_in"] == 3.25
    assert extracted[0]["confirmed_final_in"] is None
    assert (
        not {"owner_id", "plant_id", "leaf_id", "notes", "nickname"}
        & extracted[0].keys()
    )
    beta.choose(first, False)
    with admin.begin() as conn:
        assert list(export_rows(conn, b"local testing only" * 4)) == []
        purge_rows(conn, first.id)
    assert service.list_plants(first) == []
    assert len(service.list_plants(second)) == 1
    admin.dispose()


def test_active_checklist_isolated_and_prioritizes_stable_length(service):
    from leaflab.insights import expanding_leaves

    owner = Owner(uuid4())
    start = datetime.now(UTC) - timedelta(days=2)
    plant = service.create_plant(
        owner, species="Anthurium warocqueanum", nickname="Active sample"
    )
    leaf = service.start_leaf(owner, plant["id"], emergence=start, initial="4.0")
    service.save_measurement(
        owner,
        leaf["id"],
        observed_at=start + timedelta(hours=30),
        original="4.05",
        unit="in",
        request_id=uuid4(),
    )
    rows = expanding_leaves(service.engine, owner)
    assert len(rows) == 1
    assert rows[0]["attention"] == "Check final length"
    assert expanding_leaves(service.engine, Owner(uuid4())) == []


def test_benchmarks_only_publish_after_ten_consented_growers(service):
    from sqlalchemy import create_engine
    from sqlalchemy.engine import make_url

    from leaflab.beta import CONSENT_VERSION
    from leaflab.db import insert
    from scripts.refresh_benchmarks import refresh

    url = os.environ.get("MIGRATION_DATABASE_URL")
    if not url:
        pytest.skip("Migration test database is required")
    engine = create_engine(make_url(url).set(drivername="postgresql+psycopg"))
    start = datetime.now(UTC) - timedelta(days=4)
    with engine.connect() as conn:
        with conn.begin() as tx:
            for number in range(10):
                owner = uuid4()
                plant = insert(
                    conn,
                    "plants",
                    owner_id=owner,
                    species="Anthurium veitchii",
                    nickname="Test",
                )
                leaf = insert(
                    conn,
                    "leaves",
                    owner_id=owner,
                    plant_id=plant["id"],
                    number=1,
                    emergence=start,
                    stable_at=start + timedelta(days=3),
                    status="hardened",
                    final=5 + number,
                    width=2 + number if number < 9 else None,
                )
                for day in range(3):
                    insert(
                        conn,
                        "measurements",
                        owner_id=owner,
                        leaf_id=leaf["id"],
                        original="3",
                        unit="in",
                        precision="exact",
                        quality="observed",
                        length_in=3 + day,
                        observed_at=start + timedelta(days=day),
                        request_id=uuid4(),
                    )
                insert(
                    conn,
                    "research_choices",
                    owner_id=owner,
                    version=CONSENT_VERSION,
                    opted_in=number < 9,
                )
            refresh(conn)
            query = text(
                "SELECT growers,leaves,median FROM leaflab.species_benchmarks WHERE species='Anthurium veitchii'"
            )
            assert conn.execute(query).first() is None
            insert(
                conn,
                "research_choices",
                owner_id=owner,
                version=CONSENT_VERSION,
                opted_in=True,
            )
            refresh(conn)
            assert tuple(conn.execute(query).one()) == (10, 10, 9.5)
            width_stats = text(
                "SELECT width_growers, width_median FROM leaflab.species_benchmarks "
                "WHERE species='Anthurium veitchii'"
            )
            assert tuple(conn.execute(width_stats).one()) == (None, None)
            conn.execute(
                text("UPDATE leaflab.leaves SET width=11 WHERE owner_id=:o AND id=:l"),
                {"o": owner, "l": leaf["id"]},
            )
            refresh(conn)
            assert tuple(conn.execute(width_stats).one()) == (10, 6.5)
            tx.rollback()
    engine.dispose()


def test_tip_damage_keeps_reading_and_freezes_intact_forecasts(service):
    owner = Owner(uuid4())
    plant = service.create_plant(
        owner, species="Anthurium synthetic", nickname="Damage test"
    )
    now = datetime.now(UTC)
    leaf = service.start_leaf(
        owner, plant["id"], emergence=now - timedelta(days=4), initial="7"
    )
    leaf_id = leaf["id"]
    service.save_measurement(
        owner,
        leaf_id,
        observed_at=now - timedelta(days=2),
        original="9",
        unit="in",
        request_id=uuid4(),
    )
    issued = service.run_forecast(owner, leaf_id, "UTC", target=now + timedelta(days=1))
    assert issued["next_length"] is not None
    damage = service.save_measurement(
        owner,
        leaf_id,
        observed_at=now - timedelta(hours=1),
        original="8.5",
        unit="in",
        blade_state="tip broken",
        request_id=uuid4(),
    )
    assert service.get_active_measurements(owner, leaf_id)[-1]["id"] == damage["id"]
    assert service.run_forecast(owner, leaf_id, "UTC") is None
    dashboard = service.get_dashboard(owner, leaf_id)
    assert dashboard["current"] is None
    assert dashboard["damaged_measurements"] == [damage]
    assert len(dashboard["actual"]) == 2
    archived = service.get_dashboard(owner, leaf_id, str(issued["id"]))
    assert archived["current"] == issued
    assert len(archived["actual"]) == 2
    assert service.get_forecast_history(owner, leaf_id) == [issued]
    later = service.save_measurement(
        owner,
        leaf_id,
        observed_at=now - timedelta(minutes=1),
        original="8.6",
        unit="in",
        request_id=uuid4(),
    )
    assert (
        service.get_dashboard(owner, leaf_id)["damaged_measurements"][-1]["id"]
        == later["id"]
    )
    assert service.run_forecast(owner, leaf_id, "UTC") is None


def test_width_units_and_width_only_corrections_preserve_length_and_damage(service):
    owner = Owner(uuid4())
    plant = service.create_plant(
        owner, species="Anthurium synthetic", nickname="Measured blade"
    )
    now = datetime.now(UTC)
    start = now - timedelta(days=2)
    leaf = service.start_leaf(
        owner,
        plant["id"],
        emergence=start,
        initial="10.16",
        initial_width="5.08",
        initial_unit="cm",
    )
    assert service.get_active_measurements(owner, leaf["id"])[0]["width_in"] == 2
    at = now - timedelta(days=1)
    marked = service.save_measurement(
        owner,
        leaf["id"],
        observed_at=at,
        original="3.5",
        unit="in",
        blade_state="tip broken",
        notes="Tip damage",
        request_id=uuid4(),
    )
    corrected = service.save_measurement(
        owner,
        leaf["id"],
        observed_at=at,
        original="",
        unit="cm",
        width="7.62",
        replace=True,
        request_id=uuid4(),
    )
    assert corrected["supersedes"] == marked["id"]
    assert corrected["length_in"] == marked["length_in"]
    assert corrected["width_in"] == 3
    assert corrected["width_original"] == "7.62"
    assert corrected["width_unit"] == "cm"
    assert corrected["blade_state"] == "tip broken"
    assert corrected["notes"] == "Tip damage"
    clear = service.save_measurement(
        owner,
        leaf["id"],
        observed_at=at,
        original="",
        unit="in",
        clear_width=True,
        replace=True,
        request_id=uuid4(),
    )
    assert clear["width_in"] is None
    assert clear["width_original"] is None
    final = service.complete_leaf(
        owner,
        leaf["id"],
        status="length_stable",
        final="3.75",
        width="8.89",
        width_unit="cm",
        at=now,
    )
    assert final["width"] == 3.5


def test_hardened_history_records_dimensions_without_observations_or_forecasts(service):
    owner = Owner(uuid4())
    plant = service.create_plant(
        owner, species="Anthurium synthetic", nickname="History"
    )
    original = service.start_leaf(owner, plant["id"], status="expanding")
    request = uuid4()
    fields = dict(length="30.48", width="15.24", unit="cm", request_id=request)
    historical = service.log_hardened_leaf(owner, plant["id"], **fields)
    assert (
        service.log_hardened_leaf(owner, plant["id"], **fields)["id"]
        == historical["id"]
    )
    assert historical["status"] == "hardened"
    assert historical["final"] == 12
    assert historical["width"] == 6
    assert historical["emergence"] is None and historical["hardened_at"] is None
    assert not historical["reference_eligible"]
    assert service.get_active_measurements(owner, historical["id"]) == []
    assert service.get_forecast_history(owner, historical["id"]) == []
    revised = service.correct_hardened_dimensions(
        owner,
        historical["id"],
        length="12.5",
        width="",
        unit="in",
        quality="approximate",
    )
    assert revised["final"] == Decimal("12.5") and revised["width"] == 6
    assert revised["hardened_at"] is None
    with pytest.raises(DomainError, match="positive length"):
        service.correct_hardened_dimensions(owner, historical["id"], length="0")
    service.set_leaf_cut_off(owner, historical["id"], cut_off=True)
    cleared = service.correct_hardened_dimensions(owner, historical["id"], clear=True)
    assert cleared["final"] is cleared["width"] is cleared["final_quality"] is None
    assert cleared["cut_off"] and cleared["number"] == historical["number"]
    assert service.get_active_measurements(owner, historical["id"]) == []
    assert service.get_forecast_history(owner, historical["id"]) == []
    assert (
        next(
            row
            for row in service.leaves(owner, plant["id"])
            if row["id"] == original["id"]
        )["status"]
        == "expanding"
    )


def test_cut_off_leaf_keeps_its_measurements_and_archived_forecasts(service):
    from leaflab.insights import expanding_leaves

    owner = Owner(uuid4())
    plant = service.create_plant(
        owner, species="Anthurium synthetic", nickname="Cut-off test"
    )
    now = datetime.now(UTC)
    leaf = service.start_leaf(
        owner, plant["id"], emergence=now - timedelta(days=4), initial="7"
    )
    leaf_id = leaf["id"]
    service.save_measurement(
        owner,
        leaf_id,
        observed_at=now - timedelta(days=2),
        original="9",
        width="4",
        unit="in",
        request_id=uuid4(),
    )
    forecast = service.run_forecast(
        owner, leaf_id, "UTC", target=now + timedelta(days=1)
    )
    before = service.get_active_measurements(owner, leaf_id)

    with pytest.raises(DomainError):
        service.set_leaf_cut_off(Owner(uuid4()), leaf_id, cut_off=True)
    cut = service.set_leaf_cut_off(owner, leaf_id, cut_off=True)
    assert cut["cut_off"] and cut["status"] == "expanding"
    assert service.get_active_measurements(owner, leaf_id) == before
    assert expanding_leaves(service.engine, owner) == []
    (reading,) = expanding_leaves(service.engine, owner, include_cut_off=True)
    assert (reading["last_length"], reading["last_width"]) == (9, 4)
    assert service.run_forecast(owner, leaf_id, "UTC") is None
    assert service.get_dashboard(owner, leaf_id)["current"] is None
    assert (
        service.get_dashboard(owner, leaf_id, str(forecast["id"]))["current"]
        == forecast
    )

    other = service.start_leaf(owner, plant["id"])
    assert other["number"] == 2
    assert not service.set_leaf_cut_off(owner, leaf_id, cut_off=False)["cut_off"]
    assert service.get_dashboard(owner, leaf_id)["current"] == forecast


def test_removed_history_and_current_readings_with_uncertain_emergence(service):
    owner = Owner(uuid4())
    plant = service.create_plant(owner, species="Anthurium clarinervium")
    assert plant["nickname"] == ""
    removed = service.log_hardened_leaf(
        owner, plant["id"], cut_off=True, length="10", width="5"
    )
    assert removed["number"] == 1 and removed["cut_off"]
    assert removed["final"] is removed["width"] is removed["final_quality"] is None
    assert not removed["reference_eligible"]
    assert service.get_active_measurements(owner, removed["id"]) == []
    assert service.get_forecast_history(owner, removed["id"]) == []

    now = datetime.now(UTC)
    for emergence in (now - timedelta(days=14), None):
        current = service.start_leaf(
            owner,
            plant["id"],
            emergence=emergence,
            precision="approximate" if emergence else "exact",
            initial="5.5",
            initial_width="3.25",
            initial_observed_at=now,
            override=True,
        )
        assert current["emergence"] == emergence
        (reading,) = service.get_active_measurements(owner, current["id"])
        assert reading["observed_at"] == now
        assert reading["precision"] == "exact"
        assert reading["length_in"] == Decimal("5.5")
        assert reading["width_in"] == Decimal("3.25")
        forecast = service.run_forecast(
            owner, current["id"], "UTC", target=now + timedelta(days=1)
        )
        assert forecast["endpoint"] is None
