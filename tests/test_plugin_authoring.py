"""Extension authors can check API 2 payloads without starting PhotoMind."""

import json
from pathlib import Path

import pytest
from impasto import TechniqueBook

from scripts.pack_plugin import build, companion, compare_release, init_source, inspect_source

PLUGINS = Path(__file__).parents[1] / "plugins"
SOURCE = PLUGINS / "live-count"


def write_source(root, **edits):
    manifest = json.loads((SOURCE / "manifest.json").read_bytes())
    manifest.update(edits)
    (root / "manifest.json").write_text(json.dumps(manifest), "utf8")
    (root / "worker.js").write_text("function render(){return {text:'ok'}}", "utf8")
    return manifest


@pytest.mark.parametrize("stem", ["live-count", "print-size", "project-info"])
def test_packed_worker_has_source_parity(stem):
    source = PLUGINS / stem
    name = "example." + stem
    current = json.loads((PLUGINS / (name + ".pmpack")).read_bytes())
    envelope = json.loads(build(source))
    payload = envelope["package"]
    assert payload == current["package"]
    assert payload["manifest"]["id"] == name
    assert "$schema" not in payload["manifest"]
    assert payload["worker"] == (source / "worker.js").read_text("utf8")
    assert "signature" not in current


def test_catalog_is_the_single_official_package_list():
    import re

    catalog = json.loads((PLUGINS / "catalog.json").read_bytes())
    assert sorted(row["id"] for row in catalog) == sorted(
        p.stem for p in PLUGINS.glob("photomind.*.pmpack")
    )
    for row in catalog:
        assert re.fullmatch(r"PhotoMind-[A-Za-z0-9-]+", row["repository"])
        assert row["name"] and row["description"]


def test_directory_matches_downloadable_examples():
    import re

    directory = json.loads((PLUGINS / "directory.json").read_bytes())
    entries = directory["plugins"]
    assert directory["api"] == 1 and len(entries) <= 128
    assert len({row["id"] for row in entries}) == len(entries)
    local = set()
    for row in entries:
        assert set(row) == {"name", "id", "description", "repository"}
        assert re.fullmatch(
            r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9][a-zA-Z0-9._-]{0,99}", row["repository"]
        )
        if row["repository"] != "WanX609/PhotoMind":
            continue
        local.add(row["id"])
        path = PLUGINS / (row["id"] + ".pmpack")
        envelope = json.loads(path.read_bytes())
        manifest = envelope["package"]["manifest"] if "package" in envelope else envelope
        assert all(row[key] == manifest[key] for key in ("id", "name", "description"))
    assert {p.stem for p in PLUGINS.glob("example.*.pmpack")} <= local


def test_color_only_extension(tmp_path):
    colors = ["#006677", "#ECEACD"]
    data = {
        "api": 2,
        "id": "studio.ink",
        "version": "1.0.0",
        "name": "墨",
        "description": "色板",
        "swatches": colors,
    }
    (tmp_path / "manifest.json").write_text(json.dumps(data), "utf8")
    (tmp_path / "studio.ink.pmpack").write_bytes(build(tmp_path))
    assert TechniqueBook(tmp_path).inspect_pack("studio.ink.pmpack")["swatches"] == colors


@pytest.mark.parametrize(
    "name,view",
    [("photomind.collaboration", "live.workspace"), ("photomind.shortcuts", "settings.shortcuts")],
)
def test_official_release_fixtures(name, view, tmp_path):
    # Source parity is tested in each standalone plugin repository. The host
    # must still accept its released manifest and reproduce the same payload.
    package = json.loads((PLUGINS / (name + ".pmpack")).read_bytes())
    assert package["signature"]
    payload = package["package"]
    assert payload["manifest"]["id"] == name
    assert payload["manifest"]["view"] == view
    (tmp_path / "manifest.json").write_text(json.dumps(payload["manifest"]), "utf8")
    (tmp_path / "worker.js").write_text(payload["worker"], "utf8")
    assert json.loads(build(tmp_path))["package"] == payload


