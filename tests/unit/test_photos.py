from io import BytesIO

import pytest
from PIL import Image

from leaflab.domain import DomainError
from leaflab.photos import prepare_photo


def test_photo_is_reoriented_and_stripped(tmp_path):
    path = tmp_path / "phone.jpg"
    exif = Image.Exif()
    exif[274] = 6
    exif[270] = "private description"
    Image.new("RGB", (1200, 800), "green").save(path, exif=exif)
    original, thumb = prepare_photo(path)
    with Image.open(BytesIO(original)) as photo:
        assert photo.size == (800, 1200)
        assert not photo.getexif()
    with Image.open(BytesIO(thumb)) as photo:
        assert photo.size == (400, 600)
        assert not photo.getexif()


def test_rejects_non_images_and_unsupported_formats(tmp_path):
    path = tmp_path / "fake.jpg"
    path.write_bytes(b"not an image")
    with pytest.raises(DomainError):
        prepare_photo(path)
    Image.new("RGB", (10, 10)).save(path, format="GIF")
    with pytest.raises(DomainError):
        prepare_photo(path)
