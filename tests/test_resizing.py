"""Native extents affect pixels, history, replay, interchange and Agent proposals."""

import io
import struct

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.bridge import Workspace, reference
from impasto.storage import read_continuation, working_copy
from PIL import Image
from psd_tools import PSDImage
from psd_tools.constants import Resource

from desktop.playback import Timeline


@pytest.mark.parametrize(
    "name,dx,dy",
    [
        ("top-left", 0, 0),
        ("top", 13, 0),
        ("top-right", 26, 0),
        ("left", 0, 8),
        ("center", 13, 8),
        ("right", 26, 8),
        ("bottom-left", 0, 16),
        ("bottom", 13, 16),
        ("bottom-right", 26, 16),
    ],
)
def test_paper_and_saved_selection_move_without_reseeding(tmp_path, name, dx, dy):
    c = Canvas(84, 96, tile_size=16)
    with c.edit():
        c.fill("#A48249")
        c.shade((0, 1), (80, 10), [(0, "#29748a"), (1, "#251423")], grain=0.42)
        c.layer("Edge")
        with c.selection((13, 20, 76, 82)):
            mark = c.stroke(
                [(7.33, 35.9), (47.331, 66.087), (79.9, 32.7)],
                "#DA415F",
                31,
                brush="loaded_oil",
                seed=14,
            )
        c.stroke([(-5, 90), (91, 90)], "#23CFC8", 18, brush="wash", seed=54)
        c.tag("detail", [mark])
    c.configure(locked=True)
    expected = c.read()
    points = c.inspect(mark)["points"]
    path = tmp_path / "canvas.impasto"
    c.save(path)
    start = c.version
    c.resize(110, 112, mode="canvas", anchor=name)
    assert c.size == (110, 112)
    result = np.zeros((112, 110, 4), dtype="u1")
    result[dy : dy + 96, dx : dx + 84] = expected
    np.testing.assert_array_equal(c.read(), result)
    assert list(c.tags()["detail"]) == [mark]
    np.testing.assert_allclose(
        c.inspect(mark)["points"][:, :2], points[:, :2] + [dx, dy], atol=0.0001
    )
    c.save(path)
    other = Canvas.open(path)
    np.testing.assert_array_equal(other.read(), result)
    assert other.image(revision=start).size == (84, 96)
    assert other.undo() == start and other.size == (84, 96)
    np.testing.assert_array_equal(other.read(), expected)
    other.save(path)
    reopened = Canvas.open(path)
    assert reopened.redo() == c.version and reopened.size == c.size
    reopened.restore(start)
    assert reopened.size == c._size_at(start)
    np.testing.assert_array_equal(reopened.read(), expected)


def test_old_wet_dabs_do_not_pick_up_from_new_border(tmp_path):
    c = Canvas(73, 65)
    with c.edit():
        c.fill("#7fbeea")
        key = c.stroke(
            [(-11.6, 8.2), (-2.3, 9.4), (26, 27), (-3, 4)], "#e55a23", 22, brush="wet_oil", seed=18
        )
        c.stroke([(78, 42), (73.4, 50), (50, 34), (92, 10)], "#276B49", 24, brush="palette_knife")
    original = c.read()
    start = c.version
    c.resize(107, 99, mode="canvas", anchor="top-left")
    c.resize(137, 105, mode="canvas", anchor="bottom-right")
    expanded = np.zeros((105, 137, 4), dtype="u1")
    expanded[6:71, 30:103] = original
    np.testing.assert_array_equal(c.read(), expanded)
    with pytest.raises(ValueError, match="full revision"):
        c.restore_marks([key], start)
    c.resize(90, 70, mode="canvas", anchor="top-left")
    target = tmp_path / "edges.impasto"
    c.save(target)
    np.testing.assert_array_equal(Canvas.open(target).read(), expanded[:70, :90])


def test_undoable_image_scaling_preserves_identity_masks_groups_and_raster(tmp_path):
    c = Canvas(80, 60)
    c.fill("white")
    g = c.group("paint")
    mask = np.zeros((60, 80), dtype="u1")
    mask[:, :40] = 255
    layer = c.layer("blue", parent=g, mask=mask)
    c.write(np.full((15, 10, 4), [9, 27, 144, 255], "u1"), (5, 8))
    with c.batch("details") as batch:
        path = c.stroke([(4, 45), (35, 46)], "blue", 6)
    initial = c.version
    before = c.read()
    with c.edit("test rollback"):
        c.resize(160, ppi=300)
    assert c.size == (160, 120) and c.ppi == 300
    assert c.inspect(path)["size"] == 12
    assert c.batches(layer)[0]["id"] == batch.id and c.batches(layer)[0]["modified"]
    assert c.sample(15, 23) == (9, 27, 144, 255)
    assert c.sample(5, 8) == (255, 255, 255, 255)
    assert c.layers()[2]["parent"] == g and c.layers()[2]["mask"]
    assert c.view(revision=initial).size == (80, 60)
    assert c.sample(8, 12, revision=initial) == (9, 27, 144, 255)
    c.update(path, color="red")
    assert c.sample(30, 91) == (255, 0, 0, 255)
    c.save(tmp_path / "scaled.impasto")
    previous = c.read()
    tape = Timeline(Canvas.open(tmp_path / "scaled.impasto"))
    assert tape.frame(0)[1].size == (80, 60)
    for index in (tape.count, tape.count - 2, tape.count):
        frame = tape.frame(index)[1]
        pixels = before if index == tape.count - 2 else previous
        np.testing.assert_array_equal(frame, pixels)
        assert frame.info["extent"] == frame.size
    c.export(tmp_path / "original.psd", revision=initial)
    assert PSDImage.open(tmp_path / "original.psd").size == (80, 60)
    c.undo()
    c.undo()
    assert c.version == initial and c.ppi == 72
    np.testing.assert_array_equal(c.read(), before)


