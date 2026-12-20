"""Compare brush recipes on the current painting and follow existing geometry."""

from itertools import islice

import numpy as np
from PIL import Image

from .geometry import path as parse_path


def parallel_path(mark, offset, span):
    if mark["kind"] not in ("polygon", "stroke"):
        raise ValueError("follow a stroke or polygon")
    a, b = span
    if not 0 <= a < b <= 1 or not np.isfinite(offset):
        raise ValueError("expected a finite offset and 0 <= start < end <= 1")
    pts = mark["points"][:, :2].astype(float)
    if mark["kind"] == "polygon":
        pts = np.vstack([pts, pts[0]])
    length = np.r_[0, np.linalg.norm(np.diff(pts, axis=0), axis=1).cumsum()]
    if not length[-1]:
        raise ValueError("a single point has no direction")
    length, idx = np.unique(length, return_index=True)
    pts = pts[idx]
    start, end = length[-1] * np.array([a, b])
    t = np.r_[start, length[(length > start) & (length < end)], end]

    def sample(u):
        return np.column_stack([np.interp(u, length, c) for c in pts.T])

    curve = sample(t)
    if offset:
        d = min(1, length[-1] * 0.01)
        tangent = sample(t + d) - sample(t - d)
        normal = tangent[:, ::-1] * [-1, 1]
        curve += offset * normal / np.maximum(np.linalg.norm(normal, axis=1, keepdims=True), 1e-12)
    return curve.tolist()


def brush_sheet(doc, path, color, size, brushes, box, max_side, layer, seed, book):
    doc._idle()
    if isinstance(brushes, (str, dict)) or type(max_side) is not int or not 64 <= max_side <= 768:
        raise ValueError("provide a list of brushes and max_side 64..768")
    choices = list(islice(brushes, 7))
    if not 1 <= len(choices) <= 6:
        raise ValueError("compare one to six brushes")
    path = parse_path(path) if isinstance(path, str) else list(path)
    original = doc.image(box, max_side=max_side)
    w, h = original.size
    cols = min(3, len(choices) + 1)
    stride = max(w, 112) + 4
    sheet = Image.new(
        "RGBA", (cols * stride - 4, ((len(choices) + cols) // cols) * (h + 23)), "#1e2838"
    )
    from PIL import ImageDraw

    draw = ImageDraw.Draw(sheet)

    def panel(i, label, im):
        x, y = i % cols * stride, i // cols * (h + 23)
        if not label.isascii() or draw.textlength(label) > stride - 8:
            label = f"#{i}"
        draw.text((x + 4, y + 3), label, fill="white")
        sheet.paste(im, (x, y + 20))

    panel(0, "Original", original)
    for i, entry in enumerate(choices, 1):
        draft = doc.draft()
        draft._selection = doc._selection
        opts = {"brush": entry} if isinstance(entry, str) else dict(entry)
        if "technique" in opts:
            if book is None:
                raise ValueError("supply the TechniqueBook used to find this pen")
            name = opts["technique"]
            slots = book._try_pen(draft, opts, path, color, size, layer)
            sheet.info.setdefault("controls", {})[name] = slots
        else:
            name = opts.pop("brush")
            if name == "impasto":
                method = draft.impasto
            elif name == "relief_stroke":
                method = draft.relief_stroke
            else:
                method = draft.stroke
                opts["brush"] = name
            method(path, color, size, seed=seed, layer=layer, **opts)
        panel(i, f"{i}. {name}", draft.image(box, max_side=max_side))
    return sheet
