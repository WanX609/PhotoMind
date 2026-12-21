"""A tool authored by one client remains usable, editable and bounded in another."""

import asyncio
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import pytest
from impasto import Canvas, Kit, TechniqueBook, reference
from impasto.bridge import Workspace, compact_reference
from impasto.cli import main

PACK = "atelier.ink.pmpack"
EXAMPLE = {"curve": [[8, 18], [55, 32], [99, 60]]}
RULES = {
    "tone": {"title": "Ink", "type": "string", "format": "color"},
    "tip": {"type": "string", "enum": ["ink", "filbert"]},
    "width": {"type": "integer", "minimum": 2, "maximum": 30},
    "curve": {"title": "Gesture"},
}


def publish(book):
    kit = Kit()

    @kit.tool
    def border(c, curve, tone="#264469", width=12, tip="ink"):
        """Thin copper edge."""
        line = c.stroke(curve, tone, width, brush=tip)
        c.follow_stroke(line, "#cd7f32", 3, offset=-4, brush="ink")

    return kit.publish("border", book, controls=RULES, example=EXAMPLE)


def test_inspect_one_tool_in_each_location_without_inflating_inventory(tmp_path):
    book = TechniqueBook(tmp_path)
    saved = publish(book)
    original = book.dump("border")
    assert json.loads(original)["format"] == "impasto.technique.2"
    book.pack(PACK, ["border"])
    assert book.dump("border", pack=PACK) == original
    assert book.inspect_pack(PACK)["minHost"] == "0.20.0"
    for suffix in ("", ":" + PACK):
        topic, source = "tool:border" + suffix, "technique:border" + suffix
        page = reference(topic, source, root=tmp_path)
        card = page[topic]
        assert card == book.interface("border", pack=PACK if suffix else None)
        assert "actions" not in card and card["controls"] == RULES
        assert page[source]["example"] == EXAMPLE
        assert card["bindings"] == {
            "curve": "path",
            "width": "size",
            "tone": "color",
            "tip": "brush",
        }
        assert card["penControls"] == {"path": "curve", "color": "tone", "size": "width"}
        assert card["use"]["revision"] == saved["revision"]
        assert card["use"]["params"] == EXAMPLE
    assert book.catalog() == [saved]
    assert not saved.keys() & {"actions", "controls", "example", "bindings"}
    assert book.inspect_pack(PACK, details=True)["tools"] == [saved]
    with pytest.raises(ValueError, match="workspace"):
        reference("tool:border:../" + PACK, root=tmp_path)


def test_new_pins_survive_key_reordering_and_legacy_pins_are_unchanged(tmp_path):
    book = TechniqueBook(tmp_path)
    saved = publish(book)
    data = json.loads(book.dump("border"))
    reordered = json.dumps(data, sort_keys=True)
    assert book.install("reordered", reordered)["revision"] == saved["revision"]
    data["controls"]["width"]["maximum"] -= 1
    assert book.install("narrower", json.dumps(data))["revision"] != saved["revision"]
    old = book.save("legacy", [{"op": "fill", "color": "@ink"}], defaults={"ink": "red"})
    expected = (
        b'{"format":"impasto.technique.1","actions":[{"op":"fill","color":"@ink"}],'
        b'"description":"","defaults":{"ink":"red"}}'
    )
    assert book.dump("legacy") == expected
    assert old["revision"] == hashlib.sha256(expected).hexdigest()[:16]


def test_composed_aliases_never_shadow_an_authors_mark(tmp_path):
    book = TechniqueBook(tmp_path)
    publish(book)
    base = {
        "op": "stroke",
        "as": "part1_m0",
        "color": "#ff0000",
        "size": 4,
        "path": EXAMPLE["curve"],
    }
    use = book.interface("border")["use"]
    book.compose("mixed", [base, use])
    first, second, edge = book.expand("mixed")
    assert first["as"] != second["as"]
    assert edge["source"] == "$" + second["as"]
    assert len(book.use(Canvas(110, 100), "mixed")) == 3


