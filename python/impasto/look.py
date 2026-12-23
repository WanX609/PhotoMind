"""Coordinate-labelled inspection sheets from one canvas snapshot."""

from typing import NamedTuple

from PIL import Image, ImageOps

from .canvas import Snapshot, _view_size
from .drawing import _box


def _ticks(start, end, length, grid, spacing):
    last_label, last_tick = -spacing, -1
    for value in range(start + (-start % grid), end, grid):
        offset = round((value - start) * length / (end - start))
        if offset > last_tick:
            last_tick = offset
            label = offset - last_label >= spacing
            yield offset, str(value) if label else None
            if label:
                last_label = offset


MODES = ("color", "gray", "values", "mirror")


class _Panel(NamedTuple):
    snapshot: Snapshot
    box: tuple[int, int, int, int]
    title: str
    locate: bool = False


def _union(rects):
    return (
        min(r[0] for r in rects),
        min(r[1] for r in rects),
        max(r[2] for r in rects),
        max(r[3] for r in rects),
    )


def _separate(rects):
    """Cut once through the largest empty horizontal or vertical band, if useful."""
    if not rects:
        return []
    best = 24
    boxes = [_union(rects)]
    for axis in (0, 1):
        ordered = sorted(rects, key=lambda r: r[axis])
        reach = ordered[0][axis + 2]
        cut = None
        for i, r in enumerate(ordered):
            gap = r[axis] - reach
            if gap > best:
                best, cut = gap, i
            reach = max(reach, r[axis + 2])
        if cut:
            boxes = [_union(ordered[:cut]), _union(ordered[cut:])]
    return boxes


def _pad(box, size):
    x, y, r, b = box
    margin = max(12, round(max(r - x, b - y) * 0.08))
    return (
        max(0, x - margin),
        max(0, y - margin),
        min(size[0], r + margin),
        min(size[1], b + margin),
    )


def _panel(snapshot, box, size, mode):
    image = snapshot._scaled(box, size, sharp=True)
    if mode == "mirror":
        return ImageOps.mirror(image)
    if mode != "color":
        gray = ImageOps.grayscale(image)
        if mode == "values":
            gray = gray.point([round(round(i * 4 / 255) * 255 / 4) for i in range(256)])
        image = Image.merge("RGBA", (gray, gray, gray, image.getchannel("A")))
    return image


def _locators(draw, boxes, at, display, size, mirrored):
    x, y = at
    w, h = display
    for index, (l, t, r, b) in enumerate(boxes):
        if mirrored:
            l, r = size[0] - r, size[0] - l
        left, top = x + int(l * w / size[0]), y + int(t * h / size[1])
        right, bottom = x + int((r - 1) * w / size[0]), y + int((b - 1) * h / size[1])
        ink = ("#6bf8ff", "#ffc861")[index]
        draw.rectangle((left - 1, top - 1, right + 1, bottom + 1), outline="#111820")
        draw.rectangle((left, top, right, bottom), outline=ink)
        u, v = min(left, x + w - 13), max(y, top - 14)
        draw.rectangle((u, v, u + 12, v + 13), fill=ink)
        draw.text((u + 3, v), chr(65 + index), fill="#111820")


def validate_view(size, grid, mode):
    if mode not in MODES:
        raise ValueError("mode must be color, gray, values or mirror")
    if type(size) is not int or not 1 <= size <= 2048:
        raise ValueError("size must be an integer in 1..2048")
    if type(grid) is not int or grid < 0:
        raise ValueError("grid must be a nonnegative integer")


def look(canvas, *boxes, size=384, grid=0, since=None, mode="color"):
    """Show a coordinate sheet. Automatic details use the changed pixels, never mark bounds."""
    return _look(canvas, boxes, size=size, grid=grid, since=since, mode=mode)[1]


