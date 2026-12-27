"""Build the local Windows app from the project's trusted CPython environment."""

import argparse
import base64
import hashlib
import json
import math
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
from importlib.metadata import distribution
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

# Asset construction is not an external painting session.
os.environ["IMPASTO_LIVE"] = "0"

from impasto import Brush, Canvas
from impasto.brush import preset_names
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
UI = ROOT / "prototypes" / "studio"
DIST = ROOT / "dist"
OUT: Path
RUNTIME: Path
WEB: Path
GALLERY: Path


def copy(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    if (
        not dest.exists()
        or source.stat().st_mtime_ns != dest.stat().st_mtime_ns
        or source.stat().st_size != dest.stat().st_size
    ):
        shutil.copy2(source, dest)


def native_notices():
    subprocess.run(
        [sys.executable, ROOT / "scripts/native_notices.py", OUT / "licenses"], check=True
    )


def package_python():
    """A private, isolated interpreter. Do not copy user profiles, site hooks or the venv."""
    if sys.platform != "win32" or sys.implementation.name != "cpython" or sys.maxsize <= 2**32:
        raise SystemExit("Run using Windows x64 CPython in the project environment")
    home = Path(sys.base_prefix)
    std = home / "Lib"
    binary = f"python{sys.version_info.major}{sys.version_info.minor}"
    for name in [
        "python.exe",
        "python3.dll",
        binary + ".dll",
        "vcruntime140.dll",
        "vcruntime140_1.dll",
        "LICENSE.txt",
    ]:
        copy(home / name, RUNTIME / name)
    for file in (home / "DLLs").iterdir():
        if file.suffix in (".dll", ".pyd") and not file.name.startswith(
            ("_test", "_ctypes_test", "_tkinter", "tk86", "tcl86")
        ):
            copy(file, RUNTIME / "DLLs" / file.name)
    with ZipFile(
        RUNTIME / (binary + ".zip"), "w", compression=ZIP_DEFLATED, compresslevel=2
    ) as archive:
        for file in sorted(std.rglob("*.py")):
            rel = file.relative_to(std)
            if not {
                "site-packages",
                "test",
                "idlelib",
                "tkinter",
                "turtledemo",
                "ensurepip",
                "__pycache__",
            }.intersection(rel.parts):
                archive.write(file, rel.as_posix())
    # _pth disables registry lookup, site customizations, PYTHONPATH and the working directory.
    (RUNTIME / (binary + "._pth")).write_text(
        binary + ".zip\nDLLs\npackages\n.\n", encoding="ascii"
    )
    seen = {}

    def install(name):
        name = canonicalize_name(name)
        if name in seen:
            return
        dist = distribution(name)
        seen[name] = dist.version
        for dep in dist.requires or []:
            requirement = Requirement(dep)
            if requirement.marker is None or requirement.marker.evaluate({"extra": ""}):
                install(requirement.name)
        for rel in dist.files or []:
            if (
                rel.is_absolute()
                or set(rel.parts) & {"..", "tests", "test", "__pycache__", "__tests__"}
                or rel.suffix in (".pyc", ".pyi", ".pth", ".lib", ".h")
            ):
                continue
            file = Path(dist.locate_file(rel))
            if not file.is_file():
                continue
            if name == "pywin32" and not any(p.endswith(".dist-info") for p in rel.parts):
                if file.name in {
                    "_win32sysloader.pyd",
                    "win32api.pyd",
                    "win32job.pyd",
                    "win32con.py",
                    "pywintypes.py",
                }:
                    copy(file, RUNTIME / "packages" / file.name)
                elif file.name.startswith("pywintypes") and file.suffix == ".dll":
                    copy(file, RUNTIME / file.name)
                elif file.name.lower().startswith("license"):
                    copy(file, RUNTIME / "licenses" / "pywin32" / file.name)
                continue
            copy(file, RUNTIME / "packages" / rel)

    for name in ["numpy", "Pillow", "mcp"]:
        install(name)
    (RUNTIME / "versions.json").write_text(
        json.dumps(seen, indent=2, sort_keys=True), encoding="utf8"
    )


def cache_stdlib(files):
    """Cache only standard modules used by the startup check, inside the new zip."""
    binary = f"python{sys.version_info.major}{sys.version_info.minor}"
    archive = RUNTIME / (binary + ".zip")
    std = Path(sys.base_prefix) / "Lib"
    with (
        ZipFile(archive, "a", compression=ZIP_DEFLATED, compresslevel=2) as out,
        tempfile.TemporaryDirectory() as tmp,
    ):
        sources = set(out.namelist())
        for path in files:
            if not path.is_relative_to(archive):
                continue
            rel = path.relative_to(archive).as_posix()
            if rel not in sources or not rel.endswith(".py"):
                continue
            # Source and bytecode always ship together in this isolated archive.
            binary_file = py_compile.compile(
                str(std / rel),
                cfile=str(Path(tmp) / "module.pyc"),
                dfile=rel,
                doraise=True,
                invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
            )
            entry = ZipInfo(rel + "c", date_time=out.getinfo(rel).date_time)
            out.writestr(entry, Path(binary_file).read_bytes(), ZIP_DEFLATED, compresslevel=2)


def cache_module(path):
    """Keep unique build directories out of bytecode and incremental updates."""
    py_compile.compile(
        str(path),
        dfile=path.relative_to(RUNTIME).as_posix(),
        doraise=True,
        invalidation_mode=py_compile.PycInvalidationMode.CHECKED_HASH,
    )


def engine(*, fresh):
    for source in (ROOT / "python" / "impasto").rglob("*"):
        if (
            source.suffix in (".py", ".pyd", ".html", ".js", ".css")
            and "__pycache__" not in source.parts
        ):
            copy(source, RUNTIME / source.relative_to(ROOT / "python"))
    for name in [
        "__init__.py",
        "engine.py",
        "layer-notices.json",
        "changes.py",
        "exports.py",
        "recovery.py",
        "playback.py",
        "previews.py",
        "toolbox.py",
    ]:
        copy(HERE / name, RUNTIME / "desktop" / name)
    # Cache our mutable files with source hashes, even across same-second --fast builds.
    for folder in ("impasto", "desktop"):
        for path in (RUNTIME / folder).rglob("*.py"):
            cache_module(path)
    # Discover dependencies without letting CPython embed the staging path.
    # Fast builds reuse the same dependency environment.
    loaded = subprocess.check_output(
        [
            RUNTIME / "python.exe",
            "-I",
            "-B",
            "-X",
            "utf8",
            "-c",
            (
                "import sys,json; from desktop.engine import Studio; import impasto.cli,impasto.storage;"
                "from impasto.mcp_server import build; build('.');"
                "print(json.dumps([m.__file__ for m in sys.modules.copy().values() "
                "if getattr(m,'__file__',None)]))"
            ),
        ],
        cwd=OUT,
    )
    if fresh:
        startup = sorted(set(map(Path, json.loads(loaded))))
        for path in startup:
            if path.suffix == ".py" and path.is_relative_to(RUNTIME / "packages"):
                cache_module(path)
        cache_stdlib(startup)


def assets(refresh):
    # Import the existing offline sample list and precomputed stroke archive.
    sys.path.insert(0, str(UI))
    from build import SAMPLES
    from stroke_replay import replay

    cache = ROOT / ".artifacts" / "studio-ui"
    cache.mkdir(exist_ok=True, parents=True)
    table = {}
    visible = []
    tracks = []
    for key, (title, _) in SAMPLES.items():
        source = ROOT / "gallery" / (key + ".impasto")
        dest = WEB / key
        dest.mkdir(exist_ok=True, parents=True)
        copy(source, GALLERY / source.name)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        doc = Canvas.open(source)
        table[key] = {"revision": doc.version, "digest": digest}
        visible.append({"key": key, "title": title, "size": doc.size, "thumb": f"{key}/thumb.webp"})
        tracks.append({"url": f"{key}/replay.json", "revision": doc.version})
        stamp = dest / "source.txt"
        if (
            not refresh
            and stamp.exists()
            and stamp.read_text() == "chunked-1:" + digest
            and all((dest / file).is_file() for file in ["art.webp", "thumb.webp", "replay.json"])
        ):
            continue
        print("Rendering", title, flush=True)
        art = doc.image()
        art.save(dest / "art.webp", "WEBP", lossless=True, method=2)
        doc.image(max_side=480).save(dest / "thumb.webp", "WEBP", quality=90)
        for i, layer in enumerate(doc.layers()):
            if not layer.get("adjustment"):
                doc.image(layer=layer["id"], max_side=86).save(
                    dest / f"{i}.webp", "WEBP", lossless=True, method=0
                )
        tape = json.loads(replay(source, cache, refresh))
        for i, chunk in enumerate(tape["chunks"]):
            file = f"marks-{i}.bin"
            (dest / file).write_bytes(base64.b64decode(chunk[1], validate=True))
            chunk[1] = key + "/" + file
        tape["external"] = True
        (dest / "replay.json").write_text(json.dumps(tape, separators=(",", ":")), encoding="utf8")
        stamp.write_text("chunked-1:" + digest, encoding="ascii")
    (GALLERY / "samples.json").write_text(json.dumps(table), encoding="utf8")
    (WEB / "samples.js").write_text(
        f"const samples={json.dumps(visible, ensure_ascii=False)},replays={json.dumps(tracks)};\n",
        encoding="utf8",
    )


def brush_menu():
    # Order and translations are presentation choices. Always ship unlabelled new
    # presets too, using their engine names until a translation is available.
    groups = {
        "基础": {
            "round": "硬边圆笔",
            "soft": "柔边圆笔",
            "flat": "扁头笔",
            "ink": "墨水笔",
            "pencil": "铅笔",
            "charcoal": "炭笔",
            "airbrush": "喷枪",
            "dry": "干刷",
            "fan": "排刷",
        },
        "油彩与刮刀": {
            "loaded_oil": "厚涂油彩",
            "wet_oil": "湿油彩",
            "ridged_oil": "笔脊油彩",
            "oil": "油彩笔",
            "filbert": "榛形笔",
            "palette_knife": "刮刀",
            "dry_knife": "干刮刀",
            "scumble": "干擦罩色",
            "glaze": "透明罩染",
        },
        "水彩与质感": {
            "watercolor": "水彩笔",
            "wash": "水彩晕染",
            "gouache": "水粉",
            "satin": "缎面笔",
            "silk": "丝绸笔",
            "scatter": "散点笔",
        },
        "涂抹与擦除": {
            "wet_push": "湿推笔",
            "smudge": "涂抹笔",
            "blender": "混色笔",
            "eraser": "硬边橡皮",
        },
    }
    presets = set(preset_names())
    tips = [
        (label, key, group)
        for group, titles in groups.items()
        for key, label in titles.items()
        if key in presets
    ]
    tips.extend((k, k, "其他") for k in sorted(presets - {key for _, key, _ in tips}))
    if len({label for label, _, _ in tips}) != len(tips) or len(tips) != len(presets):
        raise ValueError("duplicate brush identifier or label")
    folder = WEB / "brushes"
    folder.mkdir(exist_ok=True)
    path = [
        (13 + i * 4, 37 + 14 * math.sin(i / 11), 0.06 + 0.94 * math.sin(i * math.pi / 69))
        for i in range(70)
    ]
    for _, brush, _ in tips:
        swatch = Canvas(304, 74)
        preset = Brush.preset(brush)
        if preset.mode == "erase" or preset.wet == 1:
            # A smudge or eraser needs existing ink on the very same layer.
            for x in range(10, 289, 22):
                swatch.stroke([(x, 10), (x + 9, 64)], "#777777", 13)
        swatch.stroke(path, "#202020", 33, brush=brush, seed=3)
        swatch.image().save(folder / (brush + ".webp"), "WEBP", lossless=True)
    (WEB / "tips.js").write_text(
        f"const desktopBrushes={json.dumps(tips, ensure_ascii=False)}"
        ".map(([name,id,group])=>[tr(name),id,tr(group)]);\n"
        "const desktopTips=Object.fromEntries(desktopBrushes.map(([name,id])=>[id,name]));\n",
        encoding="utf8",
    )


def ui():
    brush_menu()
    page = (UI / "template.html").read_text(encoding="utf8")
    shared = re.findall(r"\{\{([\w-]+\.(?:js|css))\}\}", page)
    page = page.replace(
        "style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data: blob:; connect-src 'none';",
        "style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data: blob:; connect-src 'self'; worker-src 'self' data:; base-uri 'none'; form-action 'none';",
    )
    page = page.replace(
        "<style>{{studio.css}}</style>",
        '<link rel="stylesheet" href="studio.css"><link rel="stylesheet" href="desktop.css"><link rel="stylesheet" href="tools.css">',
    )
    files = [
        "i18n.js",
        "samples.js",
        "icons.js",
        "tips.js",
        "tracker.js",
        "updates.js",
        "creation.js",
        "exports.js",
        "library.js",
        "plugins.js",
        "views.js",
        "workbench.js",
        "tabs.js",
        "opening.js",
        "protection.js",
        "desktop.js",
        "live.js",
        "keymap.js",
        "studio.js",
    ]
    page = (
        page[: page.index("<script>")]
        + "\n".join(f'<script src="{f}"></script>' for f in files)
        + "\n</body></html>\n"
    )
    for file in shared:
        copy(UI / file, WEB / file)
    for file in [
        "exports.js",
        "library.js",
        "plugins.js",
        "views.js",
        "workbench.js",
        "tabs.js",
        "opening.js",
        "protection.js",
        "desktop.js",
        "updates.js",
        "tracker.js",
        "creation.js",
        "tools.js",
        "plugin-manager.js",
        "shortcut-editor.js",
        "live-views.js",
        "view-worker.js",
        "versions.js",
        "review.js",
        "tools.css",
        "desktop.css",
        "live.js",
        "replay-worker.js",
    ]:
        copy(HERE / file, WEB / file)
    (WEB / "index.html").write_text(page, encoding="utf8")


def add_update_notice(output, version):
    """Only the exact release can opt in. Never carry a notice into the next build."""
    notice = HERE / "notices" / f"{version}.txt"
    if not notice.exists():
        return
    lines = notice.read_text("utf8").splitlines()
    if len(lines) != 2 or any(
        not line.strip() or len(line.encode("utf-16-le")) > 440 for line in lines
    ):
        raise ValueError("Expected two short update messages (Chinese, English)")
    path = output / "releases.win.json"
    index = json.loads(path.read_bytes())
    name = f"PhotoMind.Studio-{version}-full.nupkg"
    (asset,) = (item for item in index["Assets"] if item["FileName"] == name)
    asset["NotesMarkdown"] = "PhotoMind:important\n" + "\n".join(lines)
    path.write_bytes(json.dumps(index, ensure_ascii=False).encode("utf8"))


def release_checksums(output, version):
    """Hash only this release, even if the local feed holds older versions."""
    from impasto.files import publish

    index = json.loads((output / "releases.win.json").read_bytes())
    packages = {
        item["FileName"]: item["SHA256"].lower()
        for item in index["Assets"]
        if item["PackageId"] == "PhotoMind.Studio" and item["Version"] == version
    }
    prefix = f"PhotoMind.Studio-{version}-"
    if prefix + "full.nupkg" not in packages or not packages.keys() <= {
        prefix + "full.nupkg",
        prefix + "delta.nupkg",
    }:
        raise ValueError("Unexpected update manifest for this release")
    lines = []
    for name in (
        "PhotoMind.Studio-win-Setup.exe",
        "PhotoMind.Studio-win-Portable.zip",
        *sorted(packages),
        "releases.win.json",
        "RELEASES",
    ):
        digest = hashlib.sha256()
        with (output / name).open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        if name in packages and digest.hexdigest() != packages[name]:
            raise ValueError(f"Update package failed verification: {name}")
        lines.append(f"{digest.hexdigest()}  {name}\n")
    data = "".join(lines).encode("ascii")
    publish(output / "SHA256SUMS.txt", lambda stream: stream.write(data), overwrite=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fast", action="store_true", help="reuse the CPython runtime and gallery")
    parser.add_argument("--assets-only", action="store_true")
    parser.add_argument(
        "--refresh", action="store_true", help="regenerate gallery previews and timelines"
    )
    parser.add_argument("--no-restore", action="store_true")
    parser.add_argument(
        "--plugins-only", action="store_true", help="stage the separate publisher feed"
    )
    parser.add_argument(
        "--plugin-package", type=Path, help="stage one signed official plugin with --plugins-only"
    )
    parser.add_argument(
        "--release", action="store_true", help="build a clean installer and update feed"
    )
    parser.add_argument(
        "--update-url", help="official GitHub repository or trusted HTTPS release directory"
    )
    args = parser.parse_args()
    if args.plugin_package and not args.plugins_only:
        parser.error("--plugin-package requires --plugins-only")
    if args.plugins_only:
        if args.release or args.update_url or args.assets_only or args.fast:
            parser.error("publish the plugin feed separately from the application")
        from impasto.files import publish

        # Plugin sources and releases live in their own repositories. These
        # signed copies keep offline desktop regression runs reproducible.
        official = {item["id"] for item in json.loads((ROOT / "plugins/catalog.json").read_bytes())}
        packages = (
            [args.plugin_package]
            if args.plugin_package
            else [ROOT / "plugins" / (key + ".pmpack") for key in sorted(official)]
        )
        for path in packages:
            data = path.read_bytes()
            if len(data) > 256 * 1024 or path.stem not in official or path.suffix != ".pmpack":
                parser.error("expected an official PhotoMind package")
            if json.loads(data)["package"]["manifest"]["id"] != path.stem:
                parser.error("plugin identifier does not match the file name")
            subprocess.run(
                [
                    "pwsh",
                    "-NoProfile",
                    "-File",
                    ROOT / "scripts/sign_plugin.ps1",
                    "-Package",
                    path,
                    "-Verify",
                ],
                check=True,
            )
            output = DIST / "Releases" / "plugins" / path.name
            output.parent.mkdir(parents=True, exist_ok=True)
            if data != path.read_bytes():
                parser.error("package changed during verification")
            publish(output, lambda stream, payload=data: stream.write(payload), overwrite=True)
            print(output)
        return
    if not args.release:
        if args.update_url:
            parser.error("--update-url requires --release")
        side = os.getenv("PHOTOMIND_SIDE_BY_SIDE") == "1"
        build(args, DIST / ("PhotoMind-0.11" if side else "PhotoMind"))
        return
    if args.fast or args.assets_only:
        parser.error("release packages require a fresh runtime and desktop")
    if args.update_url:
        url = urlsplit(args.update_url)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username is not None
            or url.fragment
            or url.query
            or "\\" in args.update_url
        ):
            parser.error("provide an HTTPS directory without credentials or query parameters")
    vpk = ROOT / ".tools" / "vpk" / "vpk.exe"
    if not vpk.is_file():
        parser.error("install the pinned vpk tool first (see desktop/README.md)")
    version = ElementTree.parse(HERE / "PhotoMind.csproj").findtext("PropertyGroup/Version")
    output = DIST / "Releases"
    if (output / f"PhotoMind.Studio-{version}-full.nupkg").exists():
        parser.error("version already released; bump Version in PhotoMind.csproj")
    # Only trusted files produced by this build enter the application package.
    staging = ROOT / ".artifacts"
    staging.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=staging, prefix="release-") as stage:
        build(args, Path(stage) / "app")
        native_notices()
        if args.update_url:
            (OUT / "UpdateSource.txt").write_text(args.update_url.rstrip("/") + "/", "utf8")
            if args.update_url.rstrip("/") == "https://github.com/WanX609/PhotoMind":
                (OUT / "Source.txt").write_text(
                    f"PhotoMind {version} (AGPL-3.0-only)\n"
                    f"Source: https://github.com/WanX609/PhotoMind/tree/v{version}\n",
                    encoding="utf8",
                )
        subprocess.run(
            [
                vpk,
                "pack",
                "--packId",
                "PhotoMind.Studio",
                "--packVersion",
                version,
                "--packTitle",
                "PhotoMind",
                "--packAuthors",
                "PhotoMind",
                "--packDir",
                OUT,
                "--mainExe",
                "PhotoMind.exe",
                "--outputDir",
                output,
                "--runtime",
                "win-x64",
                "--icon",
                HERE / "PhotoMind.ico",
                "--framework",
                "webview2",
                "--shortcuts",
                "StartMenuRoot",
            ],
            # The pinned packager targets .NET 9. Allow it to run on the
            # project's .NET 10 SDK without changing the host or packaged app.
            env={"DOTNET_ROLL_FORWARD": "Major", **os.environ},
            check=True,
        )
    add_update_notice(output, version)
    release_checksums(output, version)
    print(output / "PhotoMind.Studio-win-Setup.exe")


