"""Measure native editor work separately from browser launch and file selection."""

import argparse
import json
import os
import sys
from pathlib import Path
from time import perf_counter

os.environ["IMPASTO_LIVE"] = "0"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desktop.engine import Session, _from_path
from desktop.playback import Timeline


def measure(path, *, exact=False):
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
    frame = (
        timeline.frame
        if exact or not sess.views
        else lambda index: sess.views.frame(timeline, index)
    )
    for i, fraction in enumerate((0, 0.1, 0.6, 0.9, 0.3, 0.55, 0.551, 0.552, 0.553, 1)):
        timed(f"seek{i}", lambda fraction=fraction: frame(round(timeline.count * fraction)))
    print(
        json.dumps(
            {
                "size": doc.size,
                "marks": timeline.marks,
                "tracked": len(sess.views.tracks) if sess.views and not exact else 0,
                "ms": stamps,
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("projects", type=Path, nargs="+")
    parser.add_argument(
        "--exact", action="store_true", help="Repaint each frame at full resolution"
    )
    args = parser.parse_args()
    for path in args.projects:
        measure(path, exact=args.exact)
