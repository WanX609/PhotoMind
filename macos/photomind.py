"""macOS bundle entry point. CLI commands go straight to the shared headless engine."""

import base64
import io
import json
import os
import sys
from pathlib import Path


class Document:
    """One owner on the stdin thread. No server, browser, or IPC listener."""

    def __init__(self):
        self.canvas = None
        self.path = None
        self.unsaved = False

    def dispatch(self, req):
        from impasto import Canvas, ConflictError
        from impasto.files import is_project

        cmd = req["cmd"]
        path = Path(req["path"]).resolve() if "path" in req else None
        c = self.canvas
        if cmd in ("open", "new", "copy"):
            if not path or not is_project(path):
                raise ValueError("Choose a .photomind or .impasto project.")
            if cmd != "copy" and self.unsaved:
                raise ConflictError("Save a copy first.")
            if cmd == "open":
                c = Canvas.open(path, cache_mb=256)
            else:
                if path.exists():
                    raise FileExistsError("Choose a new filename for the project.")
                if cmd == "new":
                    w, h = req["width"], req["height"]
                    if not (1 <= w <= 16384 and 1 <= h <= 16384 and w * h <= 64_000_000):
                        raise ValueError("Maximum 16,384 px per side and 64 megapixels.")
                    c = Canvas(w, h, cache_mb=256)
                c.save(path)
            self.canvas, self.path, self.unsaved = c, path, False
        elif c is None:
            raise ValueError("Open a project first.")
        elif cmd == "export":
            if path == self.path or path.suffix.lower() not in {".png", ".psd", ".ora", ".jpg"}:
                raise ValueError("Choose a PNG, JPEG, PSD or OpenRaster file.")
            background = "#ffffff" if path.suffix.lower() == ".jpg" else None
            c.export(path, overwrite=req.get("replace", False), background=background)
            return {"exported": str(path)}
        elif cmd != "refresh":
            if self.unsaved:
                raise ConflictError("Save a copy before making more changes.")
            if req["base"] != c.version:
                raise ConflictError("Displayed revision changed. Reload the project.")
            if cmd in ("undo", "redo"):
                getattr(c, cmd)()
            elif cmd == "layer":
                c.layer(req["name"])
            elif cmd == "visibility":
                c.configure(req["layer"], visible=req["visible"])
            elif cmd == "stroke":
                with c.edit("Brush stroke"):
                    c.stroke(
                        req["points"],
                        req["color"],
                        req["size"],
                        brush=req["brush"],
                        layer=req["layer"],
                    )
            else:
                raise ValueError("Unknown studio command.")
            # Never overwrite an Agent's newer save, or recreate a moved file.
            # Keep this exact stroke available as a copy if the save lost a race.
            self.unsaved = True
            try:
                if not self.path.is_file():
                    raise ConflictError("Project moved or removed.")
                c.save(self.path)
            except Exception as exc:  # noqa: BLE001 - preserve the unsaved revision on every failure
                return self.state() | {"error": f"{exc} Save a copy to keep this edit."}
            self.unsaved = False
        return self.state()

    def state(self):
        info = self.canvas.summary()
        # The inspector needs the kind only, not the effect's parameter tuple.
        for row in info["layers"]:
            if "adjustment" in row:
                row["adjustment"] = row["adjustment"][0]
        data = io.BytesIO()
        self.canvas.image(max_side=2048).save(data, format="PNG", compress_level=1)
        return {
            "document": info,
            "path": str(self.path),
            "unsaved": self.unsaved,
            "image": base64.b64encode(data.getvalue()).decode("ascii"),
        }


def serve():
    os.environ["IMPASTO_LIVE"] = "0"
    desk = Document()
    for line in sys.stdin.buffer:
        try:
            result = desk.dispatch(json.loads(line))
        except Exception as exc:  # noqa: BLE001 - return one reply for each command
            result = {"error": str(exc), "unsaved": desk.unsaved}
        sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode() + b"\n")
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    if sys.argv[1:] == ["--studio-stdio"]:
        serve()
    else:
        from impasto.cli import main

        sys.exit(main())
