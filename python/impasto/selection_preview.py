"""In-memory contact sheets for pages of editable marks."""

from itertools import islice

import numpy as np
from PIL import Image, ImageDraw

from .document import ConflictError
from .model import overlaps
from .search import Matches

_COLORS = ("#52ebff", "#ffca51", "#fd91cb", "#97f78b", "#bcb2ff", "#ff956b")
_INK = "#19212b"


def _numbered(canvas, view, ids, rows):
    # Draw source paths, avoiding per-mark document replays and occlusion by later layers.
    w, h = view.size
    image = Image.new("RGBA", (max(112, w), max(96, h)), _INK)
    dx, dy = (image.width - w) // 2, (image.height - h) // 2
    image.paste(view.image(), (dx, dy), view.image().getchannel("A").point(lambda a: a // 2))
    slots = {
        (a, b) for a in range(14, image.width - 12, 28) for b in range(10, image.height - 8, 22)
    }
    left, top, *_ = view.box
    locations = canvas._locations(ids)
    labels = []
    draw = ImageDraw.Draw(image)
    for n, (key, row) in enumerate(zip(ids, rows, strict=True)):
        layer, block, at = locations[key]
        op = canvas._node(layer).blocks[block][at]
        if not overlaps(op.bbox, view.box):
            raise ValueError(f"row {row} outside preview box")
        color = _COLORS[n % len(_COLORS)]
        pts = (np.asarray(op.coordinates())[:, :2] - (left, top)) / view.scale
        path = [tuple(p) for p in pts.astype(int).tolist()]
        mask = Image.new("L", view.size)
        pen = ImageDraw.Draw(mask)
        if op.kind == "polygon":
            pen.polygon(path, fill=60, outline=255, width=2)
        elif len(path) == 1:
            x, y = path[0]
            pen.ellipse((x - 4, y - 4, x + 4, y + 4), fill=255)
        else:
            pen.line(path, fill=255, width=3)
        image.paste(color, (dx, dy), mask)
        # Anchor to a real point on the clipped path, even for curves or partial paths.
        ys, xs = np.nonzero(mask)
        if len(xs):
            k = len(xs) * (2, 1, 3)[n % 3] // 4
            x, y = int(xs[k]), int(ys[k])
        else:
            # A thick stroke can graze the box with its centerline outside.
            x, y = np.clip(pts.mean(axis=0), (0, 0), (w - 1, h - 1)).astype(int).tolist()
        # Prefer nearby free space. Preserve find() row numbers for non-contiguous subsets.
        x, y = x + dx, y + dy
        a, b = min(slots, key=lambda p: ((p[0] - x) ** 2 + (p[1] - y - 22) ** 2, p))
        slots.remove((a, b))
        draw.line((x, y, a, b), fill=_INK, width=3)
        draw.line((x, y, a, b), fill=color)
        labels.append((a, b, row, color))
    for a, b, row, color in labels:
        draw.rounded_rectangle((a - 13, b - 9, a + 13, b + 9), 6, color, _INK)
        draw.text((a, b), str(row), fill=_INK, anchor="mm")
    return image


def selection_sheet(canvas, q, box, indices, variants, max_side):
    if not isinstance(q, Matches):
        raise TypeError("expected a find() result")
    if q.revision != canvas.version:
        raise ConflictError("canvas changed; run find() again")
    if type(max_side) is not int or not 96 <= max_side <= 1024:
        raise ValueError("max_side must be 96..1024")
    rows = tuple(islice(range(len(q.ids)) if indices is None else indices, 17))
    if (
        not 1 <= len(rows) <= 16
        or any(type(i) is not int or not 0 <= i < len(q.ids) for i in rows)
        or len(set(rows)) != len(rows)
    ):
        raise ValueError("select 1..16 distinct find() indices")
    options = tuple(islice(variants, 5))
    if len(options) > 4 or not all(isinstance(v, dict) for v in options):
        raise ValueError("provide up to four transform dictionaries")
    ids = tuple(q.ids[i] for i in rows)
    view = canvas._view(box, size=max_side, windowed=True)
    w, h = view.size
    count = 2 + len(options)
    cols = count if count <= 3 else (count + 1) // 2
    width, height = max(w, 112), max(h, 96)
    sheet = Image.new(
        "RGBA", ((width + 4) * cols - 4, (height + 24) * (1 if count <= 3 else 2)), _INK
    )
    draw = ImageDraw.Draw(sheet)

    def panel(i, title, image):
        x, y = (i % cols) * (width + 4), (i // cols) * (height + 24)
        draw.text((x + 6, y + 5), title, fill="white")
        sheet.paste(image, (x + (width - image.width) // 2, y + 22 + (height - image.height) // 2))

    panel(0, "Original", view.image())
    panel(1, "Selection", _numbered(canvas, view, ids, rows))
    for i, kwargs in enumerate(options):
        draft = canvas.draft()
        draft.transform(ids, **kwargs)
        candidate = draft._view(box, size=max_side, windowed=True)
        panel(i + 2, f"Variant {i}", candidate.image())
    return sheet
