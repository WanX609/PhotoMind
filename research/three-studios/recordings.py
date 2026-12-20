"""Turn only the actual, timestamped engine outputs into shareable, soundless MP4s."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
from pathlib import Path


def read(p):
    return json.loads(p.read_bytes())


def frames(work):
    """Cuts leave out operator idle and failed attempts. All raw samples stay in the trace set."""
    frames = []
    for record in sorted(work.glob("stage[1-4].json")):
        meta = read(record)
        folder = (work / meta["file"].replace("\\", "/")).parent
        for event in read(folder / "native.json"):
            if event["task"] != "render":
                continue
            image = folder / event["path"]
            frames.append(
                {
                    "file": image.relative_to(work).as_posix(),
                    "stage": meta["stage"],
                    "epoch": event["epoch"],
                    "sha256": hashlib.sha256(image.read_bytes()).hexdigest(),
                }
            )
    assert frames and frames[-1]["file"].endswith("/final.png")
    for i, entry in enumerate(frames):
        entry.update(
            time=round(entry["epoch"] - frames[0]["epoch"], 6),
            cutStartFrame=i * 24,
            cutDurationFrames=24 if i < len(frames) - 1 else 72,
        )
    return frames


def write_list(work, concat, ordered):
    # A numbered, local-only concat list preserves identical consecutive frames as distinct captures.
    lines = ["ffconcat version 1.0"]
    for row in ordered:
        absolute = (work / row["file"]).resolve().as_posix().replace("'", "'\\''")
        file = f"file '{absolute}'"
        lines.extend([file, "option framerate 30", f"duration {row['cutDurationFrames'] / 30:.6f}"])
    lines.extend([file, "option framerate 30"])
    concat.write_text("\n".join(lines) + "\n", encoding="utf-8")


def encode_cuts(work, movie, ordered):
    concat = movie.with_suffix(".ffconcat")
    write_list(work, concat, ordered)
    count = sum(f["cutDurationFrames"] for f in ordered)
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-threads",
            "2",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            concat,
            "-vf",
            "fps=30,scale=out_color_matrix=bt709,format=yuv420p",
            "-frames:v",
            str(count),
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "4",
            "-preset",
            "fast",
            "-g",
            "48",
            "-crf",
            "13",
            "-colorspace",
            "bt709",
            "-color_trc",
            "bt709",
            "-color_primaries",
            "bt709",
            "-movflags",
            "+faststart",
            movie,
        ],
        check=True,
    )
    stream = verify_movie(movie, count)
    concat.unlink()
    return stream


def verify_movie(movie, count=None, dimensions=(1200, 800)):
    stream = json.loads(
        subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=codec_name,pix_fmt,width,height,duration,nb_frames,r_frame_rate",
                "-of",
                "json",
                movie,
            ]
        )
    )["streams"][0]
    if (
        (count is not None and int(stream["nb_frames"]) != count)
        or stream["codec_name"] != "h264"
        or stream["pix_fmt"] != "yuv420p"
        or (stream["width"], stream["height"]) != dimensions
    ):
        raise ValueError(f"Unexpected recording {stream}")
    # Decode every frame. A valid header alone is not a playback test.
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-nostdin",
            "-threads",
            "2",
            "-i",
            movie,
            "-f",
            "null",
            "-",
        ],
        check=True,
    )
    return stream


def encode(work, out):
    out.mkdir(parents=True, exist_ok=True)
    ordered = frames(work)
    movie = out / f"{work.name}.mp4"
    timeline = out / f"{work.name}.json"
    stream = encode_cuts(work, movie, ordered)
    timeline.write_text(
        json.dumps(
            {
                "trial": work.name,
                "fps": 30,
                "source": "timed-native-captures",
                "stream": stream,
                "frames": ordered,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(
        f"{work.name} · {len(ordered)} captures, {stream['duration']} s, {movie.stat().st_size} bytes",
        flush=True,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("lab", type=Path)
    p.add_argument("labels", nargs="+")
    a = p.parse_args()
    if not (shutil.which("ffprobe") and shutil.which("ffmpeg")):
        raise SystemExit("Install FFmpeg with ffprobe and H.264 encoding first")
    for label in a.labels:
        encode(a.lab / "trials" / label, a.lab / "films")
