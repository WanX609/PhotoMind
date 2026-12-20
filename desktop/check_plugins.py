"""Exercise the real desktop against disposable plugin sources and user data."""

from __future__ import annotations

import json
import time

from check_runtime import APP, ROOT, isolated_run, window


def fixtures(root):
    from impasto import TechniqueBook

    catalog = root / "catalog"
    package = catalog / "photomind.collaboration.pmpack"
    counter = json.loads((catalog / "example.live-count.pmpack").read_bytes())["package"]
    legacy = [
        {
            "pack": {
                "api": 1,
                "id": "photomind.collaboration",
                "version": "1.0.0",
                "name": "人机协作",
                "description": "旧版",
                "liveEditor": True,
            },
            "enabled": True,
            "source": "catalog",
        },
        {
            "pack": json.loads((catalog / "example.sketchbook.pmpack").read_bytes()),
            "enabled": False,
            "source": str(catalog / "example.sketchbook.pmpack"),
        },
    ]
    (root / "plugins.json").write_text(json.dumps(legacy), "utf8")

    def write(label, body):
        target = catalog / ("pack-" + label + ".pmpack")
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        target.write_bytes(data)

    def status(label, version, worker, **options):
        manifest = {**counter["manifest"], "version": version, **options}
        write(label, {"package": {"manifest": manifest, "worker": worker}})

    write("counter", {"package": counter})
    write("tampered", package.read_bytes().replace(b"2.0.0", b"2.0.1"))
    write("junk", b"{")
    write("oversize", b" " * (256 * 1024 + 1))
    write("duplicate", b'{"api":1,"api":2}')
    write("legacy", legacy[0]["pack"])
    status("unknown", "1.1.0", counter["worker"], api=3)
    status("forbidden", "1.1.0", counter["worker"], permissions=["live.read", "live.stop"])
    status(
        "higher",
        "1.1.0",
        counter["worker"],
        view="live.workspace",
        permissions=["live.read", "live.layers"],
    )
    status(
        "v2",
        "1.0.1",
        """function render({frame,live}){
      if ('layers' in frame || 'layer' in frame || 'path' in live ||
          'writer' in live || self.origin!=='null' || self.chrome?.webview) throw Error()
      return {text:'新版计数 <b>'}
    }""",
    )
    status("error", "1.0.2", "function render(){throw Error('failed view')}")
    status("timeout", "1.0.3", "function render(){self.close()}")
    status(
        "badview",
        "1.0.0",
        "function render(){return {layout:'editor',actions:[]}}",
        id="example.panel",
        view="live.workspace",
    )
    book = TechniqueBook(catalog)
    book.install("试金石", (ROOT / "examples/techniques/鎏金勾线.json").read_bytes())
    book.pack("atelier.stroke.pmpack", "试金石", name="金边笔触")
    write("tool", (catalog / "atelier.stroke.pmpack").read_bytes())
    return package


def main():
    assert not (APP / "www/collaboration.js").exists()
    assert not list(APP.rglob("*.pmpack"))
    with isolated_run(plugins=True) as root:
        signed = fixtures(root)
        original = signed.read_bytes()
        old_index = (root / "plugins.json").read_bytes()
        index = root / "plugins/installed.json"

        def run(stage):
            start = time.monotonic()
            result = window(LIVE=1, PLUGINS=stage)
            print(f"stage {stage} ({time.monotonic() - start:.2f}s)", result, flush=True)
            assert (root / "plugins.json").read_bytes() == old_index
            assert b"function render" not in index.read_bytes()

        run(1)
        current = next((root / "plugins").glob("*.pmpack"))
        assert current.read_bytes() == original
        signed.unlink()
        run(2)
        current.write_bytes(b"damaged")
        signed.write_bytes(original)
        run(3)
        assert not list((root / "plugins").glob("*.pmpack"))
        assert [x["pack"]["id"] for x in json.loads(index.read_bytes())] == ["example.sketchbook"]
        assert signed.read_bytes() == original
        assert (root / "工具试验.photomind").is_file()


if __name__ == "__main__":
    main()
