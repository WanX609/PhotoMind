"""History, desktop and SDK must all describe the same MP4, with no screen capture."""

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
