"""Secondary test on separate copies. Hide the last visible layer, save, reopen, restore."""

import argparse
import contextlib
import json
import subprocess
import time
import urllib.request
from pathlib import Path

from reopen import read
from studio import Studio


def change(studio, visible):
    if studio.kind == "pm":
        rows = studio.canvas.summary()["layers"]
    elif studio.kind == "kl":
        rows = json.loads(studio.klad("ls", "--json"))["layers"]
    else:
        doc = studio.arachne("image", "layers")["documents"][0]
        rows = doc["layers"]
    marker = studio.folder.parent / "layer.json"
    if visible:
        name = read(marker)["name"]
        item = next(x for x in rows if x["name"] == name and not x["visible"])
    else:
        item = next(x for x in reversed(rows) if x["visible"])
        if sum(x["name"] == item["name"] for x in rows) != 1:
            raise ValueError("Layer name collision")
        marker.write_text(json.dumps({"name": item["name"], "layer": item["id"]}), encoding="utf-8")
    key = item["id"]
    if studio.kind == "pm":
        studio.canvas.configure(key, visible=visible)
    elif studio.kind == "kl":
        studio.klad("set", key, "visible=" + json.dumps(visible))
    else:
        # Same transaction and revision check as the Arachne 0.4.0 layer eye button.
        port = int(studio.server.args[-1])
        url = f"http://127.0.0.1:{port}/api/projects/{studio.project}/paint/commands"
        command = {
            "op": "image",
            "action": "updateLayer",
            "documentId": doc["id"],
            "layerId": key,
            "patch": {"visible": visible},
        }
        data = json.dumps({"revision": studio.revision, "operations": [command]}).encode()
        req = urllib.request.Request(url, data, headers={"Content-Type": "application/json"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=60) as response:
            response.read()
        updated = studio.arachne("image", "layers")["documents"][0]["layers"]
        assert next(x["visible"] for x in updated if x["id"] == key) is visible


def worker(config, art, folder, action):
    with contextlib.closing(Studio(config, folder, art, 0)) as studio:
        studio.start()
        if action == "restore":
            studio.render(folder / "still-hidden.png")
        change(studio, action == "restore")
        studio.finish()


def verify(lab, label):
    import numpy as np
    from PIL import Image

    work = lab / "trials" / label
    base = lab / "visibility" / label
    folder = base / f"check-{len(list(base.glob('check-*'))) + 1:02d}"
    art = work / read(work / "stage4.json")["file"]
    env = "pm-env" if read(work / "runtime.json")["engine"] == "pm" else "driver-env"
    exe = lab / env / "Scripts/python.exe"
    outcome = {"id": label}
    for action in ("hide", "restore"):
        dest = folder / action
        dest.mkdir(parents=True)
        start = time.perf_counter()
        with (dest / "log.txt").open("wb") as log:
            status = subprocess.run(
                [
                    exe,
                    "-E",
                    "-s",
                    "-X",
                    "utf8",
                    __file__,
                    lab,
                    label,
                    "--worker",
                    dest,
                    art,
                    action,
                ],
                cwd=dest,
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
            ).returncode
        outcome[action] = {"status": status, "seconds": round(time.perf_counter() - start, 5)}
        if status:
            print((dest / "log.txt").read_text(encoding="utf-8")[-700:])
            break
        art = dest / art.name
    else:
        a, b, c, d = [
            np.asarray(Image.open(file).convert("RGBA"), dtype=np.int16)
            for file in (
                work / "stage4.png",
                folder / "hide/final.png",
                folder / "restore/still-hidden.png",
                folder / "restore/final.png",
            )
        ]
        outcome.update(read(folder / "layer.json"))
        for k, x, y in (("hidden", a, b), ("reopen", b, c), ("restored", a, d)):
            diff = np.abs(x - y)
            outcome[k] = {"changed": int((diff.max(axis=2) > 0).sum()), "maximum": int(diff.max())}
    (folder / "outcome.json").write_text(json.dumps(outcome, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(outcome, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("lab", type=Path)
    p.add_argument("labels", nargs="+")
    p.add_argument("--worker", nargs=3)
    args = p.parse_args()
    root = args.lab.resolve()
    if args.worker:
        dst, source, what = args.worker
        worker(
            read(root / "trials" / args.labels[0] / "runtime.json"), Path(source), Path(dst), what
        )
    else:
        for name in args.labels:
            verify(root, name)
