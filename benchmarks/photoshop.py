"""Opt-in Windows check inside Photoshop. Opens and closes only new disposable test files."""

from __future__ import annotations

import hashlib
import json
import runpy
import shutil
from pathlib import Path
from uuid import uuid4

import numpy as np
from PIL import Image


def run_editor(folder, exercise):
    import win32com.client

    # Absolute paths encoded as JS literals. Never reuse a previously opened file.
    script = r"""
    (function () {
      var root = FOLDER;
      var oldDialogs = app.displayDialogs;
      var previous = app.documents.length ? app.activeDocument : null;
      var doc = null;
      var names = [];
      function png(name) {
        doc.saveAs(new File(root + "/" + name + ".png"), new PNGSaveOptions(), true, Extension.LOWERCASE);
      }
      try {
        app.displayDialogs = DialogModes.NO;
        doc = app.open(new File(root + "/verify.psd"));
        EXERCISE
      } finally {
        try {
          if (doc) doc.close(SaveOptions.DONOTSAVECHANGES);
          if (previous) app.activeDocument = previous;
        } finally {
          app.displayDialogs = oldDialogs;
        }
      }
    })()
    """.replace("EXERCISE", exercise).replace("FOLDER", json.dumps(folder.resolve().as_posix()))
    app = win32com.client.Dispatch("Photoshop.Application")
    return app.DoJavaScript(script)


TREE = r"""
        var tree = doc.layers.getByName("\u6811\u51a0");
        var trunk = doc.layers.getByName("\u6811\u5e72");
        var sky = doc.layers.getByName("\u80cc\u666f");
        for (var i=0;i<doc.layers.length;i++) names.push(doc.layers[i].name);
        if (doc.layers.length !== 3 || tree.typename !== "ArtLayer" || !tree.visible) {
          throw Error("Unexpected layer structure");
        }
        var pos = tree.bounds[0].as("px");
        var posY = tree.bounds[1].as("px");
        png("visible");
        tree.visible = false;
        png("hidden");
        tree.visible = true;
        tree.translate(UnitValue(24,"px"),UnitValue(11,"px"));
        var moved = tree.bounds[0].as("px")-pos;
        var movedY = tree.bounds[1].as("px")-posY;
        png("moved");
        tree.visible = false;
        png("hidden_after_move");
        return [app.version,doc.width.as("px"),doc.height.as("px"),names.join(","),moved,
                movedY,trunk.visible,sky.visible].join("|");
"""


KOI = r"""
        var koi = "\u4e4c\u91d1", iris = "\u773c \u00b7 \u70b9\u775b";
        var scales = "\u53e0\u9cde \u00b7 \u7ec6\u91d1";
        var fish = doc.layerSets.getByName(koi);
        var eye = fish.artLayers.getByName(iris);
        var x = eye.bounds[0].as("px"), y = eye.bounds[1].as("px");
        png("before");
        eye.translate(UnitValue(2,"px"),UnitValue(-1,"px"));
        fish.artLayers.getByName(scales).opacity = 55;
        png("retouched");
        var save = new PhotoshopSaveOptions();
        save.layers = true;
        var edited = new File(root + "/retouched.psd");
        doc.saveAs(edited,save,true,Extension.LOWERCASE);
        doc.close(SaveOptions.DONOTSAVECHANGES);
        doc = null;
        doc = app.open(edited);
        fish = doc.layerSets.getByName(koi);
        eye = fish.artLayers.getByName(iris);
        png("reopened");
        return [app.version,eye.bounds[0].as("px")-x,eye.bounds[1].as("px")-y,
                fish.artLayers.getByName(scales).opacity].join("|");
"""


def image(path):
    with Image.open(path) as im:
        return np.array(im.convert("RGBA"))


