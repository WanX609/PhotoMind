"""Measure the complete editable canopy handoff under three viewing conditions."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import runpy
import socket
import statistics
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from time import perf_counter
from urllib.request import urlopen

import numpy as np
import psutil
from impasto import Canvas
from PIL import Image


def get_bytes(url):
    with urlopen(url, timeout=20) as response:
        return response.read()


def elapsed(start):
    return round((perf_counter() - start) * 1000, 3)


def run(mode):
    tutorial = runpy.run_path("examples/canopy.py")
    c, bg, wood, crown = tutorial["make_tree"]()
    c.snapshot()
    c.render_stats(reset=True)
    counts = []
    sample_many = c.sample_many

    def counted_sample(*args, **kwargs):
        rgba = sample_many(*args, **kwargs)
        counts.append(rgba.nbytes)
        return rgba

    c.sample_many = counted_sample
    row = {}
    with ExitStack() as stack:
        dest = Path(stack.enter_context(tempfile.TemporaryDirectory())) / "tree.impasto"
        start = perf_counter()
        viewer = None
        blocked = None
        seen = []
        if mode != "off":
            viewer = stack.enter_context(c.viewer(max_side=1024))
            pool = stack.enter_context(ThreadPoolExecutor(max_workers=1))
            assert json.loads(get_bytes(viewer.url + "state"))["version"] == c.version
        row["setup_ms"] = elapsed(start)

        def capture(slow=False):
            nonlocal blocked
            if not viewer:
                return
            seq = json.loads(get_bytes(viewer.url + "state"))["seq"]
            suffix = "frame.png?seq=" + str(seq)
            if slow:
                # Request a full frame with a small TCP window, consume no bytes
                # until every save and export below has completed.
                host, port = viewer.host.split(":")
                blocked = stack.enter_context(socket.socket())
                blocked.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024)
                blocked.settimeout(20)
                blocked.connect((host, int(port)))
                path = viewer.url.removeprefix(viewer.origin) + suffix
                blocked.sendall(f"GET {path} HTTP/1.0\r\nHost: {viewer.host}\r\n\r\n".encode())
            else:
                seen.append(pool.submit(get_bytes, viewer.url + suffix))

        start = perf_counter()
        original = tutorial["leaves"](c, 3000)
        with c.edit("两片亮叶"):
            a = c.stroke([(522, 143), (543, 139)], "#fff6b8", 12, brush="ink")
            b = c.stroke([(530, 151), (546, 147)], "#ffe289", 8, brush="ink")
            c.tag("高光", [a, b])
        dense = c.snapshot()
        row["sample_and_draw_ms"] = elapsed(start)
        capture(mode == "slow")
        change = perf_counter()
        assert tutorial["leaves"](c, 2000, replace=original) == original
        thin = c.snapshot()
        row["replace_ms"] = elapsed(change)
        capture()
        write = perf_counter()
        assert c.undo() == dense.version
        c.save(dest)
        final = Canvas.open(dest)
        assert final.redo() == thin.version
        final.save(dest)
        row["save_reopen_redo_ms"] = elapsed(write)
        png = perf_counter()
        final.export(dest.with_suffix(".png"))
        row["png_ms"] = elapsed(png)
        psd = perf_counter()
        final.export(dest.with_suffix(".psd"), psd_depth=8)
        row["psd_ms"] = elapsed(psd)
        row["total_ms"] = elapsed(start)
        memory = psutil.Process().memory_info()
        row["peak_working_set_mib"] = round(getattr(memory, "peak_wset", memory.rss) / 1024**2, 1)
        row["native_paint_calls"] = (
            c.render_stats()["paint_calls"] + final.render_stats()["paint_calls"]
        )
        assert counts == [3000 * 4, 2000 * 4]
        row["sample_many_calls"] = len(counts)
        row["sample_bytes"] = sum(counts)
        row["psd_bytes"] = dest.with_suffix(".psd").stat().st_size
        row["file_bytes"] = dest.stat().st_size
        drain = perf_counter()
        if blocked:
            assert blocked.recv(20).startswith(b"HTTP/1.0 200")
            blocked.close()
        goals = {"slow": [thin], "live": [dense, thin], "off": []}
        for image, goal in zip(seen, goals[mode], strict=True):
            with Image.open(io.BytesIO(image.result(timeout=30))) as rendered:
                np.testing.assert_array_equal(rendered, goal.read())
        row["viewer_drain_and_verify_ms"] = elapsed(drain)
        row["viewer_requests"] = len(seen) + (blocked is not None)
        import workflow
        from psd_tools import PSDImage

        readback = PSDImage.open(dest.with_suffix(".psd"))
        assert [n.name for n in readback] == ["背景", "树干", "树冠"]
        np.testing.assert_array_equal(np.asarray(readback.topil(apply_icc=False)), thin.read())
        assert final.tags()["高光"] == (a, b) and len(final.operations(crown)) == 2002
        row["rgba_sha256"] = hashlib.sha256(thin.read()).hexdigest()
        row["audit"] = workflow.audit(dest, before=3000, after=2000)
        assert all(np.array_equal(final.read(layer=k), c.read(layer=k)) for k in (bg, wood))
        return row


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", choices=["off", "live", "slow"])
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path(".artifacts/benchmarks/handoff.json"))
    a = parser.parse_args()
    if a.worker:
        print(json.dumps(run(a.worker)))
        return
    if a.rounds < 1:
        parser.error("--rounds must be positive")
    results = {
        "rounds": a.rounds,
        "threads": os.getenv("RAYON_NUM_THREADS", "default"),
        "runs": {},
        "medians": {},
    }
    digests = set()
    for mode in ("off", "live", "slow"):
        rows = []
        for _ in range(a.rounds):
            raw = subprocess.check_output([sys.executable, __file__, "--worker", mode])
            item = json.loads(raw)
            rows.append(item)
            digests.add(item["rgba_sha256"])
        results["runs"][mode] = rows
        summary = {
            key: round(statistics.median(row[key] for row in rows), 3)
            for key in rows[0]
            if isinstance(rows[0][key], (int, float))
        }
        results["medians"][mode] = summary
        print(mode, summary, flush=True)
    assert len(digests) == 1
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