def _look(
    canvas, boxes, *, size, grid=0, since=None, mode="color", within=None, skip_unchanged=False
):
    """Measure once, omitting the sheet for rejected edits and silent observations."""

    if len(boxes) > (2 if since is not None else 4):
        raise ValueError("provide up to four boxes, or two with since")
    validate_view(size, grid, mode)
    full = _box(None, canvas.size)
    details = [_box(box, canvas.size) for box in boxes]
    report = {"mode": mode}
    source, revision = canvas._baseline(since)
    previous = source.snapshot(revision=revision) if since is not None else None
    current = (
        canvas._updated_snapshot(previous)
        if previous is not None and source is canvas
        else canvas.snapshot()
    )
    panels = [_Panel(current, full, "Full")]
    if previous is not None and previous.size != current.size:
        report.update(
            since=revision, changes={"resized": [previous.size, current.size], "count": None}
        )
        # Detail coordinates refer to the new canvas, even when they fall
        # outside the old paper. Only compatible overviews may carry markers.
        panels = [
            _Panel(previous, _box(None, previous.size), "Before"),
            _Panel(current, full, "Resized", locate=True),
        ]
        panels.extend(_Panel(current, box, str(i)) for i, box in enumerate(details, 1))
    elif previous is not None:
        delta, rects = previous._compare(current, full, within, details=not details)
        report.update(since=revision, changes=delta)
        if delta.get("outside") or (skip_unchanged and delta["count"] == 0):
            report["boxes"] = details
            return report, None
        if not details:
            details = [_pad(r, canvas.size) for r in _separate(rects)]
        title = f"{delta['count']:,} px" if delta["count"] else "Unchanged"
        panels = [_Panel(current, full, title, locate=True)]
        if not boxes and details == [full]:
            details = []
            panels = [_Panel(previous, full, "Before"), _Panel(current, full, title)]
        elif len(details) == 1:
            panels += [
                _Panel(previous, details[0], "A Before"),
                _Panel(current, details[0], "A Now"),
            ]
        elif len(details) == 2:
            panels = [
                _Panel(previous, full, "Before", locate=True),
                _Panel(previous, details[0], "A Before"),
                _Panel(previous, details[1], "B Before"),
                _Panel(current, full, title, locate=True),
                _Panel(current, details[0], "A Now"),
                _Panel(current, details[1], "B Now"),
            ]
    else:
        panels += [_Panel(current, box, str(i)) for i, box in enumerate(details, 1)]
    from PIL import ImageDraw

    report["boxes"] = details
    report["panels"] = []
    sizes = [_view_size(panel.box, size) for panel in panels]
    cols = 2 if len(panels) == 4 else min(3, len(panels))
    rows = (len(panels) + cols - 1) // cols
    width = max(164, max(w for w, h in sizes)) + 56
    height = max(h for w, h in sizes) + 52
    sheet = Image.new("RGBA", (cols * width, rows * height), "#19212b")
    draw = ImageDraw.Draw(sheet)
    # Region counts belong to the write receipt. Keep the same public sheet as Canvas.look.
    if within is not None:
        changes = {k: v for k, v in report["changes"].items() if k not in ("inside", "outside")}
        sheet.info["impasto"] = {**report, "changes": changes}
    else:
        sheet.info["impasto"] = report
    for i, (panel, (w, h)) in enumerate(zip(panels, sizes, strict=True)):
        snap, box, title, locate = panel
        left, top, right, bottom = box
        x0, y0 = i % cols * width, i // cols * height
        x = x0 + 40 + (width - 56 - w) // 2
        y = y0 + 38 + (height - 52 - h) // 2
        suffix = "" if mode == "color" else " / " + mode
        bounds_label = f"({left},{top})-({right},{bottom})"
        if draw.textlength(title + suffix + "   " + bounds_label) <= width - 12:
            draw.text((x0 + 8, y0 + 4), title + suffix + "   " + bounds_label, fill="white")
        else:
            draw.text((x0 + 8, y0 + 1), title + suffix, fill="white")
            draw.text((x0 + 8, y0 + 12), bounds_label, fill="white")
        report["panels"].append({"title": title, "box": box, "frame": (x, y, x + w, y + h)})
        draw.rectangle((x - 1, y - 1, x + w, y + h), outline="#8294a7")
        sheet.paste(_panel(snap, box, (w, h), mode), (x, y))
        if locate and min(w, h) >= 16:
            _locators(draw, details, (x, y), (w, h), canvas.size, mode == "mirror")
        if grid:
            ink = "#8ee5ff"
            for dx, label in _ticks(left, right, w, grid, 36):
                u = x + (w - 1 - dx if mode == "mirror" else dx)
                draw.line((u, y - 5, u, y - 1), ink)
                draw.line((u, y + h, u, y + h + 4), ink)
                if label:
                    draw.text((u, y - 8), label, ink, anchor="mb")
            for dy, label in _ticks(top, bottom, h, grid, 15):
                v = y + dy
                draw.line((x - 5, v, x - 1, v), ink)
                draw.line((x + w, v, x + w + 4, v), ink)
                if label:
                    draw.text((x - 8, v), label, ink, anchor="rm")
    return report, sheet
