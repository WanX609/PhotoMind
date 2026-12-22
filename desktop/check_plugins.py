"""Exercise the real desktop against disposable plugin sources and user data."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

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
    write("moved", {**legacy[1]["pack"], "version": "1.1.0"})
    write("tampered", package.read_bytes().replace(b"function render(", b"function changed("))
    write("junk", b"{")
    write("oversize", b" " * (256 * 1024 + 1))
    write("duplicate", b'{"api":1,"api":2}')
    write("harbor", (ROOT / "plugins/example.harbor.pmpack").read_bytes())
    directory = json.loads((ROOT / "plugins/directory.json").read_bytes())
    write("directory", directory)
    item = directory["plugins"][0]
    for label, entries in {
        "repeated": [item, item],
        "traversal": [{**item, "repository": "../other"}],
        "substitution": [{**item, "id": "photomind.shortcuts", "repository": "other/repo"}],
        "unexpected": [{**item, "url": "https://example.com/bad.pmpack"}],
        "over-limit": [{**item, "id": f"example.p{i}"} for i in range(129)],
    }.items():
        write(label, {"api": 1, "plugins": entries})
    write("legacy", legacy[0]["pack"])
    status(
        "observer",
        "1.0.0",
        """function render({frame}){
          if ('layers' in frame) throw Error()
          return {layout:'editor',transport:false,badge:'',actions:[],panel:{title:'观察',rows:[]}}
        }""",
        id="example.observer",
        view="live.workspace",
    )
    status("unknown", "1.1.0", counter["worker"], api=3)
    status("future", "2.0.0", counter["worker"], minHost="9999.0.0")
    status("prior", "1.0.0", counter["worker"], id="example.return")
    status("inactive", "2.0.0", counter["worker"], id="example.return", minHost="9999.0.0")
    status("supported", "2.0.1", counter["worker"], id="example.return")
    status("new-api", "1.0.0", counter["worker"], id="future.panel", api=3, opaque=[1, 2])
    status("new-slot", "1.0.0", counter["worker"], id="future.ribbon", view="editor.ribbon")
    status("old-api", "0.9.0", counter["worker"], id="future.panel")
    status("bad-version", "2.0.0", counter["worker"], minHost="0.20")
    status("reused", "1.0.0", "function render(){return {text:'replacement'}}")
    status("swap", "2.0.0", counter["worker"], view="editor.status")
    write("print", (ROOT / "plugins/example.print-size.pmpack").read_bytes())
    write("panel", (ROOT / "plugins/example.project-info.pmpack").read_bytes())
    status(
        "badpanel",
        "1.0.0",
        "function render(){return {rows:[{label:'title',value:'ok'}],actions:[]}}",
        id="example.extra",
        view="editor.panel",
        permissions=["document.read"],
    )
    status(
        "audit",
        "1.0.0",
        """function render(state){
          if (Object.keys(state).sort().join() !== 'document,locale' ||
              Object.keys(state.document).sort().join() !== 'dirty,height,layers,ppi,version,versions,width')
            throw Error('unexpected field')
          const d=state.document
          return {text:d.width+'x'+d.height+' #'+d.version}
        }""",
        minHost="0.15.0",
        id="example.audit",
        view="editor.status",
        permissions=["document.read"],
    )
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
    source = json.loads((ROOT / "examples/techniques/鎏金勾线.json").read_bytes())
    source.pop("format")
    source["actions"][0]["brush"] = "@tip"
    source["defaults"]["tip"] = "ink"
    book.save(
        "试金石",
        **source,
        example={"path": [[22, 99], [180, 45]]},
        controls={
            "size": {"type": "integer", "title": "Width", "minimum": 3, "maximum": 56},
            "tip": {"type": "string", "enum": ["ink", "filbert"]},
            "highlight": {"type": "string", "format": "color", "title": "Edge <i>"},
        },
    )
    book.pack("atelier.stroke.pmpack", "试金石", name="金边笔触", swatches=["#246777", "#ffd27a"])
    tool = (catalog / "atelier.stroke.pmpack").read_bytes()
    write("tool", tool)
    write("bad-color", tool.replace(b"#246777", b"invalid", 1))
    write(
        "colors",
        {
            "package": {
                "manifest": {
                    "api": 2,
                    "id": "atelier.colors",
                    "version": "1.0.0",
                    "name": "冷灰",
                    "description": "色板",
                    "swatches": ["#667788"],
                }
            }
        },
    )
    return package


def upgrade_test(previous, candidate):
    # One unchanged app, two real signed packages. The private key is never
    # needed to verify an update. Only the approved catalog is replaced.
    binaries = [APP / file for file in ("PhotoMind.exe", "PhotoMind.dll", "www/live-views.js")]

    def fingerprint():
        return [hashlib.sha256(p.read_bytes()).digest() for p in binaries]

    unchanged = fingerprint()
    with isolated_run(plugins=True) as root:
        pack = root / "catalog/photomind.collaboration.pmpack"
        pack.write_bytes(previous.read_bytes())
        before = window(LIVE=1, PLUGINS=4)
        pack.write_bytes(candidate.read_bytes())
        after = window(LIVE=1, PLUGINS=5)
        assert before["hint"] == after["restored"] != after["hint"]
        assert before["version"] != after["version"]
        assert unchanged == fingerprint()
        print("Signed upgrade and rollback, unchanged host:", before["version"], after["version"])


def check_candidate(path):
    """Use the production installer and renderer inside a disposable profile."""
    if path.suffix.lower() != ".pmpack":
        raise ValueError("select a .pmpack file")
    with path.open("rb") as stream:
        data = stream.read(256 * 1024 + 1)
    if len(data) > 256 * 1024:
        raise ValueError("package exceeds 256 KiB")
    with isolated_run() as root:
        (root / "fixture.pmpack").write_bytes(data)
        result = window(LIVE=1, PLUGINS=10)
        if json.loads((root / "plugins/installed.json").read_bytes()) or list(
            (root / "plugins").glob("*.pmpack")
        ):
            raise RuntimeError("plugin was not removed")
        print(json.dumps(result, sort_keys=True))


def check_independence(root):
    """Only the drawing and a fresh interpreter travel to the recipient."""
    (pack,) = (root / "Agent").glob("*/shared.*.pmpack")
    package = json.loads(pack.read_bytes())["package"]
    assert set(package) == {"manifest", "techniques"}
    assert set(package["techniques"]) == {"试金石"}
    clean = root / "recipient"
    clean.mkdir()
    shutil.copyfile(root / "工具试验.photomind", clean / "art.photomind")
    program = """
