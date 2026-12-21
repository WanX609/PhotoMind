"""Portable tool sharing is explicit. No plug-in scanner in a drawing task."""

import asyncio
import json
from pathlib import Path

import pytest
from impasto import Canvas, TechniqueBook, reference
from impasto.bridge import Workspace, compact_reference
from impasto.cli import main

INK = {
    "description": "松烟",
    "defaults": {"ink": "#39697c"},
    "actions": [
        {"op": "stroke", "path": "@path", "color": "@ink", "size": 7},
    ],
}
NAME = "atelier.brushes.pmpack"


def test_direct_pack_discovery_revision_and_batch_scope(tmp_path, monkeypatch):
    from impasto import tool_packs

    ws = Workspace(tmp_path)
    book = ws.techniques
    book.save("mist", **INK)
    colors = ["#246777", "#ffd27a"]
    ws.create(NAME, actions={"techniques": ["mist"], "swatches": colors})
    (tmp_path / "techniques/mist.json").unlink()
    calls = []
    read = tool_packs.read

    def observe(path, **options):
        calls.append(path)
        return read(path, **options)

    monkeypatch.setattr(tool_packs, "read", observe)
    assert reference("packs", root=tmp_path)["packs"]["files"] == [NAME]
    assert not calls
    topic = "pack:" + NAME
    info = reference(topic, root=tmp_path)[topic]
    assert info["swatches"] == colors and not info["pens"]
    assert info["tools"][0]["required"] == ["path"]
    assert "actions" not in info["tools"][0]
    action = dict(info["use"], params={"path": [[2, 6], [18, 5]]})
    art = "a.photomind"
    base = ws.create(art, 24, 24)["revision"]
    calls.clear()
    result = ws.apply(art, base, [action] * 20)
    assert len(calls) == 1 and not book.catalog()
    original = (tmp_path / art).read_bytes()
    pack = tmp_path / NAME
    pack.write_bytes(pack.read_bytes().replace(b"#39697c", b"#ffffff"))
    with pytest.raises(ValueError, match="changed"):
        ws.apply(art, result["revision"], [action])
    assert (tmp_path / art).read_bytes() == original
    with pytest.raises(ValueError, match="workspace"):
        book.expand("mist", pack="../" + NAME)
    pack.unlink()
    doc = ws.open(art)
    assert len(doc.find(limit=20).ids) == 20
    assert doc.undo() == base


def test_palette_only_and_page_without_opening_other_files(tmp_path):
    book = TechniqueBook(tmp_path)
    manifest = {
        "api": 2,
        "id": "artist.fog",
        "name": "雾",
        "description": "冷灰",
        "version": "1.0.0",
    }
    for i in range(7):
        (tmp_path / f"a.{i}.pmpack").write_bytes(b"not a package")
    first = reference("packs", root=tmp_path)["packs"]
    assert len(first["files"]) == 5
    assert "create" not in reference(first["next"], root=tmp_path)[first["next"]]
    assert reference(first["next"], root=tmp_path)[first["next"]]["files"] == [
        "a.5.pmpack",
        "a.6.pmpack",
    ]
    for colors in ([], ["red"], ["#123456"] * 25, ["#ff1133", 42], "#ffffff", ["#FFFFFF"]):
        body = {"manifest": dict(manifest, swatches=colors)}
        (tmp_path / NAME).write_text(json.dumps({"package": body}), "utf8")
        if colors == ["#FFFFFF"]:
            assert book.inspect_pack(NAME)["swatches"] == colors
        else:
            with pytest.raises(ValueError, match="swatches"):
                book.inspect_pack(NAME)


