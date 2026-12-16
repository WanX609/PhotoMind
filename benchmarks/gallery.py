"""Check the committed PNGs against their projects using only the installed SDK."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

import impasto
import numpy as np
from PIL import Image


def validate(project):
    doc = impasto.Canvas.open(project)
    frame = doc.read()
    with Image.open(project.with_suffix(".png")) as png:
        np.testing.assert_array_equal(np.asarray(png), frame)
    version = doc.version
    restored = doc.summary()
    counts = Counter(
        op["kind"]
        for layer in doc.layers()
        if not layer["group"]
        for op in doc.operations(layer["id"])
    )
    doc.undo()
    doc.snapshot()
    assert doc.redo() == version
    doc.clear_cache()
    np.testing.assert_array_equal(doc.read(), frame)
    assert doc.summary() == restored
    return {
        "size": doc.size,
        "layers": len(doc.layers()),
        "history": restored["history"],
        "operations": dict(sorted(counts.items())),
        "project_bytes": project.stat().st_size,
        "rgba_sha256": hashlib.sha256(frame).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=Path("gallery"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    records = {}
    for stem in ("headland", "citrus", "summer", "anemones", "koi"):
        records[stem] = validate(args.input / (stem + ".impasto"))
        print(stem, records[stem]["operations"], records[stem]["rgba_sha256"], flush=True)
    if args.output:
        args.output.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
