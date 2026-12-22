"""Create an Impasto study or check the shared experiment archive."""

import argparse
import hashlib
import io
import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
SLUG = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")


def create(root: Path, slug: str):
    if not SLUG.fullmatch(slug) or re.fullmatch(r"con|prn|aux|nul|(?:com|lpt)[1-9]", slug):
        raise ValueError("Use a lowercase study name such as morning-light")
    archive = root / "experiments"
    work = root / ".artifacts" / "studies" / slug
    finals = archive / "finals" / slug
    evidence = archive / "evidence" / slug
    report = archive / "reports" / (slug.upper().replace("-", "_") + ".md")
    for path in (
        work,
        root / "archives" / "studies" / slug,
        root / "archives" / "deliveries" / slug,
        finals,
        evidence,
        report,
        archive / "projects" / slug,
        archive / "projects" / f"{slug}.zip",
    ):
        if path.exists() or path.is_symlink():
            raise FileExistsError(f"Already exists: {path}")
    for folder in (work, finals, evidence):
        folder.mkdir(parents=True)
    report.parent.mkdir(parents=True, exist_ok=True)
    with report.open("x", encoding="utf-8") as file:
        file.write(f"# {slug}\n\n## 目的与条件\n\n## 过程与结果\n\n## 局限\n")
    return work, finals, evidence, report


def pack(root, slug, files):
    """Archive only named local inputs and verify CRCs. Never replace an existing package."""
    if not SLUG.fullmatch(slug) or not files:
        raise ValueError("Expected a study name and at least one relative file")
    work = (root / ".artifacts" / "studies" / slug).resolve(strict=True)
    if not work.is_relative_to(root.resolve()):
        raise ValueError("Study directory must stay in the workspace")
    entries = {}
    for filename in files:
        source = (work / filename).resolve(strict=True)
        if Path(filename).is_absolute() or not source.is_relative_to(work) or not source.is_file():
            raise ValueError("Choose individual files within the study")
        entries[source] = source.relative_to(work).as_posix()
    target = root / "experiments" / "projects" / (slug + ".zip")
    target.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(target, "x", ZIP_DEFLATED) as archive:
        for src, name in entries.items():
            archive.write(src, name)
    with ZipFile(target) as archive:
        failed = archive.testzip()
        if failed:
            raise OSError("Failed ZIP verification: " + failed)
    return target


