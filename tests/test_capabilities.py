"""Headless consumers only see opt-in, revision-pinned painting data."""

import asyncio
import json
import os

import pytest
from impasto import Canvas, TechniqueBook, reference
from impasto.bridge import Workspace, compact_reference
from impasto.cli import main


def share(folder, n=1, color="#663311", *, change=None):
    key = f"sample.palette-{n:03d}"
    row = {
        "api": 1,
        "id": key,
        "name": "水墨 " + str(n),
        "version": "1.0.0",
        "tools": ["wash"],
        "colors": 1,
        "canvases": 1,
    }
    body = {
        "manifest": {
            "api": 2,
            "id": "shared.p1",
            "version": row["version"],
            "name": row["name"],
            "description": key,
            "canvases": [{"name": "Study", "width": 40, "height": 20}],
            "swatches": [color],
        },
        "techniques": {
            "wash": {
                "format": "impasto.technique.1",
                "description": "Ink",
                "defaults": {},
                "actions": [{"op": "fill", "color": color}],
            }
        },
    }
    if change:
        change(body)
    file = folder / f"shared-{key}.jsonl"
    file.write_text(json.dumps(row) + "\n" + json.dumps({"package": body}), encoding="utf8")
    return file


@pytest.fixture
def library(tmp_path, monkeypatch):
    folder = tmp_path / "AgentLibrary"
    folder.mkdir()
    monkeypatch.setenv("PHOTOMIND_AGENT_LIBRARY", str(folder))
    return folder


def test_default_discovery_reads_only_the_users_published_directory(tmp_path, monkeypatch):
    monkeypatch.delenv("PHOTOMIND_AGENT_LIBRARY", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    profile = tmp_path / "PhotoMind"
    for folder in (profile / "plugins", tmp_path / "AgentLibrary"):
        folder.mkdir(parents=True)
        share(folder, 2)
    book = TechniqueBook(tmp_path)
    assert book.capabilities() == {"found": []}
    published = profile / "AgentLibrary"
    published.mkdir()
    share(published)
    results = [r["inspect"] for r in book.capabilities()["found"]]
    assert results == (["pack:shared:sample.palette-001"] if os.name == "nt" else [])


def test_100_entries_do_not_change_default_discovery_or_parse_bodies(
    tmp_path, library, monkeypatch
):
    from impasto import _capabilities, tool_packs

    before = compact_reference()
    book = TechniqueBook(tmp_path)
    book.save("wash", [{"op": "fill", "color": "red"}])
    book.pack("sample.wash.pmpack", ["wash"])
    for i in range(100):
        share(library, i)
    with monkeypatch.context() as guard:
        guard.setattr(_capabilities, "_directory", lambda: pytest.fail("scanned at startup"))
        assert compact_reference() == before
        assert book.packs() == ["sample.wash.pmpack"]
        assert len(book.catalog()) == 1
    monkeypatch.setattr(tool_packs, "decode", lambda *a, **k: pytest.fail("opened payload"))
    topic = "capabilities:WASH"
    found = []
    while topic:
        page = reference(topic, root=tmp_path)[topic]
        assert 0 < len(page["found"]) <= 5
        found.extend(r["inspect"] for r in page["found"])
        topic = page.get("next")
    assert len(set(found)) == 102
    assert found[-2:] == ["tool:wash", "pack:sample.wash.pmpack"]
    assert book.capabilities("水墨 87")["found"][0]["inspect"] == "pack:shared:sample.palette-087"


def test_change_revocation_and_explicit_copy_across_projects(tmp_path, library):
    path = share(library)
    book = TechniqueBook(tmp_path)
    pack = "shared:sample.palette-001"
    use = book.interface("wash", pack=pack)["use"]
    assert use["pack"] == pack and use["revision"]
    ws = Workspace(tmp_path)
    ws.create("paper.photomind", 40, 20, actions=[use])
    book.compose("saved", [use])
    share(library, color="#eeeeff")
    with pytest.raises(ValueError, match="revision|changed"):
        ws.create("changed.photomind", 40, 20, actions=[use])
    path.unlink()
    assert book.capabilities("palette") == {"found": []}
    with pytest.raises((ValueError, FileNotFoundError)):
        book.interface("wash", pack=pack)
    # An intentional, independent copy and prior work stay editable.
    assert book.use(Canvas(40, 20), "saved")
    assert ws.open("paper.photomind").width == 40


def test_cli_and_mcp_share_the_same_headless_reference(tmp_path, library, monkeypatch, capsys):
    share(library)
    monkeypatch.chdir(tmp_path)
    topic = "capabilities:水墨"
    assert main(["reference", topic]) == 0
    result = json.loads(capsys.readouterr().out)
    item = result[topic]["found"][0]["inspect"]
    detail = reference(item)[item]
    assert detail["swatches"] == ["#663311"] and detail["create"]["width"] == 40
    pytest.importorskip("mcp")
    from impasto.mcp_server import build

    async def run():
        server = build(tmp_path)
        assert len(await server.list_tools()) == 8

        async def lookup(name):
            return (await server.call_tool("painting_reference", {"topics": [name]}))[1]

        assert await lookup(topic) == result
        assert (await lookup(item))[item] == detail
        await server.call_tool("create", {**detail["create"], "actions": [detail["use"]]})

    asyncio.run(run())
    assert (tmp_path / "art.photomind").is_file()


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p.update(worker="function render(){}"),
        lambda p: p["manifest"].update(permissions=["project.read"]),
        lambda p: p["manifest"].update(commands=[{"name": "private", "text": "private"}]),
        lambda p: p["manifest"].update(description="wrong.id"),
    ],
)
def test_invalid_body_is_never_used(tmp_path, library, change):
    share(library, change=change)
    book = TechniqueBook(tmp_path)
    with pytest.raises(ValueError):
        book.inspect_pack("shared:sample.palette-001")