def test_editor_schema_tracks_examples_and_privileges():
    schema = pytest.importorskip("jsonschema")
    model = json.loads((PLUGINS / "manifest.schema.json").read_bytes())
    schema.Draft202012Validator.check_schema(model)
    validator = schema.Draft202012Validator(model)
    for manifest in PLUGINS.glob("*/manifest.json"):
        validator.validate(json.loads(manifest.read_bytes()))
    example = json.loads((SOURCE / "manifest.json").read_bytes())
    assert not validator.is_valid({**example, "permissions": ["live.read", "live.layers"]})
    assert not validator.is_valid(
        {**example, "view": "live.workspace", "permissions": ["live.read", "live.stop"]}
    )
    settings = {**example, "view": "settings.shortcuts", "permissions": ["shortcuts.configure"]}
    assert validator.is_valid(settings)
    assert not validator.is_valid({**settings, "permissions": ["live.read"]})
    assert not validator.is_valid({**settings, "view": "live.workspace"})
    editor = {
        **example,
        "view": "editor.status",
        "permissions": ["document.read"],
        "minHost": "0.19.0",
    }
    assert validator.is_valid(editor)
    assert not validator.is_valid({**editor, "permissions": ["live.read"]})
    assert not validator.is_valid({**editor, "minHost": "1.0"})
    assert not validator.is_valid({**editor, "view": "live.workspace"})


def test_slot_contract_matches_host_and_schema(tmp_path):
    slots = json.loads((PLUGINS / "slots.json").read_bytes())
    model = json.loads((PLUGINS / "manifest.schema.json").read_bytes())
    assert set(model["properties"]["view"]["enum"]) == set(slots)
    validator = pytest.importorskip("jsonschema").Draft202012Validator(model)
    for view, rule in slots.items():
        assert 0 < rule["limit"] <= 3
        grants = [rule["required"], *rule.get("optional", [])]
        manifest = write_source(tmp_path, view=view, permissions=grants)
        validator.validate(manifest)
        assert inspect_source(build(tmp_path))["permissions"] == grants
        for extra in [*rule.get("publisher", []), "unknown"]:
            rejected = write_source(tmp_path, view=view, permissions=[*grants, extra])
            assert not validator.is_valid(rejected)
            with pytest.raises(ValueError, match="permission"):
                build(tmp_path)


@pytest.mark.parametrize("kind", ["data", "live.status", "editor.status", "editor.panel"])
def test_starter_and_machine_readable_inspection(tmp_path, kind):
    source = tmp_path / "atelier"
    init_source(source, "atelier.ink", kind)
    raw = build(source)
    info = inspect_source(raw)
    assert info["bytes"] == len(raw) and info["id"] == "atelier.ink"
    assert info["headless"] == (kind == "data")
    assert info["view"] == (None if kind == "data" else kind)
    assert "render(" not in str(info)
    assert (source / "manifest.schema.json").read_bytes() == (
        PLUGINS / "manifest.schema.json"
    ).read_bytes()
    if kind == "data":
        file = tmp_path / "atelier.ink.pmpack"
        file.write_bytes(raw)
        assert TechniqueBook(tmp_path).inspect_pack(file.name)["canvases"][0]["width"] == 1800
    else:
        assert "import('./api')" in (source / "worker.js").read_text("utf8")
    with pytest.raises(FileExistsError):
        init_source(source, "atelier.ink", kind)
    assert build(source) == raw
    invalid = tmp_path / "not-created"
    with pytest.raises(ValueError):
        init_source(invalid, "photomind.invalid", kind)
    assert not invalid.exists()


def test_tool_only_source_interoperates_with_headless_engine(tmp_path):
    book = TechniqueBook(tmp_path)
    book.save("石纹", [{"op": "stroke", "path": "@path", "size": 6, "color": "red"}])
    manifest = write_source(tmp_path, id="atelier.stone")
    for key in ("view", "permissions"):
        manifest.pop(key)
    (tmp_path / "manifest.json").write_text(json.dumps(manifest), "utf8")
    output = tmp_path / "atelier.stone.pmpack"
    output.write_bytes(build(tmp_path))
    assert b"render(" not in output.read_bytes()
    assert book.inspect_pack(output.name)["techniques"] == ["石纹"]
    assert book.install_from_pack(output.name, "石纹", as_name="质感")["name"] == "质感"


def test_release_diff_reports_visible_changes_without_payloads(tmp_path):
    write_source(tmp_path, version="1.8.0", view="editor.status", permissions=["document.read"])
    old = tmp_path / "old.pmpack"
    book = TechniqueBook(tmp_path)
    book.save("ink", [{"op": "fill", "color": "red"}])
    old.write_bytes(build(tmp_path))
    with pytest.raises(ValueError, match="increase"):
        compare_release(build(tmp_path), old)
    write_source(tmp_path, version="1.10.0", view="editor.panel", permissions=["document.read"])
    book.save("ink", [{"op": "fill", "color": "blue"}], overwrite=True)
    book.save("fog", [{"op": "fill", "color": "gray"}])
    info = compare_release(build(tmp_path), old)
    assert info["previousView"] == "editor.status"
    assert info["requiresReenable"] and info["addedPermissions"] == []
    assert info["changedTechniques"] == ["ink"] and info["addedTechniques"] == ["fog"]
    assert "render(" not in str(info) and "fill" not in str(info)
    write_source(tmp_path, version="2.0.0", view="editor.status", permissions=["document.read"])
    assert not compare_release(build(tmp_path), old)["requiresReenable"]
    write_source(
        tmp_path, version="2.0.0", view="live.workspace", permissions=["live.read", "live.layers"]
    )
    diff = compare_release(build(tmp_path), old)
    assert diff["addedPermissions"] == ["live.layers", "live.read"]
    assert diff["removedPermissions"] == ["document.read"] and diff["requiresReenable"]


