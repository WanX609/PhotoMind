import asyncio
import json

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.cli import main
from PIL import Image


def _stage_args(tmp_path, output, *, named=False):
    path = tmp_path / "main.photomind"
    c = Canvas(32, 16)
    c.save(path)
    actions = [{"op": "fill", "color": "red"}]
    if named:
        actions = {"warm": actions, "cool": [{"op": "fill", "color": "blue"}]}
    candidate = tmp_path / "trial.photomind"
    args = [
        "stage-edit",
        str(path),
        str(candidate),
        str(output),
        "--base",
        c.version,
        "--json",
        json.dumps({"actions": actions}),
    ]
    return path, candidate, c.version, args


def test_staged_roundtrip(tmp_path):
    p = tmp_path / "main.impasto"
    alt = tmp_path / "a.impasto"
    c = Canvas(90, 70)
    c.fill("white")
    c.save(p)
    before = c.version

    def paint(d):
        d.layer("foreground")
        stroke = d.stroke([(10, 30), (70, 30)], "red", 18, brush="oil")
        d.tag("leaf", [stroke])

    with c.selection((0, 0, 40, 70)):
        sheet = c.try_edit(paint, keep=alt)
    assert sheet.width > 0 and c.version == before and not c.tags()
    c = Canvas.open(p)
    c.accept(alt)
    expected = Canvas.open(alt)
    c.save(p)
    c = Canvas.open(p)
    assert c.tags() == expected.tags()
    np.testing.assert_array_equal(c.read(), expected.read())
    assert c.sample(55, 30) == (255, 255, 255, 255)
    with pytest.raises(ConflictError):
        c.accept(alt)
    assert c.undo() == before
    with pytest.raises(ConflictError):
        c.try_edit(paint, keep=alt)
    with pytest.raises(ValueError):
        c.try_edit(lambda d: d.stroke([], "red"), keep=tmp_path / "bad.impasto")
    assert not (tmp_path / "bad.impasto").exists()


def test_cli_stage(tmp_path):
    p = tmp_path / "main.impasto"
    a = tmp_path / "a.impasto"
    c = Canvas(90, 70)
    c.save(p)
    assert main(["look", str(p), str(tmp_path / "full.png"), "--box", "0", "0", "60", "60"]) == 0
    assert (
        main(
            [
                "stage-edit",
                str(p),
                str(a),
                str(tmp_path / "pair.png"),
                "--base",
                c.version,
                "--json",
                json.dumps([{"op": "fill", "color": "red"}]),
            ]
        )
        == 0
    )
    assert Canvas.open(p).version == c.version
    assert main(["accept", str(p), str(a), "--base", c.version]) == 0
    assert Canvas.open(p).sample(4, 5) == (255, 0, 0, 255)


@pytest.mark.parametrize("reason", ["missing", "existing", "directory"])
def test_cli_stage_checks_output_before_saving(tmp_path, capsys, reason):
    output = tmp_path / "proof.png"
    if reason == "missing":
        output = tmp_path / "missing" / output.name
    elif reason == "existing":
        output.write_bytes(b"previous")
    else:
        output.mkdir()
    path, candidate, base, args = _stage_args(tmp_path, output)
    if reason == "directory":
        args.append("--overwrite")
    assert main(args) == 1
    captured = capsys.readouterr()
    assert not captured.out and "error" in json.loads(captured.err)
    assert not candidate.exists() and Canvas.open(path).version == base
    if reason == "existing":
        assert output.read_bytes() == b"previous"
        assert main([*args, "--overwrite"]) == 0
        assert output.read_bytes().startswith(b"\x89PNG")


@pytest.mark.parametrize("named", [False, True])
def test_cli_saved_candidate_can_be_reviewed_after_encoding_failure(
    tmp_path, capsys, monkeypatch, named
):
    def fail(*args, **kwargs):
        raise MemoryError()

    output = tmp_path / "proof.png"
    path, candidate, base, args = _stage_args(tmp_path, output, named=named)
    with monkeypatch.context() as m:
        m.setattr(Image.Image, "save", fail)
        assert main(args) == 0
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    expected = {"candidate": str(candidate), "revision": base, "feedback_error": "MemoryError"}
    if named:
        expected["choices"] = ["warm", "cool"]
    assert result == expected and not captured.err and not output.exists()
    assert Canvas.open(path).version == result["revision"]
    assert main(["review", result["candidate"], str(output)]) == 0
    panels = json.loads(capsys.readouterr().out)["panels"]
    assert panels[0]["frame"]["revision"] == result["revision"]
    assert len(panels) == (3 if named else 2)
    with Image.open(output) as image:
        assert image.getpixel((panels[1]["left"], 0)) == (255, 0, 0, 255)
        if named:
            assert image.getpixel((panels[2]["left"], 0)) == (0, 0, 255, 255)


