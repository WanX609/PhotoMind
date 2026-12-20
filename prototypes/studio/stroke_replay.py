"""Offline, reversible per-mark preview for the four bundled gallery documents."""
import base64
import hashlib
import json
import struct
import zlib
from pathlib import Path

import numpy as np
from impasto import Canvas
from impasto.render import items, pixels


def branch(doc):
    rev = doc.version
    states = []
    while rev:
        record = doc._history[rev]
        states.append(record.state)
        rev = record.parent
    return reversed(states)


def leaves(state, ids):
    for key in ids:
        node = state.nodes[key]
        if node.children is None:
            yield node
        else:
            yield from leaves(state, node.children)


def half(rgba):
    # Box filter. Align all damage rectangles to the same 2x2 grid.
    total = rgba[::2, ::2].astype(np.uint16)
    total += rgba[1::2, ::2]
    total += rgba[::2, 1::2]
    total += rgba[1::2, 1::2]
    return ((total + 2) >> 2).astype(np.uint8)


class Tape:
    def __init__(self, w, h):
        self.image = np.zeros((h // 2, w // 2, 4), np.uint8)
        self.chunks = []
        self.buffer = bytearray()
        self.count = 0

    def flush(self):
        if self.buffer:
            compressed = zlib.compress(self.buffer, 3)
            self.chunks.append([self.count, base64.b64encode(compressed).decode()])
            self.buffer.clear()

    def add(self, x, y, image, kind):
        h, w = image.shape[:2]
        old = self.image[y:y+h, x:x+w]
        delta = np.bitwise_xor(old, image)
        old[:] = image
        # Empty marks retain their index, even when clipped or fully transparent.
        if not delta.any():
            x = y = w = h = 0
        self.buffer.extend(struct.pack("<B4H", kind, x, y, w, h))
        if w:
            self.buffer.extend(delta.tobytes())
        self.count += 1
        if len(self.buffer) >= 4000000 or self.count % 512 == 0:
            self.flush()


def compile_tape(doc):
    w, h = doc.size
    assert w % 2 == h % 2 == 0
    tape = Tape(w, h)
    renderer = doc._renderer
    full = (0, 0, w, h)
    prior = {}
    previous = None
    levels = np.linspace(0, 1, 65536)
    srgb = np.rint(255 * np.where(levels <= .0031308, levels * 12.92,
                                 1.055 * levels ** (1 / 2.4) - .055)).astype(np.uint8)
    for state in branch(doc):
        layers = list(leaves(state, state.roots))
        changed = []
        for node in layers:
            ops = list(items(node.blocks))
            old = prior.get(node.id, [])
            if ops != old:
                changed.append((node, old, ops))
                prior[node.id] = ops
        # These gallery files append to one topmost layer per revision.
        # An in-place edit (e.g. koi eye correction) is one atomic step.
        if len(changed) > 1:
            raise ValueError("Multi-layer revision has no recorded cross-layer order")
        if changed:
            node, old, ops = changed[0]
            if ops[:len(old)] == old:
                assert node is layers[-1] and node.mode in ("normal", "screen")
                assert not node.clip and node.visible and node.opacity == 1
                under = state.clone()
                under.nodes[node.id].visible = False
                base = pixels(renderer.draw(under), full, True)
                raw = renderer.layer(previous.nodes[node.id]).fork() if old else None
                if raw is None:
                    blank = node.clone()
                    blank.blocks.clear()
                    raw = renderer.layer(blank).fork()
                mask = None
                if node.mask is not None:
                    mask = np.frombuffer(node.mask, np.uint8).reshape(h, w, 1) / np.float32(255)
                for mark in ops[len(old):]:
                    renderer._paint(raw, [mark])
                    kind = {"stroke": 1, "polygon": 2, "gradient": 3}[mark.kind]
                    x, y, r, b = mark.bbox
                    x, y = max(0, x & ~1), max(0, y & ~1)
                    r, b = min(w, (r+1) & ~1), min(h, (b+1) & ~1)
                    if x >= r or y >= b:
                        tape.add(0, 0, tape.image[:0, :0], kind)
                        continue
                    src = pixels(raw, (x, y, r, b), True, False)
                    dst = base[y:b, x:r]
                    a = src[:, :, 3:]
                    if mask is not None:
                        a = a * mask[y:b, x:r]
                    da = dst[:, :, 3:]
                    alpha = a + da * (1-a)
                    rgb = src[:, :, :3] * a
                    back = dst[:, :, :3] * da
                    rgb += back * (1 - (rgb if node.mode == "screen" else a))
                    rgb /= np.maximum(alpha, 1e-12)
                    data = np.empty(src.shape, np.uint8)
                    data[:, :, :3] = srgb[np.rint(rgb.clip(0, 1)*65535).astype(np.uint16)]
                    data[:, :, 3:] = np.rint(alpha*255)
                    tape.add(x//2, y//2, half(data), kind)
        previous = state
        # Reconcile metadata changes and validate each completed revision.
        target = half(pixels(renderer.draw(state), full))
        if not np.array_equal(target, tape.image):
            diff = np.abs(target.astype(np.int16)-tape.image)
            if changed and ops[:len(old)] == old and diff.max() > 2:
                raise ValueError((node.name, int(diff.max()), int((diff>2).sum())))
            if diff.max() > 2:
                tape.add(0, 0, target, 4)
    tape.flush()
    return {"width": w//2, "height": h//2, "count": tape.count, "chunks": tape.chunks}


def replay(path, cache_dir, refresh=False):
    digest = hashlib.sha256(path.read_bytes()+Path(__file__).read_bytes()).hexdigest()
    cache = cache_dir / ("marks-" + digest + ".json")
    if cache.exists() and not refresh:
        return cache.read_text(encoding="utf8")
    tape = compile_tape(Canvas.open(path))
    data = json.dumps(tape, separators=(",", ":"))
    print(path.stem, tape["count"], len(data), flush=True)
    cache_dir.mkdir(exist_ok=True, parents=True)
    cache.write_text(data, encoding="utf8")
    return data
