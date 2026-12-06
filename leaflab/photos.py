from io import BytesIO
from pathlib import Path
from uuid import uuid4

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from .db import insert, one, rows, transaction
from .domain import DomainError

BUCKET = "leaflab-photos"
MAX_UPLOAD = 8 * 1024 * 1024
register_heif_opener()


def prepare_photo(path):
    path = Path(path)
    if path.stat().st_size > MAX_UPLOAD:
        raise DomainError("Select a photo under 8 MB.")
    try:
        with Image.open(path) as source:
            if source.format not in {"JPEG", "PNG", "WEBP", "HEIF"}:
                raise DomainError("Choose a JPEG, PNG, WebP or HEIC photo.")
            if source.width * source.height > 50_000_000:
                raise DomainError(
                    "This photo has too many pixels. Choose a smaller copy."
                )
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.info.clear()
    except (OSError, UnidentifiedImageError, Image.DecompressionBombError):
        raise DomainError("This photo could not be read.") from None

    def encode(limit):
        image.thumbnail((limit, limit))
        output = BytesIO()
        image.save(output, format="JPEG", quality=85, optimize=True)
        return output.getvalue()

    return encode(2048), encode(600)


class Photos:
    def __init__(self, engine, auth_url, auth_key):
        self.engine = engine
        self.endpoint = f"{auth_url}/storage/v1/object"
        self.auth_key = auth_key

    def latest(self, owner):
        with transaction(self.engine, owner) as conn:
            result = rows(
                conn,
                """SELECT DISTINCT ON (plant_id) id, plant_id, caption
                FROM leaflab.photos WHERE owner_id=:owner AND propagation_id IS NULL
                ORDER BY plant_id, created_at DESC, id DESC""",
                owner=owner.id,
            )
            return {row["plant_id"]: row for row in result}

    def gallery(self, owner, plant):
        with transaction(self.engine, owner) as conn:
            return rows(
                conn,
                """SELECT p.id, p.caption, p.created_at, p.captured_at, p.leaf_id, p.measurement_id,
                       m.length_in, m.width_in, m.observed_at, l.emergence, l.number
                FROM leaflab.photos p
                LEFT JOIN leaflab.leaves l ON l.owner_id=p.owner_id AND l.id=p.leaf_id
                LEFT JOIN leaflab.measurements m ON m.owner_id=p.owner_id AND m.id=p.measurement_id
                WHERE p.owner_id=:owner AND p.plant_id=:plant AND p.propagation_id IS NULL
                ORDER BY p.created_at DESC, p.id DESC""",
                owner=owner.id,
                plant=plant,
            )

    def node_photos(self, owner, piece):
        with transaction(self.engine, owner) as conn:
            return rows(
                conn,
                """SELECT id, caption FROM leaflab.photos
                WHERE owner_id=:owner AND propagation_id=:piece
                ORDER BY created_at DESC, id DESC""",
                owner=owner.id,
                piece=piece,
            )

    def _request(self, client, token, method, path, **kwargs):
        headers = {"apikey": self.auth_key, "Authorization": f"Bearer {token}"}
        headers.update(kwargs.pop("headers", {}))
        try:
            result = client.request(
                method, f"{self.endpoint}/{path}", headers=headers, **kwargs
            )
            result.raise_for_status()
            return result
        except httpx.HTTPError:
            raise DomainError("Photo storage is unavailable. Try again.") from None

    def add(
        self,
        owner,
        token,
        plant,
        path,
        caption="",
        leaf=None,
        measurement=None,
        captured_at=None,
        propagation=None,
    ):
        caption = caption.strip()
        if len(caption) > 300:
            raise DomainError("Keep the caption under 300 characters.")
        images = prepare_photo(path)
        photo = uuid4()
        with httpx.Client(timeout=20) as client:
            keys = [
                f"{owner.id}/{photo}/{variant}.jpg" for variant in ("image", "thumb")
            ]
            try:
                with transaction(self.engine, owner) as conn:
                    insert(
                        conn,
                        "photos",
                        id=photo,
                        owner_id=owner.id,
                        plant_id=plant,
                        leaf_id=leaf,
                        measurement_id=measurement,
                        caption=caption,
                        captured_at=captured_at,
                        propagation_id=propagation,
                    )
                    for key, content in zip(keys, images):
                        self._request(
                            client,
                            token,
                            "POST",
                            f"{BUCKET}/{key}",
                            content=content,
                            headers={
                                "Content-Type": "image/jpeg",
                                "Cache-Control": "no-store",
                            },
                        )
            except Exception:
                try:
                    with transaction(self.engine, owner) as conn:
                        committed = one(
                            conn,
                            "SELECT id FROM leaflab.photos WHERE id=:id AND owner_id=:owner",
                            id=photo,
                            owner=owner.id,
                        )
                    if not committed:
                        self._request(
                            client, token, "DELETE", BUCKET, json={"prefixes": keys}
                        )
                except Exception:
                    pass
                raise

        return photo

    def get(self, owner, token, photo, thumbnail):
        with transaction(self.engine, owner) as conn:
            result = one(
                conn,
                "SELECT id FROM leaflab.photos WHERE id=:id AND owner_id=:owner",
                id=photo,
                owner=owner.id,
            )
        if not result:
            return None
        variant = "thumb" if thumbnail else "image"
        with httpx.Client(timeout=12) as client:
            return self._request(
                client,
                token,
                "GET",
                f"authenticated/{BUCKET}/{owner.id}/{photo}/{variant}.jpg",
            ).content