def test_combine_pinned_brush_and_pack_then_remove_both_sources(tmp_path):
    book = TechniqueBook(tmp_path)
    saved = publish(book)
    book.pack(PACK, ["border"])
    use = {"op": "use", "name": "border", "revision": saved["revision"]}
    first = use | {"params": {"curve": "@arc", "tone": "#246777"}}
    second = use | {"pack": PACK, "params": {"curve": "@trail", "tone": "@accent"}}
    params = {"arc": EXAMPLE["curve"], "trail": [[8, 58], [56, 72], [99, 90]]}
    ws = Workspace(tmp_path)
    result = ws.create(
        "techniques/double.json",
        actions={
            "compose": [first, second],
            "defaults": {"width": 7},
            "example": params,
        },
    )
    card = book.interface("double")
    assert card["required"] == ["arc", "trail"]
    assert card["controls"]["accent"] == RULES["tone"]
    assert card["defaults"] == {"width": 7, "accent": "#264469", "tip": "ink"}
    assert "use" not in [a["op"] for a in book.describe("double", source=True)["actions"]]
    expected = Canvas(110, 100)
    book.use(expected, "border", {"curve": params["arc"], "tone": "#246777", "width": 7})
    book.use(expected, "border", {"curve": params["trail"], "width": 7})
    (tmp_path / "techniques/border.json").unlink()
    (tmp_path / PACK).unlink()
    other = TechniqueBook(tmp_path)
    actual = Canvas(110, 100)
    start = actual.version
    marks = other.use(actual, "double", card["use"]["params"], revision=result["revision"])
    assert len(marks) == 4
    np.testing.assert_array_equal(actual.read(), expected.read())
    assert actual.undo() == start
    assert not actual.read().any()


def test_authoring_examples_work_through_cli_and_mcp(tmp_path, monkeypatch, capsys):
    pytest.importorskip("mcp")
    from impasto.mcp_server import build

    monkeypatch.chdir(tmp_path)
    assert main(["reference", "authoring"]) == 0
    guide = json.loads(capsys.readouterr().out)["authoring"]
    assert main(["technique", "ink", "--json", json.dumps(guide["create"]["actions"])]) == 0
    first = json.loads(capsys.readouterr().out)
    assert main(["reference", "tool:ink"]) == 0
    card = json.loads(capsys.readouterr().out)["tool:ink"]
    variation = guide["compose"]["actions"]
    variation["compose"][0]["revision"] = first["revision"]
    assert main(["technique", "lined", "--json", json.dumps(variation)]) == 0
    expected = json.loads(capsys.readouterr().out)
    assert expected["defaults"] == ["tone", "width"]

    async def run():
        app = build(tmp_path)
        assert len(await app.list_tools()) == 8

        async def call(tool, **args):
            return (await app.call_tool(tool, args))[1]

        assert (await call("painting_reference", topics=["tool:ink"]))["tool:ink"] == card
        await call("create", project="ink.photomind", width=100, height=48, actions=[card["use"]])
        other = await call("create", **guide["compose"])
        assert other["revision"] == expected["revision"]
        await call("create", project=PACK, actions={"techniques": ["fine"]})
        topic = "tool:fine:" + PACK
        result = (await call("painting_reference", topics=[topic]))[topic]
        assert result["defaults"] == {"tone": "#326675", "width": 3}
        assert result["use"]["pack"] == PACK
        return result["use"] | {"params": card["use"]["params"]}

    use = asyncio.run(run())
    (tmp_path / "techniques/fine.json").unlink()
    ws = Workspace(tmp_path)
    base = ws.info("ink.photomind")["revision"]
    ws.apply("ink.photomind", base, [use])
    assert len(ws.open("ink.photomind").operations()) == 2


@pytest.mark.parametrize(
    "override",
    [
        {"tone": "teal"},
        {"tone": "#999"},
        {"tone": "#ffffffff!"},
        {"tip": "other"},
        {"width": True},
        {"width": 1},
        {"width": 31},
        {"width": 5.2},
    ],
)
def test_constraints_before_drawing_and_when_binding_literals(tmp_path, override):
    book = TechniqueBook(tmp_path)
    pin = publish(book)["revision"]
    doc = Canvas(110, 100)
    base = doc.version
    with pytest.raises(ValueError):
        book.use(doc, "border", EXAMPLE | override)
    assert doc.version == base and not doc.read().any()
    with pytest.raises(ValueError):
        book.compose(
            "invalid", [{"op": "use", "name": "border", "revision": pin, "params": override}]
        )
    assert not (tmp_path / "techniques/invalid.json").exists()


