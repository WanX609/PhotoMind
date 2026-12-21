import numpy as np
import pytest
from impasto import Canvas
from PIL import Image, ImageOps


@pytest.mark.parametrize("parallel", [True, False])
@pytest.mark.parametrize("tile", [16, 64, 256])
def test_compare_matches_byte_reference_across_tiles(tile, parallel):
    rng = np.random.default_rng(432)
    c = Canvas(357, 222, tile_size=tile, parallel=parallel)
    d = Canvas(357, 222, tile_size=32, parallel=parallel)
    data = rng.integers(0, 256, (107, 141, 4), dtype="u1")
    c.write(data, (43, 26))
    d.write(data, (43, 26))
    assert c.snapshot().changes(d.snapshot()) == {"count": 0, "bounds": None, "max_delta": 0}
    d.write(data[::-1], (151, 62), replace=True)
    c.write(data[:48], (198, 108))
    a, b = c.snapshot(), d.snapshot()
    for threshold in (0, 1, 93, 254, 255):
        for area in ((0, 0, *c.size), (147, 64, 189, 75), (0, 0, 12, 1), (67, 7, 321, 193)):
            x, y = area[:2]
            diff = a.diff(b, area)
            ys, xs = np.nonzero((diff > threshold).any(axis=2))
            xs += x
            ys += y
            bounds = None if not len(xs) else (xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)
            result = a.changes(b, area, within=(70, 80, 201, 169), tolerance=threshold)
            assert result["count"] == len(xs)
            assert result["max_delta"] == int(diff.max())
            assert result["bounds"] == bounds
            assert result["inside"] == np.count_nonzero(
                (xs >= 70) & (xs < 201) & (ys >= 80) & (ys < 169)
            )
            assert result["inside"] + result["outside"] == result["count"]
            assert b.changes(a, area, tolerance=threshold)["bounds"] == bounds


def test_overview_reduction_and_inputs():
    c = Canvas(78, 65, tile_size=16)
    c.write(Image.new("RGBA", (24, 16), "red"), (12, 10))
    c.write(Image.new("RGBA", (24, 16), "blue"), (36, 10))
    s = c.snapshot()._surface
    assert s.overview((12, 10, 60, 26), (1, 1), False) == bytes([188, 0, 188, 255])
    assert s.overview((12, 10, 60, 42), (2, 1), True) == bytes([255, 0, 0, 128, 0, 0, 255, 128])
    data = s.overview((2, 6, 68, 51), (66, 45), True)
    assert data == c.read((2, 6, 68, 51)).tobytes()
    with pytest.raises(ValueError):
        s.overview((12, 10, 60, 26), (100, 1), True)
    with pytest.raises(ValueError):
        s.differences(s, (0, 0, 78, 66), (0, 0, 1, 1), 0, False, False)


@pytest.mark.parametrize("tile", [16, 128])
def test_display_reduction_matches_resizing_an_export_across_tiles_and_alpha(tile):
    c = Canvas(525, 347, tile_size=tile)
    art = np.random.default_rng(112).integers(0, 256, (261, 339, 4), dtype="u1")
    c.write(art, (31, 54))
    snap = c.snapshot()
    region = (6, 11, 518, 331)
    proof = Image.fromarray(snap.read(region))
    for size in [
        (1, 1),
        (4, 5),
        (128, 80),
        (157, 129),
        (471, 81),
        (512, 113),
        (8, 320),
        proof.size,
    ]:
        expected = proof.resize(size, Image.Resampling.LANCZOS)
        assert snap._scaled(region, size).tobytes() == expected.tobytes()
        # Cover both orders independently of which one this Pillow chooses.
        for parallel in (False, True):
            for order, middle in [("xy", (size[0], proof.height)), ("yx", (proof.width, size[1]))]:
                reduced = proof.convert("RGBa").resize(middle, Image.Resampling.LANCZOS)
                final = reduced.resize(size, Image.Resampling.LANCZOS).convert("RGBA")
                actual = snap._surface.overview(region, size, parallel, lanczos_order=order)
                assert actual == (proof if size == proof.size else final).tobytes()
    with pytest.raises(ValueError, match="order"):
        snap._surface.overview(region, (1, 2), True, lanczos_order="xx")


def test_large_still_previews_agree_without_round_trip_through_linear_box_grid(monkeypatch):
    from impasto import Snapshot

    c = Canvas(3072, 1536)
    stripes = np.empty((1536, 3072, 4), dtype="u1")
    stripes[:, 0::2] = [245, 228, 35, 255]
    stripes[:, 1::2] = [34, 80, 151, 255]
    c.write(stripes)
    proof = Image.fromarray(stripes).resize((384, 192), Image.Resampling.LANCZOS)

    def no_full_read(*args, **kwargs):
        raise AssertionError("a thumbnail cannot read the entire painting into Python")

    monkeypatch.setattr(Snapshot, "read", no_full_read)
    sheet = c.look(size=384)
    for preview in (
        c.image(max_side=384),
        c.view(size=384).image(),
        sheet.crop(sheet.info["impasto"]["panels"][0]["frame"]),
    ):
        assert preview.tobytes() == proof.tobytes()


