"""Agent discovery, reuse and trial behavior across SDK, CLI and compact MCP."""

import asyncio
import base64
import io
import json
import os
from pathlib import Path

import pytest
from impasto import Canvas, TechniqueBook, reference
from impasto.bridge import Workspace
from impasto.cli import main
from PIL import Image

PEN = [{"op": "stroke", "path": "@line", "color": "@ink", "size": "@width", "brush": "ink"}]
GESTURE = {"path": [[12, 40], [85, 32], [130, 53]], "color": "#eec475", "size": 15}
SLOTS = {"path": "line", "color": "ink", "size": "width"}


def test_all_agent_brush_indexes_use_the_same_complete_order():
    from impasto.bridge import compact_reference
    from impasto.brush import preset_names

    names = compact_reference()["brushes"]
    assert names == reference("brushes")["brushes"] == reference()["brushes"]
    assert names == list(preset_names())
    groups = reference("brush_groups")["brush_groups"]
    assert [n for group in groups.values() for n in group] == names
    assert len(names) == len(set(names))
    assert groups["line"] == reference("brushes:line")["brushes:line"]
    assert "pencil" in groups["line"] and "loaded_oil" in groups["impasto"]
    assert "watercolor" in groups["wash"] and "round" in groups["paint"]
    assert "line" in reference("brushes:typo")["brushes:typo"]["try"]


def test_runtime_presets_are_visible_without_silently_inheriting_a_name(monkeypatch):
    from impasto import PRESETS
    from impasto.brush import preset_groups

    doc = Canvas(160, 90)
    doc.stroke(**GESTURE, brush="ink")
    monkeypatch.setitem(PRESETS, "ink_alias", PRESETS["ink"])
    assert "ink_alias" in preset_groups()["other"]
    assert doc.brush_usage()[0]["preset"] is None


def test_project_brush_usage_is_local_and_tracks_current_revision(tmp_path, capsys):
    doc = Canvas(160, 90)
    assert doc.brush_usage() == []
    doc.fill("white")
    sample = doc.stroke(**GESTURE, brush="ink", opacity=0.4)
    doc.stroke(**GESTURE, brush="ink", opacity=0.9)
    doc.layer("More")
    changed = doc.stroke(**GESTURE, brush="ink", grain=0.31)
    original = doc.brush_usage()
    assert original == [
        {"preset": "ink", "count": 2, "id": sample, "shape": "round"},
        {"preset": None, "count": 1, "id": changed, "shape": "round"},
    ]
    with doc.edit("More pencil"):
        for _ in range(3):
            doc.stroke(**GESTURE, brush="pencil")
    assert doc.brush_usage()[0]["preset"] == "pencil"
    doc.undo()
    assert doc.brush_usage() == original
    name = tmp_path / "one.photomind"
    doc.save(name)
    data = name.read_bytes()
    assert main(["info", str(name), "--brushes"]) == 0
    assert json.loads(capsys.readouterr().out)["brushes"] == original
    assert name.read_bytes() == data
    ws = Workspace(tmp_path)
    assert "brushes" not in ws.info(name.name)
    ws.create("two.photomind", 32, 32)
    assert ws.info("two.photomind", brushes=True)["brushes"] == []
    assert reference("brushes")["brushes"][0] == "round"


def test_usage_groups_alternating_recipes_across_hidden_layers_and_pages(tmp_path, monkeypatch):
    from impasto import brush
    from impasto.render import items

    doc = Canvas(160, 90)
    base = doc.active
    first = {}
    with doc.edit():
        for i in range(300):
            name = ("ink", "pencil")[i % 2]
            mid = doc.stroke(**GESTURE, brush=name)
            first.setdefault(name, mid)
    doc.layer("Behind", parent=doc.group("Folder"))
    for name in ("pencil", "ink", "wash", "fan", "flat", "oil", "soft"):
        mid = doc.stroke(**GESTURE, brush=name, opacity=0.35)
        first.setdefault(name, mid)
    doc.configure(visible=False)
    path = tmp_path / "tied.photomind"
    doc.save(path)
    loaded = Canvas.open(path)
    result = doc.brush_usage()
    assert [(r["preset"], r["id"], r["count"]) for r in result] == [
        (name, first[name], 151 if name in ("ink", "pencil") else 1)
        for name in ("ink", "pencil", "wash", "fan", "flat", "oil")
    ]

    # Check decoder sharing separately from reuse in the scan.
    recipes = {id(mark.recipe) for mark in items(loaded._state.nodes[base].blocks)}
    assert len(recipes) == 2
    key = brush.brush_key
    calls = []

    def counted(recipe):
        if id(recipe) in recipes:
            calls.append(recipe)
        return key(recipe)

    monkeypatch.setattr(brush, "brush_key", counted)
    assert loaded.brush_usage() == result
    # Allow one key each for counting, preset lookup and the final six rows.
    assert len(calls) <= 3 * len(recipes)


