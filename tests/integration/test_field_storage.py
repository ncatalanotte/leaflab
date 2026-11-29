import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from leaflab.auth import Owner
from leaflab.beta import Beta
from leaflab.db import engine_for
from leaflab.domain import DomainError
from leaflab.field import Field
from leaflab.service import Service

pytestmark = pytest.mark.integration


@pytest.fixture
def field():
    url = os.environ.get("LEAFLAB_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set the isolated runtime PostgreSQL URL")
    return Field(Service(engine_for(url)))


def make_leaf(field, owner, closed=True):
    plant = field.service.create_plant(
        owner, species="Anthurium synthetic", nickname="Field fixture"
    )
    start = datetime.now(UTC) - timedelta(days=14)
    leaf = field.service.start_leaf(owner, plant["id"], emergence=start, initial="1")
    if closed:
        field.service.complete_leaf(
            owner,
            leaf["id"],
            status="length_stable",
            final="6",
            at=start + timedelta(days=5),
        )
        field.service.complete_leaf(
            owner, leaf["id"], status="hardened", at=start + timedelta(days=10)
        )
    return plant, leaf


def test_contributions_are_private_and_respect_current_consent(field):
    beta = Beta(field.engine, None)
    group = str(uuid4())
    owners = [Owner(uuid4()) for _ in range(3)]
    ids = []
    for owner in owners:
        beta.choose(owner, True)
        _, leaf = make_leaf(field, owner)
        ids.append(
            field.contribute(owner, leaf["id"], "cohort", group, "Cabinet")["id"]
        )
        assert field.contribute(owner, leaf["id"], "cohort", group, "Cabinet") is None
    outsider = Owner(uuid4())
    assert not field.entries(outsider)
    assert field.results(outsider, "cohort", group, None) is None
    assert field.results(owners[0], "cohort", group, "Greenhouse") is None
    assert field.results(owners[0], "cohort", group, "Cabinet")["median"] == 6
    field.withdraw(outsider, ids[0])
    assert field.results(owners[0], "cohort", group, None)["growers"] == 3
    beta.choose(owners[1], False)
    assert field.results(owners[0], "cohort", group, None) is None
    beta.choose(owners[1], True)
    field.withdraw(owners[0], ids[0])
    assert field.results(owners[1], "cohort", group, None) is None


def test_forecast_snapshots_and_loss_are_owner_scoped(field):
    owner, outsider = Owner(uuid4()), Owner(uuid4())
    plant, leaf = make_leaf(field, owner, closed=False)
    original = field.entries(owner)[0]
    at = leaf["emergence"] + timedelta(days=1)
    field.service.save_measurement(
        owner, leaf["id"], observed_at=at, original="2", unit="in", request_id=uuid4()
    )
    latest, original_after = field.entries(owner)
    assert (
        latest["attributes"]["measurements"] != original["attributes"]["measurements"]
    )
    assert original_after == original
    with pytest.raises(DomainError):
        field.add(outsider, plant["id"], leaf["id"], "loss", at, {"stage": "Aborted"})
    field.add(owner, plant["id"], leaf["id"], "loss", at, {"stage": "Aborted"})
    assert field.service.leaves(owner, plant["id"])[0]["status"] == "aborted"
    assert "field_entries" in field.service.export_owner_data(owner)
