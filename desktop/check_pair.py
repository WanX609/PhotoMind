"""Optional folder pairing. Run with --host and --join PID in separate local sessions.

Without arguments, launch both ends with the same user and the packaged SDK.
No account, policy, ACL or installed tool configuration is changed.
"""

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (
    ROOT
    / "dist"
    / ("PhotoMind-0.11" if os.getenv("PHOTOMIND_SIDE_BY_SIDE") == "1" else "PhotoMind")
)
CHECK = ROOT / ".artifacts" / "desktop-check"


def wait(pid, phase, timeout=24, *, since=0):
    signal = CHECK / f"live-{phase}-{pid}.json"
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if signal.exists() and signal.stat().st_mtime_ns >= since:
            data = json.loads(signal.read_bytes())
            root = Path(data["workspace"]).resolve(strict=True)
            assert data["phase"] == "live-" + phase and data["pid"] == pid
            assert root.parent == (CHECK / "runs").resolve()
            return root
        time.sleep(0.026)
    raise AssertionError(f"No {phase} signal from {pid}")


def write(pid):
    root = wait(pid, "paired")
    (pair,) = root.glob(".photomind-*.pmlive")
    assert pair.resolve().parent == root
    os.environ.update(IMPASTO_LIVE="1", IMPASTO_LIVE_FILE=str(pair))
    from impasto import Canvas

    started = time.time_ns()
    path = root / "沙洲.impasto"
    doc = Canvas(640, 400)
    doc.save(path)
    start = doc.version
    with doc.edit("水岸"):
        doc.fill("white")
        doc.layer("波纹")
        doc.stroke([(70, 190), (355, 190)], "#ea7147", 64)
        wait(pid, "orange", since=started)
        assert Canvas.open(path).version == start
        for i in range(24):
            doc.stroke([(40 + i * 21, 300), (85 + i * 21, 210)], "#eab308", 6)
            time.sleep(0.055)
        doc.stroke([(70, 190), (355, 190)], "#235ea2", 42)
    doc.save(path)
    wait(pid, "blue", since=started)
    assert Canvas.open(path).version == doc.version
    print("Verified unsaved preview and save via workspace", flush=True)


def host(separate):
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = subprocess.SW_HIDE
    started = time.time_ns()
    app = subprocess.Popen(
        [str(APP / "PhotoMind.exe"), "--self-test", "--watch"],
        env={**os.environ, "PHOTOMIND_TEST_LIVE": "1", "PHOTOMIND_TEST_PAIR": "1"},
        startupinfo=startup,
        cwd=APP,
    )
    try:
        root = wait(app.pid, "paired", timeout=35, since=started)
        print("Paired test PID", app.pid, flush=True)
        if not separate:
            subprocess.run(
                [
                    str(APP / "runtime" / "python.exe"),
                    "-I",
                    "-B",
                    "-X",
                    "utf8",
                    str(Path(__file__).resolve()),
                    "--join",
                    str(app.pid),
                ],
                check=True,
                timeout=60,
            )
        status = app.wait(timeout=110)
        report = json.loads((CHECK / "report.json").read_bytes())
        assert status == 0 and report["ok"], report
        assert wait(app.pid, "unpaired", since=started) == root
        assert not list(root.glob("*.pmlive")) and (root / "沙洲.impasto").is_file()
        print(
            f"Verified {report['updates']} distinct updates, final editable project and temporary file removal."
        )
    finally:
        if app.poll() is None:
            app.terminate()
            app.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--host", action="store_true")
    mode.add_argument("--join", type=int)
    args = parser.parse_args()
    if args.join:
        write(args.join)
    else:
        host(args.host)