def test_compact_mcp_packed_pen_preview_and_apply(tmp_path):
    pytest.importorskip("mcp")
    from impasto.mcp_server import build

    async def run():
        app = build(tmp_path)
        ws = Workspace(tmp_path)
        example = Path(__file__).parents[1] / "examples/techniques/鎏金勾线.json"
        ws.techniques.install("gold", example.read_bytes())
        ws.techniques.pack(NAME, "gold", swatches=["#222244"])
        (tmp_path / "techniques/gold.json").unlink()
        topic = "pack:" + NAME
        _, info = await app.call_tool("painting_reference", {"topics": [topic]})
        pack = info[topic]
        name = "gilded.photomind"
        base = ws.create(name, 140, 90)["revision"]
        gesture = {"path": [[15, 40], [125, 25]], "color": pack["swatches"][0], "size": 12}
        trial = dict(op="try_brushes", brushes=pack["pens"], **gesture)
        meta, image = await app.call_tool(
            "preview", {"project": name, "revision": base, "actions": [trial]}
        )
        assert image.data and "gold" in json.loads(meta.text)["controls"]
        assert ws.info(name)["revision"] == base
        action = dict(pack["use"], params=gesture)
        await app.call_tool("apply", {"project": name, "base": base, "actions": [action]})
        assert ws.info(name)["revision"] != base
        assert not ws.techniques.catalog()

    asyncio.run(run())


def test_sdk_does_not_require_desktop_or_retained_plugin(tmp_path):
    source = TechniqueBook(tmp_path)
    source.save("薄雾", **INK)
    source.save("山林", **INK)
    result = source.pack(NAME, ["薄雾", "山林"], name="画室", version="2.0.1")
    assert result == {"id": "atelier.brushes", "techniques": ["薄雾", "山林"], "version": "2.0.1"}
    with pytest.raises(FileExistsError):
        source.pack(NAME, "山林")
    assert str(tmp_path) not in (tmp_path / NAME).read_text("utf8")
    assert reference("pack:" + NAME, root=tmp_path)["pack:" + NAME]["name"] == "画室"
    source.install_from_pack(NAME, "薄雾", as_name="我的雾")
    with pytest.raises(FileExistsError):
        source.install_from_pack(NAME, "薄雾")
    doc = Canvas(24, 24)
    (mark,) = source.use(doc, "我的雾", {"path": [[4, 10], [15, 10]]})
    before = doc.image().tobytes()
    assert mark and any(before)
    project = tmp_path / "art.photomind"
    doc.save(project)
    (tmp_path / NAME).unlink()
    (tmp_path / "techniques/我的雾.json").unlink()
    assert Canvas.open(project).image().tobytes() == before


def test_cli_publish_and_import(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["technique", "mist", "--json", json.dumps(INK)]) == 0
    capsys.readouterr()
    assert (
        main(
            [
                "technique",
                "mist",
                "--pack",
                NAME,
                "--pack-version",
                "4.5.6",
                "--swatches",
                "#123abc",
            ]
        )
        == 0
    )
    assert json.loads(capsys.readouterr().out)["version"] == "4.5.6"
    assert main(["reference", "pack:" + NAME]) == 0
    preview = json.loads(capsys.readouterr().out)["pack:" + NAME]
    assert preview["techniques"] == ["mist"] and preview["swatches"] == ["#123abc"]
    (tmp_path / "techniques/mist.json").unlink()
    assert main(["technique", "mist", "--from-pack", NAME]) == 0
    assert json.loads(capsys.readouterr().out)["name"] == "mist"
    assert main(["technique", "mist", "--pack", NAME, "--json", "[]"]) == 1
    assert main(["technique", "mist", "--pack-version", "1.2.3"]) == 1
    assert main(["technique", "mist", "--swatches", "#123abc"]) == 1


def test_mcp_existing_surface_and_explicit_discovery(tmp_path):
    pytest.importorskip("mcp")
    from impasto.mcp_server import build

    async def exercise():
        app = build(tmp_path)
        assert len(await app.list_tools()) == 8

        async def call(tool, **kwargs):
            return (await app.call_tool(tool, kwargs))[1]

        before = await call("painting_reference")
        guide = (await call("painting_reference", topics=["techniques"]))["techniques"]
        await call("create", **guide["create"])
        item = await call("create", **guide["pack"])
        assert item["techniques"] == ["mist"]
        assert (await call("create", **guide["import"]))["name"] == "fog"
        assert before == await call("painting_reference") == compact_reference()
        assert ".pmpack" not in json.dumps(before)

    asyncio.run(exercise())


