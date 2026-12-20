"""One isolated visual call. This process never runs model-written code."""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

MODEL = "gpt-6.3-astra"
EFFORT = "medium"


def read(path):
    return path.read_text(encoding="utf-8-sig")


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def generate(codex, cwd, packet, text, images, schema, timeout):
    packet.mkdir()
    schema_path = packet / "schema.json"
    dump(schema_path, schema)
    (packet / "request.txt").write_text(text, encoding="utf-8")
    cmd = [
        str(codex),
        "exec",
        "--ignore-user-config",
        "--sandbox",
        "read-only",
        "--ephemeral",
        "--json",
        "--color",
        "never",
        "--model",
        MODEL,
        "-c",
        f'model_reasoning_effort="{EFFORT}"',
        "--output-schema",
        str(schema_path),
    ]
    for image in images:
        cmd.extend(["--image", str(image)])
    cmd.append("-")
    started = time.perf_counter()
    epoch = time.time()
    usage, messages, errors = {}, [], []
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    with (packet / "stderr.log").open("wb") as err:
        try:
            result = subprocess.run(
                cmd,
                check=False,
                cwd=cwd,
                env=env,
                timeout=timeout,
                input=text.encode("utf-8"),
                stdout=subprocess.PIPE,
                stderr=err,
            )
            status, raw = result.returncode, result.stdout
        except subprocess.TimeoutExpired as exc:
            status, raw = 124, exc.stdout or b""
    elapsed = time.perf_counter() - started
    (packet / "events.jsonl").write_bytes(raw)
    for line in raw.splitlines():
        event = json.loads(line)
        if event["type"] == "turn.completed":
            usage = event["usage"]
        if event["type"] in ("error", "turn.failed"):
            errors.append(str(event.get("message", event.get("error", ""))))
        if event["type"] == "item.completed" and event["item"]["type"] == "agent_message":
            messages.append(event["item"]["text"])
    stats = {
        "epoch": epoch,
        "model_s": elapsed,
        "status": status,
        "model": MODEL,
        "effort": EFFORT,
        "usage": usage,
        "images": [p.name for p in images],
        "errors": errors,
    }
    dump(packet / "stats.json", stats)
    print(json.dumps(stats, ensure_ascii=False), flush=True)
    if status or not messages:
        raise RuntimeError("No usable model response. Check stderr.log and events.jsonl.")
    answer = json.loads(messages[-1])
    dump(packet / "answer.json", answer)
    return answer


def call(codex, lab, label, ref):
    work = lab / "trials" / label
    stage = 1 + len(list(work.glob("stage[1234].json")))
    runs = sorted(work.glob("call-*"))
    if stage > 4 or len(runs) >= 12:
        raise SystemExit("Finished or response limit reached")
    images = [ref.resolve()]
    previous = []
    budget = 40960
    elapsed = 0
    for run in runs:
        elapsed += json.loads(read(run / "stats.json"))["model_s"]
    for sample in work.glob("attempt-*/samples.json"):
        elapsed += json.loads(read(sample))["duration"]
    if elapsed >= 1800:
        raise SystemExit("No time left")
    if stage > 1:
        images.append(work / f"stage{stage - 1}.png")
        for filename in ["shared.py", *(f"s{i}.py" for i in range(1, stage))]:
            p = work / filename
            if p.exists():
                previous.extend([filename, read(p)])
                budget -= len(read(p).encode())
        accepted = json.loads(read(work / f"stage{stage - 1}.json"))
        previous.extend(
            [
                "Last project's actual layer inspection:",
                read((work / accepted["file"]).parent / "layers.json")[:3500],
            ]
        )
    retry = ""
    if runs and not (runs[-1] / "accepted").exists():
        last = runs[-1]
        if (last / "answer.json").exists():
            answer = json.loads(read(last / "answer.json"))
            if answer["source"].strip() == "LOOKUP":
                key = answer["note"].strip().lower()
                rows = read(work / "REFERENCE.md").splitlines()
                idx = [i for i, s in enumerate(rows) if key in s.lower()]
                retry = "Requested reference lines: " + (
                    "\n".join("\n".join(rows[max(0, i - 1) : i + 4]) for i in idx[:8])[:6000]
                    or "No exact matches."
                )
            elif (last / "feedback.txt").exists():
                retry = (
                    "Your last attempt was NOT committed. Correct this stage and return its entire code again.\n"
                    + read(last / "answer.json")
                    + "\n"
                    + read(last / "feedback.txt")[-1800:]
                )
    prompt = "\n".join(
        [
            read(work / "brief.txt"),
            *previous,
            retry,
            f"Now execute stage {stage} of 4 ONLY, response {len(runs) + 1}/12. "
            f"Remaining source {budget} bytes across {5 - stage} stages. "
            f"Remaining active time {1800 - elapsed:.0f}s. "
            + ("Shared must be empty from stage 2 onwards." if stage > 1 else ""),
        ]
    )
    fields = ["note", "shared", "source"]
    packet = work / f"call-{len(runs) + 1:02d}"
    ans = generate(
        codex,
        work,
        packet,
        prompt,
        images,
        {
            "type": "object",
            "properties": {f: {"type": "string"} for f in fields},
            "required": fields,
            "additionalProperties": False,
        },
        max(1, 1800 - elapsed),
    )
    print("Lengths", {f: len(ans[f].encode()) for f in fields})
    print(ans["note"][:520])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("codex", type=Path)
    parser.add_argument("lab", type=Path)
    parser.add_argument("label")
    parser.add_argument("photo", type=Path)
    a = parser.parse_args()
    call(a.codex, a.lab.resolve(), a.label, a.photo)