from pathlib import Path
import sys
from impasto import Canvas
from PIL import Image
import numpy as np
doc = Canvas.open("art.photomind")
ids = doc.find().ids
assert len(ids) == 2
before = doc.read().copy()
assert before[..., 3].any()
doc.update(ids, color="#2066aa")
after = doc.read().copy()
assert not np.array_equal(before, after)
doc.undo()
np.testing.assert_array_equal(doc.read(), before)
doc.redo()
doc.save("next.photomind")
other = Canvas.open("next.photomind")
assert other.find().ids == ids
np.testing.assert_array_equal(other.read(), after)
other.layer("Independent")
other.stroke([(4, 4), (28, 5)], "#de841a", 3)
after = other.read()
for suffix in ("png", "psd", "ora"):
    target = Path("delivery." + suffix)
    other.export(target)
    assert target.stat().st_size > 32
    if suffix != "png":
        imported = Canvas.open(target)
        assert [r["name"] for r in imported.layers()] == [r["name"] for r in other.layers()]
        np.testing.assert_allclose(imported.read()[...,3], after[...,3], atol=1)
        imported.configure(imported.layers()[-1]["id"], visible=False)
        assert not np.array_equal(imported.read(), after)
with Image.open("delivery.png") as image:
    np.testing.assert_array_equal(np.asarray(image.convert("RGBA")), after)
