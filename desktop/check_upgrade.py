"""Verify a real published -> candidate Windows upgrade in a disposable profile.

Use the pinned portable ZIP locally. Installing to a custom directory can still
register shortcuts and HKCU entries, so Setup is reserved for a fresh hosted VM.
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
# Keep pre-isolation portable coverage and exercise the last shipped installer.
BASELINE = {
    "PhotoMind.Studio-win-Portable.zip": "03e13f655de09574b9add1256af6baa34385a93a419a42022b9afd0c05bdaa03",
    "PhotoMind.Studio-win-Setup.exe": "c3a775939707f4b646aca775b1cf4c72194603859bd39a3c6d23ec778af02104",
}


def digest(path):
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def run(*cmd, **options):
    if not options.get("capture_output"):
        options.update(stdout=sys.stdout, stderr=sys.stderr)
    return subprocess.run(cmd, timeout=240, check=True, **options)


def install_previous(baseline, install):
    if baseline.name not in BASELINE or digest(baseline) != BASELINE[baseline.name]:
        raise ValueError("Expected the pinned PhotoMind release")
    if baseline.suffix == ".exe":
        if (
            os.getenv("GITHUB_ACTIONS") != "true"
            or os.getenv("RUNNER_ENVIRONMENT") != "github-hosted"
        ):
            raise RuntimeError("Use the portable ZIP locally. Run Setup only on a fresh hosted VM.")
        run(baseline, "--silent", "--installto", install)
        assert not (install / ".portable").exists()
    else:
        with zipfile.ZipFile(baseline) as archive:
            archive.extractall(install)
        assert (install / ".portable").is_file()
        assert not (install / "current/PhotoMind.Isolation.dll").exists()


def update(install, release, restart):
    previous = ElementTree.parse(install / "current/sq.version").findtext(".//{*}version")
    version = ElementTree.parse(ROOT / "desktop/PhotoMind.csproj").findtext("PropertyGroup/Version")
    name = f"PhotoMind.Studio-{version}-full.nupkg"
    packages = install / "packages"
    packages.mkdir(exist_ok=True)
    package = packages / name
    shutil.copyfile(release / name, package)
    log = install.parent / "update.log"
    try:
        run(
            install / "Update.exe",
            "--silent",
            "--rootDir",
            install,
            "--packageDir",
            packages,
            "--log",
            log,
            "apply",
            "--package",
            package,
            *(["--", "--self-test"] if restart else ["--norestart"]),
            env={**os.environ, "PHOTOMIND_TEST_LIVE": "1", "PHOTOMIND_TEST_PLUGINS": "26"},
            cwd=install.parent,
        )
    except subprocess.CalledProcessError:
        if log.exists():
            print(log.read_text("utf8", errors="replace")[-1600:], flush=True)
        raise
    app = install / "current"
    with zipfile.ZipFile(release / name) as archive:
        for file in (
            "PhotoMind.dll",
            "PhotoMind.Isolation.dll",
            "QuickJS-LICENSE.txt",
            "www/view-worker.js",
        ):
            (entry,) = (x for x in archive.namelist() if x.endswith("/" + file))
            assert digest(app / file) == hashlib.sha256(archive.read(entry)).hexdigest(), file
    assert not list(app.rglob("*.pmpack")) and not list(app.rglob("PhotoMind.View.exe"))
    print(
        f"Velopack applied v{previous} -> {version}. Verified bridge, assembly, notice and UI.",
        flush=True,
    )


def restarted_view(ui, since):
    # Setup runs only in a disposable VM. Velopack owns this launch, so there
    # is no Popen handle. Wait only for the executable in this test installation.
    import psutil

    target = ui.APP / "PhotoMind.exe"
    until = time.monotonic() + 205
    while time.monotonic() < until:
        for process in psutil.process_iter(["exe"]):
            if process.info["exe"] and Path(process.info["exe"]) == target:
                rc = process.wait(timeout=max(0, until - time.monotonic()))
                return ui.read_report(since, rc)
        if (ui.CHECK / "report.json").is_file():
            # A fast application may have exited before Update.exe returned.
            return ui.read_report(since, None)
        time.sleep(0.1)
    raise TimeoutError("Velopack did not restart the installed desktop")


def interrupt(ui, root):
    # The view signals only after a successful signed render and OS job measurement.
    marker = os.urandom(32)
    (root / "catalog/pack-running.pmpack").write_bytes(marker)
    signal = root / "fixture.pmpack"
    with ui.start(LIVE=1, PLUGINS=27) as owner:
        end = time.monotonic() + 28
        try:
            while owner.poll() is None and time.monotonic() < end:
                try:
                    if signal.read_bytes() == marker:
                        break
                except (FileNotFoundError, PermissionError):
                    pass
                time.sleep(0.05)
            else:
                raise RuntimeError("No isolated view was running before the simulated crash")
        finally:
            if owner.poll() is None:
                owner.terminate()
            owner.wait(timeout=10)
    journals = root / "plugins/plugin-host-v1"
    (lease,) = journals.glob("*.lease")
    assert (lease.with_suffix("") / "view.exe").is_file()
    return lease


def exercise(install, release, restart):
    # check_runtime derives its private workspace from the executable's location.
    os.environ["PHOTOMIND_TEST_APP"] = str(install / "current")
    import check_runtime as ui

    assert ui.APP == install / "current"
    engine = ui.APP / "runtime/python.exe"
    with ui.isolated_run(plugins=True) as root:
        project = root / "交接画布.photomind"

        def cli(*options):
            result = run(engine, "-I", "-m", "impasto", *options, cwd=root, capture_output=True)
            return json.loads(result.stdout)

        original = cli("new", project, "480", "300")
        cli(
            "apply",
            project,
            "--base",
            original["revision"],
            "--input",
            ROOT / "docs/examples/light.json",
        )
        revision = cli("info", project)["revision"]
        assert revision != original["revision"]
        before = ui.window(LIVE=1, PLUGINS=4)
        print("Old signed workspace active", before["version"], flush=True)
        (root / "catalog/photomind.collaboration.pmpack").unlink()
        (pack,) = (root / "plugins").glob("*.pmpack")
        index = root / "plugins/installed.json"
        saved = {path: digest(path) for path in (project, pack, index)}
        (ui.CHECK / "report.json").unlink()
        since = time.time_ns()
        update(install, release, restart)
        first = restarted_view(ui, since) if restart else None
        if restart:
            print("Velopack restarted the upgraded desktop", flush=True)
        journal = root / "plugins/plugin-host-v1"
        had_journal = journal.exists()
        assert cli("info", project)["revision"] == revision
        assert journal.exists() == had_journal, "headless invocation initialized desktop views"

        def reopen(after=None):
            if after is None:
                after = ui.window(LIVE=1, PLUGINS=26)
            assert after["version"] == before["version"]
            assert after["pluginProcesses"] == 1 and after["browserStarts"] == 0
            assert not list(journal.iterdir()), "unrecovered worker or journal"
            assert saved == {path: digest(path) for path in saved}
            print("Offline restart with original project, plugin and grants", after, flush=True)

        reopen(first)
        lost = interrupt(ui, root)
        reopen()
        assert not lost.exists() and not lost.with_suffix("").exists()
        bridge = ui.APP / "PhotoMind.Isolation.dll"
        missing = install.parent / bridge.name
        bridge.rename(missing)
        try:
            result = ui.window(LIVE=1, PLUGINS=28)
            assert "missing bridge contained" in result["steps"]
        finally:
            missing.rename(bridge)
        reopen()
        print("Interrupted desktop and missing bridge recovered. No browser fallback.", flush=True)
    # Probe the actual updated binaries, including the apphost (which can have
    # different path behavior from dotnet.exe) and the staged updater dependency.
    for suite in ("plugin-host/ViewChecks", "windows/UpdateChecks"):
        run(
            "dotnet",
            "run",
            "--project",
            ROOT / f"tests/{suite}.csproj",
            "--configuration",
            "Release",
            "--artifacts-path",
            install.parent / "checks",
            f"-p:PhotoMindApp={ui.APP}",
            f"-p:RestoreConfigFile={ROOT / 'desktop/NuGet.Config'}",
            "-p:NuGetAudit=false",
            "--disable-build-servers",
        )
    for options in ([], ["--tools"]):
        run(
            sys.executable,
            "-I",
            ROOT / "docs/examples/check_cli.py",
            *options,
            engine,
            "-m",
            "impasto",
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--release", type=Path, default=ROOT / "dist/Releases")
    parser.add_argument(
        "--plugins", action="store_true", help="also run the full desktop plugin suite"
    )
    args = parser.parse_args()
    if sys.platform != "win32" or not __debug__:
        parser.error("Run with Windows Python and assertions enabled")
    cache = ROOT / ".artifacts/cache"
    if cache.resolve() != cache:
        raise ValueError("Unexpected cache location")
    cache.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="upgrade ", dir=cache))
    identity = base.stat()
    install = base / "PhotoMind Studio"
    os.environ.update(IMPASTO_LIVE="0", IMPASTO_CONFIG_DIR=str(base / "config"), PYTHONUTF8="1")
    print("Disposable test root", base, flush=True)
    baseline = args.baseline.resolve(strict=True)
    install_previous(baseline, install)
    exercise(install, args.release.resolve(strict=True), restart=baseline.suffix == ".exe")
    if args.plugins:
        # Reuse the upgraded app selected by exercise(). Keep each window's
        # own deadline and cleanup even on machines with slow WebView startup.
        from check_plugins import check_installed

        check_installed()
    # On error retain recovery records. Never delete an existing installation.
    if os.getenv("PHOTOMIND_KEEP_TEST_DATA") != "1":
        from check_runtime import remove_test_tree

        remove_test_tree(base, identity)


if __name__ == "__main__":
    main()
