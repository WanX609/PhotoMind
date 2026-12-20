"""Label and align actual captures by stage for a silent, four-up comparison video."""

import argparse
import subprocess
import tempfile
from pathlib import Path

from recordings import frames, verify_movie, write_list

LABELS = {"pm": "PhotoMind   /   0.17.0", "ar": "Arachne   /   0.4.0", "kl": "Klad   /   1.0.7"}


def cuts(work):
    # 150 frames per stage and 60 additional frames to study the final paintings.
    captured = frames(work)
    for n in range(1, 5):
        group = [f for f in captured if f["stage"] == n]
        assert group
        for i, frame in enumerate(group):
            frame["cutDurationFrames"] = round((i + 1) * 150 / len(group)) - round(
                i * 150 / len(group)
            )
    captured[-1]["cutDurationFrames"] += 60
    return captured


def compare(lab, number, font):
    workspaces = sorted((lab / "trials").glob("0?-*"))[3 * (number - 1) : 3 * number]
    out = lab / f"downloads/teton-r{number}-compare.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    font = font.resolve().as_posix().replace(":", "\\:")

    def text(s, x, y, color="fffef8", sz=21):
        return (
            f"drawtext=fontfile='{font}':text='{s}':x={x}:y={y}:fontsize={sz}:fontcolor=0x{color}"
        )

    with tempfile.TemporaryDirectory(dir=lab) as temp:
        # A static reference occupies the first slot. The three other panes use unmodified
        # PNGs captured by the engines in the original timed runs. No optical flow.
        items = ["-loop", "1", "-framerate", "30", "-t", "22", "-i", lab / "references/teton.jpg"]
        for key in LABELS:
            work = next(p for p in workspaces if p.name.endswith(key))
            src = Path(temp) / (key + ".ffconcat")
            write_list(work, src, cuts(work))
            items.extend(["-threads", "2", "-f", "concat", "-safe", "0", "-i", src])
        chain = []
        for n, name in enumerate(["Reference   /   Z3lvs, CC0", *LABELS.values()]):
            caption = text(name, 12, 10)
            extra = ""
            if n == 0:
                extra = "," + text(
                    f"Round {number}   /   aligned by stage", "w-tw-12", 13, "b6d8ca", 16
                )
            chain.append(
                f"[{n}:v]fps=30,scale=w=744:h=496:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=range=limited,"
                f"setsar=1,pad=768:540:12:38:color=0x132a29,{caption}{extra}[v{n}]"
            )
        chain.append("[v0][v1][v2][v3]xstack=inputs=4:layout=0_0|768_0|0_540|768_540[grid]")
        steps = [
            text(f"Stage {n + 1} / 4", "w-tw-12", 11, "f5d292", 18)
            + f":enable='between(n,{150 * n},{150 * n + 149 if n < 3 else 659})'"
            for n in range(4)
        ]
        chain.append("[grid]" + ",".join(steps) + "[video]")
        subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-filter_complex_threads",
                "3",
                *items,
                "-filter_complex",
                ";".join(chain),
                "-map",
                "[video]",
                "-frames:v",
                "660",
                "-an",
                "-c:v",
                "libx264",
                "-threads",
                "4",
                "-preset",
                "fast",
                "-g",
                "60",
                "-crf",
                "16",
                "-color_range",
                "tv",
                "-colorspace",
                "bt709",
                "-color_trc",
                "bt709",
                "-color_primaries",
                "bt709",
                "-movflags",
                "+faststart",
                out,
            ],
            check=True,
        )
    print(out.name, verify_movie(out, 660, (1536, 1080)), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("lab", type=Path)
    p.add_argument("round", nargs="+", type=int, choices=(1, 2, 3))
    p.add_argument("--font", type=Path, default=Path("C:/Windows/Fonts/segoeui.ttf"))
    args = p.parse_args()
    for number in args.round:
        compare(args.lab.resolve(), number, args.font)
