"""Benchmark directory browsing without opening or changing any of the projects."""

import argparse
import base64
import hashlib
import json
import os
import time
from pathlib import Path

from check_runtime import isolated_run, window


def verify_cache(root):
    """Exercise damaged entries only in an isolated, synthetic catalog."""
    from PIL import Image

    pictures = root / "pictures"
    pictures.mkdir()
    (root / "locations.json").write_text(json.dumps({"projects": str(pictures)}), "utf8")
    for i in range(84):
        project = pictures / f"Test-{i:03d}.photomind"
        project.write_bytes(b"Browsing should not start the engine")
        with Image.new("RGB", (48, 34), (32, 55, i * 3)) as picture:
            picture.save(project.with_suffix(".png"))

    def originals():
        return {p.name: hashlib.sha256(p.read_bytes()).digest() for p in pictures.iterdir()}

    before = originals()
    cache = root / "PreviewCache"
    cache.mkdir(exist_ok=True)
    for i in range(547):
        (cache / f"{i:064X}.pmcover").write_bytes(b"0" * 16000)
    unrelated = cache / "keep.pmcover"
    unrelated.write_bytes(b"keep")
    log = {}

    def check(stage, expected):
        sample = window(DIRECTORY=0)["idle"][-1]
        records = [p for p in cache.glob("*.pmcover") if len(p.stem) == 64]
        size = sum(p.stat().st_size for p in records)
        hits = sample["coverHits"]
        log[stage] = {"hits": hits, "records": len(records), "bytes": size}
        assert sample["worker"] is None and hits == expected and sample["coverDecodes"] == 84 - hits
        assert len(records) <= 512 and size <= 8 * 1024**2 and unrelated.read_bytes() == b"keep"

    check("cold", 0)
    check("warm", 84)
    valid = [p for p in cache.glob("*.pmcover") if p.read_bytes().startswith(b"{")]
    assert len(valid) == 84
    partial, damaged, expired, stale, oversized = valid[:5]
    partial.write_bytes(b"{")
    entry = json.loads(damaged.read_bytes())
    image = bytearray(base64.b64decode(entry["item"]["jpeg"]))
    image[len(image) // 2] ^= 0x0F
    entry["item"]["jpeg"] = base64.b64encode(image).decode()
    damaged.write_text(json.dumps(entry), "utf8")
    os.utime(expired, (time.time() - 17 * 86400,) * 2)
    stale.write_text(json.dumps({**json.loads(stale.read_bytes()), "stamp": "earlier"}), "utf8")
    oversized.write_bytes(b" " * 100000)
    check("repair", 79)
    check("reopen", 84)
    assert before == originals()
    return log


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("directory", nargs="?", type=Path, help="projects and PNG exports")
    source.add_argument("--verify-cache", action="store_true", help="test synthetic covers only")
    parser.add_argument("--idle", type=int, metavar="SECONDS", help="sample time (default 30)")
    parser.add_argument(
        "--reopen",
        action="store_true",
        help="also start a second process with the same isolated cache",
    )
    args = parser.parse_args()
    if args.verify_cache:
        if args.reopen or args.idle is not None:
            parser.error("--verify-cache uses its own reopen and idle settings")
        with isolated_run() as root:
            print(json.dumps(verify_cache(root)))
        return
    idle = 30 if args.idle is None else args.idle
    if not args.directory.is_dir() or not 0 <= idle <= 60:
        parser.error("Provide a directory and an idle sample length between 0 and 60 seconds")
    with isolated_run() as root:
        (root / "locations.json").write_text(
            json.dumps({"projects": str(args.directory.resolve())}), encoding="utf-8"
        )
        runs = []
        for _ in range(2 if args.reopen else 1):
            result = window(DIRECTORY=idle)
            if not result.get("count") or "down" not in result:
                raise RuntimeError("Test build does not support the gallery benchmark")
            runs.append(result)
        print(json.dumps({"cold": runs[0], "warm": runs[1]} if args.reopen else runs[0]))


if __name__ == "__main__":
    main()
