"""Assemble an ad hoc signed .app and a headless CLI for the current Mac architecture."""

import json
import platform
import plistlib
import shutil
import subprocess
import sys
import sysconfig
from importlib.metadata import distribution
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist"
APP = OUT / "PhotoMind.app"
CONTENTS = APP / "Contents"
RESOURCES = CONTENTS / "Resources"
EXE = CONTENTS / "MacOS" / "PhotoMind"


def run(*args):
    subprocess.run(args, check=True, cwd=ROOT)


def localizations(resources):
    """Compile only the SwiftUI vocabulary. No runtime plugin host on the Mac."""
    keys = json.loads((ROOT / "macos/strings.json").read_bytes())
    keys.update(json.loads((ROOT / "desktop/layer-notices.json").read_bytes()))
    for code in ("en", "zh-Hans", "ja", "ko"):
        directory = resources / f"{code}.lproj"
        directory.mkdir()
        # A host may introduce new labels between signed language pack releases.
        # The SwiftUI keys are already English, including any numbered arguments.
        table = {}
        if code not in ("en", "zh-Hans"):
            pack = json.loads((ROOT / f"plugins/photomind.languages.{code}.pmpack").read_bytes())
            table = pack["package"]["translations"][code]
        strings = {key: zh if code == "zh-Hans" else table.get(zh, key) for key, zh in keys.items()}
        (directory / "Localizable.strings").write_bytes(
            plistlib.dumps(strings, fmt=plistlib.FMT_BINARY)
        )


def main():
    if sys.platform != "darwin":
        raise SystemExit("Build on a Mac. See .github/workflows/macos.yml")
    sys.path.insert(0, str(ROOT))
    from desktop import build

    version = (
        sys.argv[1]
        if len(sys.argv) > 1
        else ElementTree.parse(ROOT / "desktop/PhotoMind.csproj").findtext("PropertyGroup/Version")
    )
    if not version.replace(".", "").isdigit() or len(version.split(".")) != 3:
        raise SystemExit("Supply a three-part version")
    arch = platform.machine()
    EXE.parent.mkdir(parents=True, exist_ok=False)
    RESOURCES.mkdir()
    localizations(RESOURCES)
    # Convert the project's existing Windows app icon using the platform tooling.
    run(
        "sips",
        "-s",
        "format",
        "icns",
        "desktop/PhotoMind.ico",
        "--out",
        RESOURCES / "PhotoMind.icns",
    )
    run(
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--name",
        "photomind",
        "--clean",
        "--noconfirm",
        "--workpath",
        OUT / "temp",
        "--specpath",
        OUT,
        "--distpath",
        OUT,
        "--collect-all",
        "impasto",
        "--exclude-module",
        "tkinter",
        ROOT / "macos" / "photomind.py",
    )
    shutil.copytree(OUT / "photomind", RESOURCES / "bin", symlinks=True)
    run(
        "xcrun",
        "swiftc",
        "-O",
        "-parse-as-library",
        "-swift-version",
        "5",
        "-target",
        f"{arch}-apple-macosx15.0",
        "macos/PhotoMind.swift",
        "-o",
        EXE,
    )
    with (CONTENTS / "Info.plist").open("wb") as out:
        plistlib.dump(
            {
                "CFBundleExecutable": "PhotoMind",
                "CFBundleDevelopmentRegion": "en",
                "CFBundleIdentifier": "io.github.wanx609.photomind",
                "CFBundleName": "PhotoMind",
                "CFBundleIconFile": "PhotoMind.icns",
                "CFBundleVersion": version,
                "CFBundleShortVersionString": version,
                "CFBundlePackageType": "APPL",
                "CFBundleInfoDictionaryVersion": "6.0",
                "LSMinimumSystemVersion": "15.0",
                "NSHighResolutionCapable": True,
                "NSPrincipalClass": "NSApplication",
                "CFBundleDocumentTypes": [
                    {
                        "CFBundleTypeName": "PhotoMind Project",
                        "CFBundleTypeRole": "Editor",
                        "LSHandlerRank": "Owner",
                        "CFBundleTypeExtensions": ["photomind", "impasto"],
                    }
                ],
            },
            out,
        )
    build.OUT = RESOURCES
    build.native_notices()
    shutil.copy(ROOT / "LICENSE", RESOURCES)
    shutil.copy(
        Path(sysconfig.get_path("stdlib")) / "LICENSE.txt", RESOURCES / "Python-LICENSE.txt"
    )
    for name in ("numpy", "pillow", "pyinstaller"):
        dist = distribution(name)
        files = [
            f for f in dist.files if f.name.lower().startswith(("license", "copying", "notice"))
        ]
        if not files:
            raise RuntimeError(f"Missing {name} license")
        for number, file in enumerate(files):
            build.copy(
                dist.locate_file(file), RESOURCES / "licenses" / name / f"{number}-{file.name}"
            )
    run("codesign", "--force", "--deep", "--sign", "-", APP)
    run("codesign", "--verify", "--deep", "--strict", APP)
    run(
        "ditto",
        "-c",
        "-k",
        "--sequesterRsrc",
        "--keepParent",
        APP,
        OUT / f"PhotoMind-macOS-{arch}.zip",
    )


if __name__ == "__main__":
    main()