def test_usage_retains_the_first_sample_across_many_distinct_recipes(tmp_path):
    doc = Canvas(160, 90)
    sample = doc.stroke(**GESTURE, brush="ink")
    with doc.edit():
        for i in range(300):
            doc.stroke(**GESTURE, brush="ink", grain=(i + 0.5) / 300)
    doc.stroke(**GESTURE, brush="ink", opacity=0.7)
    path = tmp_path / "varied.photomind"
    doc.save(path)
    expected = doc.brush_usage()
    assert expected[0] == {"preset": "ink", "id": sample, "shape": "round", "count": 2}
    assert Canvas.open(path).brush_usage() == expected


def test_only_six_settings_and_no_scan_on_plain_info(tmp_path, monkeypatch):
    doc = Canvas(160, 90)
    for name in ("fan", "ink", "flat", "pencil", "oil", "wash", "dry", "soft"):
        doc.stroke(**GESTURE, brush=name)
    doc.stroke(**GESTURE, brush="fan")
    assert len(doc.brush_usage()) == 6 and doc.brush_usage()[0]["preset"] == "fan"
    doc.save(tmp_path / "one.photomind")
    monkeypatch.setattr(Canvas, "brush_usage", lambda self: pytest.fail("unexpected scan"))
    assert "brushes" not in Workspace(tmp_path).info("one.photomind")


def test_pen_pages_skip_incompatible_items_and_duplicate_aliases(tmp_path):
    book = TechniqueBook(tmp_path)
    book.save("ink00", [{"op": "fill", "color": "blue"}])
    book.save("ink01", [dict(PEN[0], opacity="@amount")])
    book.save("ink02", [dict(PEN[0], layer="paper")])
    for i in range(7):
        book.save(f"ink{i + 3:02}", PEN, description=f"gold {i}")
    book.install("ink10", book.dump("ink03"))
    first = reference("pens:ink", root=tmp_path)["pens:ink"]
    second = reference(first["next"], root=tmp_path)[first["next"]]
    assert len(first["found"]) == 5 and "next" not in second
    assert [i["technique"] for i in first["found"] + second["found"]] == [
        f"ink{i:02}" for i in range(3, 10)
    ]
    assert book.catalog("ink10", pens=True)[0]["technique"] == "ink10"
    assert len(book.catalog("ink")) == 11


def test_rank_all_words_and_only_open_the_needed_name_matches(tmp_path, monkeypatch):
    book = TechniqueBook(tmp_path)
    book.save("fog", PEN, description="mist")
    book.save("glow", PEN, description="gold fog")
    book.save("gold", PEN, description="fog")
    assert [x["name"] for x in book.catalog("fog gold")] == ["gold", "glow", "fog"]
    for i in range(80):
        book.save(f"fog{i:03}", PEN, description="mist")
    original = TechniqueBook._bytes
    calls = []

    def load(path):
        calls.append(path.name)
        return original(path)

    monkeypatch.setattr(TechniqueBook, "_bytes", staticmethod(load))
    assert reference("techniques:fog", root=tmp_path)["techniques:fog"]["next"]
    assert len(calls) == 6


def test_partial_matches_page_across_coverage_tiers_and_aliases(tmp_path):
    book = TechniqueBook(tmp_path)
    book.save("gold", PEN, description="wet")
    book.save("golden", PEN, description="wet")
    book.save("dry", PEN, description="gold")
    book.save("goldenrain", PEN, description="wet fog")
    book.save("wet", PEN, description="ink")
    query = "gold wet fog"
    pages = [book.catalog(query, pens=True, offset=i, limit=1) for i in range(5)]
    assert [row["technique"] for page in pages for row in page] == [
        "goldenrain",
        "gold",
        "wet",
        "dry",
    ]
    assert not pages[-1]


def test_large_signatures_are_explicitly_deferred_in_agent_results(tmp_path):
    book = TechniqueBook(tmp_path)
    actions = [dict(PEN[0], size=f"@width{i}") for i in range(40)]
    saved = book.save("stack", actions)
    topic = "techniques:stack"
    row = reference(topic, root=tmp_path)[topic]["found"][0]
    assert row["required_count"] == 42 and "required" not in row
    detail = row["details"]
    assert reference(detail, root=tmp_path)[detail]["required"] == saved["required"]
    assert book.catalog() == [saved]