def test_sparse_preview_keeps_filter_support_at_crop_and_tile_edges():
    c = Canvas(909, 641, tile_size=64)
    c.write(Image.new("RGBA", (2, 2), "#ff22229b"), (127, 383))
    c.write(Image.new("RGBA", (5, 5), "#6255ee"), (885, 508))
    snapshot = c.snapshot()
    for area in [(0, 0, 909, 641), (128, 128, 887, 553), (12, 10, 308, 386), (211, 41, 711, 620)]:
        for size in [(42, 227), (1, 1), (2, 3), (145, 107)]:
            proof = Image.fromarray(snapshot.read(area)).resize(size, Image.Resampling.LANCZOS)
            assert snapshot._scaled(area, size).tobytes() == proof.tobytes()


@pytest.mark.parametrize("tile", [16, 64, 256])
def test_overview_odd_offsets_and_dirty_regions_stay_on_the_full_sampling_grid(tile):
    c = Canvas(311, 259, tile_size=tile)
    c.write(Image.new("RGBA", (109, 101), (104, 133, 77, 146)), (29, 36))
    c.write(Image.new("RGBA", (123, 153), (34, 180, 233, 213)), (133, 82))
    s = c.snapshot()._surface
    box = (9, 5, 291, 217)
    for width, height in ((282, 212), (59, 27), (3, 1)):
        raw = s.overview(box, (width, height), False)
        assert raw == s.overview(box, (width, height), True)

        def span(i, low, high, count):
            return low + (i * (high - low) + count // 2) // count

        for i, j in ((0, 0), (width - 1, height - 1), (width // 2, height // 3)):
            left, right = (span(col, 9, 291, width) for col in (i, i + 1))
            top, bottom = (span(row, 5, 217, height) for row in (j, j + 1))
            offset = (j * width + i) * 4
            assert raw[offset : offset + 4] == s.overview((left, top, right, bottom), (1, 1), False)


def test_sparse_8k_overview_catches_one_pixel_in_each_corner(tmp_path, monkeypatch):
    from impasto import Snapshot

    c = Canvas(8192, 4800)
    v = c.version
    with c.edit("corners"):
        c.write(Image.new("RGBA", (1, 1), "orange"), (0, 0))
        c.write(Image.new("RGBA", (1, 1), "blue"), (8191, 4799))
    current = c.version
    read = Snapshot.read

    def bounded(self, box=None, **kwargs):
        assert box is not None and (box[2] - box[0]) * (box[3] - box[1]) <= 4_194_304
        return read(self, box, **kwargs)

    monkeypatch.setattr(Snapshot, "read", bounded)
    sheet = c.save(tmp_path / "corners.impasto", feedback="look", size=160)
    report = sheet.info["impasto"]
    assert report["changes"] == {"count": 2, "bounds": (0, 0, *c.size), "max_delta": 255}
    assert report["boxes"] == [(0, 0, 13, 13), (8179, 4787, 8192, 4800)]
    assert len(report["panels"]) == 6 and report["since"] == v
    before = sheet.crop(report["panels"][2]["frame"])
    after = sheet.crop(report["panels"][5]["frame"])
    assert before.getbbox() is None
    assert after.getpixel((159, 159)) == (0, 0, 255, 255)
    assert c.version == current and c.look(since=v, size=160) == sheet
    assert c.look(since=current, size=160).info["impasto"]["boxes"] == []


def test_look_modes_and_explicit_selection(tmp_path):
    c = Canvas(32, 32)
    v = c.version
    c.fill("#1244bb80")
    c.ellipse(4, 16, 3, 4, "orange")
    assert len(c.look(since=v).info["impasto"]["panels"]) == 2
    original = c.image()
    for mode in ("color", "gray", "values", "mirror"):
        s = c.look(size=32, mode=mode, grid=4)
        p = s.crop(s.info["impasto"]["panels"][0]["frame"])
        p.info.clear()
        assert p.size == c.size
        if mode == "mirror":
            assert p == ImageOps.mirror(original)
        elif mode == "color":
            assert p == original
        else:
            assert p.getchannel("A") == original.getchannel("A")
            assert p.getchannel("R") == p.getchannel("G") == p.getchannel("B")
            if mode == "values":
                assert len(p.getchannel("R").getcolors()) <= 5
    box = (4, 4, 28, 28)
    s = c.look(box, since=v, mode="mirror", size=24)
    info = s.info["impasto"]
    assert info["boxes"] == [box] and len(info["panels"]) == 3
    assert (
        s.crop(info["panels"][2]["frame"]).tobytes()
        == ImageOps.mirror(original.crop(box)).tobytes()
    )
    assert c.image() == original
    with pytest.raises(ValueError):
        c.look(mode="rotate")
    with pytest.raises(ValueError):
        c.look(box, box, box, since=v)
    with pytest.raises(KeyError):
        c.look(since="missing")
    path = tmp_path / "base.impasto"
    blank = Canvas(20, 16)
    assert blank.save(path, feedback="look") == blank.look()
    with blank.edit("enclosed"):
        blank.fill("red")
        assert blank.look(since=blank.version).info["impasto"]["changes"]["count"] == 320


def test_changes_use_visible_pixels_and_separate_rows():
    c = Canvas(300, 460)
    below = c.layer("hidden")
    c.layer("top")
    c.fill("blue")
    old = c.version
    c.fill("orange", layer=below)
    info = c.look(since=old).info["impasto"]
    assert info["changes"]["count"] == 0
    assert info["panels"][0]["title"] == "Unchanged"
    with c.edit():
        c.ellipse(170, 60, 21, 11, "red")
        c.ellipse(150, 410, 19, 8, "white")
    parts = c.look(since=old).info["impasto"]["boxes"]
    assert len(parts) == 2 and parts[0][3] < parts[1][1]
