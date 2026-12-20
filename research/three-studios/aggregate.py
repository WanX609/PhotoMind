"""Reduce real runs and blinded evaluations to the public report, without picking winners."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean

from blind import DIMENSIONS
from metrics import Reference, dollars, revision

MIB = 1024**2
TOKENS = (
    "input_tokens",
    "cached_input_tokens",
    "cache_write_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
)
REF_SHA = "f75942e0f401e26b43d7605e418f417afbbeda52fff7eddabf7a4325839b8546"


def read(p):
    return json.loads(p.read_bytes())


def project_path(work, stage):
    return work / read(work / f"stage{stage}.json")["file"].replace("\\", "/")


def source_files(path):
    if path.is_file():
        return [path]
    return sorted(f for f in path.rglob("*") if f.is_file() and ".cache" not in f.parts)


def total(nums):
    vals = list(nums)
    return None if any(n is None for n in vals) else round(sum(vals), 6)


def high(nums):
    return max((n for n in nums if n is not None), default=None)


def phases(attempt):
    """Parent timing scopes include nested calls. Do not add a render twice."""
    info = read(attempt / "samples.json")
    tasks = read(attempt / "native.json") if (attempt / "native.json").exists() else []

    def seconds(name):
        return total(t["seconds"] for t in tasks if t["task"] == name)

    frames = [t for t in tasks if t["task"] == "render"]
    shots = total(t["seconds"] for t in frames if t["path"] != "final.png")
    gpu = info["gpu"]

    def peak(key, factor=1):
        value = high(t[key] for t in gpu)
        return round(value / factor, 4) if value is not None else None

    return {
        "time": round(info["duration"], 6),
        "stage": info["stage"],
        "status": info["status"],
        "cpu": round(info["cpu_s_lower"], 6),
        "rss": round(info["peak_rss"] / MIB, 3),
        "nSamples": len(info["samples"]),
        "nGpu": len(gpu),
        "gpu": peak("engine"),
        "vram": peak("dedicated", MIB),
        "shared": peak("shared", MIB),
        "setup": seconds("setup"),
        "draw": round(max(0, seconds("artist+engine") - shots), 6) if info["status"] == 0 else None,
        "inspect": seconds("save+inspect"),
        "capture": shots,
        "render": seconds("render"),
        "frames": len(frames),
        "cli": sum("status" in t for t in tasks),
        "cliErrors": sum(t.get("status", 0) != 0 for t in tasks),
        "cliSeconds": total(t["seconds"] for t in tasks if "status" in t),
    }


def evaluate(lab, label):
    reviews = []
    for case in sorted((lab / "judging").glob("round-*/panel-*")):
        mapping = read(case / "key.json")
        if label not in mapping.values():
            continue
        key = next(k for k, v in mapping.items() if v == label)
        for answer in sorted(case.glob("call-*/answer.json")):
            review = read(answer)[key]
            score = mean(review[k] for k in DIMENSIONS)
            reviews.append({"panel": case.name, "slot": key, "score": round(score, 3), **review})
            break
    if not reviews:
        return None
    return {
        "ratings": reviews,
        **{k: round(mean(r[k] for r in reviews), 4) for k in [*DIMENSIONS, "score"]},
    }


def layer_info(art, accepted, engine):
    layers = read(art.parent / "layers.json")
    if engine == "ar":
        items = layers["documents"][0]["layers"]
        count = sum(len(read(b)) for folder in accepted for b in folder.glob("batch-*.json"))
    else:
        items = layers["layers"]
        count = sum(row.get("count" if engine == "pm" else "strokes", 0) or 0 for row in items)
    return {
        "layers": len(items),
        "operations": count,
        "revisions": layers.get("history") if engine == "pm" else None,
        "vectors": sum(len(row.get("nodes", []) or []) for row in items)
        if engine == "kl"
        else None,
        "bytes": sum(p.stat().st_size for p in source_files(art)),
    }


def calls_in(work):
    stage = 1
    for call in sorted(work.glob("call-*")):
        record = read(call / "stats.json")
        answer = read(call / "answer.json") if (call / "answer.json").exists() else None
        events = [
            json.loads(line) for line in (call / "events.jsonl").read_bytes().splitlines() if line
        ]
        completed = [e["item"]["type"] for e in events if e["type"] == "item.completed"]
        if any(t not in ("agent_message", "reasoning") for t in completed):
            raise ValueError(f"Check unexpected artist actions in {call.name}")
        ok = (call / "accepted").exists()
        lookup = bool(answer and answer["source"].strip() == "LOOKUP")
        usage = record["usage"]
        yield {
            "call": int(call.name[-2:]),
            "stage": stage,
            "ok": ok,
            "lookup": lookup,
            "tool": bool(answer and not lookup),
            "error": not ok and not lookup,
            "status": record["status"],
            "model": round(record["model_s"], 6),
            "images": len(record["images"]),
            "usd": dollars(usage),
            "usage": usage,
            "clientWarnings": len(record["errors"]),
        }
        if ok:
            stage += 1


def reduce_trial(work, reference):
    label = work.name
    engine = label[-2:]
    lab = work.parents[1]
    attempts = [
        phases(folder)
        for folder in sorted(work.glob("attempt-*"))
        if (folder / "samples.json").is_file()
    ]
    calls = list(calls_in(work))
    stages = []
    accepted = []
    for i in range(1, 5):
        png = work / f"stage{i}.png"
        if not png.is_file():
            break
        art = project_path(work, i)
        accepted.append(art.parent)
        assert png.read_bytes() == (art.parent / "final.png").read_bytes()
        part = [c for c in calls if c["stage"] <= i]
        current = [s for s in attempts if s["stage"] <= i]
        analysis = reference.measure(png)
        stages.append(
            {
                "stage": i,
                "usd": total(c["usd"] for c in part),
                "time": round(sum(c["model"] for c in part) + sum(a["time"] for a in current), 5),
                "source": read(work / f"stage{i}.json")["total_source"],
                "sha": hashlib.sha256(png.read_bytes()).hexdigest(),
                **analysis,
                **layer_info(art, accepted, engine),
                "changes": revision(work / f"stage{i - 1}.png", png) if i > 1 else None,
            }
        )
    if sum(c["ok"] for c in calls) != len(stages):
        raise ValueError(f"Missing final marker in {label}")
    checks = sorted((lab / "reopened" / label).glob("check-*/outcome.json"))
    elapsed = total(c["model"] for c in calls)
    engine_s = total(a["time"] for a in attempts)
    start = min(read(p)["epoch"] for p in work.glob("call-*/stats.json"))
    end = max(
        max(
            [
                d["epoch"] + d["duration"]
                for d in (read(p) for p in work.glob("attempt-*/samples.json"))
            ],
            default=0,
        ),
        max(d["epoch"] + d["model_s"] for d in (read(p) for p in work.glob("call-*/stats.json"))),
    )
    return {
        "id": label,
        "engine": engine,
        "round": 1 + (int(label[:2]) - 1) // 3,
        "stages": stages,
        "attempts": attempts,
        "calls": calls,
        "model": elapsed,
        "engineTime": engine_s,
        "time": round(elapsed + engine_s, 5),
        "wall": round(end - start, 5),
        "failedTime": total(a["time"] for a in attempts if a["status"]),
        **{
            k: total(a[k] for a in attempts if a[k] is not None)
            for k in (
                "cpu",
                "capture",
                "render",
                "inspect",
                "setup",
                "draw",
                "cli",
                "cliErrors",
                "cliSeconds",
                "frames",
                "nSamples",
                "nGpu",
            )
        },
        **{k: high(a[k] for a in attempts) for k in ("gpu", "vram", "shared", "rss")},
        "usage": {k: total(c["usage"].get(k) for c in calls) for k in TOKENS},
        "usd": total(c["usd"] for c in calls),
        "firstClose": next((s["stage"] for s in stages if s["close"]), None),
        "feedback": sum(max(0, c["images"] - 1) for c in calls),
        "uniqueFeedback": len({c["stage"] for c in calls if c["images"] > 1}),
        "requests": len(calls),
        "errors": sum(c["error"] for c in calls),
        "submissions": sum(c["tool"] for c in calls),
        "lookups": sum(c["lookup"] for c in calls),
        "retries": sum(c["error"] for c in calls[:-1]),
        "warnings": sum(c["clientWarnings"] for c in calls),
        "reopen": [read(p) for p in checks],
        "judgment": evaluate(lab, label),
    }


def compile_data(lab):
    source = lab / "references/teton.jpg"
    if hashlib.sha256(source.read_bytes()).hexdigest() != REF_SHA:
        raise ValueError("Wrong reference")
    ref = Reference(source)
    trials = [
        reduce_trial(work, ref)
        for work in sorted((lab / "trials").glob("0?-*"))
        if (work / "stage4.json").exists() or (work / "stopped.txt").exists()
    ]
    controls = []
    for work in sorted((lab / "trials").glob("control-??-*")):
        if (work / "stage1.json").exists():
            controls.append(
                {"id": work.name, "engine": work.name[-2:], **phases(project_path(work, 1).parent)}
            )
    judges = [read(p) for p in sorted((lab / "judging").glob("round-*/panel-*/call-*/stats.json"))]
    return {
        "sha": REF_SHA,
        "trials": trials,
        "controls": controls,
        "judges": {
            "calls": len(judges),
            "time": total(r["model_s"] for r in judges),
            "usd": total(dollars(r["usage"]) for r in judges),
            "usage": {k: total(r["usage"].get(k) for r in judges) for k in TOKENS},
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lab", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    results = compile_data(args.lab.resolve())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )
    for line in results["trials"]:
        print(
            line["id"],
            line["time"],
            line["usd"],
            "errors",
            line["errors"],
            "SSIM",
            [s["ssim"] for s in line["stages"]],
        )
    print(len(results["controls"]), "control runs")
