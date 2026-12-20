"""History, desktop and SDK must all describe the same MP4, with no screen capture."""

import asyncio
import json
import subprocess
import threading
from types import SimpleNamespace

import numpy as np
import pytest
from impasto import Canvas, ConflictError, document, video
from impasto.bridge import Workspace
from impasto.cli import invoke, parser
from impasto.playback import Timeline
from impasto.render import StackRenderer
from PIL import Image

from desktop.engine import Studio

codec = pytest.mark.skipif(not video.encoder(), reason="optional local FFmpeg")


def painting():
    doc = Canvas(64, 48)
    doc.fill("#fb0a11")
    doc.fill("#0bbc23")
    doc.fill("#1042ef")
    return doc


def decode(path, size):
    w, h = size
    rgb = subprocess.check_output(
        [
            video.encoder(),
            "-v",
            "error",
            "-xerror",
            "-i",
            path,
            "-pix_fmt",
            "rgb24",
            "-f",
            "rawvideo",
            "-",
        ],
        timeout=25,
    )
    return np.frombuffer(rgb, np.uint8).reshape(-1, h, w, 3)


@codec
def test_elapsed_evenly_distributes_bursts(tmp_path, monkeypatch):
    times = iter([1_000_000_000, 1_000_001_000, 3_500_000_000])
    monkeypatch.setattr(document, "time", SimpleNamespace(time_ns=lambda: next(times)))
    doc = painting()
    assert doc.export_info("mp4")["creationFrames"] == 75
    out = tmp_path / "elapsed.mp4"
    doc.export(out, resolution=0)
    frames = decode(out, doc.size)
    assert len(frames) == 75
    assert list(frames[:, 12, 12].argmax(axis=1)) == [0] * 25 + [1] * 25 + [2] * 25