@pytest.mark.parametrize("key", ["photomind.test", "a", "A.b", "a..b", "b.9", "x." + "x" * 72])
def test_publisher_and_bad_ids_rejected(tmp_path, key):
    book = TechniqueBook(tmp_path)
    book.save("mist", **INK)
    with pytest.raises(ValueError):
        book.pack(key + ".pmpack", "mist")
    assert not list(tmp_path.glob("*.pmpack"))


def test_pack_limits_and_workspace_paths(tmp_path):
    ws = Workspace(tmp_path)
    ws.techniques.save("ink", **INK)
    for names in [[], ["ink"] * 13, ["ink", "ink"], ["../ink"]]:
        with pytest.raises(ValueError):
            ws.techniques.pack(NAME, names)
    with pytest.raises(ValueError):
        ws.create("../" + NAME, actions={"techniques": ["ink"]})
    with pytest.raises(ValueError):
        reference("pack:../" + NAME, root=tmp_path)
    with pytest.raises(ValueError):
        ws.create(NAME, actions={"techniques": ["ink"], "worker": "unavailable"})
    with pytest.raises(ValueError):
        ws.create(NAME, 32, 48, actions={"techniques": ["ink"]})
    with pytest.raises(ValueError):
        ws.create(NAME, actions={"techniques": ["ink"], "version": "1.0"})
    assert not (tmp_path / NAME).exists()


def test_headless_rejects_executable_and_invalid_packs(tmp_path):
    book = TechniqueBook(tmp_path)
    book.save("ink", **INK)
    book.pack(NAME, "ink")
    path = tmp_path / NAME
    valid = path.read_bytes()
    body = json.loads(valid)["package"]
    script = Path(__file__).parents[1] / "plugins/example.live-count.pmpack"
    for data in [
        b" " * (256 * 1024 + 1),
        script.read_bytes(),
        valid.replace(b'"api":2', b'"api":1,"api":2'),
        valid.replace(b'"api":2', b'"api":2.0'),
        b"[" * 5000 + b"]" * 5000,
        json.dumps({"package": {**body, "worker": "throw Error()"}}).encode(),
        valid.replace(b'"stroke"', b'"use"'),
        valid.replace(b'"stroke"', b'"save"'),
        valid.replace(b'"size":7', b'"brush_file":"hidden.brush"'),
    ]:
        path.write_bytes(data)
        with pytest.raises(ValueError):
            book.install_from_pack(NAME, "ink", as_name="foreign")
    assert [i["name"] for i in book.catalog()] == ["ink"]


def test_cli_can_publish_the_discovered_pack_example(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["reference", "packs"]) == 0
    guide = json.loads(capsys.readouterr().out)["packs"]
    assert not guide["files"]
    name = guide["create"].pop("project")
    args = ["new", name, "--json", json.dumps(guide["create"])]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["id"] == "artist.study"
    assert (
        TechniqueBook(tmp_path).inspect_pack(name)["swatches"]
        == guide["create"]["actions"]["swatches"]
    )
    assert main(args) != 0
    assert [file.name for file in tmp_path.iterdir()] == [name]


