"""Convert a reviewed binary leaf mask into a measured SVG outline."""

import base64
import binascii
from math import hypot

import numpy as np
from scipy import ndimage

from .domain import DomainError

MASK_LIMIT = 256
INVALID = "Review the trace and mark the blade attachment and tip before saving."


def _boundary_paths(mask):
    padded = np.pad(mask, 1)
    edges = {}
    for direction, neighbors in enumerate(
        (padded[:-2, 1:-1], padded[1:-1, 2:], padded[2:, 1:-1], padded[1:-1, :-2])
    ):
        for y, x in zip(*np.nonzero(mask & ~neighbors), strict=True):
            corners = [(x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1)]
            edges.setdefault(corners[direction], []).append(
                corners[(direction + 1) % 4]
            )
    while edges:
        origin = next(iter(edges))
        points = [origin]
        while points[-1] in edges:
            current = points[-1]
            points.append(edges[current].pop())
            if not edges[current]:
                del edges[current]
            if points[-1] == origin:
                if len(points) >= 5:
                    yield np.asarray(points[:-1], dtype=float)
                break


def _decode_layer(encoded, width, height, max_value):
    if not isinstance(encoded, str) or len(encoded) > 4 * ((width * height + 2) // 3):
        raise ValueError
    pixels = np.frombuffer(base64.b64decode(encoded, validate=True), dtype=np.uint8)
    if pixels.size != width * height or np.any(pixels > max_value):
        raise ValueError
    return pixels.reshape(height, width)


def reviewed_trace(payload, *, variegation_color=None):
    try:
        width, height = payload["width"], payload["height"]
        if any(type(n) is not int or not 1 <= n <= MASK_LIMIT for n in (width, height)):
            raise ValueError
        mask = _decode_layer(payload["mask"], width, height, 1).astype(bool)
        painted = (
            _decode_layer(payload["variegation"], width, height, 2)
            if variegation_color and "variegation" in payload
            else None
        )
        anchors = np.asarray([payload["attachment"], payload["tip"]], dtype=float)
        if anchors.shape != (2, 2) or not np.isfinite(anchors).all():
            raise ValueError
        if np.any(anchors < 0) or np.any(anchors > [width, height]):
            raise ValueError
    except (KeyError, TypeError, ValueError, OverflowError, binascii.Error) as exc:
        raise DomainError(INVALID) from exc
    origin, tip = anchors
    direction = tip - origin
    length = hypot(*direction)
    if length < max(width, height) * 0.12:
        raise DomainError(INVALID)
    components, count = ndimage.label(mask)
    sizes = np.bincount(components.ravel(), minlength=count + 1)
    sizes[0] = 0
    if not sizes.max() or sizes.max() < 64:
        raise DomainError("The reviewed trace needs to contain a leaf.")
    blade = components == sizes.argmax()
    for x, y in anchors:
        radius = max(4, round(max(width, height) * 0.06))
        if not blade[
            max(0, int(y) - radius) : int(y) + radius + 1,
            max(0, int(x) - radius) : int(x) + radius + 1,
        ].any():
            raise DomainError(INVALID)
    along = direction / length
    across = np.array([along[1], -along[0]])
    loops = []
    for points in _boundary_paths(blade):
        # Keep turns in the pixel boundary and preserve enclosed openings.
        points = points[
            np.any(
                (points - np.roll(points, 1, axis=0))
                != (np.roll(points, -1, axis=0) - points),
                axis=1,
            )
        ]
        area = (
            abs(
                np.sum(
                    points[:, 0] * np.roll(points[:, 1], -1)
                    - points[:, 1] * np.roll(points[:, 0], -1)
                )
            )
            / 2
        )
        if area >= 6:
            rel = points - origin
            loops.append(np.column_stack((rel @ across, (rel @ along) / length)))
    if not loops or sum(map(len, loops)) > 10000:
        raise DomainError("Simplify the mask or try a clearer leaf photo.")
    bounds = np.concatenate(loops)
    left, right = bounds[:, 0].min(), bounds[:, 0].max()
    top, bottom = bounds[:, 1].min(), bounds[:, 1].max()
    breadth = right - left
    if breadth < 4 or top < -0.75 or bottom > 1.25:
        raise DomainError(INVALID)

    def svg_path(outlines):
        return " ".join(
            "M "
            + " L ".join(f"{(x - left) / breadth:.4f} {y:.4f}" for x, y in loop)
            + " Z"
            for loop in outlines
        )

    result = {
        "path": svg_path(loops),
        "width_ratio": float(breadth / length),
        "attachment_x": float(-left / breadth),
        "tip_x": float(-left / breadth),
        "lobe_height": float(max(0, -top)),
        "tip_overhang": float(max(0, bottom - 1)),
    }
    if painted is not None:
        layers = {}
        for value, style in ((1, "solid"), (2, "speckled")):
            paths = []
            for points in _boundary_paths(blade & (painted == value)):
                rel = points - origin
                paths.append(np.column_stack((rel @ across, (rel @ along) / length)))
            if sum(map(len, paths)) > 15000:
                raise DomainError("Simplify the variegation painting before saving.")
            if paths:
                layers[style] = svg_path(paths)
        if layers:
            result["variegation"] = {"color": variegation_color, **layers}
    return result
