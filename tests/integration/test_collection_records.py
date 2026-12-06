import os
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from PIL import Image

from leaflab.auth import Owner
from leaflab.collection_records import CollectionRecords, label_code, species_name
from leaflab.db import engine_for
from leaflab.domain import DomainError
from leaflab.photos import Photos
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
    result = records.promote(owner, child["id"], "", "Unknown", on)
    assert (
        records.promote(owner, child["id"], "Ignored on retry", "Unknown", on) == result
    )
    assert records.resolve(owner, label_code("PLT", result))[1]["nickname"] == ""
    assert records.resolve(owner, child_code)[1]["resulting_plant_id"] == result
    assert len(service.export_owner_data(owner)["propagation"]) == 3


def test_backfilled_pot_is_initial_placement_and_keeps_generated_identifier():
    url = os.environ.get("LEAFLAB_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set the isolated runtime PostgreSQL URL")
    owner = Owner(uuid4())
    service = Service(engine_for(url))
    records = CollectionRecords(service)
    first = service.create_plant(owner, species="Anthurium test")
    code = label_code("PLT", first["id"])
    assert first["nickname"] == ""
    assert records.resolve(owner, code)[1]["id"] == first["id"]
    initial = dict(
        selection="new",
        dimensions=dict(
            name="Established pot", diameter=None, depth=None, unit="in", medium=None
        ),
    )
    pot = records.backfill_pot(owner, first["id"], **initial)
    assert records.backfill_pot(owner, first["id"], **initial) == pot
    records.update_pot_size(owner, str(pot), "6", None, "in")
    on = date(2026, 1, 2)
    other = service.create_plant(
        owner, species=first["species"], pot_setup={"selection": str(pot), "on": on}
    )
    state = records.index(owner)
    assert len(state["pots"]) == 1
    assert state["pots"][0]["diameter_cm"] == Decimal("15.24")
    assert state["pot_moves"] == []
    assert state["occupancy"] == {first["id"]: pot, other["id"]: pot}
    rows = {row["id"]: row for row in service.list_plants(owner)}
    assert rows[first["id"]]["initial_pot_on"] is None
    assert rows[other["id"]]["initial_pot_on"] == on
    for nickname in ("Shelf plant", ""):
        records.identify(
            owner,
            first["id"],
            scientific=first["species"],
            nickname=nickname,
            common_name="",
            cultivar="",
            variegation="Unknown",
            nursery_label="",
        )
        assert records.resolve(owner, code)[1]["nickname"] == nickname
    records.move(owner, first["id"], selection="", on=date(2026, 1, 3))
    assert records.index(owner)["occupancy"][first["id"]] is None
    assert records.index(owner)["occupancy"][other["id"]] == pot