def build(args, folder):
    global OUT, WEB, GALLERY, RUNTIME
    OUT = folder
    WEB, GALLERY, RUNTIME = OUT / "www", OUT / "gallery", OUT / "runtime"
    WEB.mkdir(exist_ok=True, parents=True)
    # Retire only the exact generated files from a pre-0.14 dev build.
    if not args.release:
        for name, digest in {
            "www/collaboration.js": "8b198e7a8df5de60a64a620e918307b56f600546269b3d48a6a3a9f5da737efa",
            "plugins/example.sketchbook.pmpack": "844677ae596c19142553bbacc2eb136c8013cf39a6a8e8b01e5b12187169efcd",
            "plugins/photomind.collaboration.pmpack": "59e36b80812807278e418da62ebd207731bef071e679085069753089523e03c1",
        }.items():
            path = OUT / name
            if (
                path.is_file()
                and path.resolve() == path
                and hashlib.sha256(path.read_bytes()).hexdigest() == digest
            ):
                path.unlink()
    if not args.fast:
        package_python()
        assets(args.refresh)
    engine(fresh=not args.fast)
    if not args.assets_only:
        ui()
        if not args.no_restore:
            subprocess.run(
                ["dotnet", "restore", HERE / "PhotoMind.csproj", "--locked-mode"], check=True
            )
        # A preceding --fast build may leave a DLL whose CodeView record points
        # to a local PDB even when publish omits the PDB itself. Isolate compiler
        # outputs from incremental builds, reusing only restored packages.
        release_options = []
        if args.release:
            release_options = [
                "-p:DebugType=None",
                "-p:DebugSymbols=false",
                f"-p:IntermediateOutputPath={OUT.parent.as_posix()}/obj/",
                f"-p:OutputPath={OUT.parent.as_posix()}/bin/",
            ]
        subprocess.run(
            [
                "dotnet",
                "publish",
                HERE / "PhotoMind.csproj",
                "-c",
                "Release",
                "--no-restore",
                *release_options,
                "-o",
                OUT,
            ],
            check=True,
        )
        if args.release:
            assembly = (OUT / "PhotoMind.dll").read_bytes().lower()
            if any(
                str(path).lower().encode(encoding) in assembly
                for path in (ROOT, Path.home())
                for encoding in ("utf-8", "utf-16-le")
            ):
                raise RuntimeError("Desktop assembly contains a local build path")
        nuget = Path(os.environ.get("NUGET_PACKAGES", Path.home() / ".nuget" / "packages"))
        package = next(
            iter(json.loads((HERE / "packages.lock.json").read_bytes())["dependencies"].values())
        )
        sdk = nuget / "microsoft.web.webview2" / package["Microsoft.Web.WebView2"]["resolved"]
        for name in ["LICENSE.txt", "NOTICE.txt"]:
            copy(sdk / name, OUT / "WebView2" / name)
        copy(HERE / "Velopack-LICENSE.txt", OUT / "Velopack-LICENSE.txt")
        copy(ROOT / "LICENSE", OUT / "LICENSE")
        copy(ROOT / "LICENSING.md", OUT / "LICENSING.md")
        # Resolve notices against the runtime packs actually shipped, not the
        # machine-wide SDK, which can have a different servicing version.
        deps = json.loads((OUT / "PhotoMind.deps.json").read_bytes())
        for library in deps["libraries"]:
            if not library.startswith("runtimepack."):
                continue
            package_id, version = library.removeprefix("runtimepack.").split("/")
            files = nuget / package_id.lower() / version
            notices = [
                p
                for p in files.iterdir()
                if p.name.upper() in {"LICENSE", "LICENSE.TXT", "THIRD-PARTY-NOTICES.TXT"}
            ]
            if not any(p.stem.upper() == "LICENSE" for p in notices):
                raise RuntimeError(f"Missing license for {library}")
            for notice in notices:
                copy(notice, OUT / "licenses" / package_id / notice.name)
        if not args.release:
            print(OUT / "PhotoMind.exe")


if __name__ == "__main__":
    main()
