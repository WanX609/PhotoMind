import asyncio
import json
import os

import numpy as np
import pytest
from impasto import Canvas, TechniqueBook, reference
from impasto.bridge import Workspace
from impasto.cli import main

GLOW = {
    "description": "candle warm light",
    "defaults": {"ink": "gold"},
    "actions": [
        {"op": "stroke", "path": "@path", "size": 18, "color": "@ink", "opacity": 0.35},
        {"op": "stroke", "path": "@path", "size": 4, "color": "white"},
    ],
}
PARAMS = {"path": [[10, 14], [40, 25]]}


def test_reference_pages_prioritize_exact_names_and_preserve_query(tmp_path):
    book = TechniqueBook(tmp_path)
    names = [f"a{i:02}glow" for i in range(14)]
    for name in [*names, "glow", "other"]:
        book.save(name, **GLOW)
    assert len(book.catalog()) == 12
    topic = "techniques:GLOW"
    seen = []
    for _ in range(3):
        result = reference(topic, root=tmp_path)[topic]
        assert len(result["found"]) == 5
        seen.extend(row["name"] for row in result["found"])
        topic = result.get("next")
    assert topic is None
    assert seen == ["glow", *names]
    first = reference("techniques", root=tmp_path)["techniques"]
    second = reference(first["next"], root=tmp_path)[first["next"]]
    assert "create" in first and "create" not in second
    assert second["found"] == book.catalog(offset=5, limit=5)


def test_cli_technique_next_is_a_topic_and_stays_local(tmp_path, monkeypatch, capsys):
    book = TechniqueBook(tmp_path)
    for i in range(6):
        book.save(f"水光{i}", **GLOW)
    monkeypatch.chdir(tmp_path)
    topic = "techniques:水光"
    assert main(["reference", topic]) == 0
    more = json.loads(capsys.readouterr().out)[topic]["next"]
    assert main(["reference", more]) == 0
    last = json.loads(capsys.readouterr().out)[more]
    assert last == {"found": [book.describe("水光5")]}
    (tmp_path / "other").mkdir()
    assert reference(more, root=tmp_path / "other")[more] == {"found": []}


def test_save_discover_edit_delete_file_does_not_break_art(tmp_path):
    book = TechniqueBook(tmp_path)
    saved = book.save("灯光", **GLOW)
    assert saved["required"] == ["path"] and saved["defaults"] == ["ink"]
    assert book.catalog("warm") == [saved]
    assert book.catalog("灯") == [saved]
    assert book.catalog("moon") == []
    assert book.describe("灯光", source=True)["actions"] == GLOW["actions"]
    doc = Canvas(60, 40)
    rev = doc.version
    ids = book.use(doc, "灯光", PARAMS, revision=saved["revision"])
    assert len(ids) == 2
    assert doc.history()[-1]["parent"] == rev
    doc.save(tmp_path / "light.impasto")
    (tmp_path / "techniques" / "灯光.json").unlink()
    other = Canvas.open(tmp_path / "light.impasto")
    np.testing.assert_array_equal(doc.read(), other.read())
    other.update(ids[0], color="red")
    assert other.inspect(ids[0])["color"][0] == 255
    other.undo()
    assert other.undo() == rev


def test_version_check_and_batch_rollback(tmp_path):
    book = TechniqueBook(tmp_path)
    saved = book.save("glow", **GLOW)
    with pytest.raises(FileExistsError):
        book.save("glow", **GLOW)
    bad = [GLOW["actions"][0], {"op": "stroke", "path": [[0, 0]], "size": -1}]
    book.save("glow", bad, overwrite=True)
    doc = Canvas(40, 40)
    before = doc.version
    with pytest.raises(ValueError, match="changed"):
        book.use(doc, "glow", PARAMS, revision=saved["revision"])
    with pytest.raises(ValueError, match=r"actions\[1\]"):
        book.use(doc, "glow", PARAMS | {"ink": "red"})
    assert doc.version == before and not doc.read().any()
    with pytest.raises(ValueError, match="missing"):
        book.use(doc, "glow")
    with pytest.raises(ValueError, match="expected parameters"):
        book.use(doc, "glow", {"etc": 1})


def test_recipe_alias_expands_full_mark_ids_and_previews(tmp_path):
    ws = Workspace(tmp_path)
    args = {"actions": [{"op": "overpaint", "threshold": 8, "budget": 128, "sizes": [6, 3]}]}
    ws.create("techniques/oil.json", actions=args)
    proj = "p.impasto"
    start = ws.create(proj, 100, 90, actions=[{"op": "fill", "color": "navy"}])
    actions = [
        {"op": "use", "name": "oil", "as": "all"},
        {"op": "tag", "name": "oil", "ids": "$all"},
    ]
    _, png = ws.preview_edit(proj, start["revision"], actions)
    assert ws.info(proj)["revision"] == start["revision"]
    result = ws.apply(proj, start["revision"], actions, box=[0, 0, 100, 90])
    assert result["png"] == png
    assert result["refs"]["all"]["count"] == len(ws.tags(proj, "oil")["tags"]["oil"]) > 32
    (tmp_path / "techniques" / "oil.json").write_text("invalid")
    assert not ws.techniques.catalog()
    assert len(ws.open(proj).tags()["oil"]) > 32


