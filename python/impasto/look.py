"""Coordinate-labelled inspection sheets from one canvas snapshot."""

from PIL import Image, ImageDraw

from .canvas import _view_size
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


def look(canvas, *boxes, size=384, grid=0):
    """Show the canvas and up to four details. Grid ticks use absolute canvas pixels."""
    if len(boxes) > 4:
        raise ValueError("provide at most four detail boxes")
    if type(size) is not int or not 1 <= size <= 2048:
        raise ValueError("size must be an integer in 1..2048")
    if type(grid) is not int or grid < 0:
        raise ValueError("grid must be a nonnegative integer")
    bounds = [_box(box, canvas.size) for box in (None, *boxes)]
    sizes = [_view_size(box, size) for box in bounds]
    cols = 2 if len(bounds) == 4 else min(3, len(bounds))
    rows = (len(bounds) + cols - 1) // cols
    width = max(164, max(w for w, h in sizes)) + 56
    height = max(h for w, h in sizes) + 52
    sheet = Image.new("RGBA", (cols * width, rows * height), "#19212b")
    draw = ImageDraw.Draw(sheet)
    snap = canvas.snapshot()
    for i, (box, (w, h)) in enumerate(zip(bounds, sizes)):
        left, top, right, bottom = box
        x0, y0 = i % cols * width, i // cols * height
        x = x0 + 40 + (width - 56 - w) // 2
        y = y0 + 38 + (height - 52 - h) // 2
        title = f"{i or 'Full'}   ({left}, {top}) - ({right}, {bottom})"
        draw.text((x0 + 8, y0 + 4), title, fill="white")
        draw.rectangle((x - 1, y - 1, x + w, y + h), outline="#8294a7")
        image = snap.image(box)
        if image.size != (w, h):
            mode = Image.Resampling.NEAREST if max(image.size) < size else Image.Resampling.LANCZOS
            image = image.resize((w, h), mode)
        sheet.paste(image, (x, y))
        if grid:
            ink = "#8ee5ff"
            for dx, label in _ticks(left, right, w, grid, 36):
                u = x + dx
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
    return sheet
