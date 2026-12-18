"""Bundle the prototype with local gallery paintings for offline review."""

import hashlib
import json
import sys
from base64 import b64encode
from io import BytesIO
from pathlib import Path

from impasto import Canvas

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "dist"
SAMPLES = {
    "headland": (
        "海岬灯塔",
        [
            ("天空", [0, 1]),
            ("云层", [2]),
            ("远山与海面", [3, 4]),
            ("归帆", [5]),
            ("海岬与浪花", [6, 7]),
            ("白房与树丛", [8]),
            ("灯塔", [9]),
            ("前景岩石", [10]),
            ("滨海野花", [11, 12]),
        ],
    ),
    "koi": (
        "莲池游鲤",
        [
            ("靛青底色", [0]),
            ("水下流影", [1]),
            ("水草", [2]),
            ("乌金", [3]),
            ("红白", [12]),
            ("水波", [21]),
            ("睡莲", [22]),
            ("落花与金箔", [25]),
        ],
    ),
    "anemones": (
        "银莲花",
        [
            ("普鲁士蓝", [0]),
            ("茎与叶", [1]),
            ("风铃草", [2]),
            ("朱红", [3, 4, 5]),
            ("象牙白", [6, 7, 8]),
            ("玫瑰粉", [9, 10, 11]),
        ],
    ),
    "summer": (
        "夏日海风",
        [
            ("晴空", [0, 1]),
            ("海面与电线", [2, 3]),
            ("头发与飘带", [4, 5]),
            ("衣领", [6, 7, 8, 9]),
            ("面庞", [10, 11, 12, 13]),
            ("双眼", list(range(14, 20))),
            ("刘海与发饰", [20, 21, 22]),
            ("浪花", [23]),
        ],
    ),
}


def encode(image):
    out = BytesIO()
    image.save(out, "WEBP", lossless=True, method=2)
    return "data:image/webp;base64," + b64encode(out.getvalue()).decode()


def render(key, title, groups):
    path = ROOT / "gallery" / (key + ".impasto")
    digest = hashlib.sha256(path.read_bytes() + repr((title, groups)).encode()).hexdigest()
    cache = ROOT / ".artifacts" / "studio-ui" / (digest + ".json")
    cache.parent.mkdir(exist_ok=True, parents=True)
    if cache.exists() and "--refresh" not in sys.argv:
        return cache.read_text(encoding="utf8")
    doc = Canvas.open(path)
    layers = doc.layers()
    assert [i for _, ids in groups for i in ids] == [
        i for i, l in enumerate(layers) if not l["parent"]
    ]
    plates = []
    for name, indices in groups:
        image = doc.image(
            without=[l["id"] for i, l in enumerate(layers) if not l["parent"] and i not in indices]
        )
        if not image.getbbox():
            raise ValueError(name)
        plates.append([name, encode(image)])
    data = json.dumps(
        {
            "title": title,
            "key": key,
            "size": doc.size,
            "thumb": encode(doc.image(max_side=480)),
            "layers": plates,
        },
        ensure_ascii=False,
    )
    cache.write_text(data, encoding="utf8")
    return data


def replay(key):
    """Follow the saved branch, omitting revisions with no visible change."""
    path = ROOT / "gallery" / (key + ".impasto")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    cache = ROOT / ".artifacts" / "studio-ui" / f"replay-v1-{digest}.json"
    if cache.exists() and "--refresh" not in sys.argv:
        return cache.read_text(encoding="utf8")
    doc = Canvas.open(path)
    parents = {h["id"]: h["parent"] for h in doc.history()}
    branch = []
    revision = doc.version
    while revision:
        branch.append(revision)
        revision = parents[revision]
    frames = []
    previous = None
    for rev in reversed(branch):
        image = doc.image(revision=rev, max_side=1200)
        if image == previous:
            continue
        previous = image
        out = BytesIO()
        image.save(out, "WEBP", quality=86, method=3)
        frames.append("data:image/webp;base64," + b64encode(out.getvalue()).decode())
    print(key, len(frames), "frames", flush=True)
    data = json.dumps(frames)
    cache.write_text(data, encoding="utf8")
    return data


if __name__ == "__main__":
    data = "[" + ",".join(render(key, *entry) for key, entry in SAMPLES.items()) + "]"
    replays = "[" + ",".join(replay(key) for key in SAMPLES) + "]"
    OUT.mkdir(exist_ok=True)
    page = (HERE / "template.html").read_text(encoding="utf8")
    for name in ["studio.css", "icons.js", "studio.js"]:
        source = (HERE / name).read_text(encoding="utf8")
        page = page.replace("{{" + name + "}}", source)
    (OUT / "PhotoMind.html").write_text(page.replace("{{samples}}", data).replace("{{replays}}", replays), encoding="utf8")
    print(OUT / "PhotoMind.html")
