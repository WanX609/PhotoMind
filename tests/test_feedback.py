import asyncio
import json

import pytest
from impasto import Canvas, ConflictError, Snapshot
from impasto.bridge import Workspace
from impasto.mcp_server import CORE, build
from PIL import Image


def test_save_feedback(tmp_path):
    c = Canvas(80, 50)
    path = tmp_path / "edit.impasto"
    assert c.save(path) is None
    start = c.version
    c.stroke([(25, 32)], "red", 5)
    c.stroke([(52, 33)], "blue", 4)
    pair = c.save(path, feedback="changes", since=start)
    assert pair == c.review_changes(start)[1]
    assert c.save(path, feedback="preview", size=40).size == (40, 25)
    with pytest.raises(ValueError):
        c.save(path, feedback="invalid")
    assert Canvas.open(path).version == c.version


def test_cli_feedback(tmp_path):
    from impasto.cli import main

    p = tmp_path / "painting.impasto"
    img = tmp_path / "changes.png"
    c = Canvas(64, 64)
    c.save(p)
    args = [
        "apply",
        str(p),
        "--base",
        c.version,
        "--changes",
        str(img),
        "--json",
        '[{"op":"fill","color":"blue"}]',
    ]
    assert main(args) == 0
    assert img.read_bytes().startswith(b"\x89PNG")
    args[3] = Canvas.open(p).version
    assert main(args) == 1 and Canvas.open(p).version == args[3]


@pytest.mark.parametrize(
    ("error", "message"),
    [(OSError("full"), "full"), (ValueError("encoder"), "encoder"), (MemoryError(), "MemoryError")],
)
def test_cli_apply_keeps_saved_revision_when_png_fails(
    tmp_path, capsys, monkeypatch, error, message
):
    from impasto.cli import main

    def fail(*args, **kwargs):
        raise error

    path = tmp_path / "paint.photomind"
    out = tmp_path / "proof.png"
    c = Canvas(32, 16)
    c.save(path)
    args = ["apply", str(path), "--base", c.version, "--preview", str(out)]
    with monkeypatch.context() as m:
        m.setattr(Image.Image, "save", fail)
        assert main([*args, "--json", '[{"op":"fill","color":"red"}]']) == 0
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    saved = Canvas.open(path)
    assert result["revision"] == saved.version != c.version
    assert saved.sample(0, 0) == (255, 0, 0, 255)
    assert result["feedback_error"] == message and not captured.err
    assert "output" not in result and not out.exists() and not list(tmp_path.glob("*.tmp"))


def test_cli_apply_still_fails_before_commit(tmp_path, capsys, monkeypatch):
    from impasto.cli import main

    def fail(*args, **kwargs):
        raise ValueError("render failed")

    path = tmp_path / "paint.photomind"
    out = tmp_path / "proof.png"
    c = Canvas(32, 16)
    c.save(path)
    args = ["apply", str(path), "--base", c.version, "--preview", str(out)]
    monkeypatch.setattr(Canvas, "_feedback", fail)
    assert main([*args, "--json", '[{"op":"fill","color":"red"}]']) == 1
    captured = capsys.readouterr()
    assert not captured.out and json.loads(captured.err)["message"] == "render failed"
    assert Canvas.open(path).version == c.version and not out.exists()


def test_guard_and_look_share_one_measurement_and_never_publish_on_failure(tmp_path, monkeypatch):
    from impasto import look

    ws = Workspace(tmp_path)
    name = "local.photomind"
    base = ws.create(name, 96, 80)["revision"]
    before = (tmp_path / name).read_bytes()
    steps = [{"op": "stroke", "path": [[23, 25]], "color": "red", "size": 6}]
    compare = Snapshot._compare
    calls = []

    def tracked(*args, **kwargs):
        calls.append(kwargs.get("details", False))
        return compare(*args, **kwargs)

    monkeypatch.setattr(Snapshot, "_compare", tracked)
    with monkeypatch.context() as m:
        m.setattr(look, "_panel", lambda *a: pytest.fail("rendered a rejected guard"))
        with pytest.raises(ConflictError, match="outside"):
            ws.apply(name, base, steps, within=[1, 1, 5, 5], feedback="look")
    assert calls == [True] and (tmp_path / name).read_bytes() == before
    calls.clear()
    region = [12, 12, 45, 46]
    ok = ws.apply(name, base, steps, within=region, feedback="look")
    assert calls == [True]
    c = Canvas.open(tmp_path / name)
    assert ok["changes"] == c.snapshot(revision=base).changes(c.snapshot(), within=region)
    expected = c.look(since=base)
    assert ok["image"].tobytes() == expected.tobytes()
    assert ok["image"].info == expected.info


def test_cli_unchanged_look_still_writes_a_sheet(tmp_path):
    from impasto.cli import main

    path = tmp_path / "blank.photomind"
    out = tmp_path / "proof.png"
    c = Canvas(32, 16)
    c.save(path)
    args = ["apply", str(path), "--base", c.version, "--look", str(out)]
    assert main([*args, "--json", '[{"op":"layer","name":"empty"}]']) == 0
    with Image.open(out) as sheet:
        assert sheet.tobytes() == Canvas.open(path).look(since=c.version).tobytes()


