"""Exercise the installed Codex CLI in isolation, with loopback responses and no model key."""

import base64
import io
import json
import re
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

from check_runtime import APP, CHECK, isolated_run, start
from impasto import Canvas
from PIL import Image


class Fixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_error(404)

    def do_POST(self):
        if self.path != "/v1/responses":
            self.send_error(404)
            return
        size = int(self.headers["Content-Length"])
        body = self.rfile.read(size)
        if self.headers.get("Content-Encoding") == "zstd":
            import zstandard

            body = zstandard.ZstdDecompressor().decompress(body, max_output_size=8_000_000)
        request = json.loads(body)
        self.server.request_models.add(request["model"])
        transcript = "\n".join(
            part.get("text", "")
            for row in request["input"]
            if row.get("role") == "user"
            for part in row["content"]
        )
        # The server only supplies hardcoded local test commands. Never echo
        # arbitrary prompt content, paths, environment values or shell fragments.
        files = re.findall(r"canvas-[0-9a-f]{32}\.photomind", transcript)
        assert files and "Authorization" not in self.headers
        file = files[-1]
        # A steer can cancel an in-flight response and replay the request.
        # Derive the next step from actual command outputs, never request count.
        calls = {
            e["call_id"]
            for e in request["input"]
            if e.get("type") == "function_call" and file in e["arguments"]
        }
        outputs = [
            e["output"]
            for e in request["input"]
            if e.get("type") == "function_call_output" and e["call_id"] in calls
        ]
        stage = (
            6
            if "浪尖" in transcript
            else 5
            if "观察即可" in transcript
            else 3
            if "继续修改第二版" in transcript
            else 0
        ) + len(outputs)
        print(f"Test response {stage}", flush=True)
        self.server.stages.add(stage)
        if stage in (0, 3):
            turn = next(
                part["text"]
                for row in request["input"]
                if row.get("role") == "user"
                for part in row["content"]
                if file in part.get("text", "")
            )
            assert f'project="{file}"' in turn and "doc.save(project)" in turn
            assert ("TechniqueBook" in turn) == (stage == 0)
            assert ("box 为选区" in turn) == (stage == 3)
            self.server.prompt_lengths[stage] = len(turn)
        images = [
            part["image_url"]
            for row in request["input"]
            if row.get("role") == "user"
            for part in row["content"]
            if part.get("type") == "input_image"
        ]
        if stage == 3 and images:
            raw = base64.b64decode(images[-1].split(",", 1)[1])
            with Image.open(io.BytesIO(raw)) as image:
                self.server.crop = image.size == (144, 88) and image.getpixel((15, 25))[0] == 30
        elif stage in (0, 5) and images:
            self.server.failed = True
        for out in outputs:
            if "saved-fixture" not in out:
                print(str(out)[:360], flush=True)
                self.server.failed = True
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def event(kind, **kwargs):
            data = json.dumps({"type": kind, **kwargs})
            self.wfile.write(f"event: {kind}\ndata: {data}\n\n".encode())
            self.wfile.flush()

        key = uuid4().hex
        rid = "resp_" + key
        event("response.created", response={"id": rid, "status": "in_progress"})
        if stage == 4:
            # Leave the real turn active until the editor requests interruption.
            self.server.closed.wait(30)
            return
        if stage == 7 and not self.server.external:
            # Save a competing revision of this test process's own source.
            marker = CHECK / f"handoff-{self.server.pid}-ready.json"
            original = Path(json.loads(marker.read_bytes())["path"]).resolve(strict=True)
            assert (
                original.is_relative_to((CHECK / "runs").resolve())
                and original.name == "水面.photomind"
            )
            other = Canvas.open(original)
            other.layer("External")
            other.save(original)
            self.server.external = True
        if stage in (0, 1, 3, 6):
            if stage == 0:
                assert "请画一片海" in transcript
                edit = "c.layer('Sea');c.fill('#1e5577')"
                time.sleep(0.8)
            elif stage == 1:
                self.server.steered = "再加一笔亮色" in transcript
                edit = (
                    "c.layer('Light');d=c.draft();d.stroke([(90,150),(280,170)],'gold',14);"
                    "c.accept(d);"
                    "from impasto import TechniqueBook;"
                    "b=TechniqueBook('.');"
                    "b.save('SeaLight',[dict(op='stroke',path='@track',color='@ink',size='@width')],"
                    "defaults=dict(ink='#ffcc33',width=14),"
                    "controls=dict(width=dict(type='integer',minimum=1,maximum=40,title='Size')),"
                    "example=dict(track=[[90,150],[280,170]]));"
                    "b.pack('artist.light.pmpack','SeaLight')"
                )
            elif stage == 6:
                edit = "c.layer('Foam');c.stroke([(178,190),(209,205)],'white',8)"
            else:
                self.server.resumed = "继续修改第二版" in transcript and "请画一片海" in transcript
                edit = (
                    "from impasto import TechniqueBook;"
                    "b=TechniqueBook('.');"
                    "assert {x['name'] for x in b.catalog()}=={'SeaLight','CloudLight'};"
                    "card=b.interface('CloudLight');"
                    "assert card['defaults']['width']==24 and card['controls']['width']['maximum']==40;"
                    "c.layer('Cloud');b.use(c,'CloudLight',dict(track=[[120,40],[205,44]],ink='white'),revision=card['revision'])"
                )
            python = str(APP / "runtime" / "python.exe").replace("'", "''")
            script = (
                f"from impasto import Canvas;p='{file}';c=Canvas.open(p);"
                f"{edit};c.save(p);print('saved-fixture')"
            )
            args = {"cmd": f"& '{python}' -I -B -X utf8 -c \"{script}\"", "yield_time_ms": 30000}
            item = {
                "type": "function_call",
                "call_id": "call_" + key,
                "name": "exec_command",
                "arguments": json.dumps(args),
            }
        else:
            if stage == 2:
                time.sleep(1.2)
            if stage == 5:
                self.server.fresh = "观察即可" in transcript and "请画一片海" not in transcript
            item = {
                "type": "message",
                "id": "msg_" + key,
                "role": "assistant",
                "content": [{"type": "output_text", "text": "完成本地测试"}],
                "phase": "final_answer",
            }
        try:
            event("response.output_item.done", output_index=0, item=item)
            event(
                "response.completed", response={"id": rid, "status": "completed", "output": [item]}
            )
        except ConnectionError:
            pass  # Codex replaced an in-flight request on steer.