def test_ppi_only_is_non_visual_and_survives_delivery(tmp_path):
    c = Canvas(51, 35)
    c.fill("#E77A1A")
    ref = c.read()
    old = c.version
    c.resize(ppi=300)
    assert c.size == (51, 35) and c.version != old
    np.testing.assert_array_equal(c.read(), ref)
    c.deliver(tmp_path / "sheet")
    stem = tmp_path / "sheet" / "sheet"
    check = Canvas.open(stem.with_suffix(".photomind"))
    assert check.ppi == 300 and check.undo() == old and check.ppi == 72
    for ext in (".png", ".tiff", ".jpg"):
        path = stem.with_suffix(ext)
        if ext != ".png":
            c.export(path)
        with Image.open(path) as image:
            assert image.info["dpi"] == pytest.approx((300, 300), abs=0.01)
    psd = PSDImage.open(stem.with_suffix(".psd"))
    resolution = psd.image_resources.get_data(Resource.RESOLUTION_INFO)
    assert struct.unpack_from(">I", resolution.tobytes())[0] == 300 << 16


def test_resize_does_not_mutate_original_on_rejection_or_failed_edit(tmp_path):
    c = Canvas(64, 48)
    c.stroke([(34, 32)], "navy", 12)
    base = c.version
    expected = c.read()
    for kw in (
        {"width": 0},
        {"height": 0.5},
        {"anchor": "diagonal"},
        {"ppi": 0},
        {"ppi": True},
        {"mode": "other"},
    ):
        with pytest.raises(ValueError):
            c.resize(**kw)
    with pytest.raises(RuntimeError), c.batch("locked"):
        c.resize(60)
    with pytest.raises(ValueError), c.selection((0, 0, 18, 22)):
        c.resize(60)
    with pytest.raises(RuntimeError), c.edit("rollback"):
        c.resize(32)
        c.fill("crimson")
        raise RuntimeError
    assert c.version == base and c.size == (64, 48)
    np.testing.assert_array_equal(c.read(), expected)
    draft = c.draft()
    draft.resize(84, 63, ppi=180)
    c.accept(draft)
    assert c.size == (84, 63) and c.ppi == 180
    c.undo()
    assert c.size == (64, 48) and c.ppi == 72


def test_resize_is_an_existing_agent_edit_including_preview_and_workspace(tmp_path):
    assert "resize" in reference()["actions"]
    ws = Workspace(tmp_path)
    result = ws.create("work.impasto", 96, 60, actions=[{"op": "fill", "color": "navy"}])
    base = result["revision"]
    action = {"op": "resize", "width": 120, "height": 85, "mode": "canvas", "ppi": 300}
    preview, png = ws.preview_edit("work.impasto", base, {"try": [action]}, size=120)
    assert Image.open(io.BytesIO(png)).size == (120, 85)
    assert ws.info("work.impasto")["size"] == (96, 60)
    with pytest.raises(ConflictError):
        ws.apply("work.impasto", base, {"accept": preview["trial"]}, within=(0, 0, 50, 50))
    ok = ws.apply("work.impasto", base, {"accept": preview["trial"]}, feedback="look")
    assert ok["size"] == (120, 85) and ok["ppi"] == 300
    assert ok["changes"]["resized"] == [(96, 60), (120, 85)]
    assert ws.preview("work.impasto", revision=base)[0]["canvas"] == (96, 60)
    panels = ws.review("work.impasto", [base, ok["revision"]])[0]["panels"]
    assert [p["frame"]["box"] for p in panels] == [(0, 0, 96, 60), (0, 0, 120, 85)]
    dest = tmp_path / "work.impasto"
    copy = tmp_path / "copy.impasto"
    doc = Canvas.open(dest)
    working_copy(doc, dest, copy)
    candidate = Canvas.open(copy)
    candidate.resize(240)
    candidate.save(copy)
    loaded = read_continuation(doc, dest, copy)
    assert loaded.size == (240, 170) and doc.size == (120, 85)
    loaded.save(dest)
    assert Canvas.open(dest).size == (240, 170)


