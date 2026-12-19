"""Desktop export jobs prepare an immutable plan, then encode off the editor thread."""

from pathlib import Path
from threading import Event, Thread

from impasto import Canvas, ExportError
from impasto.exporting import Plan, publish_delivery
from impasto.files import publish


class Cancelled(Exception):
    pass


def prepare(doc, dest, options):
    snapshot = doc.draft()
    snapshot._choices = doc._choices.copy()
    fmt = "psd" if options.get("bundle") else dest.suffix[1:].lower()
    plan = Plan(
        snapshot,
        fmt,
        snapshot.version,
        None,
        options.get("policy", "strict"),
        "white" if fmt == "jpg" else None,
        psd_depth=options.get("psd_depth"),
    )
    if not plan.report["ready"]:
        raise ExportError(plan.report)
    return plan, snapshot


class ExportJob:
    def __init__(self, key, target, options, *, document=None, source=None):
        self.key = key
        self.target = Path(target)
        self.options = options
        self.stop = Event()
        self.phase = 0
        prepared = prepare(document, self.target, options) if document else None
        self.state = {"status": "running", "percent": 0}
        self.worker = Thread(target=self._run, args=(prepared, source), name="PhotoMind export")
        self.worker.start()

    def _checkpoint(self):
        if self.stop.is_set():
            raise Cancelled()
        self.phase += 1
        self.state = {"status": "running", "percent": min(96, self.phase * 24)}

    def _run(self, prepared, source):
        try:
            if not prepared:
                doc = Canvas.open(source, cache_mb=256)
                if doc.width * doc.height > 16_000_000 or max(doc.size) > 8192:
                    raise ValueError("超出桌面导出尺寸范围")
                prepared = prepare(doc, self.target, self.options)
            plan, snapshot = prepared
            if self.options.get("bundle"):
                publish_delivery(plan, snapshot, self.target, self._checkpoint)
                result = {"folder": str(self.target), "count": plan.report["layer_count"]}
            else:

                def write(out):
                    self._checkpoint()
                    plan.write(out, 95, self.options.get("output_size"))
                    self._checkpoint()

                publish(self.target, write, not self.options.get("quick", False))
                result = {"file": self.target.name}
            self.state = {"status": "done", "revision": plan.revision, **result}
        except Cancelled:
            self.state = {"status": "cancelled"}
        except Exception as exc:  # noqa: BLE001 - return a copyable error to the requesting tab
            self.state = {"status": "error", "message": str(exc)[:480]}
