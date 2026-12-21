"""Compare Photoshop recomposition before/after editing real 8- and 16-bit PSDs.

Requires Windows, Photoshop and pywin32. Only temporary PSD copies are edited.
Use a full-canvas opaque painting with a visible unlocked normal top layer.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from time import perf_counter
from uuid import uuid4

import numpy as np
from impasto import Canvas
from PIL import Image
from psd_tools import PSDImage


def editor(folder):
    import win32com.client

    js = r"""
    (function(){
        var folder=ROOT;
        var mode=app.displayDialogs, original=app.documents.length?app.activeDocument:null;
        var doc=null, copy=null, data=[];
        function snapshot(name){
            copy=doc.duplicate("PhotoMind proof",true);
            if(copy.colorProfileName!="sRGB IEC61966-2.1")
                copy.convertProfile("sRGB IEC61966-2.1",Intent.RELATIVECOLORIMETRIC,true,false);
            if(copy.bitsPerChannel!=BitsPerChannelType.EIGHT)
                copy.bitsPerChannel=BitsPerChannelType.EIGHT;
            copy.saveAs(new File(folder+"/"+name+".png"),new PNGSaveOptions(),true,Extension.LOWERCASE);
            copy.close(SaveOptions.DONOTSAVECHANGES);copy=null;
        }
        try{
            app.displayDialogs=DialogModes.NO;
            doc=app.open(new File(folder+"/probe.psd"));
            data.push(app.version,doc.bitsPerChannel,doc.colorProfileName,doc.layers.length,doc.layers[0].name);
            var top=doc.layers[0];
            top.visible=false;
            snapshot("hidden");
            top.visible=true;
            snapshot("shown");
            top.opacity=55;
            snapshot("edited");
            var output=new File(folder+"/revised.psd");
            var options=new PhotoshopSaveOptions();
            options.layers=true;options.embedColorProfile=true;
            doc.saveAs(output,options,true,Extension.LOWERCASE);
            doc.close(SaveOptions.DONOTSAVECHANGES); doc=null;
            doc=app.open(output);
            data.push(doc.bitsPerChannel,doc.colorProfileName,doc.layers.length,doc.layers[0].name,doc.layers[0].opacity);
            snapshot("reopened");
            return data.join("|");
        }finally{
            try{
                if(copy)copy.close(SaveOptions.DONOTSAVECHANGES);
                if(doc)doc.close(SaveOptions.DONOTSAVECHANGES);
                if(original)app.activeDocument=original;
            }finally{app.displayDialogs=mode;}
        }
    })()
    """.replace("ROOT", json.dumps(folder.resolve().as_posix()))
    return win32com.client.Dispatch("Photoshop.Application").DoJavaScript(js).split("|")


def compare(actual, target):
    d = np.abs(actual.astype("i2") - target)
    peak = d.max(axis=2)
    return {
        "rgb_mae": round(float(d.mean()), 5),
        "max_channel_delta": int(d.max()),
        "p99_pixel_delta": float(np.percentile(peak, 99)),
        "pixels_over_10": int(np.count_nonzero(peak > 10)),
    }


def check(c, folder, depth):
    folder.mkdir()
    path = folder / "probe.psd"
    start = perf_counter()
    report = c.export(path, psd_depth=depth, overwrite=False)
    elapsed = perf_counter() - start
    original = PSDImage.open(path)
    data = editor(folder)
    saved = PSDImage.open(folder / "revised.psd")

    def layout(psd):
        return [
            (layer.name, layer.has_mask(), layer.visible, layer.is_group())
            for layer in psd.descendants()
        ]

    assert layout(original) == layout(saved)
    assert original.depth == saved.depth == depth and len(layout(saved)) == report["layer_count"]
    assert data[1:5] == data[5:9] and abs(float(data[9]) - 55) < 0.25
    pics = {}
    for name in ("shown", "hidden", "edited", "reopened"):
        with Image.open(folder / (name + ".png")) as im:
            pics[name] = np.asarray(im.convert("RGB"))
    top = c._state.roots[-1]
    draft = c.draft()
    draft.configure(top, visible=False)
    hidden = draft.read()[..., :3]
    draft.configure(top, visible=True, opacity=saved[-1].opacity / 255)
    metrics = {
        "photoshop": data[0],
        "profile": data[2],
        "layers": len(layout(saved)),
        "masks": sum(m[1] for m in layout(saved)),
        "bytes": path.stat().st_size,
        "export_ms": round(elapsed * 1000),
        "shown": compare(pics["shown"], c.read()[..., :3]),
        "hidden": compare(pics["hidden"], hidden),
        "changed_on_hide": int((pics["hidden"] != pics["shown"]).any(axis=2).sum()),
        "opacity_55": compare(pics["edited"], draft.read()[..., :3]),
        "reopened_vs_edited": compare(pics["reopened"], pics["edited"]),
    }
    assert metrics["changed_on_hide"] > 0
    # The saved file is the input here, not the original PhotoMind PSD or
    # its merged compatibility preview. Continue on a detached project.
    incoming = Canvas.open(folder / "revised.psd")
    metrics["import_vs_photoshop"] = compare(incoming.read()[..., :3], pics["reopened"])
    assert len(incoming.layers()) == len(layout(saved))
    project = c.draft()
    started = perf_counter()
    received = project.receive_layers(folder / "revised.psd", base=project.version)
    metrics["receive_ms"] = round((perf_counter() - started) * 1000)
    metrics["preserved"] = len(received["preserved"])
    metrics["receive_vs_photoshop"] = compare(project.read()[..., :3], pics["reopened"])
    assert project.undo() == c.version
    project.redo()
    with project.edit("Agent continuation"):
        project.layer("Retouch")
        project.stroke([(10, 12), (30, 18)], "#efb76f", 6)
    project.save(folder / "continued.photomind")
    again = Canvas.open(folder / "continued.photomind")
    np.testing.assert_array_equal(again.read(), project.read())
    again.export(folder / "continued.psd", overwrite=False)
    return metrics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("dest", type=Path)
    args = parser.parse_args()
    c = Canvas.open(args.source)
    top = c._state.nodes[c._state.roots[-1]]
    assert top.visible and not top.locked and top.opacity == 1 and top.mode == "normal"
    assert c.read()[..., 3].min() == 255
    folder = args.dest / uuid4().hex
    folder.mkdir(parents=True)
    print(folder, flush=True)
    result = {"size": c.size, "revision": c.version}
    for depth in (16, 8):
        row = check(c, folder / str(depth), depth)
        print(depth, row, flush=True)
        result[str(depth)] = row
        (folder / "report.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )


if __name__ == "__main__":
    main()