def test_previous_paper_geometry_survives_edits_filters_partial_render_and_scaling(tmp_path):
    c = Canvas(72, 40, tile_size=16)
    c.fill("#517C51")
    c.write(np.full((16, 13, 4), [220, 69, 17, 255], "u1"), (2, 5))
    c.filter("blur", 3)
    c.layer("ink")
    with c.selection((12, 10, 62, 27)):
        key = c.stroke([(12, 20), (52, 20)], "red", 5)
    path = c.polygon([(53, 19), (64, 19), (64, 28)], "blue")
    expected = c.read()
    c.resize(116, 72, mode="canvas")
    c.clear_cache()
    np.testing.assert_array_equal(c.read((24, 19, 70, 48)), expected[3:32, 2:48])
    assert c.inspect(key)["selection_bounds"] == (34, 26, 84, 43)
    assert c.inspect(path)["args"][0][0] == (75, 35)
    c.update(key, color="yellow")
    assert c.sample(52, 36) == (255, 255, 0, 255)
    c.transform(key, translate=(0, -10))
    assert c.sample(52, 26) == (255, 255, 0, 255)
    c.transform(path, translate=(-16, 24))
    assert c.sample(67, 60) == (0, 0, 255, 255)
    c.stroke([(4, 4), (7, 4)], "green", 6)
    c.resize(232)
    assert c.sample(104, 52) == (255, 255, 0, 255)
    assert c.sample(134, 120) == (0, 0, 255, 255)
    assert c.sample(10, 8) == (0, 128, 0, 255)
    c.save(tmp_path / "edited.impasto")
    np.testing.assert_array_equal(Canvas.open(tmp_path / "edited.impasto").read(), c.read())


@pytest.mark.parametrize("legacy", [False, True])
@pytest.mark.parametrize("shade", [False, True])
def test_moved_paper_mask_covers_crops_and_wet_pickup(tmp_path, legacy, shade):
    from dataclasses import replace

    from desktop.engine import Session

    c = Canvas(80, 80)
    key = c.shade((0, 0), (80, 0), [(0, "red"), (1, "red")]) if shade else c.fill("red")
    c.resize(280, 80, mode="canvas", anchor="top-left")
    c.transform(key, translate=(190, 0))
    if legacy:
        # Simulate a project saved by a build that moved the selection only.
        c._modify(key, lambda op: replace(op, bbox=(0, 0, 80, 80)), "Old bounds")
        path = tmp_path / "old.photomind"
        c.save(path)
        original = path.read_bytes()
        c = Canvas.open(path)
        assert original == path.read_bytes()
    assert c.inspect(key)["bounds"] == (0, 0, 280, 80)
    pts = [(204, 32), (205, 30)]
    np.testing.assert_array_equal(c.sample_many(pts), [[255, 0, 0, 255]] * 2)
    c.stroke([(205, 35), (239, 35)], "#337799", 8, brush="wet_oil", seed=135)
    full = c.read()
    c.clear_cache()
    np.testing.assert_array_equal(c.sample_many(pts), [full[y, x] for x, y in pts])
    np.testing.assert_array_equal(c.read((203, 30, 240, 44)), full[30:44, 203:240])
    upper = c.layer("新图层")
    s = Session(c)
    s.display()
    s.release_display()
    patch = s.edit(
        {
            "base": c.version,
            "label": "蓝点",
            "kind": "stroke",
            "layer": upper,
            "args": {"path": [(216, 35)], "size": 5, "color": "blue"},
        }
    )
    x, y, r, b = patch["box"]
    c.clear_cache()
    np.testing.assert_array_equal(np.asarray(patch["image"]), c.read()[y:b, x:r])


def test_canvas_agent_crop_in_new_margin_and_compare_sizes(tmp_path):
    ws = Workspace(tmp_path)
    name = "wide.impasto"
    start = ws.create(name, 80, 40, actions=[{"op": "fill", "color": "navy"}])
    result = ws.apply(
        name,
        start["revision"],
        [{"op": "resize", "mode": "canvas", "width": 120, "anchor": "left"}],
        box=(91, 0, 119, 40),
    )
    assert result["size"] == (120, 40)
    assert not Image.open(io.BytesIO(result["png"])).getbbox()
    c = ws.open(name)
    draft = tmp_path / "choices.impasto"
    c.try_edit({"small": lambda d: d.resize(40), "large": lambda d: d.resize(240)}, keep=draft)
    c.accept(draft, choice="small")
    assert c.size == (40, 13)
    c.accept(draft, choice="large", replace="small")
    assert c.size == (240, 80)
    c.stroke([(50, 17)], "teal", 10)
    with pytest.raises(ConflictError):
        c.accept(draft, choice="small", replace="large")