def check():
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        server.stages = set()
        server.prompt_lengths = {}
        server.external = False
        server.failed = server.steered = server.resumed = server.fresh = server.crop = False
        server.request_models = set()
        server.closed = threading.Event()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            result = start(AGENT=server.server_port)
            server.pid = result.pid
            try:
                result.wait(timeout=210)
            except subprocess.TimeoutExpired:
                result.kill()
                result.wait()
                raise
        finally:
            server.closed.set()
            server.shutdown()
        report = json.loads((CHECK / "report.json").read_bytes())
        print(report["steps"], flush=True)
        assert result.returncode == 0 and report["ok"], report
        assert server.request_models == {"gpt-5.4-mini"}, server.request_models
        assert server.stages == set(range(8)) and not server.failed and server.external
        print(f"Input characters by stage {server.prompt_lengths}")
        assert server.prompt_lengths[3] < server.prompt_lengths[0]
        assert server.steered and server.resumed and server.fresh, vars(server).keys()
        assert server.crop, "Expected a 144 × 88 crop of the saved version"
        original = Path(report["path"])
        doc = Canvas.open(original)
        assert [layer["name"] for layer in doc.layers()][-4:] == [
            "Sea",
            "Light",
            "Cloud",
            "External",
        ]
        delivery = Path(report["delivery"])
        baseline = Canvas.open(delivery / (delivery.name + ".photomind"))
        previous = [record | {"current": False} for record in baseline.history()]
        assert previous == doc.history()[:-1]
        assert original.parts[-3:] == ("Codex", "水面", "水面.photomind")
        (copy,) = (original.parents[2] / "Agent").rglob("*.photomind")
        assert copy == Path(report["recovery"])
        separate = Canvas.open(copy)
        assert separate.history()[:-2] == previous
        assert separate.layers()[-1]["name"] == "Foam"
        assert not list((original.parents[2] / "Agent").rglob("*.pmlive"))
        print(
            "Codex start, preview, steer, resume, stop, no-op, delivery and concurrent recovery verified"
        )


if __name__ == "__main__":
    with isolated_run():
        check()
