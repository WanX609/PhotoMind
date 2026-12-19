"""Measure native editor work separately from browser launch and file selection."""

import json
import os
import sys
from pathlib import Path
from time import perf_counter

os.environ["IMPASTO_LIVE"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desktop.engine import Session, _from_path
from desktop.playback import Timeline


def measure(path):
    stamps = {}

    def timed(label, fn):
        start = perf_counter()
        result = fn()
        stamps[label] = round(1000 * (perf_counter() - start), 1)
        return result

    doc = timed("load", lambda: _from_path(path))
    sess = Session(doc, path)
    timed("display", sess.display)
    timeline = timed("timeline", lambda: Timeline(doc))
    for i, fraction in enumerate((0, 0.1, 0.6, 0.9, 0.3, 0.55, 0.551, 0.552, 0.553, 1)):
        timed(
            f"seek{i}", lambda fraction=fraction: timeline.frame(round(timeline.count * fraction))
        )
    print(json.dumps({"size": doc.size, "marks": timeline.marks, "ms": stamps}), flush=True)


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        measure(Path(arg))
