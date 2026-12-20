"""Submit a new drawing stage. Run inside a dedicated, disposable participant workspace."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
ROOT = Path.cwd()
CONFIG = json.loads((ROOT / "runtime.json").read_text(encoding="utf-8"))
CAP = 40_960


def read(path):
    return path.read_text(encoding="utf-8-sig") if path.exists() else ""


def worker(folder, stage):
    sys.path.insert(0, str(HERE))
    from studio import execute

    previous = None
    if stage > 1:
        last = ROOT / ("stage" + str(stage - 1) + ".json")
        old = json.loads(last.read_text(encoding="utf-8"))
        previous = ROOT / old["file"]
    execute(CONFIG, folder, previous, stage, folder / "source.py")


def observe(folder, stage):
    # Only the child tree is attributed to the engine. The Codex host and sampler are external.
    sys.path.insert(0, str(HERE))
    from gpu import Gpu, scope

    samples = []
    try:
        gpu = Gpu()
    except (OSError, AttributeError):
        gpu = None
    next_read = 0
    start = time.perf_counter()
    epoch = time.time()
    with (folder / "stdout.txt").open("wb") as stdout, (folder / "error.txt").open("wb") as stderr:
        p = subprocess.Popen(
            [sys.executable, "-I", "-X", "utf8", __file__, "worker", str(folder), str(stage)],
            stdout=stdout,
            stderr=stderr,
        )
        root = psutil.Process(p.pid)
        history, cpu = [], {}
        while p.poll() is None:
            stamp = time.perf_counter() - start
            rss = 0
            pids = []
            try:
                nodes = [root, *root.children(recursive=True)]
            except psutil.Error:
                nodes = [root]
            for node in nodes:
                try:
                    with node.oneshot():
                        rss += node.memory_info().rss
                        value = node.cpu_times()
                        cpu[node.pid] = max(cpu.get(node.pid, 0), value.user + value.system)
                        pids.append(node.pid)
                except psutil.Error:
                    continue
            history.append([round(stamp, 5), rss, round(sum(cpu.values()), 6), pids])
            if gpu and stamp >= next_read:
                value = gpu.snapshot()
                if value:
                    samples.append(value)
                next_read = stamp + 0.2
            time.sleep(0.02)
    elapsed = time.perf_counter() - start
    if gpu:
        gpu.close()
    info = {
        "stage": stage,
        "epoch": epoch,
        "duration": elapsed,
        "status": p.returncode,
        "cpu_s_lower": sum(cpu.values()),
        "peak_rss": max([s[1] for s in history], default=0),
    }
    raw = dict(info, samples=history)
    raw["gpu"] = scope(samples, [raw])
    (folder / "samples.json").write_text(json.dumps(raw), encoding="utf-8")
    return info


def submit(stage):
    assert 1 <= stage <= 4, "Select stage 1 to 4"
    source = ROOT / f"s{stage}.py"
    if not source.exists():
        raise SystemExit(f"Write {source.name} before running this stage")
    target = ROOT / f"stage{stage}.json"
    if target.exists() or (stage > 1 and not (ROOT / f"stage{stage - 1}.json").exists()):
        raise SystemExit("Only the next incomplete stage may be submitted.")
    n = len(list(ROOT.glob("attempt-*"))) + 1
    if n > 12:
        raise SystemExit("Run budget used up")
    code = read(ROOT / "shared.py") + "\n" + read(source)
    consumed = sum(len(read(ROOT / f"s{i}.py").encode()) for i in range(1, stage + 1))
    consumed += len(read(ROOT / "shared.py").encode())
    if consumed > CAP:
        raise SystemExit(f"Source cap exceeded. {consumed}/{CAP} bytes")
    folder = ROOT / f"attempt-{n:02d}"
    folder.mkdir()
    (folder / "source.py").write_text(code, encoding="utf-8")
    info = observe(folder, stage)
    print(f"Attempt {n}/12. Source {consumed}/{CAP} bytes. Runtime {info['duration']:.3f} s.")
    print(read(folder / "stdout.txt")[-1000:])
    if info["status"]:
        print(read(folder / "error.txt")[-1600:], file=sys.stderr)
        raise SystemExit(1)
    art = next(folder.glob("art.*"))
    info.update(file=str(art.relative_to(ROOT)), total_source=consumed, attempt=n)
    target.write_text(json.dumps(info), encoding="utf-8")
    shutil.copyfile(folder / "final.png", ROOT / f"stage{stage}.png")
    print(f"Stage {stage} saved. Inspect stage{stage}.png with view_image.")


if __name__ == "__main__":
    os.environ["PYTHONUTF8"] = "1"
    if sys.argv[1] == "worker":
        worker(Path(sys.argv[2]), int(sys.argv[3]))
    else:
        submit(int(sys.argv[1]))
