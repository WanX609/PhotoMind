"""Box-select editable paths, inspect them in context and try reversible changes."""

import numpy as np
from PIL import Image

from .document import ConflictError


def editable_layers(canvas, layers):
    if isinstance(layers, str):
        layers = [layers]
    wanted = None if layers is None else {canvas.layer_id(k) for k in layers}
    blocked = set()
    for layer in canvas.layers():
        key = layer["id"]
        if (
            layer["parent"] in blocked
            or layer["locked"]
            or not layer["visible"]
            or not layer["opacity"]
        ):
            blocked.add(key)
        elif (
            not layer["group"] and not layer.get("adjustment") and (wanted is None or key in wanted)
        ):
            yield layer


class Focus:
    def __init__(self, canvas, box, layers, shading):
        canvas._idle()
        self._canvas = canvas
        self._epoch = canvas._epoch
        self.version = canvas.version
        self.box = box
        x, y, r, b = box
        self.center = ((x + r) / 2, (y + b) / 2)
        self.nearby = []
        self.ids, self.groups = self.select(canvas, box, layers, shading, self.nearby)

    @staticmethod
    def select(canvas, box, layers, shading, nearby=None):
        if type(shading) is not bool:
            raise ValueError("shading must be a boolean")
        kinds = ("stroke", "polygon", "shade", "gradient") if shading else ("stroke", "polygon")
        x, y, r, b = box
        groups = []
        ids = []
        for layer in editable_layers(canvas, layers):
            key = layer["id"]
            start = len(ids)
            partial = 0
            for block in canvas._node(key).blocks:
                for page in block.pages:
                    for op in page.within(box):
                        if op.kind not in kinds:
                            continue
                        pts = np.asarray(op.coordinates())[:, :2]
                        if np.all(pts >= (x, y)) and np.all(pts < (r, b)):
                            ids.append(op.id)
                        else:
                            partial += 1
            if partial and nearby is not None:
                nearby.append({"layer": key, "name": layer["name"], "candidates": partial})
            if len(ids) > start:
                groups.append(
                    {"layer": key, "name": layer["name"], "start": start, "stop": len(ids)}
                )
        return tuple(ids), groups

    def _check(self):
        self._canvas._idle()
        if self._canvas.version != self.version or self._canvas._epoch != self._epoch:
            raise ConflictError("canvas changed; focus again")

    def trial(self, translate=(0, 0), *, scale=(1, 1), angle=0, origin=None, radius=None, ids=None):
        """Return a detached Canvas. Set radius to push locally instead of affine transform."""
        self._check()
        ids = self.ids if ids is None else ((ids,) if isinstance(ids, str) else tuple(ids))
        if not ids or not set(ids).issubset(self.ids):
            raise ValueError("choose at least one path from this focus")
        origin = self.center if origin is None else origin
        d = self._canvas.draft()
        if radius is None:
            d.transform(ids, translate=translate, scale=scale, angle=angle, origin=origin)
        else:
            if tuple(scale) != (1, 1) or angle:
                raise ValueError("push cannot be combined with scale or angle")
            d.push(ids, origin, translate, radius)
        return d

    def image(self, trial=None, *, size=256):
        """Overview, detail and detail with selected paths omitted or replaced by a trial."""
        self._check()
        if type(size) is not int or not 16 <= size <= 2048:
            raise ValueError("size must be 16..2048")
        c = self._canvas
        if trial is not None and trial.size != c.size:
            raise ValueError("different canvas sizes")
        overview = c.image(max_side=size)
        w, h = overview.size
        x, y, r, b = self.box
        from PIL import ImageDraw

        ImageDraw.Draw(overview).rectangle(
            (
                int(x * w / c.width),
                int(y * h / c.height),
                min(w - 1, int(r * w / c.width)),
                min(h - 1, int(b * h / c.height)),
            ),
            outline="#ff3860",
        )
        zoom = c._view(self.box, size=size, windowed=True).image()
        alt = (
            c._view(self.box, size=size, without=self.ids, windowed=True)
            if trial is None
            else trial._view(self.box, size=size, windowed=True)
        ).image()
        out = Image.new("RGBA", (w + 2 * zoom.width + 8, max(h, zoom.height)), "#e6e3de")
        for start, im in [(0, overview), (w + 4, zoom), (w + 8 + zoom.width, alt)]:
            out.paste(im, (start, (out.height - im.height) // 2))
        return out
