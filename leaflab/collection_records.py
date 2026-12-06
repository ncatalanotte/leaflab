"""Owner-scoped pots, propagation, and stable label resolution."""

import re
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text

from .db import insert, one, transaction
from .domain import DomainError, inches

PREFIXES = {"PLT": "plants", "POT": "pots", "PRO": "propagation"}
VARIEGATION = (
    "Unknown",
    "None observed",
    "White variegation",
    "Yellow variegation",
    "Mint variegation",
    "Other variegation",
)
METHODS = ["Corm", "Cutting", "Division", "Seedling"]
STAGES = [
    "Waiting",
    "Air layer attached",
    "Sprouted",
    "Rooted",
    "First new leaf",
    "Failed",
    "Lost",
]
POSITIONS = ["Rooted base", "Mid cut", "Top cut", "Unknown"]
ROOTS = ["Unknown", "Original roots retained", "New roots present", "None seen"]


def species_name(value):
    name = " ".join(str(value or "").split())
    aliases = {
        "a. warocq": "Anthurium warocqueanum",
        "a. warocqueanum": "Anthurium warocqueanum",
        "alocasia macrorrhiza": "Alocasia macrorrhizos",
    }
    return aliases.get(name.casefold(), name)


def label_code(prefix, key):
    return f"{prefix}-{UUID(str(key)).hex[:12].upper()}"


def size_text(pot):
    return f"Ø {pot['diameter_cm']:g} cm" + (
        f" × {pot['depth_cm']:g} cm deep" if pot["depth_cm"] else ""
    )


def required(value, label):
    value = str(value or "").strip()
    if not value or len(value) > 180:
        raise DomainError(f"Enter {label} using 1–180 characters.")
    return value


def optional_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise DomainError("Enter a valid date.") from None


def owned(conn, owner, table, key):
    try:
        key = UUID(str(key))
    except ValueError:
        raise DomainError("Choose an available record.") from None
    record = one(
        conn,
        f"SELECT * FROM leaflab.{table} WHERE owner_id=:o AND id=:id",
        o=owner.id,
        id=key,
    )
    if not record:
        raise DomainError("Choose an available record.")
    return record


def new_pot(conn, owner, *, name, diameter, depth, unit, medium, on):
    def cm(value):
        result = (inches(value, unit) * Decimal("2.54")).quantize(Decimal(".01"))
        if not 0 < result <= 1000:
            raise DomainError("Enter a pot dimension between 0.01 and 1,000 cm.")
        return result

    return insert(
        conn,
        "pots",
        owner_id=owner.id,
        name=required(name, "a pot name"),
        diameter_cm=cm(diameter),
        depth_cm=cm(depth) if depth else None,
        medium=str(medium or "").strip()[:180] or None,
        started_on=on,
    )


def assign_pot(conn, owner, plant, selection, on, dimensions=None):
    if selection == "new":
        pot = new_pot(conn, owner, on=on, **dimensions)["id"]
    elif selection:
        pot = owned(conn, owner, "pots", selection)["id"]
    else:
        pot = None
    insert(
        conn, "pot_moves", owner_id=owner.id, plant_id=plant, pot_id=pot, moved_on=on
    )
    return pot


