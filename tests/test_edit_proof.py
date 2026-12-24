"""Compare private crop optimizations to independent, complete RGBA renders."""

from io import BytesIO

import pytest
from impasto import Canvas, ConflictError
from impasto.bridge import Workspace
from PIL import Image


def landscape(path, *, hidden=False):
    doc = Canvas(967, 705, tile_size=64)
    doc.fill("#90a8bc")
    doc.strokes([[(740, 480 + i), (870, 512 + i)] for i in range(145)], "red", 6)
    group = doc.group("Shore", opacity=0.7)
    ink = doc.layer("Wash", parent=group)
    doc.stroke([(15, 37), (191, 70)], "green", 24)
    doc.stroke([(136, 75), (12, 42)], "gold", 33, brush="wet_oil", seed=9)
    doc.layer("Light", parent=group, clip=True)
    doc.stroke([(79, 67), (101, 55)], "white", 23)
    if hidden:
        doc.configure(group, visible=False)
    doc.save(path)
    return doc.version, ink


def dab(layer):
    return {
        "op": "stroke",
        "layer": layer,
        "path": [[39, 45], [103, 59]],
        "brush": "wet_oil",
        "size": 17,
        "color": "navy",
        "seed": 57,
    }


@pytest.mark.parametrize("resident", [True, False])
@pytest.mark.parametrize("hidden", [True, False])
def test_cold_proof_includes_outside_damage_but_skips_distant_paint(tmp_path, resident, hidden):
    path = tmp_path / "crop.photomind"
    base, ink = landscape(path, hidden=hidden)
    saved = path.read_bytes()
    ws = Workspace(tmp_path, resident=resident)
    crop = (32, 31, 71, 80)
    meta, png = ws.preview_edit(path.name, base, {"try": [dab(ink)]}, box=crop)
    stats = ws._proposal.doc.render_stats()
    assert stats["full"] == 0
    assert stats["operations"] < 20
    reference = Canvas.open(path, cache_mb=0, parallel=False)
    before = reference.snapshot()
    reference.stroke([(39, 45), (103, 59)], "navy", 17, layer=ink, brush="wet_oil", seed=57)
    after = reference.snapshot()
    assert before.changes(after, within=crop) == meta["changes"]
    assert (meta["changes"]["outside"] == 0) == hidden
    with Image.open(BytesIO(png)) as image:
        assert image.tobytes() == after.image(crop).tobytes()
    assert path.read_bytes() == saved
    ticket = {"accept": meta["trial"]}
    if not hidden:
        for actions in (ticket, [dab(ink)]):
            with pytest.raises(ConflictError, match="outside"):
                ws.apply(path.name, base, actions, within=crop)
            assert path.read_bytes() == saved
    # A different guard must be verified again, including after a failed acceptance.
    result = ws.apply(path.name, base, ticket, within=(0, 0, 210, 160))
    assert result["changes"]["outside"] == 0
    assert ws.open(path.name).image().tobytes() == after.image().tobytes()
    reopened = Canvas.open(path)
    reopened.undo()
    assert reopened.image().tobytes() == before.image().tobytes()
    reopened.redo()
    assert reopened.image().tobytes() == after.image().tobytes()


def test_bounded_sdk_and_bridge_reports_keep_source_pixels_on_translation(tmp_path):
    path = tmp_path / "reports.photomind"
    before, ink = landscape(path)
    doc = Canvas.open(path)
    doc.stroke([(55, 45), (97, 58)], "cyan", 8, layer=ink)
    doc.save(path)
    crop = (40, 31, 74, 82)
    limit = (44, 32, 70, 58)
    prior, last = doc.snapshot(revision=before), doc.snapshot()
    expected = prior.changes(last, crop, within=limit)
    cold = Canvas.open(path, cache_mb=0)
    assert cold.edit_report(before, box=crop, within=limit)["pixels"] == expected
    delta, sheet = cold.review_changes(before, box=crop)
    assert prior.changes(last, crop).items() <= delta.items()
    assert sheet.tobytes() == doc.review_changes(before, box=crop)[1].tobytes()
    assert cold.render_stats()["full"] == 0
    ws = Workspace(tmp_path)
    for shift in (None, (31, 1), (-40, -7), (500, -100)):
        expected = prior.changes(last, crop, within=limit, translate=shift)
        report = ws.changes(path.name, before=before, box=crop, within=limit, translate=shift)
        assert {k: report[k] for k in expected} == expected