@pytest.mark.parametrize("parameterized", [False, True])
def test_author_checks_agree_with_agent_revisions(tmp_path, parameterized, monkeypatch):
    import sys

    from scripts.pack_plugin import main

    # Reformatting a saved tool must not silently invalidate a pinned Agent call.
    write_source(tmp_path, version="1.0.0")
    book = TechniqueBook(tmp_path)
    args = {"example": {"color": "blue"}} if parameterized else {}
    first = book.save("ink", [{"op": "fill", "color": "@color"}], **args)
    old = tmp_path / "old.pmpack"
    old.write_bytes(build(tmp_path))
    second = book.save("ink", [{"color": "@color", "op": "fill"}], overwrite=True, **args)
    changed = first["revision"] != second["revision"]
    assert changed is not parameterized

    monkeypatch.setattr(sys, "argv", ["pack_plugin", str(tmp_path), str(old), "--check"])
    if changed:
        with pytest.raises(SystemExit) as error:
            main()
        assert error.value.code == 2
    else:
        main()
    write_source(tmp_path, version="1.0.1")
    report = compare_release(build(tmp_path), old)
    assert report["changedTechniques"] == (["ink"] if changed else [])


def test_release_diff_checks_the_suggested_call(tmp_path, monkeypatch):
    import sys

    from scripts.pack_plugin import main

    write_source(tmp_path, version="1.0.0")
    book = TechniqueBook(tmp_path)
    for name in ("ink", "mist"):
        book.save(name, [{"op": "fill", "color": "red"}])
    envelope = json.loads(build(tmp_path))
    tools = envelope["package"]["techniques"]
    envelope["package"]["techniques"] = dict(reversed(tools.items()))
    old = tmp_path / "old.pmpack"
    old.write_text(json.dumps(envelope), encoding="utf8")
    monkeypatch.setattr(sys, "argv", ["pack_plugin", str(tmp_path), str(old), "--check"])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    write_source(tmp_path, version="1.0.1")
    report = compare_release(build(tmp_path), old)
    assert report["firstTechniqueChanged"] and not report["changedTechniques"]


def test_release_diff_rejects_bad_references(tmp_path):
    write_source(tmp_path, id="studio.one")
    raw = build(tmp_path)
    old = tmp_path / "old.pmpack"
    write_source(tmp_path, id="studio.two")
    old.write_bytes(build(tmp_path))
    with pytest.raises(ValueError, match="different plugin id"):
        compare_release(raw, old)
    for data in (b"{}", b'{"package": {}, "package":{}}', b" " * (256 * 1024 + 1)):
        old.write_bytes(data)
        with pytest.raises(ValueError):
            compare_release(raw, old)


def test_mixed_plugin_companion_is_pure_data_and_preserves_pins(tmp_path):
    from impasto import reference

    book = TechniqueBook(tmp_path)
    write_source(tmp_path, commands=[{"name": "demo", "text": "private template"}])
    with pytest.raises(ValueError, match="no techniques"):
        companion(build(tmp_path))
    example = {"path": [[3, 4], [26, 8]]}
    saved = book.save(
        "笔", [{"op": "stroke", "path": "@path", "size": 6, "color": "red"}], example=example
    )
    book.save("纸", [{"op": "fill", "color": "white"}])
    original = build(tmp_path)
    (tmp_path / "source.pmpack").write_bytes(original)
    with pytest.raises(ValueError, match="data-only"):
        book.inspect_pack("source.pmpack")
    name, data = companion(original)
    assert companion(original) == (name, data)
    assert b"private template" not in data and b"worker" not in data
    (tmp_path / name).write_bytes(data)
    info = reference("pack:" + name, root=tmp_path)["pack:" + name]
    assert info["id"].startswith("shared.") and info["techniques"] == ["笔", "纸"]
    assert info["use"] == book.interface("笔", pack=name)["use"]
    assert info["use"]["revision"] == saved["revision"] and info["use"]["params"] == example
    assert book.dump("纸") == book.dump("纸", pack=name)