def test_cli_stage_does_not_overwrite_racing_output(tmp_path, capsys, monkeypatch):
    from impasto import cli

    output = tmp_path / "proof.png"
    _, candidate, base, args = _stage_args(tmp_path, output)
    publish = cli.publish

    def racing_publish(path, write, overwrite):
        path.write_bytes(b"other writer")
        publish(path, write, overwrite)

    with monkeypatch.context() as m:
        m.setattr(cli, "publish", racing_publish)
        assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["candidate"] == str(candidate) and result["revision"] == base
    assert result["feedback_error"] and "output" not in result
    assert output.read_bytes() == b"other writer"
    assert Canvas.open(result["candidate"]).sample(1, 1) == (255, 0, 0, 255)
    assert main(["review", result["candidate"], str(output)]) == 1
    assert json.loads(capsys.readouterr().err)["error"] == "FileExistsError"


def test_unsaved_trials_still_raise_on_png_or_storage_failure(tmp_path, monkeypatch):
    from impasto.bridge import Workspace

    def fail(*args, **kwargs):
        raise OSError("unavailable")

    ws = Workspace(tmp_path)
    name, candidate = "main.photomind", "trial.photomind"
    base = ws.create(name, 32, 16, [{"op": "fill", "color": "#806a90"}])["revision"]
    Image.new("RGB", (32, 16), "#8a7291").save(tmp_path / "ref.png")
    choices = {color: [{"op": "fill", "color": color}] for color in ("red", "blue")}
    with monkeypatch.context() as m:
        m.setattr(Image.Image, "save", fail)
        with pytest.raises(OSError, match="unavailable"):
            ws.preview_edit(name, base, {"choices": choices})
        with pytest.raises(OSError, match="unavailable"):
            ws.stage_edit(name, candidate, base, {"match_colors": "ref.png"})
    monkeypatch.setattr(Canvas, "save", fail)
    with pytest.raises(OSError, match="unavailable"):
        ws.stage_edit(name, candidate, base, choices)
    assert not (tmp_path / candidate).exists() and ws.open(name).version == base


def test_mcp_stage_preserves_wire_shape_and_saved_choices(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from impasto.mcp_server import build
    from mcp.server.fastmcp import Image as MCPImage

    def fail(*args, **kwargs):
        raise ValueError("no image")

    async def check():
        app = build(tmp_path, full=True)
        project = "main.photomind"
        c = Canvas(32, 16)
        c.save(tmp_path / project)
        shared = {"project": project, "base": c.version}
        choices = {color: [{"op": "fill", "color": color}] for color in ("red", "blue")}
        stage = {**shared, "actions": choices}
        result = await app.call_tool("stage_edit", {**stage, "candidate": "ok.photomind"})
        assert [block.type for block in result] == ["text", "image"]
        assert result[1].mimeType == "image/png"
        expected = {"revision": c.version, "choices": list(choices)}
        assert json.loads(result[0].text) == {**expected, "candidate": "ok.photomind"}
        with monkeypatch.context() as m:
            m.setattr(MCPImage, "to_image_content", fail)
            result = await app.call_tool("stage_edit", {**stage, "candidate": "full.photomind"})
        assert len(result) == 1
        assert json.loads(result[0].text) == {
            **expected,
            "candidate": "full.photomind",
            "feedback_error": "no image",
        }
        with monkeypatch.context() as m:
            m.setattr(Image.Image, "save", fail)
            actions = {"stage": "core.photomind", "choices": choices}
            result = await app.call_tool("apply", {**shared, "actions": actions})
        assert len(result[0]) == 1
        assert result[1] == {
            **expected,
            "candidate": "core.photomind",
            "feedback_error": "no image",
        }
        for name in ("full.photomind", "core.photomind"):
            assert list(Canvas.open(tmp_path / name).summary()["choices"]) == list(choices)
        assert Canvas.open(tmp_path / project).version == c.version

    asyncio.run(check())