class CollectionRecords:
    def __init__(self, service):
        self.service = service
        self.engine = service.engine

    def index(self, owner):
        with transaction(self.engine, owner, snapshot=True) as conn:
            data = {}
            for table in (
                "pots",
                "pot_moves",
                "pot_events",
                "propagation",
                "propagation_leaves",
            ):
                data[table] = self.service._records(
                    conn, owner, table, "ORDER BY created_at DESC"
                )
            data["occupancy"] = {
                move["plant_id"]: move["pot_id"]
                for move in reversed(
                    sorted(
                        data["pot_moves"],
                        key=lambda move: (move["moved_on"], move["created_at"]),
                        reverse=True,
                    )
                )
            }
            return data

    def identify(
        self,
        owner,
        key,
        *,
        scientific,
        nickname,
        common_name,
        cultivar,
        variegation,
        nursery_label,
    ):
        if variegation not in VARIEGATION:
            raise DomainError("Choose a variegation value.")
        with transaction(self.engine, owner) as conn:
            plant = owned(conn, owner, "plants", key)
            conn.execute(
                text("""UPDATE leaflab.plants SET
                species=:species, nickname=:nickname, common_name=:common, cultivar=:cultivar,
                variegation=:variegation, nursery_label=:nursery,
                species_id=(SELECT id FROM leaflab.species WHERE lower(scientific_name)=lower(:species))
                WHERE owner_id=:o AND id=:id"""),
                dict(
                    species=required(scientific, "a scientific name"),
                    nickname=required(nickname, "a plant label"),
                    common=common_name[:180] or None,
                    cultivar=cultivar[:180] or None,
                    variegation=variegation,
                    nursery=nursery_label[:180] or None,
                    o=owner.id,
                    id=plant["id"],
                ),
            )

    def move(self, owner, plant, **values):
        with transaction(self.engine, owner) as conn:
            plant = owned(conn, owner, "plants", plant)
            return assign_pot(conn, owner, plant["id"], **values)

    def add_pot_event(self, owner, pot, on, kind, notes):
        if kind not in {"Watered", "Substrate changed", "Other"}:
            raise DomainError("Choose a pot event type.")
        with transaction(self.engine, owner) as conn:
            pot = owned(conn, owner, "pots", pot)
            insert(
                conn,
                "pot_events",
                owner_id=owner.id,
                pot_id=pot["id"],
                event_on=on,
                kind=kind,
                notes=str(notes or "")[:1500],
            )

    def resolve(self, owner, raw):
        match = re.fullmatch(
            r"(PLT|POT|PRO)-([0-9A-F]{12})", str(raw or "").strip().upper()
        )
        if not match:
            return None
        prefix, code = match.groups()
        with transaction(self.engine, owner) as conn:
            row = one(
                conn,
                f"""SELECT * FROM leaflab.{PREFIXES[prefix]} WHERE owner_id=:o
                AND upper(left(replace(id::text,'-',''),12))=:code""",
                o=owner.id,
                code=code,
            )
        return (prefix, row) if row else None

    def create_propagation(
        self,
        owner,
        *,
        method,
        name,
        scientific,
        common_name,
        on,
        quantity,
        parent=None,
        pot=None,
        position=None,
        air_layered=None,
        root_state=None,
        stage="Waiting",
        notes="",
        batch=None,
        inherited=(),
    ):
        if (
            method not in METHODS
            or stage not in STAGES
            or position not in [None, *POSITIONS]
            or root_state not in [None, *ROOTS]
        ):
            raise DomainError("Choose a valid propagation method and stage.")
        if not 1 <= quantity <= 500:
            raise DomainError("Enter a quantity between 1 and 500.")
        with transaction(self.engine, owner) as conn:
            source = owned(conn, owner, "plants", parent) if parent else None
            container = owned(conn, owner, "pots", pot) if pot else None
            row = insert(
                conn,
                "propagation",
                owner_id=owner.id,
                name=required(name, "a propagation name"),
                species=source["species"]
                if source
                else required(species_name(scientific), "a scientific name"),
                common_name=(source["common_name"] if source else common_name) or None,
                method=method,
                position=position,
                air_layered=air_layered,
                root_state=root_state,
                started_on=on,
                quantity=quantity,
                parent_plant_id=source["id"] if source else None,
                pot_id=container["id"] if container else None,
                batch_id=batch,
                stage=stage,
                notes=str(notes or "")[:1500],
            )
            for key in dict.fromkeys(inherited):
                leaf = owned(conn, owner, "leaves", key)
                if not source or leaf["plant_id"] != source["id"]:
                    raise DomainError("Choose existing leaves from the parent plant.")
                insert(
                    conn,
                    "propagation_leaves",
                    owner_id=owner.id,
                    propagation_id=row["id"],
                    leaf_id=leaf["id"],
                )
            return row

    def split(self, owner, batch, name, on):
        with transaction(self.engine, owner) as conn:
            source = owned(conn, owner, "propagation", batch)
            one(
                conn,
                "SELECT id FROM leaflab.propagation WHERE owner_id=:o AND id=:id FOR UPDATE",
                o=owner.id,
                id=source["id"],
            )
            count = one(
                conn,
                "SELECT count(*) AS n FROM leaflab.propagation WHERE owner_id=:o AND batch_id=:id",
                o=owner.id,
                id=source["id"],
            )["n"]
            if source["quantity"] <= count or source["quantity"] == 1:
                raise DomainError(
                    "All members of this batch already have individual records."
                )
            return insert(
                conn,
                "propagation",
                owner_id=owner.id,
                name=required(name, "an individual name"),
                species=source["species"],
                common_name=source["common_name"],
                method=source["method"],
                position=source["position"],
                air_layered=source["air_layered"],
                root_state=source["root_state"],
                started_on=on,
                quantity=1,
                stage="Waiting",
                parent_plant_id=source["parent_plant_id"],
                pot_id=source["pot_id"],
                batch_id=source["id"],
            )

    def update_propagation(self, owner, key, stage, separated, rooted, first_leaf):
        if stage not in STAGES:
            raise DomainError("Choose a valid propagation stage.")
        with transaction(self.engine, owner) as conn:
            record = owned(conn, owner, "propagation", key)
            if any(
                value and value < record["started_on"]
                for value in (separated, rooted, first_leaf)
            ):
                raise DomainError(
                    "Milestone dates must be on or after the propagation start."
                )
            conn.execute(
                text("""UPDATE leaflab.propagation SET stage=:stage,
                separated_on=COALESCE(:separated,separated_on),rooted_on=COALESCE(:rooted,rooted_on),
                first_leaf_on=COALESCE(:first_leaf,first_leaf_on) WHERE owner_id=:o AND id=:id"""),
                dict(
                    stage=stage,
                    separated=separated,
                    rooted=rooted,
                    first_leaf=first_leaf,
                    o=owner.id,
                    id=record["id"],
                ),
            )

    def promote(self, owner, key, nickname, variegation, on):
        if variegation not in VARIEGATION:
            raise DomainError("Choose a variegation value.")
        with transaction(self.engine, owner) as conn:
            record = owned(conn, owner, "propagation", key)
            record = one(
                conn,
                "SELECT * FROM leaflab.propagation WHERE owner_id=:o AND id=:id FOR UPDATE",
                o=owner.id,
                id=record["id"],
            )
            if record["resulting_plant_id"]:
                return record["resulting_plant_id"]
            if record["quantity"] != 1 or record["stage"] in {
                "Failed",
                "Lost",
                "Air layer attached",
            }:
                raise DomainError(
                    "Create an individual record and separate an attached layer before starting its journal."
                )
            if record["position"] == "Rooted base" and record["parent_plant_id"]:
                raise DomainError("The rooted base keeps its original plant journal.")
            plant = insert(
                conn,
                "plants",
                owner_id=owner.id,
                species=record["species"],
                common_name=record["common_name"],
                nickname=required(nickname, "a plant label"),
                variegation=variegation,
            )
            if record["pot_id"]:
                assign_pot(conn, owner, plant["id"], str(record["pot_id"]), on)
            conn.execute(
                text(
                    "UPDATE leaflab.propagation SET resulting_plant_id=:plant WHERE owner_id=:o AND id=:id"
                ),
                dict(plant=plant["id"], o=owner.id, id=record["id"]),
            )
            return plant["id"]
