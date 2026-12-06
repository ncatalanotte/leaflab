import os
from datetime import date
from uuid import uuid4

import pytest

from leaflab.auth import Owner
from leaflab.collection_records import CollectionRecords, label_code, species_name
from leaflab.db import engine_for
from leaflab.domain import DomainError
from leaflab.service import Service

pytestmark = pytest.mark.integration


def test_shared_pot_and_propagation_have_owner_scoped_stable_labels():
    url = os.environ.get("LEAFLAB_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set the isolated runtime PostgreSQL URL")
    owner, outsider = Owner(uuid4()), Owner(uuid4())
    service = Service(engine_for(url))
    records = CollectionRecords(service)
    on = date(2026, 1, 1)
    first = service.create_plant(
        owner,
        nickname="A",
        species=species_name("Alocasia macrorrhiza"),
        pot_setup={
            "selection": "new",
            "on": on,
            "dimensions": {
                "name": "Shared",
                "diameter": "6",
                "depth": "",
                "unit": "in",
                "medium": "Bark",
            },
        },
    )
    data = records.index(owner)
    pot = data["pots"][0]
    assert float(pot["diameter_cm"]) == 15.24
    second = service.create_plant(
        owner,
        nickname="B",
        species=first["species"],
        pot_setup={"selection": str(pot["id"]), "on": on},
    )
    pot_code = label_code("POT", pot["id"])
    assert records.resolve(outsider, pot_code) is None
    assert records.resolve(owner, pot_code)[1] == pot
    assert set(records.index(owner)["occupancy"]) == {first["id"], second["id"]}
    records.move(owner, second["id"], selection="", on=date(2026, 1, 2))
    assert records.index(owner)["occupancy"] == {
        first["id"]: pot["id"],
        second["id"]: None,
    }
    batch = records.create_propagation(
        owner,
        parent=first["id"],
        method="Corm",
        name="Batch",
        quantity=2,
        scientific="",
        common_name="",
        on=on,
    )
    child = records.split(owner, batch["id"], "Sprout 1", on)
    records.split(owner, batch["id"], "Sprout 2", on)
    with pytest.raises(DomainError):
        records.split(owner, batch["id"], "Extra", on)
    child_code = label_code("PRO", child["id"])
    assert records.resolve(outsider, child_code) is None
    result = records.promote(owner, child["id"], "Corm A", "Unknown", on)
    assert records.promote(owner, child["id"], "Corm A", "Unknown", on) == result
    assert records.resolve(owner, child_code)[1]["resulting_plant_id"] == result
    assert len(service.export_owner_data(owner)["propagation"]) == 3
