"""Measure native replay by requesting selected frames, with a pixel hash per position.

Run from the root with python -m benchmarks.replay_seek FILE --output LOG.json.
The packaged Python can also run this file via standard input in isolated mode.
"""

import argparse
import hashlib
import json
import statistics
from pathlib import Path
from time import perf_counter

from impasto import Canvas

from desktop.playback import Timeline


def measure(project, start, jump):
    tape = Timeline(Canvas.open(project))
    start = tape.count // 2 + 1 if start is None else start
    jump = (tape.count * 5) // 6 if jump is None else jump
    if not 1 <= start <= tape.count - 16 or not 1 <= jump <= tape.count:
        raise ValueError("Choose a timeline with at least 16 steps after the start position")
    moves = {
        "initial": [start],
        "forward": range(start + 1, start + 17),
        "back": range(start + 15, start - 1, -1),
        "adjacent": [start + 1, start] * 6,
        "jump": [jump, start, tape.count] * 2,
    }
    durations, frames = {}, {}
    for name, positions in moves.items():
        samples = []
        for pos in positions:
            begin = perf_counter()
            _, image = tape.frame(pos)
            samples.append(round((perf_counter() - begin) * 1000, 2))
            digest = hashlib.sha256(image.tobytes()).hexdigest()
            assert frames.setdefault(str(pos), digest) == digest, f"replay changed at {pos}"
        durations[name] = samples
        print(f"{name} median {statistics.median(samples):.2f} ms", flush=True)
    return {"ms": durations, "frames": frames}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("--start", type=int)
    parser.add_argument("--jump", type=int)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--compare", type=Path)
    args = parser.parse_args()
    result = measure(args.project, args.start, args.jump)
    if args.compare:
        expected = json.loads(args.compare.read_bytes())["frames"]
        assert expected == result["frames"], "frame hashes or sampled positions differ"
        print(f"Matched all {len(expected)} frames")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
