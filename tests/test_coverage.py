"""Cold layer admission must never drop a tile at a word, page or canvas edge."""

import random
import struct

import pytest
from impasto import _native
from impasto.model import Block, Layer, Op, Page
from impasto.render import Renderer


def reservation(renderer, pages, sparse):
    layer = Layer("layer", "Layer", blocks=[Block(tuple(pages))])
    work, charge = renderer._layer_cost(layer, sparse=sparse)
    return work, charge - renderer._index_bytes


@pytest.mark.parametrize("tile", [16, 128])
@pytest.mark.parametrize("page_size", [1, 23, 24, 128])
def test_union_matches_set_of_tiles_across_pages(tile, page_size):
    w, h = 179 * tile - 3, 6 * tile + 1
    renderer = Renderer(w, h, tile)
    boxes = [
        (-1, 0, 64 * tile, 3),
        (63 * tile, 0, 64 * tile + 1, tile),
        (64 * tile, 0, 128 * tile, 2),
        (7, tile, 157 * tile, tile + 1),
        (w - 1, h - 1, w + 13, h + 1),
        (-123, 0, 0, h),
        (0, h, w, h + 1),
        (w, -1, w + 2, h),
    ]
    rng = random.Random(88)
    for _ in range(250):
        x, y = rng.randrange(-tile, w), rng.randrange(-tile, h)
        boxes.append((x, y, x + rng.randrange(1, 3 * tile), y + rng.randrange(1, tile)))
    ops = [Op(str(i), "fill", box) for i, box in enumerate(boxes)]
    pages = [Page(ops[i : i + page_size]) for i in range(0, len(ops), page_size)]
    cost = sum((r - x) * (b - y) for x, y, r, b in boxes)
    cells = {
        (i, j)
        for i in range(179)
        for j in range(7)
        if any(
            max(i * tile, x) < min((i + 1) * tile, r, w)
            and max(j * tile, y) < min((j + 1) * tile, b, h)
            for x, y, r, b in boxes
        )
    }
    assert 0 < len(cells) < renderer._slots
    assert reservation(renderer, pages, True) == (cost, len(cells) * renderer._tile_bytes)
    assert reservation(renderer, pages, False) == (cost, renderer._slots * renderer._tile_bytes)


@pytest.mark.parametrize("sparse", [False, True])
def test_off_paper_and_unbounded_pages_keep_priority(sparse):
    renderer = Renderer(130, 66, 64)
    outside = Page([Op("a", "fill", (-2, 0, -1, 1)), Op("b", "fill", (130, 65, 150, 67))])
    assert reservation(renderer, [outside], sparse) == (41, 0)
    for kind, frame in (("filter", None), ("fill", (-2, 0, 51, 15))):
        first = Page([Op("f", kind, (1, 1, 2, 3), frame=frame)])
        assert reservation(renderer, [first, outside], sparse) == (
            43,
            renderer._slots * renderer._tile_bytes,
        )


def test_packed_queries_validate_inputs_even_after_full_coverage():
    edge = (-(2**31), -(2**31), 2**31 - 1, 2**31 - 1)
    packed = struct.pack("<4i", *edge)
    assert _native.layer_cost((9, 9, 16), True, [(packed * 2, False)]) == (2 * (2**32 - 1) ** 2, 1)
    with pytest.raises(ValueError, match="invalid packed rectangles"):
        _native.layer_cost((9, 9, 16), True, [(packed, True), (b"x", False)])
    with pytest.raises(ValueError, match="invalid packed rectangles"):
        _native.intersections(packed + b"x", edge)
    for size in [(1, 1, 0), (20000, 20000, 16), (0, 9, 16)]:
        with pytest.raises(ValueError):
            _native.layer_cost(size, True, [])
