"""Offline validation. Read the released ZIPs without extracting or running any artist code."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from io import BytesIO
from pathlib import Path
from statistics import mean
from zipfile import ZipFile

import numpy as np
from aggregate import DIMENSIONS, REF_SHA, TOKENS
from metrics import Reference, dollars, revision
from PIL import Image


def require(ok, label):
    if not ok:
        raise ValueError(label)


def equal(a, b, label):
    require(math.isclose(a, b, rel_tol=0, abs_tol=0.00011), f"{label}: {a} != {b}")


def check_zip(z):
    names = z.namelist()
    hashes = [s.split("  ", 1) for s in z.read("SHA256SUMS.txt").decode().splitlines()]
    require(len(names) == len(set(names)) == len(hashes) + 1, z.filename)
    checked = set()
    for sha, key in hashes:
        require(key not in checked and key != "SHA256SUMS.txt", key)
        require(hashlib.sha256(z.read(key)).hexdigest() == sha, key)
        checked.add(key)
    print("OK", Path(z.filename).name, len(checked), "verified entries", flush=True)


def model_stats(records, row):
    name = row["id"]
    calls = []
    for call in row["calls"]:
        base = f"trials/{name}/call-{call['call']:02d}/"
        packet = json.loads(records.read(base + "stats.json"))
        require(packet["model"] == "gpt-6.3-astra" and packet["effort"] == "medium", base)
        require(packet["images"][0] == "teton.jpg", base)
        require(
            packet["images"][1:]
            == ([f"stage{call['stage'] - 1}.png"] if call["stage"] > 1 else []),
            base,
        )
        events = [
            json.loads(line) for line in records.read(base + "events.jsonl").splitlines() if line
        ]
        completed = [e["usage"] for e in events if e["type"] == "turn.completed"]
        require(completed == [packet["usage"]], base)
        require(
            all(
                e["item"]["type"] in {"agent_message", "reasoning"}
                for e in events
                if e["type"] == "item.completed"
            ),
            base,
        )
        calls.append(packet)
        if call["ok"]:
            ans = json.loads(records.read(base + "answer.json"))
            code = records.read(f"trials/{name}/s{call['stage']}.py").decode()
            require(code.strip() == ans["source"].strip(), f"Script mismatch {base}")
            if call["stage"] == 1:
                require(
                    records.read(f"trials/{name}/shared.py").decode().strip()
                    == ans["shared"].strip(),
                    base,
                )
        equal(dollars(packet["usage"]), call["usd"], name)
    require(len(calls) == row["requests"] <= 12, name)
    for key in TOKENS:
        require(sum(p["usage"].get(key, 0) for p in calls) == row["usage"][key], key)
    equal(sum(p["model_s"] for p in calls), row["model"], name)
    equal(sum(dollars(p["usage"]) for p in calls), row["usd"], name)
    raw = [
        json.loads(records.read(p))
        for p in records.namelist()
        if p.startswith(f"trials/{name}/attempt-") and p.endswith("/samples.json")
    ]
    require(len(raw) == len(row["attempts"]), name)
    equal(sum(r["duration"] for r in raw), row["engineTime"], name)
    equal(row["model"] + row["engineTime"], row["time"], name)
    require(row["time"] <= 1800, name)
    require(abs(max(r["peak_rss"] for r in raw) / (1024**2) - row["rss"]) < 0.001, name)
    equal(sum(r["cpu_s_lower"] for r in raw), row["cpu"], name)


def validate(round_id, folder, rows):
    with (
        ZipFile(folder / f"teton-r{round_id}-records.zip") as records,
        ZipFile(folder / f"teton-r{round_id}-projects.zip") as projects,
    ):
        for z in [records, projects]:
            check_zip(z)
            photo = z.read("references/teton.jpg")
            require(hashlib.sha256(photo).hexdigest() == REF_SHA, z.filename)
        ref = Reference(BytesIO(photo))
        for row in rows:
            name = row["id"]
            base = f"trials/{name}/"
            model_stats(records, row)
            prior = None
            for s in row["stages"]:
                n = s["stage"]
                doc = json.loads(records.read(base + f"stage{n}.json"))
                item = base + doc["file"].replace("\\", "/")
                require(
                    any(p == item or p.startswith(item + "/") for p in projects.namelist()), item
                )
                image = projects.read(base + f"stage{n}.png")
                require(hashlib.sha256(image).hexdigest() == s["sha"], item)
                require(image == records.read(item.rsplit("/", 1)[0] + "/final.png"), item)
                calc = ref.measure(BytesIO(image))
                for k, v in calc.items():
                    equal(v, s[k], k)
                if prior is not None:
                    require(revision(BytesIO(prior), BytesIO(image)) == s["changes"], name)
                prior = image
                require(doc["total_source"] == s["source"] <= 40960, name)
            scores = []
            all_slots = set()
            for rating in row["judgment"]["ratings"]:
                panel = rating["panel"]
                slot = rating["slot"]
                prefix = f"judging/round-{round_id}/{panel}/"
                require(json.loads(records.read(prefix + "key.json"))[slot] == name, prefix)
                response = next(
                    p
                    for p in records.namelist()
                    if p.startswith(prefix + "call-") and p.endswith("/answer.json")
                )
                raw = json.loads(records.read(response))[slot]
                require(all(rating[k] == v for k, v in raw.items()), prefix)
                all_slots.add(slot)
                scores.append(mean(raw[d] for d in DIMENSIONS))
            require(all_slots == set("ABC") and len(scores) == 3, name)
            equal(mean(scores), row["judgment"]["score"], name)
            print(
                "OK", name, "raw calls, cost, time, memory, 4 stages, image metrics, rotated panel"
            )


def check_visibility(layers, folder, trial):
    """Independently measure the hidden, reopened and restored native exports."""
    base = "visibility/" + trial["id"] + "/"
    paths = sorted(
        k for k in layers.namelist() if k.startswith(base) and k.endswith("/outcome.json")
    )
    require(len(paths) == len(trial["visibility"]) > 0, base)
    with ZipFile(folder / f"teton-r{trial['round']}-projects.zip") as projects:
        raw = projects.read("trials/" + trial["id"] + "/stage4.png")

    def rgba(png):
        with Image.open(BytesIO(png)) as im:
            return np.asarray(im.convert("RGBA"), dtype=np.int16)

    original = rgba(raw)
    for path, outcome in zip(paths, trial["visibility"], strict=True):
        require(json.loads(layers.read(path)) == outcome, path)
        if outcome.get("restore", {}).get("status") != 0:
            continue
        root = path.removesuffix("outcome.json")
        hidden, reopened, restored = [
            rgba(layers.read(root + name))
            for name in ("hide/final.png", "restore/still-hidden.png", "restore/final.png")
        ]
        for key, a, b in (
            ("hidden", hidden, original),
            ("reopen", reopened, hidden),
            ("restored", restored, original),
        ):
            require(a.shape == b.shape, path)
            diff = np.abs(a - b)
            require(int(np.any(diff, axis=2).sum()) == outcome[key]["changed"], path)
            require(int(diff.max()) == outcome[key]["maximum"], path)


def check_csv(path, trials):
    with path.open(encoding="utf-8-sig", newline="") as src:
        records = list(csv.DictReader(src))
    require(len(records) == 4 * len(trials), path)
    for t in trials:
        rows = [r for r in records if r["trial"] == t["id"]]
        for r, s in zip(rows, t["stages"], strict=True):
            require(r["png_sha256"] == s["sha"] and int(r["stage"]) == s["stage"], t["id"])
            equal(float(r["active_s"]), s["time"], t["id"])
            equal(float(r["usd_equivalent"]), s["usd"], t["id"])
        for key in TOKENS:
            require(int(rows[-1][key]) == t["usage"][key], key)
        equal(float(rows[-1]["mean_blind_score"]), t["judgment"]["score"], t["id"])


def audit(folder, partial):
    summary = json.loads((folder / "teton-results.json").read_bytes())
    require(summary["sha"] == REF_SHA, "reference")
    trials = summary["trials"]
    if (table := folder / "teton-stages.csv").exists():
        check_csv(table, trials)
    rounds = sorted({r["round"] for r in trials})
    if not partial:
        require(rounds == [1, 2, 3], "Missing round")
    for n in rounds:
        group = [t for t in trials if t["round"] == n]
        require(sorted(t["engine"] for t in group) == ["ar", "kl", "pm"], n)
        validate(n, folder, group)
    if not partial:
        for other in ("controls", "process", "layers", "replay"):
            with ZipFile(folder / f"teton-{other}.zip") as src:
                check_zip(src)
                if other == "layers":
                    for row in trials:
                        check_visibility(src, folder, row)
                if other == "controls":
                    require(len(summary["controls"]) == 18, "control count")
                    for ctrl in summary["controls"]:
                        path = f"trials/{ctrl['id']}/stage1.json"
                        equal(ctrl["time"], json.loads(src.read(path))["duration"], path)
                if other in {"process", "replay"}:
                    for row in trials:
                        key = ("films/" if other == "process" else "replays/") + row["id"]
                        info = json.loads(src.read(key + ".json"))
                        require(info["stream"]["codec_name"] == "h264", key)
                        video = src.read(key + ".mp4")
                        if other == "process":
                            require(len(info["frames"]) == row["video"]["frames"], key)
                            with ZipFile(folder / f"teton-r{row['round']}-records.zip") as logs:
                                for cut in info["frames"]:
                                    data = logs.read("trials/" + row["id"] + "/" + cut["file"])
                                    require(hashlib.sha256(data).hexdigest() == cut["sha256"], key)
                        if other == "replay":
                            require(info["sha256"] == hashlib.sha256(video).hexdigest(), key)
                            equal(float(info["stream"]["duration"]), 24, key)
                            if row["engine"] != "pm":
                                checks = info["verification"]
                                for check, stage in zip(checks, row["stages"], strict=True):
                                    require(
                                        check["changed"] == 0
                                        and check["originalSha"] == stage["sha"],
                                        key,
                                    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    audit(args.folder, args.partial)