assert "impasto.tool_packs" not in sys.modules
"""
    result = subprocess.run(
        [APP / "runtime/python.exe", "-I", "-B", "-X", "utf8", "-c", program],
        cwd=clean,
        env={**os.environ, "IMPASTO_LIVE": "0", "LOCALAPPDATA": str(clean)},
        capture_output=True,
        timeout=45,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf8", errors="replace"))
    print("Independent reopen, edit, undo, redo, save, PNG pixels, PSD and ORA layers passed")


def profile(rounds: int, idle: int):
    """Compare the same empty profile with disabled, idle and visible extensions."""
    for number in range(rounds):
        scenarios = ("empty", "disabled", "enabled")
        for kind in scenarios if number % 2 == 0 else reversed(scenarios):
            with isolated_run() as root:
                folder = root / "plugins"
                if kind != "empty":
                    folder.mkdir()
                    rows = []
                    for n in range(32):
                        if n < 6:
                            sample = "print-size" if n < 3 else "project-info"
                            path = ROOT / f"plugins/example.{sample}.pmpack"
                            payload = json.loads(path.read_bytes())["package"]
                        else:
                            payload = {
                                "manifest": {
                                    "api": 2,
                                    "version": "1.0.0",
                                    "name": "Study",
                                    "description": "Reusable prompts",
                                    "commands": [{"name": f"Study {n}", "text": "paint " * 150}],
                                }
                            }
                        key = f"sample.pack-{n}"
                        payload["manifest"]["id"] = key
                        raw = json.dumps({"package": payload}, ensure_ascii=False).encode()
                        digest = hashlib.sha256(raw).hexdigest().upper()
                        file = folder / (digest + ".pmpack")
                        file.write_bytes(raw)
                        rows.append(
                            {
                                "pack": payload["manifest"],
                                "digest": digest,
                                "enabled": kind == "enabled",
                                "source": str(file),
                            }
                        )
                    (folder / "installed.json").write_text(json.dumps(rows), "utf8")
                result = window(PLUGINS=12, PLUGIN_IDLE=idle)
                assert result["editor"]["workers"] == (6 if kind == "enabled" else 0)
                print(json.dumps(dict(case=kind, run=number + 1, **result)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        type=int,
        choices=range(1, 11),
        help="measure clean, disabled and enabled profiles (rounds)",
    )
    parser.add_argument(
        "--idle",
        type=int,
        choices=range(61),
        default=30,
        metavar="SECONDS",
        help="idle time per profile, 0 to 60 s",
    )
    parser.add_argument("--previous", type=Path, help="verify an earlier signed view without hints")
    parser.add_argument("--package", type=Path, help="also exercise an independently staged feed")
    parser.add_argument(
        "--candidate", type=Path, help="test one trusted .pmpack in a disposable desktop profile"
    )
    args = parser.parse_args()
    if args.profile:
        if args.previous or args.package or args.candidate:
            parser.error("use --profile separately")
        profile(args.profile, args.idle)
        return
    if args.candidate:
        if args.previous or args.package:
            parser.error("use --candidate separately from catalog tests")
        check_candidate(args.candidate)
        return
    candidate = args.package or ROOT / "plugins/photomind.collaboration.pmpack"
    if args.previous:
        upgrade_test(args.previous, candidate)
    assert not (APP / "www/collaboration.js").exists()
    assert not list(APP.rglob("*.pmpack"))
    with isolated_run(plugins=True) as root:
        if args.package:
            (root / "catalog/photomind.collaboration.pmpack").write_bytes(candidate.read_bytes())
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
        damaged = next(p for p in (root / "plugins").glob("*.pmpack") if p != current)
        damaged.write_bytes(b"damaged")
        current.write_bytes(b"damaged")
        signed.write_bytes(original)
        run(3)
        assert not list((root / "plugins").glob("*.pmpack"))
        assert [x["pack"]["id"] for x in json.loads(index.read_bytes())] == ["example.sketchbook"]
        assert signed.read_bytes() == original
        check_independence(root)
        keys = root / "keybindings.json"
        assert not keys.exists()
        run(6)
        assert json.loads(keys.read_bytes()) == {
            "undo": "Ctrl+U",
            "tool:pen": "V",
            "tool:move": "M",
        }
        run(7)
        assert json.loads(keys.read_bytes()) == {}
        keys.write_bytes(b'{"undo": "Ctrl+S"}')
        run(8)
        assert keys.read_bytes() == b'{"undo": "Ctrl+S"}'
        assert not list(root.glob("keybindings.*.bak"))
        damaged = b'{"undo": "Ctrl+S",'
        keys.write_bytes(damaged)
        run(9)
        assert not keys.exists()
        assert [f.read_bytes() for f in root.glob("keybindings.*.bak")] == [damaged]

        # Simulate a portable host downgrade. Installations were valid for the
        # newer host, so the older one must keep both revisions recoverable.
        def revision(label):
            path = root / f"catalog/pack-{label}.pmpack"
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest().upper()
            (index.parent / (digest + ".pmpack")).write_bytes(data)
            return {
                "pack": json.loads(data)["package"]["manifest"],
                "source": str(root / "fixture.pmpack"),
                "digest": digest,
            }

        saved = json.loads(index.read_bytes())
        downgrade = {**revision("future"), "enabled": True, "previous": revision("counter")}
        inactive = {**revision("inactive"), "enabled": True, "previous": revision("prior")}
        deferred = [
            {
                **revision("new-api"),
                "enabled": True,
                "previous": revision("old-api"),
                "settings": {"installationNote": "keep on downgrade"},
            },
            {**revision("new-slot"), "enabled": False},
        ]
        index.write_text(json.dumps([*saved, downgrade, inactive, *deferred]), encoding="utf8")
        run(11)
        assert json.loads(index.read_bytes()) == [*saved, *deferred]
        assert not list(index.parent.glob("installed.json.backup-*"))
        hashes = {row["digest"] for row in [*deferred, deferred[0]["previous"]]}
        retained = list(index.parent.glob("*.pmpack"))
        assert {p.stem for p in retained} == hashes
        assert all(hashlib.sha256(p.read_bytes()).hexdigest().upper() == p.stem for p in retained)


if __name__ == "__main__":
    main()