def review(root, slug):
    """Make a local comparison page from audited PNGs. Do not execute or extract projects."""
    from PIL import Image

    if not SLUG.fullmatch(slug):
        raise ValueError("Invalid study name")
    evidence = root / "experiments" / "evidence" / slug
    config = json.loads((evidence / "review.json").read_text(encoding="utf8"))
    audit = json.loads((evidence / "replay.json").read_text(encoding="utf8"))
    package = json.loads((evidence / "package.json").read_text(encoding="utf8"))
    path = root / "experiments" / "projects" / (slug + ".zip")
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for part in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(part)
    if digest.hexdigest() != package["sha256"]:
        raise ValueError("Archive differs from the audited package")
    output = root / ".artifacts" / "studies" / slug / "review"
    frames = output / "frames"
    if not frames.resolve().is_relative_to(root.resolve()):
        raise ValueError("Review directory must stay in the workspace")
    frames.mkdir(parents=True, exist_ok=True)
    written = set()
    with ZipFile(path) as archive:
        for scene in config["scenes"]:
            scene["frames"] = {}
            for key, track in config["tracks"].items():
                paths = []
                name = scene["id"] + "-" + key
                steps = audit[name]["steps"]
                if [s["step"] for s in steps] != list(range(1, 7)):
                    raise ValueError(f"Expected six rounds for {name}")
                for step in steps:
                    number = step["step"]
                    folder = (
                        scene["id"] + "-" + track.get("base", key)
                        if number <= 3
                        else name + "/next"
                    )
                    data = archive.read(f"{folder}/{number:02}.png")
                    with Image.open(io.BytesIO(data)) as im:
                        if im.format != "PNG" or im.size != (864, 576):
                            raise ValueError(f"Unexpected frame for {name}")
                        signature = hashlib.sha256(im.convert("RGBA").tobytes()).hexdigest()
                    if signature != step["rgba_sha256"]:
                        raise ValueError(f"Frame differs from replay for {name} at {number}")
                    target = frames / (signature + ".png")
                    if target not in written:
                        if target.is_symlink():
                            raise ValueError("Invalid frame path")
                        target.write_bytes(data)
                        written.add(target)
                    paths.append("frames/" + target.name)
                scene["frames"][key] = paths
    template = Path(__file__).with_name("review.html").read_text(encoding="utf8")
    page = output / "index.html"
    if page.is_symlink():
        raise ValueError("Invalid review path")
    payload = json.dumps(config, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    page.write_text(template.replace("__REVIEW_DATA__", payload), encoding="utf8")
    return page


def gallery_links(html):
    """The offline gallery has a single manifest of relative reports and illustrations."""
    match = re.search(
        r'<script type="application/json" id="studies">(.*?)</script>', html, re.DOTALL
    )
    if not match:
        raise ValueError("missing studies manifest")
    for study in json.loads(match[1]):
        yield study["link"]
        if "extra" in study:
            yield study["extra"][1]
        for row in study["rows"]:
            if "process" in row:
                yield row["process"][1]
            for _, src in row["images"]:
                yield src


def check(root: Path):
    archive = root / "experiments"
    for name in ("reports", "finals", "evidence", "projects"):
        if not (archive / name).is_dir():
            yield f"Missing directory: {name}"
    for path in sorted(archive.rglob("*")):
        rel = path.relative_to(archive)
        if path.is_dir():
            if (
                path.parent == archive / "finals"
                and not (archive / "evidence" / path.name).is_dir()
            ):
                yield f"Missing evidence for {rel}"
            continue
        match rel.parts:
            case ("gallery.html",):
                try:
                    for link in gallery_links(path.read_text(encoding="utf8")):
                        target = (archive / link).resolve()
                        if not target.is_relative_to(archive) or not target.is_file():
                            yield f"{rel}: missing gallery target {link}"
                except (KeyError, IndexError, ValueError, TypeError) as error:
                    yield f"{rel}: invalid gallery data: {error}"
            case ("README.md" | "GUIDE.md",) | ("projects", "README.md"):
                pass
            case ("reports", file) if file.endswith(".md"):
                pass
            case ("finals", _, file) if file.endswith(".png"):
                pass
            case ("evidence", _, _, *_) if path.suffix in {".png", ".json"}:
                pass
            case ("projects", file) if file.endswith(".zip"):
                pass
            case ("projects", _, _, *_) if path.suffix.lower() in (".photomind", ".impasto"):
                pass
            case _:
                yield f"Unexpected file: {rel}"
                continue
        if path.suffix == ".md":
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                for link in re.findall(r"\]\(([^)]+)\)", line):
                    url = urlsplit(link)
                    if url.scheme or url.netloc or not url.path:
                        continue
                    target = (path.parent / unquote(url.path)).resolve()
                    if not target.is_relative_to(root) or not target.exists():
                        yield f"{rel}:{number}: missing local target {link}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("new").add_argument("slug")
    actions.add_parser("review").add_argument("slug")
    package = actions.add_parser("pack")
    package.add_argument("slug")
    package.add_argument("files", nargs="+")
    actions.add_parser("check")
    args = parser.parse_args()
    if args.action == "review":
        try:
            print(review(ROOT, args.slug))
        except (OSError, ValueError, KeyError) as error:
            parser.error(str(error))
    elif args.action == "pack":
        try:
            print(pack(ROOT, args.slug, args.files).relative_to(ROOT))
        except (OSError, ValueError) as error:
            parser.error(str(error))
    elif args.action == "new":
        try:
            for path in create(ROOT, args.slug):
                print(path.relative_to(ROOT))
        except (OSError, ValueError) as error:
            parser.error(str(error))
    else:
        errors = list(check(ROOT))
        if errors:
            raise SystemExit("\n".join(errors))
        print("Experiment layout and local links OK")


if __name__ == "__main__":
    main()