@pytest.mark.parametrize(
    "name", ["../new", "nested/file", "C:evil", "CON", "", "test.py", "a..b", "\\server", "☂"]
)
def test_forbidden_technique_name(tmp_path, name):
    with pytest.raises(ValueError):
        Workspace(tmp_path).create(f"techniques/{name}.json", actions=GLOW)


@pytest.mark.parametrize(
    "actions",
    [
        [{"op": "use", "name": "a"}],
        [{"op": "save", "path": "s"}],
        [{"op": "layer", "name": "t"}],
        [{"op": "stroke", "brush_file": "test.brush"}],
        [{"op": "stroke", "frame": "@frame"}],
        [{"op": "@op"}],
        [{"op": "stroke", "color": "@x()"}],
        [],
        [{"op": "stroke"}] * 65,
    ],
)
def test_reject_nonportable_or_nested_actions(tmp_path, actions):
    with pytest.raises(ValueError):
        TechniqueBook(tmp_path).save("foo", actions)
    assert not (tmp_path / "techniques").exists()


def test_no_overwrite_escalation_and_hardlinks(tmp_path):
    ws = Workspace(tmp_path)
    ws.create("techniques/glow.json", actions=GLOW)
    with pytest.raises(ValueError):
        ws.create("techniques/glow.json", actions=GLOW | {"overwrite": True})
    with pytest.raises(ValueError):
        ws.create("techniques/file.json", 32, 32, actions=GLOW)
    os.link(tmp_path / "techniques" / "glow.json", tmp_path / "link.json")
    with pytest.raises(ValueError):
        ws.techniques.use(Canvas(10, 10), "glow", PARAMS)
    assert not ws.techniques.catalog()


def test_cli_discovery_is_local(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["technique", "glow", "--json", json.dumps(GLOW)]) == 0
    assert json.loads(capsys.readouterr().out)["name"] == "glow"
    assert main(["reference", "techniques:light"]) == 0
    assert json.loads(capsys.readouterr().out)["techniques:light"]["found"][0]["name"] == "glow"
    assert reference("technique:glow")["technique:glow"]["actions"] == GLOW["actions"]


def test_mcp_round_trip_scoped_to_root(tmp_path):
    pytest.importorskip("mcp")
    from impasto.mcp_server import build

    async def run():
        app = build(tmp_path)
        assert len(await app.list_tools()) == 8

        async def call(tool, **arguments):
            _, data = await app.call_tool(tool, arguments)
            return data

        guide = (await call("painting_reference", topics=["techniques"]))["techniques"]
        saved = await call("create", **guide["create"])
        assert (tmp_path / "techniques" / "mist.json").exists()
        result = await call("painting_reference", topics=["techniques:fog", "technique:mist"])
        assert result["techniques:fog"]["found"] == [saved]
        assert result["technique:mist"]["actions"] == guide["create"]["actions"]["actions"]
        obj = await call(
            "create", project="test.impasto", width=100, height=60, actions=[guide["use"]]
        )
        assert len(obj["results"][0]) == 1
        initial = await call("painting_reference")
        book = TechniqueBook(tmp_path)
        for i in range(5):
            book.save(f"fog{i}", **GLOW)
        assert initial == await call("painting_reference")
        assert "mist" not in json.dumps(initial)
        first = (await call("painting_reference", topics=["techniques:fog"]))["techniques:fog"]
        more = first["next"]
        assert (await call("painting_reference", topics=[more]))[more] == {"found": [saved]}
        assert len(await app.list_tools()) == 8

    asyncio.run(run())


def test_capture_working_brush_from_an_id_without_copying_pixels_or_path(tmp_path):
    ws = Workspace(tmp_path)
    src = Canvas(171, 95)
    path = [[22, 14, 0.13], [36, 24, 1], [91, 38, 0.6], [121, 79, 0.21]]
    mark = src.stroke(
        path,
        "#60adc5d5",
        19,
        brush="loaded_oil",
        angle=26,
        opacity=0.78,
        seed=27,
        secondary="#cc8877",
    )
    src.save(tmp_path / "wave.impasto")
    origin = {"project": "wave.impasto", "revision": src.version, "id": mark}
    saved = ws.create("techniques/foam.json", actions={"from": origin, "description": "sea foam"})
    assert saved["required"] == ["path"]
    spec = ws.techniques.describe("foam", source=True)
    assert spec["actions"][0]["path"] == "@path"
    assert mark not in json.dumps(spec)
    dst = Canvas(171, 95)
    id2 = ws.techniques.use(dst, "foam", {"path": path})[0]
    assert id2 != mark
    assert dst.inspect(id2)["brush"] == src.inspect(mark)["brush"]
    np.testing.assert_array_equal(dst.read(), src.read())
    with pytest.raises(ValueError):
        ws.create("techniques/invalid.json", actions={"from": origin, "overwrite": True})
    from impasto import ConflictError

    with pytest.raises(ConflictError):
        ws.create("techniques/stale.json", actions={"from": origin | {"revision": "old"}})
    assert not (tmp_path / "techniques" / "stale.json").exists()


def test_capture_rejects_non_strokes(tmp_path):
    c = Canvas(128, 128)
    mark = c.fill("white")
    with pytest.raises(ValueError, match="brush stroke"):
        TechniqueBook(tmp_path).capture("not_a_pen", c, mark)
