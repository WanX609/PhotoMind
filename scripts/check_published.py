"""Smoke-test public GitHub binaries on disposable GitHub-hosted runners."""

from __future__ import annotations

import hashlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = json.loads((ROOT / "scripts/published.json").read_bytes())
CHECK = ROOT / "docs/examples/check_cli.py"


def get(name, repo="PhotoMind"):
    tag, digest = ASSETS[name]
    path = Path.cwd() / name
    url = f"https://github.com/WanX609/{repo}/releases/download/{tag}/{name}"
    print(f"Downloading {name}", flush=True)
    with urllib.request.urlopen(url, timeout=120) as reply, path.open("xb") as out:
        shutil.copyfileobj(reply, out)
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"Wrong checksum for {name}")
    return path


def run(*args):
    subprocess.run(args, timeout=240, check=True)


def verify_cli(*cli):
    for options in ((), ("--tools",)):
        run(sys.executable, "-I", CHECK, *options, *cli)


def check():
    if (
        os.environ.get("GITHUB_ACTIONS") != "true"
        or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted"
    ):
        raise RuntimeError(
            "Use a fresh hosted runner. For a local check use docs/examples/check_cli.py."
        )
    root = Path(os.environ["RUNNER_TEMP"]).resolve() / "Published apps"
    root.mkdir()
    os.chdir(root)
    os.environ.pop("PYTHONPATH", None)
    os.environ.update(IMPASTO_LIVE="0", PYTHONUTF8="1")
    if sys.platform == "win32":
        pack = get("photomind.languages.pmpack", "PhotoMind-Languages")
        run(
            "pwsh",
            "-NoProfile",
            "-File",
            ROOT / "scripts/sign_plugin.ps1",
            "-Package",
            pack,
            "-Verify",
        )
        setup = get("PhotoMind.Studio-win-Setup.exe")
        install = root / "Installed"
        run(setup, "--silent", "--installto", install)
        verify_cli(install / "current/runtime/python.exe", "-m", "impasto")
        with zipfile.ZipFile(get("PhotoMind.Studio-win-Portable.zip")) as z:
            if any(name.lower().endswith(".pmpack") for name in z.namelist()):
                raise ValueError("Windows portable archive bundles optional plugins")
            z.extractall(root / "Portable")
        app = root / "Portable/current"
        # Exercise the release's updater dependency offline, on the disposable runner.
        run(
            "dotnet",
            "run",
            "--project",
            ROOT / "tests/windows/UpdateChecks.csproj",
            "--artifacts-path",
            root / "UpdateChecks",
            f"-p:PhotoMindApp={app}",
        )
        cli = [app / "runtime/python.exe", "-m", "impasto"]
        wheel_tag = "win_amd64"
    elif sys.platform == "darwin":
        arch = platform.machine()
        run("ditto", "-x", "-k", get(f"PhotoMind-macOS-{arch}.zip"), root)
        app = root / "PhotoMind.app"
        run("codesign", "--verify", "--deep", "--strict", app)
        resources = app / "Contents/Resources"
        titles = set()
        for locale in ("en", "zh-Hans", "ja", "ko"):
            table = resources / f"{locale}.lproj" / "Localizable.strings"
            titles.add(plistlib.loads(table.read_bytes())["Open Project…"])
        if len(titles) != 4 or "" in titles:
            raise ValueError("Missing or duplicate Mac language resources")
        cli = [resources / "bin/photomind"]
        wheel_tag = f"macosx_15_0_{arch}"
    else:
        raise RuntimeError("No desktop archive for this runner")
    verify_cli(*cli)
    sample = get("artist.tide.pmpack")
    topic = f"tool:tide:{sample.name}"
    card = json.loads(subprocess.check_output([*cli, "reference", topic], timeout=90))[topic]
    expected_tool = json.loads((CHECK.parent / "tidelight.json").read_bytes())
    if card["controls"] != expected_tool["controls"] or card["use"]["pack"] != sample.name:
        raise ValueError("Published brush controls or pack binding changed")
    wheel = get(next(name for name in ASSETS if name.endswith(wheel_tag + ".whl")))
    run(sys.executable, "-m", "pip", "install", wheel)
    verify_cli("photomind")
    import numpy as np
    from PIL import Image

    # This release was verified on both Mac architectures. Keep exact per-platform
    # fingerprints for the two known rounding differences. Reject any new drift.
    preview = json.loads((ROOT / "scripts/preview-render-hashes.json").read_bytes())
    known = preview[platform.machine()] if sys.platform == "darwin" else {}
    failures = []
    for slug, count in [("dusk-bend", 26), ("moss-ruins", 15), ("spring-lake", 20)]:
        project = get(f"{slug}.photomind")
        info = json.loads(subprocess.check_output([*cli, "info", project], timeout=90))
        if len(info["layers"]) != count:
            raise ValueError("Missing layers")
        png = root / f"{slug}.png"
        run(*cli, "export", project, png)
        expected = next((ROOT / "experiments/finals" / slug).glob("*.png"))
        with Image.open(png) as image, Image.open(expected) as ref:
            if image.size != ref.size:
                raise ValueError("Size mismatch")
            actual = np.asarray(image.convert("RGBA"))
            reference = np.asarray(ref.convert("RGBA"))
            delta = np.abs(actual.astype(np.int16) - reference)
            peak = int(delta.max())
            count_changed = int(np.count_nonzero(delta.max(axis=2)))
            first = np.argwhere(delta > 0)[:4].tolist()
            digest = hashlib.sha256(actual).hexdigest()
            print(
                f"{slug}: {count} layers, {info['history']} revisions, max channel delta {peak}, "
                f"{count_changed}/{image.width * image.height} pixels, MAE {delta.mean():.9f}, "
                f"first [y,x,channel] {first}, RGBA sha256 {digest}",
                flush=True,
            )
            if peak and (peak > 1 or known.get(slug) != digest):
                failures.append(slug)
            elif peak:
                print(f"Known macOS rounding difference confirmed for {slug}.", flush=True)
    if failures:
        raise ValueError(f"Check rendering difference against gallery for {failures}")
    print("All downloaded artifacts verified", flush=True)


if __name__ == "__main__":
    check()
