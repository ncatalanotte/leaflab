"""Owner-scoped pots, propagation, and stable label resolution."""

import re
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text

from .db import insert, one, rows, transaction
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
POT_EVENT_KINDS = ("Watered", "Repotted", "Substrate changed", "Other")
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

NODE_VARIEGATION = ["Unknown", "None visible", "Speckled", "Sectoral", "Mixed"]


def is_monstera(species):
    return bool(re.match(r"^(monstera\b|m\.\s*\w)", species.strip(), re.IGNORECASE))


def species_name(value):
    name = " ".join(str(value or "").split())
    aliases = {
        "a. warocq": "Anthurium warocqueanum",
        "a. warocqueanum": "Anthurium warocqueanum",
        "alocasia macrorrhiza": "Alocasia macrorrhizos",
    }
    return aliases.get(name.casefold(), name)


def collection_genus(scientific, nickname=""):
    name = species_name(scientific)
    abbreviation = re.fullmatch(r"([a-z])\.\s*(\S+).*", name.casefold())
    if abbreviation:
        initial, epithet = abbreviation.groups()
        known = {
            "a": {
                "Alocasia": {
                    "longiloba",
                    "macrorrhiza",
                    "macrorrhizos",
                    "sabrina",
                    "sebrina",
                    "sulawesi",
                    "zebrina",
                },
                "Anthurium": {
                    "clarinervium",
                    "crystallinum",
                    "friedrichsthalii",
                    "pallidiflorum",
                    "veitchii",
                    "villenaorum",
                    "warocqueanum",
                },
            },
            "m": {"Monstera": {"adansonii", "deliciosa"}},
            "p": {"Philodendron": {"gloriosum", "melanochrysum", "verrucosum"}},
        }.get(initial, {})
        for genus, epithets in known.items():
            if epithet in epithets:
                return genus
        nickname_genus = (
            nickname.split(maxsplit=1)[0].title() if nickname.strip() else ""
        )
        return nickname_genus if nickname_genus in known else "Other plants"
    first, _, _ = name.partition(" ")
    return (
        first.title()
        if first.isalpha() and first.casefold() != "unknown"
        else "Other plants"
    )


def label_code(prefix, key):
    return f"{prefix}-{UUID(str(key)).hex[:12].upper()}"


def size_text(pot):
    if pot["diameter_cm"] is None:
        return "Size not recorded"
    return f"Ø {pot['diameter_cm']:g} cm" + (
        f" × {pot['depth_cm']:g} cm deep" if pot["depth_cm"] else ""
    )


def required(value, label):
    value = str(value or "").strip()
    if not value or len(value) > 180:
        raise DomainError(f"Enter {label} using 1–180 characters.")
    return value


def optional_piece_text(value, limit):
    value = str(value or "").strip()
    if len(value) > limit:
        raise DomainError(f"Keep cutting details within {limit} characters.")
    return value or None


def optional_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise DomainError("Enter a valid date.") from None


def owned(conn, owner, table, key, *, lock=False):
    try:
        key = UUID(str(key))
    except ValueError:
        raise DomainError("Choose an available record.") from None
    record = one(
        conn,
        f"SELECT * FROM leaflab.{table} WHERE owner_id=:o AND id=:id"
        + (" FOR UPDATE" if lock else ""),
        o=owner.id,
        id=key,
    )
    if not record:
        raise DomainError("Choose an available record.")
    return record


def pot_dimension(value, unit):
    if not value:
        return None
    result = (inches(value, unit) * Decimal("2.54")).quantize(Decimal(".01"))
    if not 0 < result <= 1000:
        raise DomainError("Enter a pot dimension between 0.01 and 1,000 cm.")
    return result


def new_pot(conn, owner, *, name, diameter, depth, unit, medium, on):
    return insert(
        conn,
        "pots",
        owner_id=owner.id,
        name=required(name, "a pot name"),
        diameter_cm=pot_dimension(diameter, unit),
        depth_cm=pot_dimension(depth, unit),
        medium=str(medium or "").strip()[:180] or None,
        started_on=on,
    )