def test_agent_export_matches_shared_data_and_keeps_tools_only_compatible(tmp_path):
    from impasto import reference

    write_source(
        tmp_path,
        commands=[{"name": "draft", "text": "private template"}],
        swatches=["#FCFEFA"],
        canvases=[{"name": "Paper", "width": 80, "height": 60}],
    )
    book = TechniqueBook(tmp_path)
    raw = build(tmp_path)
    assert not inspect_source(raw)["headless"]
    assert inspect_source(raw)["agentData"] == ["swatches", "canvases"]
    with pytest.raises(ValueError, match="no techniques"):
        companion(raw)
    first, data = companion(raw, agent_data=True)
    (tmp_path / first).write_bytes(data)
    info = reference("pack:" + first, root=tmp_path)["pack:" + first]
    assert info["swatches"] == ["#FCFEFA"] and info["create"]["height"] == 60
    saved = book.save("spot", [{"op": "fill", "color": "#665544"}])
    raw = build(tmp_path)
    assert inspect_source(raw)["agentData"] == ["techniques", "swatches", "canvases"]
    only, tools = companion(raw)
    both, exported = companion(raw, agent_data=True)
    assert len({first, only, both}) == 3
    assert b"swatches" not in tools and b"canvases" not in tools
    assert all(
        word not in exported
        for word in (b"worker", b"commands", b"permissions", b"private template")
    )
    for path, body in [(only, tools), (both, exported)]:
        (tmp_path / path).write_bytes(body)
        assert book.interface("spot", pack=path)["use"]["revision"] == saved["revision"]
    assert book.dump("spot", pack=only) == book.dump("spot", pack=both)


def test_agent_export_rejects_view_and_command_only_plugins(tmp_path):
    write_source(tmp_path, commands=[{"name": "draft", "text": "private"}])
    raw = build(tmp_path)
    assert inspect_source(raw)["agentData"] == []
    with pytest.raises(ValueError, match="no techniques"):
        companion(raw, agent_data=True)


def test_long_example_stays_out_of_inventory(tmp_path):
    book = TechniqueBook(tmp_path)
    book.save(
        "ink",
        [{"op": "stroke", "path": "@path", "size": 5, "color": "red"}],
        example={"path": [[x, 1] for x in range(140)]},
    )
    pack = "artist.ink.pmpack"
    book.pack(pack, "ink")
    info = book.inspect_pack(pack, details=True)
    assert info["use"]["params"] == {} and info["exampleAt"] == info["inspect"]
    assert len(book.interface("ink", pack=pack)["use"]["params"]["path"]) == 140


@pytest.mark.parametrize(
    "bad",
    [
        {"view": "settings.shortcuts", "permissions": ["live.read"]},
        {"view": "settings.shortcuts", "permissions": ["shortcuts.configure", "live.read"]},
        {"view": "live.workspace", "permissions": ["shortcuts.configure", "live.read"]},
        {"api": 2.0},
        {"version": "2.0"},
        {"minHost": "2147483648.0.0"},
        {"minHost": None},
        {"view": "editor.status", "permissions": ["live.read"]},
        {"view": "live.status", "permissions": ["document.read"]},
        {"id": "a/b"},
        {"name": "bad\nname"},
        {"view": "always"},
        {"swatches": ["#abc"]},
        {"swatches": ["#aabbcc;"]},
        {"swatches": ["#00aacc"] * 25},
        {"permissions": []},
        {"permissions": ["live.read", "live.read"]},
        {"permissions": ["live.read", "live.layers"]},
        {"view": "live.workspace", "permissions": ["live.read", "project.open"]},
        {"liveEditor": True},
        {"canvases": [{"name": "巨幅", "width": 8000, "height": 8000}]},
        {"commands": [{"name": "test", "text": "x", "execute": True}]},
    ],
)
def test_pack_rejects_invalid_manifest(tmp_path, bad):
    write_source(tmp_path, **bad)
    with pytest.raises(ValueError):
        build(tmp_path)


def test_malformed_sources_fail_before_output(tmp_path):
    write_source(tmp_path)
    for text in ("", "x" * (96 * 1024 + 1)):
        (tmp_path / "worker.js").write_text(text, "utf8")
        with pytest.raises(ValueError, match="worker"):
            build(tmp_path)
    (tmp_path / "manifest.json").write_text('{"api":1,"api":2}', "utf8")
    with pytest.raises(ValueError, match="duplicate"):
        build(tmp_path)