def test_monstera_chop_groups_pieces_and_retains_mother_journal(tmp_path, monkeypatch):
    url = os.environ.get("LEAFLAB_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set the isolated runtime PostgreSQL URL")
    owner, outsider = Owner(uuid4()), Owner(uuid4())
    service = Service(engine_for(url))
    records = CollectionRecords(service)
    on = date(2026, 1, 1)
    mother = service.create_plant(owner, species="M. deliciosa")
    inherited = service.log_hardened_leaf(owner, mother["id"], length="6")
    observed = dict(stem="Sectoral", growth="Unknown")
    pieces = [
        dict(observed, position="Rooted base"),
        dict(observed, position="Mid cut"),
        dict(
            observed, position="Top cut", airLayer="yes", leaves=[str(inherited["id"])]
        ),
    ]
    request = uuid4()
    assert records.create_chop(owner, mother["id"], on, pieces, request) == request
    assert records.create_chop(owner, mother["id"], on, pieces, request) == request
    data = records.index(owner)
    assert data["chops"][0]["base_leaf_number"] == 1
    entries = sorted(data["propagation"], key=lambda row: row["stem_order"])
    assert [row["position"] for row in entries] == ["Rooted base", "Mid cut", "Top cut"]
    assert entries[2]["air_layered"]
    assert data["propagation_leaves"][0]["leaf_id"] == inherited["id"]
    assert not records.index(outsider)["chops"]
    photo = tmp_path / "node.png"
    Image.new("RGB", (24, 24), "green").save(photo)
    photos = Photos(service.engine, "", "")
    uploads = []
    monkeypatch.setattr(
        photos,
        "_request",
        lambda _client, _token, method, path, **_: uploads.append((method, path)),
    )
    photo_id = photos.add(
        owner, "test", mother["id"], photo, propagation=entries[2]["id"]
    )
    assert len(uploads) == 2
    assert photos.node_photos(owner, entries[2]["id"])[0]["id"] == photo_id
    assert photos.node_photos(outsider, entries[2]["id"]) == []
    assert photos.latest(owner) == {}
    with pytest.raises(DomainError, match="keeps its original"):
        records.promote(owner, entries[0]["id"], "", "Unknown", on)
    child_id = records.promote(owner, entries[2]["id"], "", "Unknown", on)
    assert not service.leaves(owner, child_id)
    assert service.leaves(owner, mother["id"])[0]["id"] == inherited["id"]
    with pytest.raises(DomainError, match="Assign each inherited leaf"):
        records.create_chop(
            owner,
            mother["id"],
            on,
            [dict(piece, leaves=[str(inherited["id"])]) for piece in pieces],
            uuid4(),
        )
    assert len(records.index(owner)["chops"]) == 1


def test_share_outline_with_same_species_and_keep_existing_geometry():
    url = os.environ.get("LEAFLAB_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set the isolated runtime PostgreSQL URL")
    from leaflab.service import json_data

    owner, other_owner = Owner(uuid4()), Owner(uuid4())
    service = Service(engine_for(url))
    green = service.create_plant(owner, species="Alocasia zebrina")
    red = service.create_plant(owner, species="A. sebrina")
    other = service.create_plant(owner, species="Anthurium clarinervium")
    private = service.create_plant(other_owner, species="Alocasia zebrina")
    trace = dict(
        path="M 0 0 L 1 0 L .5 1 Z",
        width_ratio=0.5,
        attachment_x=0.5,
        tip_x=0.5,
        lobe_height=0,
        variegation={"color": "#f4efd7", "solid": "M 0 0 L 1 0 L .5 1 Z"},
    )
    first = service.log_hardened_leaf(
        owner,
        green["id"],
        length="7",
        blade_shape="photo",
        blade_trace=json_data(trace),
    )
    pick = f"shared_trace:{green['id']}"
    service.set_plant_outline(owner, red["id"], pick)
    inherited = service.log_hardened_leaf(owner, red["id"], length="8")
    assert inherited["blade_trace"]["template_leaf_id"] == str(first["id"])
    assert "variegation" not in inherited["blade_trace"]
    with pytest.raises(DomainError, match="from this species"):
        service.set_plant_outline(owner, other["id"], pick)
    with pytest.raises(DomainError, match="from this species"):
        service.set_leaf_outline(
            owner, inherited["id"], f"shared_trace:{private['id']}"
        )
    trace["path"] = "M 0 0 L 1 0 L .7 1 Z"
    later = service.log_hardened_leaf(
        owner,
        green["id"],
        length="8",
        blade_shape="photo",
        blade_trace=json_data(trace),
    )
    fresh = service.log_hardened_leaf(owner, red["id"], length="9")
    assert fresh["blade_trace"]["template_leaf_id"] == str(later["id"])
    service.set_leaf_outline(owner, inherited["id"], pick)
    kept = service.leaves(owner, red["id"])[1]
    assert kept["final"] == Decimal("8")
    assert kept["blade_trace"]["template_leaf_id"] == str(first["id"])
    assert kept["outline_override"]["trace"]["template_leaf_id"] == str(later["id"])