def test_unavailable_optional_library_does_not_hide_workspace(tmp_path, monkeypatch):
    book = TechniqueBook(tmp_path)
    book.save("local", [{"op": "fill", "color": "red"}])
    book.pack("personal.ink.pmpack", ["local"])
    (tmp_path / "oversize.pmpack").write_bytes(b"x" * (256 * 1024 + 1))
    (tmp_path / "empty.pmpack").touch()
    (book._directory / "large.json").write_bytes(b"x" * (128 * 1024 + 1))
    monkeypatch.setenv("PHOTOMIND_AGENT_LIBRARY", "relative")
    assert [r["inspect"] for r in book.capabilities()["found"]] == [
        "tool:local",
        "pack:personal.ink.pmpack",
    ]
    with pytest.raises(ValueError, match="Agent library"):
        book.inspect_pack("shared:sample.palette-001")


def test_invalid_summary_is_not_advertised(tmp_path, library):
    book = TechniqueBook(tmp_path)
    for n, updates in enumerate(
        [
            {"version": "latest"},
            {"version": "3.1.2147483648"},
            {"tools": ["blue", "BLUE"]},
            {"tools": [], "canvases": 0, "colors": 0},
        ]
    ):
        path = share(library, n)
        line, body = path.read_bytes().split(b"\n", 1)
        path.write_bytes(json.dumps(json.loads(line) | updates).encode() + b"\n" + body)
    path = share(library, 4)
    path.write_bytes(path.read_bytes().split(b"\n", 1)[0] + b"\n")
    assert book.capabilities() == {"found": []}


def test_ignores_bad_headers_and_respects_process_opt_out(tmp_path, library, monkeypatch):
    share(library)
    share(library, 2).write_bytes(b"{}" * 20000)
    share(library, 3).write_bytes(b"\xff\n")
    share(library, 4).write_bytes(b'{"id":"bad","id":2}\n')
    book = TechniqueBook(tmp_path)
    assert len(book.capabilities()["found"]) == 1
    for bad in ["../sample.palette-001", "a:b", r"..\x.y", "", "no.such/id"]:
        with pytest.raises(ValueError):
            book.inspect_pack("shared:" + bad)
    monkeypatch.setenv("PHOTOMIND_AGENT_LIBRARY", "")
    assert book.capabilities() == {"found": []}
    with pytest.raises(ValueError):
        book.inspect_pack("shared:sample.palette-001")