def test_mcp_skips_empty_sheets_and_reuses_exact_trial_png(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from impasto import look
    from mcp.server.fastmcp.exceptions import ToolError

    def fail_save(*args, **kwargs):
        raise OSError("storage busy")

    async def check():
        app = build(tmp_path)
        name = "blank.photomind"
        c = Canvas(48, 32)
        c.save(tmp_path / name)
        with monkeypatch.context() as m:
            m.setattr(look, "_panel", lambda *a: pytest.fail("rendered a silent panel"))
            result = await app.call_tool(
                "apply",
                {
                    "project": name,
                    "base": c.version,
                    "actions": [{"op": "layer", "name": "empty"}],
                    "feedback": "look",
                    "within": [0, 0, 2, 2],
                },
            )
            assert result[1]["changes"]["outside"] == 0 and len(result[0]) == 1
            same = await app.call_tool("preview", {"project": name, "since": c.version})
            assert len(same) == 1 and json.loads(same[0].text)["unchanged"]
        base = result[1]["revision"]
        proposal = {"try": [{"op": "fill", "color": "red"}]}
        proof = await app.call_tool(
            "preview", {"project": name, "revision": base, "actions": proposal}
        )
        ticket = {"accept": json.loads(proof[0].text)["trial"]}
        accept = {"project": name, "base": base, "actions": ticket, "feedback": "preview"}
        with monkeypatch.context() as m:
            m.setattr(Canvas, "save", fail_save)
            with pytest.raises(ToolError, match="storage busy"):
                await app.call_tool("apply", accept)
        assert Canvas.open(tmp_path / name).version == base
        with monkeypatch.context() as m:
            m.setattr(Image, "open", lambda *a, **kw: pytest.fail("decoded the proof"))
            m.setattr(Image.Image, "save", lambda *a, **kw: pytest.fail("encoded the proof again"))
            accepted = await app.call_tool("apply", accept)
        assert accepted.content[1].data == proof[1].data
        assert accepted.structuredContent["revision"] == Canvas.open(tmp_path / name).version

    asyncio.run(check())


def test_mcp_preserves_committed_trial_receipt_when_png_fails(tmp_path, monkeypatch):
    pytest.importorskip("mcp")

    def fail_proof(*args, **kwargs):
        raise OSError("proof unavailable")

    async def check():
        app = build(tmp_path)
        name = "paint.photomind"
        c = Canvas(48, 32)
        c.save(tmp_path / name)
        proof = await app.call_tool(
            "preview",
            {
                "project": name,
                "revision": c.version,
                "actions": {"try": [{"op": "fill", "color": "gold"}]},
            },
        )
        ticket = {"accept": json.loads(proof[0].text)["trial"]}
        with monkeypatch.context() as m:
            m.setattr(Image.Image, "save", fail_proof)
            result = await app.call_tool(
                "apply", {"project": name, "base": c.version, "actions": ticket, "feedback": "look"}
            )
        committed = Canvas.open(tmp_path / name)
        assert committed.version != c.version
        assert result[1]["revision"] == committed.version
        assert result[1]["feedback_error"] == "proof unavailable"
        assert result[1]["changes"]["count"] == 48 * 32
        assert committed.image().getpixel((2, 3)) == (255, 215, 0, 255)

    asyncio.run(check())


def test_core_mcp(tmp_path):
    pytest.importorskip("mcp")
    from mcp.server.fastmcp.exceptions import ToolError

    async def check():
        app = build(tmp_path)
        full = build(tmp_path, full=True)
        schemas = await app.list_tools()
        assert {t.name for t in schemas} == CORE
        assert len(await full.list_tools()) > len(CORE)
        ref = await app.call_tool("painting_reference", {})
        assert "actions" in ref[1] and "example" not in ref[1]
        p = "x.impasto"
        c = Canvas(40, 40)
        c.save(tmp_path / p)
        original = (tmp_path / p).read_bytes()
        trial = {
            "project": p,
            "revision": c.version,
            "actions": [{"op": "fill", "color": "red"}],
            "box": [0, 0, 20, 20],
        }
        preview = await app.call_tool("preview", trial)
        metadata = json.loads(preview[0].text)
        assert metadata["preview_only"] and metadata["frame"]["revision"] == c.version
        assert metadata["changes"]["outside"] == 1200 and preview[1].mimeType == "image/png"
        assert (tmp_path / p).read_bytes() == original
        for invalid in ({"revision": None}, {"layer": c.active}, {"only": []}):
            with pytest.raises(ToolError, match="trial actions need current revision"):
                await app.call_tool("preview", trial | invalid)
        result = await app.call_tool(
            "apply",
            {
                "project": p,
                "base": c.version,
                "actions": [{"op": "fill", "color": "red"}],
                "feedback": "changes",
            },
        )
        assert result.content[1].mimeType == "image/png"
        assert json.loads(result.content[0].text)["revision"] == Canvas.open(tmp_path / p).version
        with pytest.raises(ToolError, match="stale base"):
            await app.call_tool("preview", trial)

    asyncio.run(check())