def test_unknown_damage_falls_back_and_local_reads_never_publish_incomplete_frames(tmp_path):
    path = tmp_path / "fallback.photomind"
    base, ink = landscape(path)
    cold = Canvas.open(path)
    cold.configure(ink, opacity=0.25)
    crop = (3, 3, 45, 53)
    changes, view = cold._edit_proof(base, crop, size=50)
    assert cold.render_stats()["full"] > 0
    assert changes["outside"] > 0
    assert changes == cold.snapshot(revision=base).changes(cold.snapshot(), within=crop)
    assert view.image().tobytes() == cold.view(crop, size=50).image().tobytes()

    cold = Canvas.open(path)
    cold.stroke([(16, 28), (65, 43)], "lime", 10, layer=ink)
    changes, _ = cold._edit_proof(base, crop, size=50)
    assert cold.render_stats()["full"] == 0
    assert cold.snapshot().sample(820, 551) == Canvas.open(path).sample(820, 551)
    assert changes == cold.snapshot(revision=base).changes(cold.snapshot(), within=crop)


def test_separate_unseen_stroke_blocks_acceptance_and_direct_write(tmp_path):
    path = tmp_path / "distant.photomind"
    base, layer = landscape(path)
    actions = [dab(layer), {**dab(layer), "path": [[193, 137], [224, 142]]}]
    original = path.read_bytes()
    crop, wide = (0, 0, 150, 105), (0, 0, 310, 250)
    ws = Workspace(tmp_path, resident=True)
    proof, _ = ws.preview_edit(path.name, base, {"try": actions}, box=crop)
    assert ws._proposal.doc.render_stats()["full"] == 0
    reference = ws._proposal.doc
    before = reference.snapshot(revision=base)
    after = reference.snapshot()
    assert before.changes(after, within=crop) == proof["changes"]
    assert proof["changes"]["outside"] > 0
    for request in (actions, {"accept": proof["trial"]}):
        with pytest.raises(ConflictError, match="outside"):
            ws.apply(path.name, base, request, within=crop)
        assert path.read_bytes() == original
    result = Workspace(tmp_path).apply(path.name, base, actions, within=wide)
    assert result["changes"] == before.changes(after, within=wide)
    opened = Canvas.open(path)
    assert opened.image().tobytes() == after.image().tobytes()
    assert opened.undo() == base
    assert opened.image().tobytes() == before.image().tobytes()


@pytest.mark.parametrize("ext", ["ora", "psd"])
def test_file_trial_reuses_composite_created_during_receipt(tmp_path, ext):
    path = tmp_path / "file.photomind"
    doc = Canvas(192, 192, tile_size=64)
    doc.fill("gold")
    # Use enough paint for the layered receiver's fused render/compare path.
    doc.strokes([[(i % 180, i // 180 + 4)] for i in range(540)], "ivory", 3)
    layer = doc.layer("Reflection")
    doc.fill("#5577aa7f")
    doc.layer("Light")
    doc.stroke([(18, 48), (145, 132)], "snow", 18)
    doc.save(path)
    base = doc.version
    doc.move_layer(layer, index=2)
    file = tmp_path / f"edited.{ext}"
    doc.export(file)
    ws = Workspace(tmp_path)
    report, png = ws.preview_edit(path.name, base, {"from_layers": file.name})
    draft = ws._proposal.doc
    assert draft.render_stats()["composite_hits"] >= 1
    assert report["changes"]["count"] > 0
    reference = Canvas.open(path)
    reference.receive_layers(file)
    with Image.open(BytesIO(png)) as image:
        assert image.tobytes() == reference.image().tobytes()


def test_sibling_drafts_and_layer_review_stay_in_the_selected_window(tmp_path):
    path = tmp_path / "sibling.photomind"
    base, ink = landscape(path)
    doc = Canvas.open(path)
    choices = {
        "One": lambda d: d.stroke([(42, 45), (73, 54)], "skyblue", 7, layer=ink),
        "Two": lambda d: d.stroke([(86, 56), (43, 46)], "teal", 9, layer=ink),
    }
    crop = (15, 20, 115, 88)
    sheet = doc.try_edit(choices, box=crop, size=88)
    strip = doc.review_layer(ink, box=crop)
    assert doc.render_stats()["full"] == 0
    assert doc.version == base
    ref = Canvas.open(path)
    ref.snapshot()
    assert ref.try_edit(choices, box=crop, size=88).tobytes() == sheet.tobytes()
    assert ref.review_layer(ink, box=crop).tobytes() == strip.tobytes()
