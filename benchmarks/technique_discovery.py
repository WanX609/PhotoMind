"""Compare first-page latency and payload on a reproducible workspace. No model needed."""

import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path

from impasto import reference


def measure(count, repeats):
    sample = next((Path(__file__).resolve().parents[1] / "examples/techniques").glob("*.json"))
    spec = json.loads(sample.read_bytes())
    with tempfile.TemporaryDirectory() as root:
        folder = Path(root) / "techniques"
        folder.mkdir()
        for i in range(count):
            spec["description"] = f"沿笔触加一道金边 · 高光 {i} " + (
                "浪尖" if i % 50 == 0 else "岩壁"
            )
            (folder / f"gold{i:05}.json").write_text(
                json.dumps(spec, ensure_ascii=False), encoding="utf8"
            )
        for query in ("gold", "浪尖", "missing"):
            topic = f"techniques:{query}"
            times = []
            for _ in range(repeats):
                start = time.perf_counter()
                data = reference(topic, root=root)
                times.append((time.perf_counter() - start) * 1000)
            hits = data[topic]["found"]
            expected = range(0, count, 50 if query == "浪尖" else 1) if query != "missing" else []
            assert [item["name"] for item in hits] == [f"gold{i:05}" for i in expected[:5]]
            size = len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
            print(count, query, f"{statistics.median(times):.2f} ms", size, "bytes", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--counts", type=int, nargs="+", default=[100, 1000])
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    for n in args.counts:
        measure(n, args.repeats)
