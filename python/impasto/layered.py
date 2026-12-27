"""One interchange boundary for files from other editors.

Never trust a foreign layer number as evidence that the paint is unchanged.
Readers build a detached tree. Only a fully decoded, checked tree can be
published as a new document or as one undoable change to an existing version.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from zlib import crc32

import numpy as np

from .model import Block, Layer, Op, Page, State, uid

MAX_LAYERS = 8000
MAX_DEPTH = 64
MAX_PIXELS = 64_000_000
MAX_BYTES = 512 * 1024**2
MAX_FILE = 2**31 - 1
MAX_METADATA = 8 * 1024**2
OUTCOMES = ("preserved", "patched", "replaced", "added", "removed", "metadata")


def summary(report):
    """Bound agent receipts even when thousands of layers match."""
    result = {k: v for k, v in report.items() if k not in OUTCOMES}
    result["counts"] = {k: len(report[k]) for k in OUTCOMES}
    for key in OUTCOMES[1:]:
        if report[key]:
            result[key] = [name[:100] for name in report[key][:8]]
    return result


def external_id(key):
    # Stable across reorder/rename. No path, document ID or history in the file.
    return (crc32(key.encode()) & 0x3FFFFFFF) + 1


def raster(data, x, y, w, h, *, replace=False):
    return Op(uid(), "raster", (x, y, x + w, y + h), ((x, y), (w, h), replace), data)


def check_bounds(x, y, w, h, limit=MAX_PIXELS):
    if (
        not 1 <= w <= 32768
        or not 1 <= h <= 32768
        or w * h > limit
        or max(abs(x), abs(y), abs(x + w), abs(y + h)) >= 10_000_000
    ):
        raise ValueError("Unsupported layer or canvas dimensions")


class Sheet:
    def __init__(self, fmt, width, height, ppi, profile, depth, limit):
        check_bounds(0, 0, width, height, limit)
        self.state = State([], {}, "", size=(width, height), ppi=ppi)
        self.state.composite_space = "linear" if profile.linear else "srgb"
        self.state.channel_depth = depth
        self.format = fmt
        self.depth = depth
        self.profile = profile
        self.keys = {}
        self.remaining = MAX_BYTES
        self.warnings = []
        if profile.transform:
            self.warn(
                "Converted embedded ICC colours to sRGB with LittleCMS"
                + (" at 8 bits per RGB channel" if depth == 16 else "")
            )

    def warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)

    def reserve(self, count):
        if count < 0 or count > self.remaining:
            raise ValueError("Layer data exceeds the 512 MiB import budget")
        self.remaining -= count

    def add(self, target, name, *, number=None, **properties):
        if len(self.state.nodes) >= MAX_LAYERS:
            raise ValueError("Too many layers")
        if "\0" in name or len(name) > 4096:
            raise ValueError("Invalid layer name")
        node = Layer(uid(), name, **properties)
        self.state.nodes[node.id] = node
        target.append(node.id)
        if number:
            self.keys[node.id] = number
        return node

    def finish(self):
        state = self.state
        leaves = [state.nodes[n["id"]] for n in state.layer_rows(brief=True) if not n.get("group")]
        if not leaves:
            raise ValueError("The file has no editable pixel layers")
        if state.active not in state.nodes or state.nodes[state.active].children is not None:
            state.active = next(
                (n.id for n in reversed(leaves) if n.visible and not n.locked), leaves[-1].id
            )
        return self

    def report(self):
        return {
            "format": self.format,
            "size": self.state.size,
            "ppi": self.state.ppi,
            "depth": self.depth,
            "profile": self.profile.name,
            "composite_space": self.state.composite_space,
            "layers": len(self.state.nodes),
            "warnings": self.warnings.copy(),
        }

    def document(self, cls, *, parallel=True, cache_mb=512):
        doc = cls(*self.state.size, ppi=self.state.ppi, parallel=parallel, cache_mb=cache_mb)
        with doc.edit("Import " + self.format):
            doc._state = self.state
        doc.import_report = self.report()
        return doc


def read(path, *, limit=MAX_PIXELS):
    path = Path(path)
    with path.open("rb") as stream:
        size = stream.seek(0, 2)
        if size > MAX_FILE:
            raise ValueError("PSD and OpenRaster import is limited to 2 GiB")
        stream.seek(0)
        if path.suffix.lower() == ".psd":
            from .psd_reader import read_psd

            return read_psd(stream, size, limit).finish()
        if path.suffix.lower() == ".ora":
            from .ora import read_ora

            return read_ora(stream, limit).finish()
    raise ValueError("Expected a .psd or .ora file")


def _compare(doc, old, incoming, sheet, raw=None):
    """Measure the true changed region in exported pixel coordinates.

    Use the union of both bounds to catch erased edges. Read strips to
    keep temporary float memory bounded.
    """
    from .render import pixels

    w, h = doc.size
    op = incoming.blocks[0].pages[0].ops[0] if incoming.blocks else None
    if not old.blocks:
        if op is None:
            return True, None
        # A blank layer in an OpenRaster file still needs a PNG.
        if sheet.format == "ORA" and op.data == bytes(4):
            return True, None
        return False, None
    baked = sheet.format == "ORA" and old.mask is not None
    if op and not baked and len(old.blocks) == 1 and old.count == 1:
        prior = old.blocks[0].pages[0].ops[0]
        if prior == replace(op, id=prior.id):
            return True, None
    high = sheet.depth == 16 or sheet.profile.linear
    dtype = "<u2" if high else "u1"
    values = None
    if op:
        (x, y), (width, height), _ = op.args
        if x < 0 or y < 0 or x + width > w or y + height > h:
            return False, None  # Retain out-of-canvas pixels in the new raster.
        values = np.frombuffer(op.data, dtype=dtype).reshape(height, width, 4)
    if raw is None:
        raw = doc._renderer.layer(old)
    if baked:
        raw = raw.fork()
        raw.mask(old.mask, 1)
    l, t, r, bottom_row = raw.tile_bounds() or (w, h, 0, 0)
    if values is not None:
        l, t = min(l, x), min(t, y)
        r, bottom_row = max(r, x + width), max(bottom_row, y + height)
    left, top, right, bottom = w, h, 0, 0
    difference = None
    rows = max(1, 262144 // max(1, r - l))
    for row in range(t, bottom_row, rows):
        end = min(row + rows, bottom_row)
        expected = pixels(raw, (l, row, r, end), linear=high, parallel=doc._renderer.parallel)
        if high:
            expected = np.rint(np.clip(expected, 0, 1) * 65535).astype("<u2")
        actual = np.zeros_like(expected)
        if values is not None:
            a, b = max(row, y), min(end, y + height)
            if b > a:
                actual[a - row : b - row, x - l : x - l + width] = values[a - y : b - y]
        if high:
            # Photoshop stores 16-bit colour with one rounding step at the
            # 15-bit boundary. Never apply this tolerance to 8-bit colours.
            delta = np.abs(expected.astype("i4") - actual)
            changed = np.any(delta > 1, axis=-1)
        else:
            changed = np.any(expected != actual, axis=-1)
        changed &= (expected[..., 3] != 0) | (actual[..., 3] != 0)
        if not changed.any():
            continue
        if baked:
            return False, None
        if difference is None:
            difference = np.zeros((h, w), dtype="u1")
        difference[row:end, l:r] = changed
        xs = np.flatnonzero(changed.any(axis=0))
        ys = np.flatnonzero(changed.any(axis=1))
        left, right = min(left, l + int(xs[0])), max(right, l + int(xs[-1]) + 1)
        top, bottom = min(top, row + int(ys[0])), max(bottom, row + int(ys[-1]) + 1)
    if difference is None:
        return True, None
    # Existing native marks must still be editable *between* two returned
    # dabs. Store a tight selection on the patch, including erased pixels.
    selection = difference[top:bottom, left:right]
    changes = int(selection.sum())
    if changes * 2 > w * h or values is None:
        return False, None
    extra = selection.size * (np.dtype(dtype).itemsize * 4 + 1) - len(op.data)
    if extra > sheet.remaining:
        return False, None
    sheet.reserve(max(extra, 0))
    patch = np.zeros((bottom - top, right - left, 4), dtype=dtype)
    a, b, c, d = max(left, x), max(top, y), min(right, x + width), min(bottom, y + height)
    if c > a and d > b:
        patch[b - top : d - top, a - left : c - left] = values[b - y : d - y, a - x : c - x]
    if changes == selection.size:
        return False, raster(patch.tobytes(), left, top, right - left, bottom - top, replace=True)
    patch[selection == 0] = 0
    width, height = right - left, bottom - top
    op = raster(patch.tobytes(), 0, 0, width, height, replace=True)
    return False, replace(
        op,
        bbox=(left, top, right, bottom),
        frame=(left, top, width, height),
        selection=(selection * 255).tobytes(),
    )


def _matches(before, sheet):
    """IDs are hints for renamed layers. A name alone must be unique on both sides."""
    nodes = before.nodes
    numbers = {key: external_id(key) for key in nodes}
    ids = {n: k for k, n in numbers.items() if n}
    by_name = {(v.name, v.children is None): k for k, v in nodes.items()}
    matches = {}
    used = set()
    native_counts = Counter(numbers.values())
    foreign_counts = Counter(sheet.keys.values())
    for key, n in sheet.keys.items():
        if native_counts[n] == foreign_counts[n] == 1:
            prior = ids[n]
            if (nodes[prior].children is None) == (sheet.state.nodes[key].children is None):
                matches[key] = prior
                used.add(prior)
    original_names = Counter((v.name, v.children is None) for v in nodes.values())
    incoming_names = Counter((v.name, v.children is None) for v in sheet.state.nodes.values())
    for key, node in sheet.state.nodes.items():
        name = (node.name, node.children is None)
        if (
            key not in matches
            and original_names[name] == incoming_names[name] == 1
            and by_name[name] not in used
        ):
            matches[key] = by_name[name]
            used.add(by_name[name])
    return matches


@dataclass(frozen=True)
class LayerRevision:
    """The exact reviewed pixels. No second read or recomposition on accept."""

    state: State
    report: dict

    def apply(self, doc):
        from .document import ConflictError

        doc._idle()
        base = self.report["previous"]
        if doc.version != base:
            raise ConflictError("stale base revision")
        if self.report["changed"]:
            with doc.edit("Receive " + self.report["format"], base=base):
                doc._state = self.state
        return dict(self.report, revision=doc.version, preview=False)


def prepare(
    doc, path, *, base=None, blend="project", limit=MAX_PIXELS, progress=None, compose=False
):
    """Reconcile a returned stack without touching the current version."""
    from .document import ConflictError

    doc._idle()
    version = doc.version
    if base is not None and base != version:
        raise ConflictError("stale base revision")
    if blend not in ("project", "file"):
        raise ValueError("blend must be 'project' or 'file'")
    before = doc._state
    sheet = read(path, limit=limit)
    state = sheet.state
    state.attachments = before.attachments
    if state.size != before.size:
        raise ValueError("Canvas size changed. Open this file as a new project instead.")
    report = sheet.report()
    report["file_composite_space"] = state.composite_space
    if state.composite_space != before.composite_space and blend == "project":
        report["warnings"].append(
            "Preserved the project's blend space. Choose file blending to match the external editor."
        )
    if blend == "project":
        state.composite_space = before.composite_space
        state.channel_depth = before.channel_depth
    if not getattr(sheet, "has_resolution", True):
        state.ppi = before.ppi
    matches = _matches(before, sheet)
    outcome = {name: [] for name in OUTCOMES}

    def canonical(key):
        return matches.get(key, key)

    # Reconcile the tree first. A returned stack may be reordered or contain
    # new groups. Rendering a source in the old order would pair the wrong tiles.
    result = {}
    matched = {}
    inputs = {}
    for key, node in state.nodes.items():
        if node.children is not None:
            node.children = list(map(canonical, node.children))
        node.id = canonical(key)
        result[node.id] = node
        if key not in matches:
            outcome["added"].append(node.name)
            continue
        old = before.nodes[node.id]
        matched[node.id] = old
        # A Photoshop Save As sets the alpha bit on a fully locked layer,
        # even if the author never enabled a separate transparency lock.
        if sheet.format == "ORA" or (old.locked and node.locked):
            node.alpha_lock = old.alpha_lock
        if abs(node.opacity - old.opacity) <= 0.5 / 255 and sheet.format == "PSD":
            node.opacity = old.opacity
        if node.children is None and not old.adjustment:
            inputs[node.id] = old
        elif old.adjustment:
            outcome["replaced"].append(node.name)
    state.nodes = result
    state.roots = list(map(canonical, state.roots))
    state.active = canonical(state.active)
    if before.active in result and result[before.active].children is None:
        state.active = before.active

    compared = {}

    def compare(source, raw=None):
        node = result[source.id]
        old = inputs.get(source.id)
        if old is None:
            return node
        same, patch = _compare(doc, old, node, sheet, raw)
        if same:
            node.blocks = old.blocks.copy()
            if sheet.format == "ORA":
                node.mask = old.mask
            compared[node.id] = "preserved"
        elif patch:
            node.blocks = [*old.blocks, Block((Page([patch]),))]
            compared[node.id] = "patched"
        else:
            compared[node.id] = "replaced"
        if progress:
            progress(len(compared), len(inputs) + len(matched))
        return node

    if compose:
        # Feed each verified source directly to the normal compositor, before
        # it can fall out of the tile budget. Blank originals need no rendering.
        sources = []
        for row in state.layer_rows(brief=True):
            key = row["id"]
            old = inputs.get(key)
            sources.append(old if old and old.blocks else result[key])
        doc._renderer.warm_layers(sources, resolve=compare, compose=state, resume=True)
    else:
        doc._renderer.warm_layers(inputs.values(), visit=compare, resume=True)

    for key, old in inputs.items():
        if key not in compared:
            compare(old)
    for index, (key, old) in enumerate(matched.items()):
        node = result[key]
        if key in compared:
            outcome[compared[key]].append(node.name)
        if progress:
            progress(len(inputs) + index, len(inputs) + len(matched))
        if any(
            getattr(node, k) != getattr(old, k)
            for k in (
                "name",
                "mode",
                "opacity",
                "mask",
                "clip",
                "visible",
                "locked",
                "alpha_lock",
                "children",
            )
        ):
            outcome["metadata"].append(node.name)
    outcome["removed"] = [n.name for k, n in before.nodes.items() if k not in result]
    if before.tags:
        wanted = {ref for ids in before.tags.values() for ref in ids}
        found = {
            op.id
            for node in result.values()
            for block in node.blocks
            for op in block
            if op.id in wanted
        }
        for tag, refs in before.tags.items():
            surviving = tuple(ref for ref in refs if ref in found)
            if surviving:
                state.tags[tag] = surviving
        if state.tags != before.tags:
            report["warnings"].append("Some tagged marks remain only in the previous revision")
    if not matches:
        report["warnings"].append(
            "No matching layer IDs or unique names. This replaces the current stack."
        )
    changed = state != before
    report.update(
        **outcome,
        changed=changed,
        previous=version,
        revision=version,
        preview=True,
        composite_space=state.composite_space,
    )
    return LayerRevision(state, report)