@codec
@pytest.mark.parametrize(("speed", "expected"), [(0.5, 150), (1.25, 60), (2, 38), (64, 2)])
def test_speed_uses_elapsed_time_and_keeps_both_endpoints(tmp_path, monkeypatch, speed, expected):
    times = iter([1_000_000_000, 1_000_001_000, 3_500_000_000])
    monkeypatch.setattr(document, "time", SimpleNamespace(time_ns=lambda: next(times)))
    doc = painting()
    out = tmp_path / "speed.mp4"
    plan = doc.export_info("mp4", speed=speed, resolution=0)
    assert plan["frames"] == plan["motionFrames"] == expected
    assert plan["size"] == doc.size
    assert doc.export(out, speed=speed, resolution=0)["frames"] == expected
    frames = decode(out, doc.size)
    assert len(frames) == expected
    assert frames[0, 12, 12].argmax() == 0 and frames[-1, 12, 12].argmax() == 2
    if expected % 3 == 0:
        assert list(frames[:, 12, 12].argmax(axis=1)) == [
            i for i in range(3) for _ in range(expected // 3)
        ]


@codec
def test_slow_motion_rounds_after_scaling(tmp_path, monkeypatch):
    times = iter([1_000_000_000, 1_000_001_000, 1_080_000_000])
    monkeypatch.setattr(document, "time", SimpleNamespace(time_ns=lambda: next(times)))
    doc = painting()
    # 80 ms = 2.4 frames at 1x. Rounding before scaling would give 8 frames.
    assert doc.export_info("mp4", speed=0.25)["frames"] == 10
    assert doc.export(tmp_path / "slow.mp4", speed=0.25, resolution=0)["frames"] == 10


@codec
def test_cli_and_mcp_export_same_multiplier(tmp_path, monkeypatch):
    pytest.importorskip("mcp")
    from impasto.mcp_server import build

    name = "scene.photomind"
    with monkeypatch.context() as ctx:
        ctx.setattr(document, "time", SimpleNamespace(time_ns=lambda: 1_000_000_000))
        doc = painting()
    doc.save(tmp_path / name)
    out = tmp_path / "cli.mp4"
    args = vars(
        parser().parse_args(
            ["export", str(tmp_path / name), str(out), "--speed", "4", "--resolution", "0"]
        )
    )
    assert invoke(args.pop("command"), args)["frames"] == 225
    pre = vars(
        parser().parse_args(
            ["preflight", str(tmp_path / name), "mp4", "--speed", "4", "--resolution", "0"]
        )
    )
    assert invoke(pre.pop("command"), pre)["frames"] == 225
    full = build(tmp_path, full=True)
    _, plan = asyncio.run(
        full.call_tool("preflight", {"project": name, "format": "mp4", "speed": 4, "resolution": 0})
    )
    assert plan["frames"] == 225 and list(plan["size"]) == list(doc.size)
    app = build(tmp_path)
    _, compact = asyncio.run(
        app.call_tool(
            "export",
            {
                "project": name,
                "output": "mcp.mp4",
                "speed": 4,
                "resolution": 0,
                "check_only": True,
            },
        )
    )
    assert compact == plan
    assert not (tmp_path / "mcp.mp4").exists()
    _, result = asyncio.run(
        app.call_tool("export", {"project": name, "output": "mcp.mp4", "speed": 4, "resolution": 0})
    )
    assert result["frames"] == len(decode(tmp_path / "mcp.mp4", doc.size)) == 225
    assert list(result["size"]) == list(doc.size)
    with pytest.raises(ValueError, match="MP4"):
        doc.export(tmp_path / "not.png", speed=2)
    with pytest.raises(ValueError):
        Workspace(tmp_path).export(name, "bundle", bundle=True, speed=2)


def test_cli_and_mcp_can_export_resized_flat_images_without_changing_project(tmp_path):
    pytest.importorskip("mcp")
    from impasto.mcp_server import build

    doc = painting()
    project = tmp_path / "size.photomind"
    doc.save(project)
    for verb, target in (("preflight", "png"), ("export", str(tmp_path / "small.png"))):
        options = vars(
            parser().parse_args([verb, str(project), target, "--output-size", "40", "30"])
        )
        assert invoke(options.pop("command"), options)["size"] == (40, 30)
    with Image.open(tmp_path / "small.png") as image:
        assert image.size == (40, 30)
    app = build(tmp_path)
    before = set(tmp_path.iterdir())
    _, estimate = asyncio.run(
        app.call_tool(
            "export",
            {
                "project": project.name,
                "format": "png",
                "output_size": [32, 24],
                "check_only": True,
            },
        )
    )
    assert list(estimate["size"]) == [32, 24] and set(tmp_path.iterdir()) == before
    _, result = asyncio.run(
        app.call_tool(
            "export", {"project": project.name, "output": "cover.png", "output_size": [32, 24]}
        )
    )
    assert list(result["size"]) == [32, 24]
    assert Canvas.open(project).size == (64, 48)
    with pytest.raises(ValueError):
        doc.export_info("psd", output_size=(40, 30))
    with pytest.raises(ValueError):
        doc.export_info("mp4", output_size=(40, 30))
    with pytest.raises(ValueError):
        doc.export_info("png", speed=2)
    with pytest.raises(ValueError):
        Workspace(tmp_path).export(project.name, "bundle", bundle=True, output_size=(40, 30))


@codec
def test_speed_can_compress_a_long_session(tmp_path, monkeypatch):
    times = iter([1_000_000_000, 1_000_001_000, 7_201_000_000_000])
    monkeypatch.setattr(document, "time", SimpleNamespace(time_ns=lambda: next(times)))
    movie = video.Movie(painting())
    assert movie.info()["creationFrames"] is None
    assert movie.timing(None, 4) == (54000, 54000)
    with pytest.raises(ValueError, match="1 hour"):
        movie.encode(tmp_path / "too-long.mp4", speed=1)


@codec
def test_mp4_declares_colour_range_matrix_primaries_and_transfer(tmp_path):
    encoder = video.encoder()
    probe = encoder.with_name("ffprobe" + encoder.suffix)
    if not probe.is_file():
        pytest.skip("optional FFprobe")
    movie = tmp_path / "colour.mp4"
    painting().export(movie, duration=1, resolution=0)
    tags = json.loads(
        subprocess.check_output(
            [
                probe,
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=pix_fmt,color_range,color_space,color_primaries,color_transfer",
                "-of",
                "json",
                movie,
            ]
        )
    )["streams"][0]
    assert tags == {
        "pix_fmt": "yuv420p",
        "color_range": "tv",
        "color_space": "bt709",
        "color_primaries": "bt709",
        "color_transfer": "bt709",
    }


@codec
def test_no_measurable_clock_falls_back_to_30_seconds(tmp_path, monkeypatch):
    monkeypatch.setattr(document, "time", SimpleNamespace(time_ns=lambda: 1_000_000_000))
    doc = painting()
    assert doc.export_info("mp4")["creationFrames"] is None
    assert doc.export(tmp_path / "fallback.mp4", resolution=0)["frames"] == 900


@pytest.mark.parametrize(
    "extent,quality,expected",
    [
        ((3840, 2160), 1080, (1920, 1080)),
        ((900, 1600), 2160, (2160, 3840)),
        ((1200, 960), 1080, (1350, 1080)),
        ((900, 900), 720, (720, 720)),
        ((7000, 3500), 0, (3840, 1920)),
        ((1, 1), 0, (2, 2)),
        ((65, 47), 0, (66, 48)),
    ],
)
def test_delivery_box(extent, quality, expected):
    assert video.dimensions(extent, quality) == expected


def test_movie_does_not_accept_a_single_still_or_overwrite_other_formats(tmp_path, monkeypatch):
    single = Canvas(30, 20)
    single.fill("red")
    assert not single.export_info("mp4")["ready"]
    with pytest.raises(ValueError, match="回放步骤"):
        single.export(tmp_path / "still.mp4")
    with pytest.raises(ValueError, match="only available"):
        single.export(tmp_path / "bad.png", duration=2)
    monkeypatch.setattr(video, "encoder", lambda: None)
    blocked = painting().export_info("MP4")
    assert not blocked["ready"] and "FFmpeg" in blocked["issues"][0]["reason"]
    with pytest.raises(ValueError, match="save"):
        single.save(tmp_path / "still.mp4")
    with pytest.raises(ValueError, match="FFmpeg"):
        painting().export(tmp_path / "missing.mp4")
    assert not list(tmp_path.iterdir())


def test_frame_matches_native_playback_across_layers_and_edits():
    c = Canvas(80, 48)
    with c.edit("one"):
        c.fill("#204573")
        c.layer("glass", opacity=0.82)
        c.stroke([(10, 12), (60, 24)], "cyan", 13)
        c.stroke([(70, 29), (10, 36)], "#ffaa55", 6, brush="oil")
    c.configure(opacity=0.58)
    c.resize(48, 96, mode="canvas")
    c.stroke([(20, 20), (40, 90)], "yellow", 5)
    t = Timeline(c)
    assert t.marks >= 4
    renderer = None
    for step in range(1, t.count + 1):
        _, _, state, _ = t.position(step)
        if renderer is None or renderer.size[:2] != state.size:
            renderer = StackRenderer(*state.size, 128)
        expected = t.frame(step, max_side=None)[1]
        matte = (8, 23, 41, 255)
        flat = Image.alpha_composite(Image.new("RGBA", state.size, matte), expected)
        assert video._frame(renderer, state, None, state.size, matte) == flat.tobytes()
        if state.size != c.size:
            resized = video._frame(renderer, state, None, c.size, matte)
            assert len(resized) == 48 * 96 * 4 and resized[:4] == bytes(matte)


@codec
def test_every_step_ends_on_the_requested_revision(tmp_path):
    doc = painting()
    current = doc.version
    old = doc._history[current].parent
    out = tmp_path / "画面 不含界面.mp4"
    result = doc.export(out, revision=old, duration=0, resolution=0, overwrite=False)
    assert doc.version == current
    frames = decode(out, doc.size)
    assert frames.shape[0] == result["frames"] == 62
    assert result["revision"] == old
    np.testing.assert_allclose(frames[0, 12, 12], [251, 10, 17], atol=4)
    np.testing.assert_allclose(frames[1, 12, 12], [11, 188, 35], atol=4)
    np.testing.assert_allclose(frames[-1, 12, 12], frames[1, 12, 12], atol=3)
    with pytest.raises(FileExistsError):
        doc.export(out, overwrite=False)


@codec
def test_cli_export_limits_and_cancel_preserve_previous_file(tmp_path):
    doc = painting()
    source = tmp_path / "input.impasto"
    doc.save(source)
    pre = vars(parser().parse_args(["preflight", str(source), "mp4"]))
    report = invoke(pre.pop("command"), pre)
    assert report["ready"] and report["count"] == 3 and report["fps"] == 30
    assert report["size"] == (1440, 1080)
    out = tmp_path / "短片.mp4"
    args = vars(
        parser().parse_args(
            ["export", str(source), str(out), "--duration", "1", "--resolution", "0"]
        )
    )
    info = invoke(args.pop("command"), args)
    assert info["fps"] == 30 and info["bytes"] == out.stat().st_size
    frames = decode(out, doc.size)
    assert len(frames) == 30
    # Three evenly spaced exposures, followed by a hold on the final revision.
    np.testing.assert_allclose(frames[6, 12, 12], [251, 10, 17], atol=4)
    np.testing.assert_allclose(frames[9, 12, 12], [11, 188, 35], atol=4)
    np.testing.assert_allclose(frames[16, 12, 12], [16, 66, 239], atol=4)
    np.testing.assert_allclose(frames[-1, 10, 10], [16, 66, 239], atol=4)
    before = out.read_bytes()
    for invalid in (
        {"layer": doc.active},
        {"duration": -1},
        {"duration": True},
        {"speed": True},
        {"speed": 0},
        {"speed": float("nan")},
        {"speed": 65},
        {"speed": 2, "duration": 0},
        {"speed": 1, "duration": 5},
        {"resolution": 480},
        {"background": "#00000000"},
        {"psd_depth": 16},
    ):
        with pytest.raises(ValueError):
            doc.export(out, **invalid)
    with pytest.raises(ValueError):
        Workspace(tmp_path).export(source.name, "../other.mp4")
    cancel = threading.Event()
    with pytest.raises(video.Cancelled):
        video.Movie(doc).encode(
            out,
            duration=1,
            resolution=0,
            progress=lambda done, total: cancel.set(),
            cancel=cancel,
            overwrite=True,
        )
    assert out.read_bytes() == before and not list(tmp_path.glob("*.tmp"))


@codec
@pytest.mark.parametrize("n", [2, 7, 13, 22, 23, 24, 51])
def test_sampling_keeps_frame_count_and_endpoints(tmp_path, n):
    doc = Canvas(20, 20)
    for i in range(n):
        doc.fill("red" if not i else "blue" if i == n - 1 else "green")
    out = tmp_path / "check.mp4"
    doc.export(out, duration=1, resolution=0)
    frames = decode(out, doc.size)
    assert len(frames) == 30
    np.testing.assert_allclose(frames[0, 5, 5], [255, 0, 0], atol=4)
    np.testing.assert_allclose(frames[-1, 5, 5], [0, 0, 255], atol=4)


@codec
def test_desktop_export_allows_concurrent_edits_but_uses_captured_snapshot(tmp_path, monkeypatch):
    studio = Studio(tmp_path)
    doc = painting()
    studio._register(1, doc)
    start = doc.version
    entered, proceed = threading.Event(), threading.Event()
    encode = video.Movie.encode

    def gated(self, *args, **kwargs):
        entered.set()
        assert proceed.wait(5)
        return encode(self, *args, **kwargs)

    monkeypatch.setattr(video.Movie, "encode", gated)
    out = tmp_path / "from editor.mp4"
    data = {"format": "mp4", "base": start, "duration": 1, "resolution": 0}
    assert studio.request("videoInfo", 1, data)["count"] == 3
    studio.request("export", 1, data, out)
    try:
        assert entered.wait(5)
        assert studio.request("videoStatus", 1)["status"] == "running"
        with pytest.raises(ValueError, match="正在导出"):
            studio.request("export", 1, data, out)
        doc.fill("black")
        with pytest.raises(ConflictError):
            studio.request("export", 1, data, out)
    finally:
        proceed.set()
        studio.video.worker.join(15)
    result = studio.request("videoStatus", 1)
    assert result["status"] == "done" and result["revision"] == start != doc.version
    np.testing.assert_allclose(decode(out, doc.size)[-1, 12, 12], [16, 66, 239], atol=4)
    assert doc.sample(12, 12) == (0, 0, 0, 255)