def test_live_catalog_rechecks_content_even_at_same_timestamp(tmp_path):
    book = TechniqueBook(tmp_path)
    book.save("wet", PEN, description="sea")
    path = tmp_path / "techniques" / "wet.json"
    stamp = path.stat()
    first = book.catalog("sea", pens=True)[0]
    path.write_bytes(path.read_bytes().replace(b"sea", b"sky"))
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert not book.catalog("sea")
    assert book.catalog("sky", pens=True)[0]["revision"] != first["revision"]
    with pytest.raises(ValueError, match="changed"):
        Canvas(140, 90).try_brushes(**GESTURE, brushes=[first], book=book)
    os.link(path, tmp_path / "copy.json")
    assert not book.catalog(pens=True)
    path.unlink()
    assert not book.catalog()


def test_mixed_brush_sheet_is_pixel_identical_and_leaves_selection_untouched(tmp_path):
    book = TechniqueBook(tmp_path)
    book.save("金", PEN)
    example = Path(__file__).resolve().parents[1] / "examples/techniques/鎏金勾线.json"
    book.install("镀金", example.read_bytes())
    doc = Canvas(140, 90)
    doc.fill("navy")
    before = doc.version
    pens = book.catalog("金", pens=True)
    with doc.selection((0, 0, 93, 90)):
        sheet = doc.try_brushes(**GESTURE, brushes=["ink", *pens], book=book)
        assert sheet.info["controls"]["金"] == SLOTS
        assert doc.version == before
        assert (
            sheet.crop((144, 20, 284, 110)).tobytes() == sheet.crop((288, 20, 428, 110)).tobytes()
        )
        book.use(doc, "镀金", GESTURE, revision=pens[1]["revision"])
        assert sheet.crop((0, 133, 140, 223)).tobytes() == doc.image().tobytes()
        assert doc.undo() == before
    with pytest.raises(ValueError, match="revision"):
        doc.try_brushes(**GESTURE, brushes=[{"technique": "金"}], book=book)


def test_cli_pens_pass_straight_to_trial_and_cannot_change_root(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    ws = Workspace(tmp_path)
    ws.techniques.save("金", PEN)
    name = "painting.photomind"
    base = ws.create(name, 140, 90)["revision"]
    original = Path(name).read_bytes()
    assert main(["reference", "pens:金"]) == 0
    pens = json.loads(capsys.readouterr().out)["pens:金"]["found"]
    recipe = {**GESTURE, "brushes": pens}
    assert (
        main(["try-brushes", name, "out.png", "--recipe", json.dumps(recipe), "--base", base]) == 0
    )
    assert json.loads(capsys.readouterr().out)["controls"]["金"] == SLOTS
    assert Path(name).read_bytes() == original
    with pytest.raises(ValueError, match="workspace"):
        ws.try_brushes(name, dict(recipe, book="outside"))


def test_compact_mcp_discover_preview_and_apply_with_revision(tmp_path):
    pytest.importorskip("mcp")
    from impasto.mcp_server import build

    async def run():
        app = build(tmp_path)
        book = TechniqueBook(tmp_path)
        book.save("alpha", PEN)
        _, data = await app.call_tool("painting_reference", {"topics": ["pens:alpha"]})
        pen = data["pens:alpha"]["found"][0]
        name = "a.photomind"
        ws = Workspace(tmp_path)
        base = ws.create(name, 140, 90)["revision"]
        actions = [{"op": "try_brushes", **GESTURE, "brushes": [pen]}]
        meta, image = await app.call_tool(
            "preview", {"project": name, "revision": base, "actions": actions}
        )
        slots = json.loads(meta.text)["controls"]["alpha"]
        assert ws.info(name)["revision"] == base
        sheet = Image.open(io.BytesIO(base64.b64decode(image.data)))
        params = {slot: GESTURE[field] for field, slot in slots.items()}
        action = {"op": "use", "name": "alpha", "revision": pen["revision"], "params": params}
        await app.call_tool("apply", {"project": name, "base": base, "actions": [action]})
        assert sheet.crop((144, 20, 284, 110)) == ws.open(name).image()
        _, current = await app.call_tool("info", {"project": name, "brushes": True})
        assert current["brushes"][0]["preset"] == "ink"
        assert current["brushes"][0]["count"] == 1
        _, index = await app.call_tool("painting_reference", {"topics": ["brushes:line"]})
        assert "ink" in index["brushes:line"]

    asyncio.run(run())