def assign_pot(conn, owner, plant, selection, on, dimensions=None, *, initial=False):
    if selection == "new":
        pot = new_pot(conn, owner, on=on, **dimensions)["id"]
    elif selection:
        pot = owned(conn, owner, "pots", selection)["id"]
    else:
        pot = None
    if initial:
        if pot is None:
            raise DomainError("Choose an existing pot or create one.")
        conn.execute(
            text("""UPDATE leaflab.plants SET initial_pot_id=:pot, initial_pot_on=:on
            WHERE owner_id=:o AND id=:id"""),
            dict(pot=pot, on=on, o=owner.id, id=plant),
        )
    else:
        insert(
            conn,
            "pot_moves",
            owner_id=owner.id,
            plant_id=plant,
            pot_id=pot,
            moved_on=on,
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
                "chops",
                "propagation",
                "propagation_leaves",
            ):
                data[table] = self.service._records(
                    conn, owner, table, "ORDER BY created_at DESC"
                )
            data["occupancy"] = {
                row["id"]: row["initial_pot_id"]
                for row in rows(
                    conn,
                    "SELECT id, initial_pot_id FROM leaflab.plants WHERE owner_id=:o AND initial_pot_id IS NOT NULL",
                    o=owner.id,
                )
            }
            data["occupancy"].update(
                {
                    move["plant_id"]: move["pot_id"]
                    for move in sorted(
                        data["pot_moves"],
                        key=lambda row: (row["moved_on"], row["created_at"]),
                    )
                }
            )
            return data

    def update_pot_size(self, owner, key, diameter, depth, unit):
        width, height = pot_dimension(diameter, unit), pot_dimension(depth, unit)
        if width is None and height is None:
            raise DomainError("Enter a pot diameter or depth.")
        with transaction(self.engine, owner) as conn:
            pot = owned(conn, owner, "pots", key)
            conn.execute(
                text("""UPDATE leaflab.pots SET diameter_cm=COALESCE(:diameter,diameter_cm),
                depth_cm=COALESCE(:depth,depth_cm) WHERE owner_id=:o AND id=:id"""),
                dict(diameter=width, depth=height, o=owner.id, id=pot["id"]),
            )

    def backfill_pot(self, owner, plant, *, selection, on=None, dimensions=None):
        """Record a pot already in use without recording a movement."""
        with transaction(self.engine, owner) as conn:
            item = owned(conn, owner, "plants", plant, lock=True)
            if item["initial_pot_id"]:
                return item["initial_pot_id"]
            if one(
                conn,
                "SELECT id FROM leaflab.pot_moves WHERE owner_id=:o AND plant_id=:id LIMIT 1",
                o=owner.id,
                id=item["id"],
            ):
                raise DomainError("This plant already has recorded pot history.")
            return assign_pot(
                conn, owner, item["id"], selection, on, dimensions, initial=True
            )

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
        blade_shape=None,
    ):
        if variegation not in VARIEGATION:
            raise DomainError("Choose a variegation value.")
        with transaction(self.engine, owner) as conn:
            plant = owned(conn, owner, "plants", key)
            conn.execute(
                text("""UPDATE leaflab.plants SET
                species=:species, nickname=:nickname, common_name=:common, cultivar=:cultivar,
                variegation=:variegation, nursery_label=:nursery,
                blade_shape=COALESCE(:blade_shape,blade_shape),
                species_id=(SELECT id FROM leaflab.species WHERE lower(scientific_name)=lower(:species))
                WHERE owner_id=:o AND id=:id"""),
                dict(
                    species=required(scientific, "a scientific name"),
                    nickname=required(nickname, "a nickname")
                    if nickname.strip()
                    else "",
                    common=common_name[:180] or None,
                    cultivar=cultivar[:180] or None,
                    variegation=variegation,
                    nursery=nursery_label[:180] or None,
                    blade_shape=blade_shape,
                    o=owner.id,
                    id=plant["id"],
                ),
            )

    def move(self, owner, plant, **values):
        with transaction(self.engine, owner) as conn:
            plant = owned(conn, owner, "plants", plant, lock=True)
            return assign_pot(conn, owner, plant["id"], **values)

    def add_pot_event(self, owner, pot, on, kind, notes):
        if kind not in POT_EVENT_KINDS:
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

    def create_chop(self, owner, parent, cut_on, pieces, request_id):
        if not isinstance(pieces, (list, tuple)) or not 1 <= len(pieces) <= 30:
            raise DomainError("Record between 1 and 30 stem pieces.")
        try:
            request_id = UUID(str(request_id))
        except ValueError as exc:
            raise DomainError("Reopen the chop form and try again.") from exc
        positions = ["Rooted base", "Mid cut", "Top cut"]
        if any(
            not isinstance(piece, dict) or piece.get("position") not in positions
            for piece in pieces
        ):
            raise DomainError("Choose a valid position for each stem piece.")
        ranks = [positions.index(piece["position"]) for piece in pieces]
        if (
            ranks != sorted(ranks)
            or ranks.count(0) > 1
            or ranks.count(2) > 1
            or all(rank == 0 for rank in ranks)
        ):
            raise DomainError(
                "List pieces from base to tip, with at least one mid or top cut."
            )
        with transaction(self.engine, owner) as conn:
            source = owned(conn, owner, "plants", parent, lock=True)
            if source["archived"] or not is_monstera(source["species"]):
                raise DomainError("Choose an active Monstera to record a chop.")
            existing = one(
                conn,
                "SELECT parent_plant_id FROM leaflab.chops WHERE owner_id=:o AND id=:id",
                o=owner.id,
                id=request_id,
            )
            if existing:
                if existing["parent_plant_id"] != source["id"]:
                    raise DomainError(
                        "Reopen the chop form for this plant and try again."
                    )
                return request_id
            leaves = self.service._records(
                conn, owner, "leaves", "AND plant_id=:p", p=source["id"]
            )
            leaves_by_id = {str(leaf["id"]): leaf["id"] for leaf in leaves}
            insert(
                conn,
                "chops",
                id=request_id,
                owner_id=owner.id,
                parent_plant_id=source["id"],
                cut_on=cut_on,
                base_leaf_number=max((leaf["number"] for leaf in leaves), default=0),
            )
            allocated = set()
            for index, piece in enumerate(pieces):
                position = piece["position"]
                inherited = piece.get("leaves", [])
                if not isinstance(inherited, (list, tuple)) or any(
                    not isinstance(key, str)
                    or key not in leaves_by_id
                    or key in allocated
                    for key in inherited
                ):
                    raise DomainError(
                        "Assign each inherited leaf to one piece from this plant."
                    )
                allocated.update(inherited)
                self._save_chop_piece(
                    conn,
                    owner,
                    source,
                    request_id,
                    cut_on,
                    index,
                    position,
                    piece,
                    [leaves_by_id[key] for key in dict.fromkeys(inherited)],
                )
        return request_id

    def _save_chop_piece(
        self, conn, owner, source, chop, cut_on, index, position, piece, inherited
    ):
        root_state = piece.get("roots") or (
            "Original roots retained" if position == "Rooted base" else "Unknown"
        )
        air_layer = piece.get("airLayer", "")
        stem = piece.get("stem")
        growth = piece.get("growth")
        if (
            root_state not in ROOTS
            or air_layer not in ("", "yes", "no")
            or stem not in NODE_VARIEGATION
            or growth not in NODE_VARIEGATION
        ):
            raise DomainError("Choose valid root and variegation observations.")
        pot = owned(conn, owner, "pots", piece["pot"]) if piece.get("pot") else None
        rooted = root_state in ("Original roots retained", "New roots present")
        row = insert(
            conn,
            "propagation",
            owner_id=owner.id,
            parent_plant_id=source["id"],
            species=source["species"],
            common_name=source["common_name"],
            method="Cutting",
            name=required(
                piece.get("name")
                or (
                    f"Mid cut · piece {index + 1}"
                    if position == "Mid cut"
                    else position
                ),
                "a cutting label",
            ),
            position=position,
            quantity=1,
            pot_id=pot["id"] if pot else None,
            root_state=root_state,
            air_layered={"yes": True, "no": False}.get(air_layer),
            started_on=cut_on,
            separated_on=cut_on if position != "Rooted base" else None,
            stage="Rooted" if rooted else "Waiting",
            chop_id=chop,
            stem_order=index,
            node_position=optional_piece_text(piece.get("node"), 180),
            stem_variegation=stem,
            growth_point_variegation=growth,
            notes=optional_piece_text(piece.get("notes"), 1500),
        )
        for leaf in inherited:
            insert(
                conn,
                "propagation_leaves",
                owner_id=owner.id,
                propagation_id=row["id"],
                leaf_id=leaf,
            )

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
                nickname=required(nickname, "a nickname") if nickname.strip() else "",
                variegation=variegation,
            )
            if record["pot_id"]:
                assign_pot(
                    conn, owner, plant["id"], str(record["pot_id"]), on, initial=True
                )
            conn.execute(
                text(
                    "UPDATE leaflab.propagation SET resulting_plant_id=:plant WHERE owner_id=:o AND id=:id"
                ),
                dict(plant=plant["id"], o=owner.id, id=record["id"]),
            )
            return plant["id"]
