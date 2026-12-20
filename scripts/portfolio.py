"""Bundle editable studies, a standalone gallery and reference renders into a local ZIP."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
from impasto import Canvas, __version__
from PIL import Image
from psd_tools import PSDImage

ROOT = Path(__file__).resolve().parents[1]
WORKS = [
    ("koi", "锦池", "装饰绘画", "两尾鱼和睡莲各有独立图层组。最后一笔是红白锦鲤眼睛里的高光。"),
    ("headland", "海岬", "板绘厚涂", "从远处的海平线到近处的野花，试试单独查看浪花与崖壁的用笔。"),
    (
        "summer",
        "末班渡轮",
        "日系插画",
        "线稿、肤色、虹膜与衣领分层保留。近眼高光的两笔可以一起移动。",
    ),
    (
        "citrus",
        "蓝釉与柑橘",
        "油画静物",
        "深色釉面和柑橘的高光由多次叠色形成，画布保留上色的先后顺序。",
    ),
    (
        "anemones",
        "银莲花",
        "双色笔刷",
        "用渐变铺底，花瓣与花蕊全部由笔触绘成。纸纹和笔尖随原生工程保存。",
    ),
    (
        "canopy",
        "秋叶",
        "批次重画",
        "撤销最后一次重画，树冠会从 2,002 笔恢复为 3,002 笔，仍保留两笔独立高光。",
    ),
]


def checksum(file):
    result = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024**2), b""):
            result.update(chunk)
    return result.hexdigest()


def check_layers(doc, layers, psd, ora):
    """Check structure, visible embedded composites and all independently encoded layer extents."""
    expected = doc.read()
    names = [n["name"] for n in layers]
    tree = PSDImage.open(psd)
    records = list(tree.descendants())
    if [node.name for node in records] != names:
        raise ValueError(f"unexpected layer order in {psd}")
    np.testing.assert_array_equal(tree.topil(apply_icc=False).convert("RGBA"), expected)
    # Recover unmasked pixels, including those that make no contribution to the preview.
    raw = doc.draft()
    with raw.edit("Verify layer payloads"):
        for n in layers:
            if n["locked"]:
                raw.configure(n["id"], locked=False)
            if n["opacity"] != 1:
                raw.configure(n["id"], opacity=1)
    masked = raw.draft()
    for n in layers:
        if n["mask"]:
            raw.configure(n["id"], mask=None)

    def check_raster(image, offset, pixels, source):
        frame = Image.fromarray(pixels)
        bounds = frame.getbbox()
        if bounds is None:
            if image is not None and image.getbbox() is not None:
                raise ValueError(f"unexpected content in {source}")
            return
        if (
            image is None
            or offset != bounds[:2]
            or image.size != (bounds[2] - bounds[0], bounds[3] - bounds[1])
        ):
            raise ValueError(f"unexpected bounds in {source}")
        np.testing.assert_array_equal(image, frame.crop(bounds))

    with ZipFile(ora) as z:
        data = ET.fromstring(z.read("stack.xml"))

        parents = {}

        def visit(parent):
            for item in reversed(parent):
                parents[item] = parent
                yield item
                if item.tag == "stack":
                    yield from visit(item)

        entries = list(visit(data.find("stack")))
        if [item.get("name") for item in entries] != names:
            raise ValueError(f"unexpected layer order in {ora}")
        psd_nodes = {None: tree}
        ora_nodes = {None: data.find("stack")}
        for n, record, entry in zip(layers, records, entries, strict=True):
            if (
                record.parent is not psd_nodes[n["parent"]]
                or parents[entry] is not ora_nodes[n["parent"]]
            ):
                raise ValueError(f"unexpected parent group for {n['name']}")
            psd_nodes[n["id"]] = record
            ora_nodes[n["id"]] = entry
            if record.has_mask() != n["mask"] or record.is_group() != n["group"]:
                raise ValueError(f"unexpected PSD layer attributes for {n['name']}")
            if (
                record.has_mask()
                and record.mask.topil().tobytes() != doc._state.nodes[n["id"]].mask
            ):
                raise ValueError(f"unexpected PSD mask for {n['name']}")
            if record.visible != n["visible"] or record.opacity != round(n["opacity"] * 255):
                raise ValueError(f"unexpected PSD opacity for {n['name']}")
            if (
                entry.tag != ("stack" if n["group"] else "layer")
                or float(entry.get("opacity")) != n["opacity"]
                or entry.get("visibility") != ("visible" if n["visible"] else "hidden")
            ):
                raise ValueError(f"unexpected ORA layer attributes for {n['name']}")
            if not n["group"]:
                paint = raw.read(layer=n["id"])
                psd_image = record.topil(apply_icc=False) if record.has_pixels() else None
                check_raster(psd_image, record.bbox[:2], paint, "PSD " + n["name"])
                x, y = int(entry.get("x")), int(entry.get("y"))
                with z.open(entry.get("src")) as stream, Image.open(stream) as raster:
                    if n["mask"]:
                        paint = masked.read(layer=n["id"])
                    check_raster(raster, (x, y), paint, "ORA " + n["name"])
        with z.open("mergedimage.png") as stream, Image.open(stream) as img:
            np.testing.assert_array_equal(img, expected)


def collect(row, assets, source):
    key, title, kind, caption = row
    for ext in ("png", "impasto"):
        name = f"{key}.{ext}"
        shutil.copyfile(ROOT / "gallery" / name, assets / name)
    doc = Canvas.open(assets / (key + ".impasto"))
    layers = doc.layers()
    with Image.open(assets / (key + ".png")) as png:
        np.testing.assert_array_equal(png.convert("RGBA"), doc.read())
        png.thumbnail((224, 224), Image.Resampling.LANCZOS)
        png.save(assets / (key + "-small.png"))
    for ext in ("psd", "ora"):
        file = assets / f"{key}.{ext}"
        if source:
            shutil.copyfile(source / file.name, file)
        else:
            # Published gallery checks the raw 8-bit channels against PNG/ORA.
            doc.export(file, psd_depth=8 if ext == "psd" else None)
    check_layers(doc, layers, assets / (key + ".psd"), assets / (key + ".ora"))
    groups = sum(n["group"] for n in layers)
    strokes = sum(
        m["kind"] == "stroke" for n in layers if not n["group"] for m in doc.operations(n["id"])
    )
    print(key, len(layers) - groups, "paint layers,", strokes, "strokes", flush=True)
    return {
        "key": key,
        "title": title,
        "kind": kind,
        "caption": caption,
        "width": doc.width,
        "height": doc.height,
        "layers": len(layers) - groups,
        "groups": groups,
        "history": len(doc.history()),
        "strokes": strokes,
    }


def bundle(folder, layers=None):
    folder = folder.resolve()
    archive = folder.with_name(folder.name + ".zip")
    if archive.exists() or folder.exists():
        raise FileExistsError("choose a new output folder and ZIP name")
    folder.parent.mkdir(exist_ok=True, parents=True)
    # TemporaryDirectory on Windows can grant access only to the process owner.
    # Stage under the destination's ordinary inherited permissions before publication.
    with ExitStack() as cleanup:
        stage = folder.parent / (".impasto-gallery-" + uuid4().hex)
        stage.mkdir()
        cleanup.callback(shutil.rmtree, stage)
        output = stage / "portfolio"
        assets = output / "art"
        assets.mkdir(parents=True)
        catalog = [collect(row, assets, layers) for row in WORKS]
        template = Path(__file__).with_name("portfolio.html").read_text("utf-8")
        html = template.replace("__CATALOG__", json.dumps(catalog, ensure_ascii=False)).replace(
            "__VERSION__", __version__
        )
        (output / "index.html").write_text(html, encoding="utf-8")
        hashes = {
            p.relative_to(output).as_posix(): checksum(p)
            for p in sorted(output.rglob("*"))
            if p.is_file()
        }
        manifest = {"version": __version__, "works": catalog, "sha256": hashes}
        (output / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        files = [*hashes, "manifest.json"]
        with ZipFile(stage / "bundle.zip", "x", compression=ZIP_DEFLATED, compresslevel=5) as z:
            for name in files:
                z.write(output / name, name)
        with ZipFile(stage / "bundle.zip") as z:
            if z.testzip() is not None or set(z.namelist()) != set(files):
                raise ValueError("ZIP verification failed")
        output.rename(folder)
        (stage / "bundle.zip").rename(archive)
    print(folder / "index.html", archive, archive.stat().st_size, checksum(archive), sep="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".artifacts" / "Impasto-Gallery")
    parser.add_argument("--layers", type=Path, help="reuse PSD/ORA from benchmarks/deliver.py")
    args = parser.parse_args()
    bundle(args.output, args.layers)
