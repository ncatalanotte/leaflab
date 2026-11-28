import json
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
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
    second = service.run_forecast(owner, leaf, "America/Denver")
    assert second["id"] != first["id"]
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
