"""Exercise the desktop with isolated copies of long, multi-revision projects."""

import argparse
import json
import shutil
import sys
from pathlib import Path

from check_runtime import isolated_run, slow_transitions, window


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", type=Path, nargs="+")
    parser.add_argument(
        "--edit",
        action="store_true",
        help="edit both canvases, switch tabs, undo and redo on copies",
    )
    parser.add_argument(
        "--transitions",
        type=int,
        default=0,
        metavar="N",
        help="exercise the maximize button during uniform playback (even, 2–96)",
    )
    parser.add_argument(
        "--play-through",
        type=int,
        metavar="SECONDS",
        default=0,
        help="also measure uniform 1x playback, with this total time budget",
    )
    args = parser.parse_args()
    if not 0 <= args.play_through <= 86400:
        parser.error("play-through test budget must be 0–86400 seconds")
    if args.transitions not in range(0, 97, 2):
        parser.error("--transitions must be even and between 2 and 96 or 0 to skip")
    with isolated_run() as root:
        for number, source in enumerate(args.projects):
            if source.suffix.lower() not in (".impasto", ".photomind"):
                raise ValueError("Use a PhotoMind project with stroke and version history")
            dest = root / f"test-{number}{source.suffix}"
            shutil.copyfile(source, dest)
            for parent in (source.parent / "导出", source.parent):
                png = parent / (source.stem + ".png")
                if png.is_file():
                    shutil.copyfile(png, dest.with_suffix(".png"))
                    break
        result = window(
            SEEK=1,
            PERF=int(args.edit),
            PLAY_THROUGH=args.play_through,
            TRANSITIONS=args.transitions,
        )
        projects = result.get("projects")
        if not projects or len(projects) != len(args.projects):
            raise RuntimeError(
                "Missing project results. Check the desktop build selected for this test."
            )
        if args.play_through and any("through" not in project for project in projects):
            raise RuntimeError("This desktop build does not include the full playback check")
        if args.transitions and any(
            len(project.get("switches", [])) != args.transitions for project in projects
        ):
            raise RuntimeError("This desktop build did not measure every replay window transition")
        if args.transitions:
            result["slowTransitions"] = slow_transitions(result)
            if result["slowTransitions"]:
                print("Replay transitions >= 100 ms:", result["slowTransitions"], file=sys.stderr)
        if args.edit and any(not project.get("handover") for project in projects):
            raise RuntimeError(
                "An edit check was skipped. Use a project with a writable paint layer."
            )
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
