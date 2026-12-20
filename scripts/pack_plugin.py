"""Build a portable PhotoMind extension. No SDK, desktop or network needed for views."""

import argparse
import json
from pathlib import Path

LIMIT = 256 * 1024


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def build(source):
    manifest = json.loads((source / "manifest.json").read_text("utf8"))
    if manifest.get("api") != 2:
        raise ValueError("expected a PhotoMind API 2 manifest")
    package = {"manifest": manifest}
    if manifest.get("view"):
        package["worker"] = (source / "worker.js").read_text("utf8")
    tools = sorted((source / "techniques").glob("*.json"))
    if tools:
        from impasto import TechniqueBook

        package["techniques"] = {path.stem: TechniqueBook.read_file(path) for path in tools}
    raw = encode({"package": package}) + b"\n"
    if len(raw) > LIMIT:
        raise ValueError("package exceeds 256 KiB")
    return raw


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="plugin directory with manifest.json")
    parser.add_argument("output", type=Path, help="destination .pmpack")
    parser.add_argument(
        "--check", action="store_true", help="check source parity, ignoring signature"
    )
    args = parser.parse_args()
    if args.output.suffix != ".pmpack":
        parser.error("output must be a .pmpack file")
    raw = build(args.source)
    if args.check:
        if json.loads(args.output.read_bytes())["package"] != json.loads(raw)["package"]:
            parser.error("package differs from source")
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(raw)
    print(args.output)


if __name__ == "__main__":
    main()