@pytest.mark.parametrize(
    "change",
    [
        {"controls": {"missing": {"type": "boolean"}}},
        {"controls": {"x": {"type": "number", "step": 3}}},
        {"controls": {"x": {"type": "number", "minimum": 4, "maximum": 3}}},
        {"controls": {"x": {"type": "integer", "maximum": True}}},
        {"controls": {"x": {"type": "string", "enum": ["a", "a"]}}},
        {"controls": {"x": {"type": "boolean", "enum": ["a"]}}},
        {"controls": {"x": {"title": "one\ntwo"}}},
        {"controls": {"x": {"type": "unknown"}}},
        {"controls": {"x": {"type": "boolean"}}, "defaults": {"x": 1}},
        {"controls": {"x": {"type": "boolean"}}, "example": {"x": "true"}},
        {"example": {}},
        {"example": {"x": "a" * 8193}},
        {"example": {"other": 1}},
    ],
)
def test_bad_interface_rejected_even_on_import(tmp_path, change):
    tool = {"actions": [{"op": "fill", "color": "@x"}]}
    with pytest.raises(ValueError):
        TechniqueBook.prepare(**tool, **change)
    data = {"format": "impasto.technique.2", "description": "", "defaults": {}, **tool, **change}
    with pytest.raises(ValueError):
        TechniqueBook(tmp_path).install("bad", json.dumps(data))
    assert not (tmp_path / "techniques").exists()


def test_unsafe_or_ambiguous_compositions_never_persist(tmp_path):
    book = TechniqueBook(tmp_path)
    use = {"op": "use", "name": "border", "revision": publish(book)["revision"]}
    for parts in (
        [use | {"revision": None}],
        [use | {"revision": "stale"}],
        [use | {"params": {"tone": "@bad-name"}}],
        [use | {"params": {"curve": ["@width"]}}],
        [use | {"params": {"tone": "@width"}}],
        [use | {"op": "save"}],
        [use, {"op": "save"}],
        [use] * 33,
    ):
        with pytest.raises(ValueError):
            book.compose("invalid", parts)
    with pytest.raises(ValueError):
        book.install(
            "invalid",
            json.dumps(
                {
                    "format": "impasto.technique.2",
                    "actions": [use],
                    "description": "",
                    "defaults": {},
                    "controls": RULES,
                }
            ),
        )
    assert not (tmp_path / "techniques/invalid.json").exists()


def test_no_background_discovery_and_single_read_per_run(tmp_path, monkeypatch):
    ws = Workspace(tmp_path)
    first = compact_reference()
    publish(ws.techniques)
    for i in range(101):
        (tmp_path / f"artist.brush{i}.pmpack").write_bytes(b"not opened")
    (tmp_path / "folder.pmpack").mkdir()
    other = tmp_path / "elsewhere"
    other.touch()
    os.link(other, tmp_path / "linked.pmpack")
    from impasto import tool_packs

    monkeypatch.setattr(tool_packs, "read", lambda *a, **kw: pytest.fail("unexpected package scan"))
    reads = []
    read = TechniqueBook._bytes

    def traced(path):
        reads.append(Path(path).name)
        return read(path)

    monkeypatch.setattr(TechniqueBook, "_bytes", staticmethod(traced))
    assert compact_reference() == first and not reads
    assert len(ws.techniques.packs(limit=100)) == 100 and not reads
    files = ws.techniques.pack_files()
    assert len(files) == 101 and all(f.startswith("artist.") for f in files)
    assert files[100:] == ws.techniques.packs(offset=100) and not reads
    step = ws.techniques.interface("border")["use"]
    reads.clear()
    rev = ws.create("art.photomind", 110, 100, actions=[step] * 20)["revision"]
    assert reads == ["border.json"]
    ws.techniques.save("border", [{"op": "fill", "color": "red"}], overwrite=True)
    with pytest.raises(ValueError, match="changed"):
        ws.apply("art.photomind", rev, [step])
    assert reads == ["border.json"] * 2
