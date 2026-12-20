"""Drivers for three original engines. Only the engines ever produce artwork pixels."""

from __future__ import annotations

import contextlib
import json
import os
import runpy
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path


class Studio:
    def __init__(self, config, folder, previous, stage):
        self.kind = config["engine"]
        self.config = config
        self.folder = folder
        self.stage = stage
        self.previous = previous
        self.records = []
        self.frames = 0
        self.layers = []
        self.executions = 0
        self.marks = 0
        self.program = config.get("exe")
        self.out = folder / ("art." + {"pm": "photomind", "kl": "klad", "ar": "arcd"}[self.kind])
        self.server = None
        self.epoch = time.perf_counter()

    def record(self, what, start, **more):
        now = time.perf_counter()
        self.records.append(
            dict(
                task=what, start=round(start - self.epoch, 6), seconds=round(now - start, 6), **more
            )
        )

    def run(self, label, args):
        start = time.perf_counter()
        done = subprocess.run(
            [self.program, *map(str, args)],
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=180,
        )
        self.record(label, start, status=done.returncode)
        if done.returncode:
            raise RuntimeError((done.stderr or done.stdout)[-1400:])
        return done.stdout.strip()

    def klad(self, *args):
        """Klad subcommand, with the bundle path inserted immediately after its name."""
        return self.run("klad " + args[0], [args[0], self.out, *args[1:]])

    def apply(self, ops):
        if not ops:
            return ""
        path = self.folder / f"batch-{self.executions:03d}.jsonl"
        self.executions += 1
        with path.open("w", encoding="utf-8") as stream:
            for op in ops:
                stream.write(json.dumps(op, ensure_ascii=False, separators=(",", ":")) + "\n")
        return self.klad("apply", "--file", path)

    def arachne(self, *args):
        output = self.run(
            " ".join(args[:2]),
            [
                *args,
                "--data-dir",
                self.data,
                "--json",
                *(["--project", self.project] if self.project else []),
            ],
        )
        answer = json.loads(output)
        if "revision" in answer:
            self.revision = answer["revision"]
        return answer

    def layer(self, name):
        result = self.arachne("image", "add-layer", "--name", name, "--if-revision", self.revision)
        self.layers.append({"id": result["layer"], "name": name})
        return result["layer"]

    def paint(self, layer, rows):
        if not rows:
            return
        path = self.folder / f"batch-{self.executions:03d}.json"
        self.executions += 1
        path.write_text(json.dumps(rows, separators=(",", ":")), encoding="utf-8")
        result = self.arachne(
            "image", "stroke", "--layer", layer, "--from", path, "--if-revision", self.revision
        )
        self.marks += result["strokes"]
        return result

    def start_service(self):
        console = Path(self.config["console"])
        self.data = self.folder / "service"
        self.data.mkdir()
        env = dict(os.environ, ARACHNE_ALLOW_EXTERNAL_DATA="1", ARACHNE_DATA_DIR=str(self.data))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with (self.folder / "service.log").open("wb") as log:
            self.server = subprocess.Popen(
                ["node", "server.mjs", "--port", str(port)],
                cwd=console,
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(140):
            if self.server.poll() is not None:
                raise RuntimeError((self.folder / "service.log").read_text(encoding="utf-8")[-600:])
            try:
                with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=0.4):
                    return
            except (OSError, urllib.error.URLError):
                time.sleep(0.1)
        raise TimeoutError("Arachne did not start")

    def start(self):
        start = time.perf_counter()
        os.environ.update(IMPASTO_LIVE="0", KLAD_NO_TELEMETRY="1")
        if self.kind == "pm":
            from impasto import Canvas

            if self.previous:
                shutil.copyfile(self.previous, self.out)
                self.canvas = Canvas.open(self.out)
            else:
                self.canvas = Canvas(1200, 800)
            api = {"c": self.canvas}
        elif self.kind == "kl":
            if self.previous:
                shutil.copytree(self.previous, self.out)
            else:
                self.klad("new", "--width", 1200, "--height", 800)
            api = {"apply": self.apply, "klad": self.klad}
        else:
            self.start_service()
            self.project = None
            if self.previous:
                self.project = self.arachne("project", "open", self.previous)["project"]
                response = self.arachne("image", "layers")
            else:
                response = self.arachne(
                    "image", "create", "--name", "Study", "--width", 1200, "--height", 800
                )
                self.project = response["project"]
            self.layers = response["documents"][0]["layers"]
            api = {
                "layer": self.layer,
                "paint": self.paint,
                "arc": self.arachne,
                "revision": lambda: self.revision,
                "layers": self.layers,
            }
        self.record("setup", start)
        return dict(api, snap=self.snap, W=1200, H=800, stage=self.stage)

    def render(self, path):
        start = time.perf_counter()
        if self.kind == "pm":
            self.canvas.export(path, overwrite=False)
        elif self.kind == "kl":
            self.klad("render", "-o", path)
        else:
            self.arachne("image", "export", "--output", path)
        self.record("render", start, path=path.name, epoch=time.time())

    def snap(self):
        if self.frames >= 10:
            raise ValueError("At most 10 in-progress frames per stage")
        self.frames += 1
        self.render(self.folder / f"frame-{self.frames:02d}.png")

    def finish(self):
        start = time.perf_counter()
        if self.kind == "pm":
            self.canvas.save(self.out)
            summary = self.canvas.summary()
        elif self.kind == "kl":
            summary = json.loads(self.klad("ls", "--json"))
        else:
            summary = self.arachne("image", "layers")
            self.arachne("project", "save", "--output", self.out)
        self.record("save+inspect", start)
        self.render(self.folder / "final.png")
        return summary

    def close(self):
        if self.server and self.server.poll() is None:
            self.server.terminate()
            self.server.wait(10)
        (self.folder / "native.json").write_text(
            json.dumps(self.records, ensure_ascii=False, indent=2), encoding="utf-8"
        )


def execute(config, folder, previous, stage, source):
    engine = Studio(config, folder, previous, stage)
    with contextlib.closing(engine):
        env = engine.start()
        start = time.perf_counter()
        runpy.run_path(str(source), init_globals=env)
        engine.record("artist+engine", start)
        result = engine.finish()
        (folder / "layers.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
