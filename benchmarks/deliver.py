"""Reproduce editable handoffs, independently decode each layer and verify both previews."""

from __future__ import annotations

import argparse
import io
import json
import shutil
import zipfile
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np
from impasto import Canvas
from PIL import Image
from psd_tools import PSDImage


def in_photoshop(source):
    import win32com.client

    folder = source.parent / "checks" / uuid4().hex
    folder.mkdir(parents=True)
    shutil.copyfile(source, folder / "probe.psd")
    js = r"""
    (function(){
      var root = ROOT;
      var dialogMode = app.displayDialogs;
      var initial = app.documents.length ? app.activeDocument : null, d = null;
      try {
        app.displayDialogs = DialogModes.NO;
        d=app.open(new File(root + "/probe.psd"));
        var data = [app.version,d.layers.length,d.layerSets.length];
        if (d.layerSets.length && d.layerSets[0].layerSets.length) {
          var outer=d.layerSets[0], inner=outer.layerSets[0], spot=inner.layers[0];
          data.push(outer.name,inner.name,spot.name,spot.opacity,d.layers[0].visible);
        }
        d.saveAs(new File(root + "/editor.png"),new PNGSaveOptions(),true,Extension.LOWERCASE);
        return data.join("|");
      } finally {
        try {
          if (d) d.close(SaveOptions.DONOTSAVECHANGES);
          if (initial) app.activeDocument=initial;
        } finally {app.displayDialogs=dialogMode;}
      }
    })()
    """.replace("ROOT", json.dumps(folder.resolve().as_posix()))
    result = win32com.client.Dispatch("Photoshop.Application").DoJavaScript(js)
    with Image.open(folder / "editor.png") as im:
        return result.split("|"), np.asarray(im.convert("RGBA"))


def fixture():
    c = Canvas(160, 120)
    c.configure(name="纸")
    c.fill("#103040")
    parent = c.group("灯光")
    inner = c.group("内层", parent=parent)
    mask = np.full((120, 160), 255, dtype="u1")
    mask[:, :80] = 0
    c.layer("光晕", parent=inner, mask=mask, opacity=0.6)
    c.stroke([(80, 60)], "white", 96)
    c.layer("隐藏", visible=False)
    c.fill("crimson")
    return c


def handoff(name, c, folder, photoshop=False):
    before = c.summary()
    reference = c.read()
    layers = c.layers()
    psd = folder / (name + ".psd")
    ora = folder / (name + ".ora")
    start = perf_counter()
    report = c.export(psd, psd_depth=8)
    psd_ms = 1000 * (perf_counter() - start)
    info = c.export(ora)
    assert c.summary() == before
    decoded = PSDImage.open(psd)
    records = list(decoded.descendants())
    assert [n["name"] for n in layers] == [m.name for m in records]
    assert report["layer_count"] == len(layers)
    for n, m in zip(layers, records, strict=True):
        assert m.visible == n["visible"] and m.opacity == round(n["opacity"] * 255)
        assert m.has_mask() == n["mask"] and m.is_group() == n["group"]
        if not n["group"] and n["count"] and not n["mask"] and n["opacity"] == 1:
            x, y, r, b = m.bbox
            if r > x and b > y:
                # Compare all RGBA samples in the encoded layer with isolated source pixels.
                raw = np.asarray(m.topil(apply_icc=False).convert("RGBA"))
                np.testing.assert_array_equal(raw, c.read((x, y, r, b), layer=n["id"]))
    np.testing.assert_array_equal(
        np.asarray(decoded.topil(apply_icc=False).convert("RGBA")), reference
    )
    with zipfile.ZipFile(ora) as z, Image.open(io.BytesIO(z.read("mergedimage.png"))) as preview:
        np.testing.assert_array_equal(np.asarray(preview), reference)
    row = {
        "size": c.size,
        "layers": len(layers),
        "psd_bytes": psd.stat().st_size,
        "ora_bytes": ora.stat().st_size,
        "psd_ms": round(psd_ms, 3),
        "psd_preview_exact": True,
        "ora_preview_exact": True,
        "psd_masks": sum(n["mask"] for n in layers),
        "ora_baked_masks": len(info["baked_masks"]),
    }
    if photoshop:
        result, rendered = in_photoshop(psd)
        assert int(result[1]) == sum(n["parent"] is None for n in layers)
        if name == "groups":
            assert result[3:6] == ["灯光", "内层", "光晕"] and result[-1] == "false"
            assert abs(float(result[6]) - 60) < 0.1
            np.testing.assert_array_equal(rendered[60, 60], reference[60, 60])
            assert rendered[60, 90, 0] > 120
        d = np.abs(rendered.astype("i2") - reference)
        row["photoshop"] = {
            "version": result[0],
            "root_layers": int(result[1]),
            "groups": int(result[2]),
            "mean_channel_delta": round(float(d.mean()), 4),
            "p99_channel_delta": round(float(np.percentile(d, 99)), 2),
            "max_channel_delta": int(d.max()),
        }
    print(name, row, flush=True)
    return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path(".artifacts/delivery"))
    parser.add_argument("--photoshop", action="store_true")
    args = parser.parse_args()
    folder = args.output
    folder.mkdir(exist_ok=True, parents=True)
    report = {}
    for name in ("groups", "headland", "summer", "citrus", "anemones", "koi", "canopy"):
        c = fixture() if name == "groups" else Canvas.open(Path("gallery") / (name + ".impasto"))
        report[name] = handoff(name, c, folder, args.photoshop)
        (folder / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