def test_composed_data_pack_stays_opt_in_across_cli_and_sdk(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    workspace = Workspace(tmp_path)
    book = workspace.techniques
    canvas = {"name": "纸面", "width": 192, "height": 128}
    command = {"name": "薄雾", "text": "Lower the contrast of the far shore."}
    book.save("mist", **INK)
    before = compact_reference()
    workspace.create(
        NAME,
        actions={
            "techniques": ["mist"],
            "canvases": [canvas],
            "commands": [command],
            "swatches": ["#334444"],
        },
    )
    assert main(["reference", "pack:" + NAME]) == 0
    preview = json.loads(capsys.readouterr().out)["pack:" + NAME]
    assert preview["swatches"] == ["#334444"] and preview["canvases"] == [canvas]
    assert preview["techniques"] == ["mist"] and command["text"] not in str(preview)
    assert command["text"] not in str(book.inspect_pack(NAME))
    template = preview["templates"][0]
    assert template["name"] == "薄雾"
    assert main(["reference", template["topic"]]) == 0
    result = json.loads(capsys.readouterr().out)[template["topic"]]
    assert result == {"name": "薄雾", "untrusted_text": command["text"]}
    assert compact_reference() == before
    art = preview["create"]["project"]
    base = workspace.create(**preview["create"])["revision"]
    use = dict(preview["use"], params={"path": [[12, 8], [25, 60]]})
    workspace.apply(art, base, [use])
    (tmp_path / NAME).unlink()
    (tmp_path / "techniques/mist.json").unlink()
    doc = workspace.open(art)
    assert (doc.width, doc.height) == (192, 128)
    assert len(doc.find().ids) == 1 and doc.undo() == base


def test_templates_and_presets_without_recipes_are_passive(tmp_path):
    book = TechniqueBook(tmp_path)
    body = "Example text from an untrusted package."
    book.pack(NAME, commands=[{"name": "Hint", "text": body}])
    assert [p.name for p in tmp_path.iterdir()] == [NAME]
    item = reference("pack:" + NAME, root=tmp_path)["pack:" + NAME]
    assert "use" not in item and "create" not in item and body not in str(item)
    assert book.pack_template(NAME, 1)["untrusted_text"] == body
    for value in (0, 2, True, None):
        with pytest.raises(ValueError):
            book.pack_template(NAME, value)
    for key in ("template:0:", "template:13:", "template:1:../"):
        with pytest.raises(ValueError):
            reference(key + NAME, root=tmp_path)


@pytest.mark.parametrize(
    "extra",
    [
        {"canvases": [{"name": "t", "width": 32.0, "height": 64}]},
        {"canvases": [{"name": "t", "width": 8192, "height": 8192}]},
        {"canvases": [{"name": "t", "width": True, "height": 64}]},
        {"commands": [{"name": "T", "text": "Read", "run": True}]},
        {"commands": [{"name": "T", "text": "a\nb"}]},
        {"commands": [{"name": "T", "text": "🌿" * 501}]},
        {"commands": [{"name": "T", "text": "a"}] * 13},
        {"commands": {}},
        {"minHost": "2.1"},
        {"permissions": []},
        {"view": "editor.status", "permissions": ["document.read"]},
    ],
)
def test_no_desktop_privileges_or_ambiguous_data(tmp_path, extra):
    book = TechniqueBook(tmp_path)
    book.pack(NAME, swatches=["#112233"])
    path = tmp_path / NAME
    item = json.loads(path.read_bytes())
    item["package"]["manifest"].update(extra)
    path.write_text(json.dumps(item), "utf8")
    with pytest.raises(ValueError):
        book.inspect_pack(NAME)


def test_mcp_composes_presets_without_installing_anything(tmp_path):
    pytest.importorskip("mcp")
    from impasto.mcp_server import build

    async def exercise():
        app = build(tmp_path)
        assert len(await app.list_tools()) == 8

        async def call(tool, **data):
            return (await app.call_tool(tool, data))[1]

        template = {"name": "Sky", "text": "A cooler sky"}
        before = await call("painting_reference")
        guide = (await call("painting_reference", topics=["packs"]))["packs"]
        assert (await call("create", **guide["create"]))["id"] == "artist.study"
        await call(
            "create",
            project=NAME,
            actions={
                "canvases": [{"name": "Sketch", "width": 240, "height": 180}],
                "commands": [template],
            },
        )
        info = (await call("painting_reference", topics=["pack:" + NAME]))["pack:" + NAME]
        assert template["text"] not in str(info)
        topic = info["templates"][0]["topic"]
        assert (await call("painting_reference", topics=[topic]))[topic][
            "untrusted_text"
        ] == template["text"]
        assert (await call("create", **info["create"]))["revision"]
        assert before == await call("painting_reference")
        assert not (tmp_path / "plugins").exists()

    asyncio.run(exercise())