def run():
    out = Path(".artifacts/photoshop") / uuid4().hex[:10]
    tutorial = runpy.run_path("examples/canopy.py")
    doc = tutorial["run"](out)
    delivery = out / "canopy"
    doc.deliver(delivery, revision=doc.version)
    np.testing.assert_array_equal(image(delivery / "canopy.png"), doc.read())
    native = type(doc).open(delivery / "canopy.impasto")
    assert native.version == doc.version and native.history() == doc.history()
    target = out / "verify.psd"
    shutil.copyfile(delivery / "canopy.psd", target)
    checksum = hashlib.sha256(target.read_bytes()).hexdigest()
    print(f"Testing only {target}", flush=True)
    result = run_editor(out, TREE)
    print(result, flush=True)
    version, w, h, names, motion, vertical, trunk, sky = result.split("|")
    assert hashlib.sha256(target.read_bytes()).hexdigest() == checksum
    assert (int(w), int(h)) == doc.size and names == "树冠,树干,背景"
    assert abs(float(motion) - 24) < 0.01 and trunk == sky == "true"
    assert abs(float(vertical) - 11) < 0.01
    visible, hidden, moved, hidden_again = [
        image(out / f"{name}.png") for name in ("visible", "hidden", "moved", "hidden_after_move")
    ]
    np.testing.assert_array_equal(hidden, hidden_again)

    def metrics(a, b):
        d = np.abs(a.astype("i2") - b.astype("i2"))
        return {
            "changed_pixels": int(np.any(d != 0, axis=2).sum()),
            "mean_channel_delta": round(float(d.mean()), 4),
            "max_delta": int(d.max()),
        }

    leaves = np.any(visible != hidden, axis=2)
    assert leaves.sum() > 10000
    assert np.count_nonzero(np.any(visible != moved, axis=2)) > 10000
    top = doc.active
    source = doc.read()
    doc.configure(top, visible=False)
    no_crown = doc.read()
    doc.configure(top, visible=True)
    crown = doc.read(layer=top)
    alpha = crown[:, :, 3] > 0
    combined = alpha.copy()
    combined[11:, 24:] |= alpha[:-11, :-24]
    outside = int(np.count_nonzero(np.any(visible != moved, axis=2) & ~combined))
    report = {
        "version": version,
        "canvas": doc.size,
        "layers_top_first": names.split(","),
        "tree_shift": [int(float(motion)), int(float(vertical))],
        "source_preserved": True,
        "hidden_lower_layers_differ": metrics(hidden, hidden_again),
        "editor_vs_native": metrics(visible, source),
        "hidden_vs_native": metrics(hidden, no_crown),
        "toggle_effect": metrics(visible, hidden),
        "move_effect": metrics(visible, moved),
        "move_outside_both_silhouettes": outside,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    (out / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    assert not outside
    return report


def check_layered_save():
    """Edit two children of one group in Photoshop, save a new PSD and open it again."""
    from impasto import Canvas
    from psd_tools import PSDImage

    out = Path(".artifacts/photoshop") / uuid4().hex[:10]
    out.mkdir(parents=True)
    doc = Canvas.open("gallery/koi.impasto")
    doc.deliver(out / "koi")
    original = out / "koi" / "koi.psd"
    target = out / "verify.psd"
    shutil.copyfile(original, target)
    checksum = hashlib.sha256(original.read_bytes()).digest()
    version, dx, dy, opacity = run_editor(out, KOI).split("|")
    assert hashlib.sha256(target.read_bytes()).digest() == checksum
    assert (round(float(dx), 3), round(float(dy), 3)) == (2, -1)
    assert abs(float(opacity) - 55) < 0.3
    assert Canvas.open(out / "koi" / "koi.impasto").history() == doc.history()
    reference = image(out / "koi" / "koi.png")
    np.testing.assert_array_equal(reference, doc.read())

    def hierarchy(psd):
        return [
            (item.parent.name, item.name, item.is_group(), item.has_mask(), item.visible)
            for item in psd.descendants()
        ]

    source = PSDImage.open(original)
    np.testing.assert_array_equal(
        np.asarray(source.topil(apply_icc=False).convert("RGBA")), reference
    )
    edited = PSDImage.open(out / "retouched.psd")
    rows = hierarchy(source)
    assert rows == hierarchy(edited)
    groups = sum(group for _, _, group, _, _ in rows)
    masks = sum(mask for _, _, _, mask, _ in rows)
    before = image(out / "before.png")
    result = image(out / "retouched.png")
    reopened = image(out / "reopened.png")
    np.testing.assert_array_equal(result, reopened)
    changed = np.any(before != reopened, axis=2)
    expected = np.zeros_like(changed)
    for psd in (source, edited):
        for layer in psd.descendants():
            if layer.parent.name == "乌金" and layer.name in {"叠鳞 · 细金", "眼 · 点睛"}:
                l, t, r, b = layer.bbox
                expected[t:b, l:r] = True
    assert changed.any() and not (changed & ~expected).any()
    report = {
        "editor_version": version,
        "revision": doc.version,
        "history": len(doc.history()),
        "paint_layers": len(rows) - groups,
        "groups": groups,
        "masks": masks,
        "hierarchy_preserved": True,
        "source_preserved": True,
        "eye_shift": [float(dx), float(dy)],
        "masked_layer_opacity_percent": float(opacity),
        "changed_pixels": int(changed.sum()),
        "changed_outside_layers": int((changed & ~expected).sum()),
        "png_after_reopen_identical": True,
        "editor_vs_reference_mean": round(float(np.abs(before.astype("i2") - reference).mean()), 4),
    }
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(out, report)
    return report


if __name__ == "__main__":
    run()
    check_layered_save()
