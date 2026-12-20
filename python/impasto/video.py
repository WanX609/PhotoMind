"""Turn the selected history branch into a silent, constant-rate H.264 time-lapse."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from .files import publish
from .model import color
from .playback import Timeline
from .render import StackRenderer

FPS = 30
QUALITY = (720, 1080, 2160)


def encoder():
    # Ignore implicit/current-directory executable lookups (e.g. a downloaded project).
    filename = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    folders = os.get_exec_path()
    if os.name == "nt" and os.getenv("LOCALAPPDATA"):
        folders.append(str(Path(os.environ["LOCALAPPDATA"]) / "ffmpeg" / "bin"))
    for folder in folders:
        candidate = Path(folder) / filename
        if candidate.is_absolute() and candidate.is_file() and os.access(candidate, os.X_OK):
            return candidate
    return None


def dimensions(size, resolution):
    """Fit in a landscape or portrait delivery box; never crop off the canvas."""
    w, h = size
    if type(resolution) is not int or resolution not in (0, *QUALITY):
        raise ValueError("resolution must be 0 (original), 720, 1080 or 2160")
    limit = resolution or 2160
    scale = min(limit / min(size), limit * 16 / (9 * max(size)))
    if not resolution and scale >= 1:
        # Chroma subsampling needs even extents. Keep all original pixels.
        return tuple(value + value % 2 for value in size)
    return tuple(max(2, 2 * round(value * scale / 2)) for value in (w, h))


def matte_color(background):
    matte = color("white" if background is None else background)
    if matte[3] != 255:
        raise ValueError("视频背景需要不透明颜色")
    return matte


class Unavailable(ValueError):
    """A valid project can lack replay data or a local encoder."""


class Cancelled(Exception):
    """An interrupted export never publishes a partial file."""


class Movie:
    """Retain only immutable history states. The editor can continue on another revision."""

    def __init__(self, doc, revision=None):
        doc._idle()
        self.tape = Timeline(doc, revision)
        if self.tape.count < 2:
            raise Unavailable("至少需要两个回放步骤。请在含绘画历史的工程中导出。")
        self.exe = encoder()
        if not self.exe:
            raise Unavailable("未找到 FFmpeg。请安装支持 libx264 的 FFmpeg 并加入 PATH。")
        frames = (self.tape.elapsed_us * FPS + 500_000) // 1_000_000
        self.elapsed_frames = frames if frames >= 2 else None
        self.creation_frames = frames if 2 <= frames <= 3600 * FPS else None

    def info(self):
        return {
            "revision": self.tape.revision,
            "count": self.tape.count,
            "marks": self.tape.marks,
            "fps": FPS,
            "creationFrames": self.creation_frames,
            "elapsedFrames": self.elapsed_frames,
            "sizes": {str(q): dimensions(self.tape.size, q) for q in (0, *QUALITY)},
        }

    def speed_frames(self, speed):
        """Use the unrounded drawing time and round only the final frame count."""
        if type(speed) not in (float, int) or not 0.25 <= speed <= 64:
            raise ValueError("speed must be a number from 0.25 to 64")
        elapsed_us = self.tape.elapsed_us if self.elapsed_frames else 30_000_000
        # Even for very short edits retain the first and last frame.
        total = max(2, int(elapsed_us * FPS / (1_000_000 * speed) + 0.5))
        return total if total <= 3600 * FPS else None

    def timing(self, duration, speed):
        """Return total and moving frames. A multiplier uses the original clock, never a preset."""
        if speed is not None:
            if duration is not None:
                raise ValueError("choose either speed or duration for MP4")
            total = self.speed_frames(speed)
            if total is None:
                raise ValueError(
                    "MP4 exceeds 1 hour at this speed. Increase speed or set duration."
                )
            return total, total
        if duration is None:
            if self.creation_frames is not None:
                return self.creation_frames, self.creation_frames
            duration = 30
        if type(duration) is not int or not 0 <= duration <= 3600:
            raise ValueError("duration must be 0 (one step per frame) or 1–3600 seconds")
        if not duration:
            return self.tape.count + 2 * FPS, self.tape.count
        total = duration * FPS
        return total, total - min(2 * FPS, total // 4)

    def encode(
        self,
        path,
        *,
        duration=None,
        speed=None,
        resolution=1080,
        background=None,
        overwrite=False,
        progress=None,
        cancel=None,
    ):
        path = Path(path)
        if path.suffix.lower() != ".mp4":
            raise ValueError("请选择 .mp4 文件")
        total, motion = self.timing(duration, speed)
        matte = matte_color(background)
        size = dimensions(self.tape.size, resolution)
        # The encoder can upscale while the next native frame is rendering.
        # Downsample large documents in linear light before writing to the pipe.
        raw = self.tape.size if resolution and max(size) > max(self.tape.size) else size
        count = self.tape.count
        # Send each distinct frame only once. For sparse timelines the encoder
        # holds each image equally long, then appends a still of the finished art.
        samples = min(count, motion)
        rate = str(FPS) if samples == motion else f"{samples * FPS}/{motion}"
        filters = (
            f"scale={size[0]}:{size[1]}:flags=lanczos:out_color_matrix=bt709:out_range=tv,"
            "format=yuv420p,setsar=1,"
        )
        if samples < motion:
            filters += f"fps={FPS},"
        # Tag the final YUV frames. Some FFmpeg builds discard output-only
        # primaries and transfer flags when the raw RGBA input has no tags.
        filters += (
            f"tpad=stop_mode=clone:stop={total - motion},"
            "setparams=range=limited:color_primaries=bt709:color_trc=bt709:colorspace=bt709"
        )

        def check():
            if cancel is not None and cancel.is_set():
                raise Cancelled()

        def write(output):
            check()
            with tempfile.TemporaryFile() as log:
                args = [
                    self.exe,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-nostdin",
                    "-y",
                    "-f",
                    "rawvideo",
                    "-pix_fmt",
                    "rgba",
                    "-video_size",
                    f"{raw[0]}x{raw[1]}",
                    "-framerate",
                    rate,
                    "-i",
                    "pipe:0",
                    "-an",
                    "-vf",
                    filters,
                    "-c:v",
                    "libx264",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "16",
                    "-threads",
                    "4",
                    "-movflags",
                    "+faststart",
                    "-f",
                    "mp4",
                    output.name,
                ]
                with subprocess.Popen(
                    args,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=log,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                ) as child:
                    try:
                        try:
                            for i, pixels in enumerate(self._frames(samples, raw, matte, check), 1):
                                child.stdin.write(pixels)
                                if progress:
                                    progress(i * motion // samples, total)
                            child.stdin.close()
                        except BrokenPipeError:
                            pass
                        while child.poll() is None:
                            if cancel is None:
                                child.wait()
                            elif cancel.wait(0.1):
                                raise Cancelled()
                        if child.returncode or not child.stdin.closed:
                            log.seek(0)
                            reason = log.read(420).decode("utf8", "replace").strip()
                            raise RuntimeError(
                                "视频编码失败，请检查 FFmpeg 是否支持 libx264，以及剩余磁盘空间。"
                                + reason
                            )
                    except BaseException:
                        child.kill()
                        child.wait()
                        raise
            check()

        publish(path, write, overwrite)
        if progress:
            progress(total, total)
        return {
            "format": "MP4",
            "revision": self.tape.revision,
            "size": size,
            "frames": total,
            "fps": FPS,
            "steps": count,
        }

    def _frames(self, samples, raw, matte, check):
        renderer = None
        for i in range(samples):
            check()
            # Always include the first mark and the exact final revision.
            step = 1 + i * (self.tape.count - 1) // (samples - 1)
            pos, _, state, _ = self.tape.position(step)
            if renderer is None or renderer.size[:2] != state.size:
                renderer = StackRenderer(*state.size, self.tape.renderer.size[2], cache_mb=384)
            tracks = self.tape.parts[pos].tracks
            target = next(iter(tracks)) if tracks and len(tracks) == 1 else None
            yield _frame(renderer, state, target, raw, matte)


def _frame(renderer, state, target, size, matte):
    surface = renderer.compose(state, target)
    w, h = state.size
    # Fit each historic canvas into the final aspect ratio, including resizes.
    scale = min(size[0] / w, size[1] / h)
    if 0 <= size[0] - w <= 1 and 0 <= size[1] - h <= 1:
        scale = 1  # Pad an odd original, without stretching it.
    fitted = tuple(max(1, round(k * scale)) for k in (w, h))
    if scale < 1:
        data = surface.overview((0, 0, w, h), fitted, renderer.parallel)
        frame = Image.frombuffer("RGBA", fitted, data, "raw", "RGBA", 0, 1)
    else:
        data = surface.read((0, 0, w, h), False, renderer.parallel)
        frame = Image.frombuffer("RGBA", (w, h), data, "raw", "RGBA", 0, 1)
        if fitted != (w, h):
            frame = frame.resize(fitted, Image.Resampling.BICUBIC)
    if frame.size == size and frame.getchannel("A").getextrema()[0] == 255:
        return data if scale <= 1 or fitted == (w, h) else frame.tobytes()
    background = Image.new("RGBA", size, matte)
    background.alpha_composite(frame, ((size[0] - frame.width) // 2, (size[1] - frame.height) // 2))
    return background.tobytes()
