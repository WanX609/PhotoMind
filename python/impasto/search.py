"""Bounded metadata search. Exact per-mark replay is explicit and page-limited."""

from colorsys import rgb_to_hsv
from dataclasses import dataclass
from functools import lru_cache
from itertools import islice
from math import isfinite

from .brush import Brush
from .focus import editable_layers
from .model import color as rgba


@dataclass(frozen=True, repr=False)
class Matches:
    revision: str
    ids: tuple
    rows: tuple
    next: int | None
    checked: int
    columns: tuple

    def __repr__(self):
        return (
            f"# {' '.join(self.columns)} (checked={self.checked}, next={self.next})\n"
            + "\n".join(f"{i} {row}" for i, row in enumerate(self.rows))
        )


def _range(name, pair, maximum):
    if pair is None:
        return None
    if (
        not isinstance(pair, (list, tuple))
        or len(pair) != 2
        or not all(type(v) in (float, int) and isfinite(v) for v in pair)
        or not 0 <= pair[0] <= pair[1] <= maximum
    ):
        raise ValueError(f"{name} must be [min,max] within 0..{maximum}")
    return pair


def _changed_pages(node, previous):
    # A local edit can share thousands of immutable pages with its parent. Index
    # only the unshared old pages, including pages whose offsets changed on deletion.
    current = {page for block in node.blocks for page in block.pages}
    prior = {page for block in previous.blocks for page in block.pages} if previous else set()
    # Across reopened files shared pages have a common digest but different identities.
    added, removed = current - prior, prior - current
    if added and removed:
        shared = {p.digest for p in added if p.digest}.intersection(p.digest for p in removed)
        if shared:
            added = {p for p in added if p.digest not in shared}
            removed = {p for p in removed if p.digest not in shared}
    return added, {op.id: op for page in removed for op in page.ops}


@lru_cache(maxsize=1024)
def _hue(r, g, b):
    # Near-neutrals fluctuate wildly in angle on tiny differences between channels.
    if max(r, g, b) - min(r, g, b) < 12:
        return None
    return rgb_to_hsv(r / 255, g / 255, b / 255)[0] * 360


def find_marks(
    canvas,
    box,
    layers,
    kind,
    color,
    tolerance,
    size,
    opacity,
    shape,
    brush,
    visible,
    limit,
    offset,
    since=None,
    hue=None,
):
    if (
        type(visible) is not bool
        or type(limit) is not int
        or not 1 <= limit <= (32 if visible else 512)
        or type(offset) is not int
        or offset < 0
    ):
        raise ValueError(
            "visible must be boolean, offset nonnegative and limit 1..512 (1..32 with visible)"
        )
    gradients = ("shade", "gradient")
    if kind not in (None, "stroke", "polygon", *gradients) or shape not in (
        None,
        *gradients,
        "round",
        "flat",
        "bristle",
        "fiber",
        "tip",
        "polygon",
    ):
        raise ValueError("unknown kind or tip shape")
    angle = None
    if hue is not None:
        if color is not None:
            raise ValueError("choose either hue or color")
        angle = _hue(*rgba(hue)[:3])
        if angle is None:
            raise ValueError("hue needs a chromatic color (RGB spread >= 12)")
        tolerance = 15 if tolerance is None else tolerance
        if type(tolerance) is not int or not 0 <= tolerance <= 180:
            raise ValueError("hue tolerance must be 0..180 degrees")
    else:
        tolerance = 0 if tolerance is None else tolerance
        if type(tolerance) is not int or not 0 <= tolerance <= 255 or (tolerance and color is None):
            raise ValueError("RGB tolerance needs a color and must be 0..255")
    lighting = kind in gradients or (kind is None and shape in gradients)
    kinds = gradients if lighting else ("stroke", "polygon")
    size = _range("size", size, float("inf"))
    opacity = _range("opacity", opacity, 1)
    target = rgba(color)[:3] if color is not None else None
    preset = Brush.preset(brush) if brush is not None else None
    if visible:
        canvas._idle()

    def candidates():
        for layer in reversed(list(editable_layers(canvas, layers))):
            node = canvas._node(layer["id"])
            if since is not None:
                pages, old = _changed_pages(node, since.nodes.get(node.id))
            for block in reversed(node.blocks):
                for page in reversed(block.pages):
                    if since is not None and page not in pages:
                        continue
                    for op in reversed(list(page.within(box))):
                        if op.kind not in kinds or (kind and kind != op.kind):
                            continue
                        if since is not None and op == old.get(op.id):
                            continue
                        if lighting:
                            x, y = op.canvas_args()[0]
                            if not box[0] <= x < box[2] or not box[1] <= y < box[3]:
                                continue
                        tip = op.recipe
                        mark_shape = tip.shape if tip else op.kind
                        if shape and mark_shape != shape:
                            continue
                        if preset and (
                            not tip or tip.with_settings(opacity=preset.opacity) != preset
                        ):
                            continue
                        info = op.summary(endpoints=False)
                        diameter = info.get("size")
                        if size and (diameter is None or not size[0] <= diameter <= size[1]):
                            continue
                        if lighting:
                            r, g, b, a = op.args[2][0][1] if op.kind == "shade" else op.args[2]
                        else:
                            r, g, b, a = info["color"]
                        if (
                            target
                            and max(abs(x - y) for x, y in zip(target, (r, g, b), strict=True))
                            > tolerance
                        ):
                            continue
                        if angle is not None:
                            h = _hue(r, g, b)
                            if h is None or abs((h - angle + 180) % 360 - 180) > tolerance:
                                continue
                        alpha = a / 255 * (op.paint.opacity if tip else 1)
                        if opacity and not opacity[0] <= alpha <= opacity[1]:
                            continue
                        yield (
                            op.id,
                            (
                                layer["name"],
                                op.bbox,
                                f"#{r:02x}{g:02x}{b:02x}",
                                round(alpha, 4),
                                round(diameter, 3) if tip else None,
                                mark_shape,
                            )
                            + (op.canvas_args()[:2] if lighting else ()),
                        )

    page = list(islice(candidates(), offset, offset + limit + 1))
    end = offset + limit if len(page) > limit else None
    current = canvas.snapshot() if visible and page else None
    ids, rows = [], []
    for key, row in page[:limit]:
        if visible:
            delta = current.changes(canvas.snapshot(without=key), box)
            if not delta["count"]:
                continue
            row += (delta["count"], delta["max_delta"])
        ids.append(key)
        rows.append(row)
    columns = ("layer", "bounds", "rgb", "alpha", "size", "shape")
    if lighting:
        columns += ("start", "end")
    return Matches(
        canvas.version,
        tuple(ids),
        tuple(rows),
        end,
        min(len(page), limit),
        columns + (("pixels", "peak") if visible else ()),
    )
