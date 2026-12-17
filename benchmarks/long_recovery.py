"""Replay the accidental gradient deletion against an independent R5 draft."""

import argparse
import json
from pathlib import Path

import numpy as np
from impasto import Canvas


def recover(source, out):
    c = Canvas.open(source)
    d = c.draft()
    old = next(h["id"] for h in c.history() if h["label"].startswith("r2 山与海"))
    prior = c.draft()
    prior.restore(old)
    ridge = c.layer_id("ridge")

    def gradient(name):
        marks = prior.operations(prior.layer_id(name))
        (key,) = [o["id"] for o in marks if o["kind"] == "gradient"]
        return prior.inspect(key)

    assert gradient("ridge")["has_selection"] and not gradient("sea")["has_selection"]
    missing = gradient("ridge")["id"]
    assert [m for m in prior.operations(ridge) if m["id"] != missing] == c.operations(ridge)
    # Refuse to silently replace any later retouch on this same layer.
    np.testing.assert_array_equal(
        prior.snapshot(layer=ridge, without=missing).read(), c.read(layer=ridge)
    )
    mask = c.silhouette(ridge)
    with d.edit("Recover ridge shading", base=c.version):
        d.restore_layer_content(ridge, old)
        outside = int(np.count_nonzero(np.any(c.read() != d.read(), axis=2) & (mask == 0)))
        d.constrain(missing, mask)
    info, sheet = d.review_changes(c.version, max_side=320)
    assert info["count"] > 0
    assert not np.any(np.any(c.read() != d.read(), axis=2) & (c.silhouette(ridge) == 0))
    other = [l["id"] for l in c.layers() if l["id"] != ridge]
    for key in other:
        np.testing.assert_array_equal(c.read(layer=key), d.read(layer=key))
    path = source.with_name("recovery.impasto")
    d.save(path)
    reopened = Canvas.open(path)
    np.testing.assert_array_equal(reopened.read(), d.read())
    reopened.undo()
    np.testing.assert_array_equal(reopened.read(), c.read())
    sheet.save(out / "recovery.png")
    info.update(
        other_layers_verified=len(other),
        source=source.name,
        outside_before=outside,
        outside_after=0,
    )
    (out / "recovery.json").write_text(json.dumps(info, indent=2) + "\n", "utf8")
    print(info)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    recover(args.source, args.out)
