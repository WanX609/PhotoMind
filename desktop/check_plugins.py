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
        "replaces": [{**item, "replaces": "photomind.languages"}],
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
          'writer' in live || typeof self!=='undefined' || typeof fetch!=='undefined' ||
          typeof std!=='undefined' || typeof os!=='undefined' || typeof chrome!=='undefined') throw Error()
      return {text:'新版计数 <b>'}
    }""",
    )
    status("error", "1.0.2", "function render(){throw Error('failed view')}")
    status("timeout", "1.0.3", "function render(){while(true){}}")
    status(
        "large-reply",
        "1.0.4",
        "function render(){return {text:'small',padding:'x'.repeat(2048)}}",
    )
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
    hybrid = json.loads(tool)["package"]
    hybrid["manifest"].update(
        view="editor.panel",
        permissions=["document.read"],
        commands=[{"name": "Draft", "text": "private template"}],
        canvases=[{"name": "Thumbnail", "width": 240, "height": 160}],
    )
    hybrid["worker"] = "function render(){return {rows:[]}}"
    write("hybrid", {"package": hybrid})
    invalid = json.loads(json.dumps(hybrid))
    invalid["manifest"]["id"] = "atelier.invalid"
    invalid["techniques"]["试金石"]["actions"][0]["op"] = "typo_fill"
    write("bad-recipe", {"package": invalid})
    for revision in range(2, 7):
        hybrid["manifest"]["version"] = f"1.{revision - 1}.0"
        write(f"hybrid{revision}", {"package": hybrid})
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
        staged = root / "plugins/update-photomind.collaboration.pmpack"
        pending = window(LIVE=1, PLUGINS=16)
        assert (
            pending["version"] == before["version"]
            and staged.read_bytes() == candidate.read_bytes()
        )
        staged.write_bytes(b"interrupted transfer")
        rejected = window(LIVE=1, PLUGINS=17)
        assert (
            rejected["version"] == before["version"]
            and staged.read_bytes() == candidate.read_bytes()
        )
        preferences = root / "plugins/updates.json"
        recorded = json.loads(preferences.read_bytes())
        recorded["photomind.collaboration"]["available"] = "9999.0.0"
        preferences.write_text(json.dumps(recorded), "utf8")
        mismatch = window(LIVE=1, PLUGINS=17)
        assert mismatch["version"] == before["version"]
        assert staged.read_bytes() == candidate.read_bytes()
        # Windows permits reading the old policy but denies replacement.
        # No version change until the matching policy can be published.
        policy = preferences.read_bytes()
        with preferences.open("rb"):
            locked = window(LIVE=1, PLUGINS=22)
        assert locked["version"] == before["version"]
        assert preferences.read_bytes() == policy and staged.read_bytes() == candidate.read_bytes()
        # Make the policy unreadable during startup only. The test host restores
        # the intact fixture before the user selects manual in the same window.
        preferences.rename(root / "saved-updates.json")
        preferences.write_bytes(b"{")
        recovered = window(LIVE=1, PLUGINS=25)
        assert recovered["version"] == before["version"]
        assert not json.loads(preferences.read_bytes()) and not staged.exists()
        preferences.write_bytes(policy)
        staged.write_bytes(candidate.read_bytes())
        applied = window(LIVE=1, PLUGINS=18)
        assert not staged.exists() and applied["version"] == after["version"]
        assert applied["restored"] == before["version"]
        assert not json.loads((root / "plugins/updates.json").read_bytes())
        # Reinstalling the very same signed package after losing the index
        # must not re-authorize an earlier automatic update. Keep unrelated
        # preferences opaque until their own installations can be verified.
        pack.write_bytes(previous.read_bytes())
        staged.write_bytes(candidate.read_bytes())
        neighbor = {"example.future": {"mode": "notify", "future": 3}}
        preferences.write_text(json.dumps({**json.loads(policy), **neighbor}), "utf8")
        (root / "plugins/installed.json").unlink()
        reinstalled = window(LIVE=1, PLUGINS=4)
        assert reinstalled["version"] == before["version"]
        assert not staged.exists() and json.loads(preferences.read_bytes()) == neighbor
        assert unchanged == fingerprint()
        print(
            "Signed manual and automatic upgrade, damaged stage, restart, rollback, unchanged host:",
            before["version"],
            after["version"],
            flush=True,
        )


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


def check_public_library(root):
    folder = root / "AgentLibrary"
    (entry,) = folder.glob("*.jsonl")
    data = entry.read_bytes()
    assert b"private template" not in data and b"worker" not in data and b"permissions" not in data
    program = """
from impasto import reference
import sys
row,=reference("capabilities:试金石")["capabilities:试金石"]["found"]
topic=row["inspect"]
assert topic=="pack:shared:atelier.stroke"
item=reference(topic)[topic]
assert item["create"]["width"]==240 and item["swatches"][0]=="#246777"
assert item["use"]["pack"]=="shared:atelier.stroke" and item["use"]["revision"]
assert "templates" not in item and "desktop" not in sys.modules
from impasto.bridge import Workspace
ws=Workspace(".")
ws.create("published.photomind",240,160,actions=[item["use"]])
assert len(ws.open("published.photomind").find().ids)==2
"""
    external = root / "independent"
    external.mkdir()
    subprocess.run(
        [APP / "runtime/python.exe", "-I", "-B", "-X", "utf8", "-c", program],
        cwd=external,
        env={**os.environ, "PHOTOMIND_AGENT_LIBRARY": str(folder), "IMPASTO_LIVE": "0"},
        check=True,
        timeout=30,
    )


def runtime_rollback():
    with isolated_run(plugins=True) as root:
        fixtures(root)
        window(LIVE=1, PLUGINS=29)
        (choice,) = (root / "plugins").glob("*.worker")
        with choice.open("rb"):
            window(LIVE=1, PLUGINS=30)
        assert choice.exists()
        window(LIVE=1, PLUGINS=31)
        assert not choice.exists()
        window(LIVE=1, PLUGINS=32)
        print("Locked browser preference, rollback and restart passed", flush=True)


def subscription_test():
    """The mock HTTPS transport serves the last publisher's payload to every URL."""
    import msvcrt

    with isolated_run(plugins=True) as root:
        folder = root / "plugins"
        folder.mkdir()
        rows, policies = [], {}
        for n in range(13):
            identity = f"example.schedule-{n}"
            manifest = {
                "api": 2,
                "id": identity,
                "version": "1.0.0",
                "name": "Schedule",
                "description": "Update fixture",
                "swatches": ["#FFFFFF"],
            }
            body = json.dumps({"package": {"manifest": manifest}}).encode()
            digest = hashlib.sha256(body).hexdigest().upper()
            (folder / f"{digest}.pmpack").write_bytes(body)
            source = f"https://example.invalid/{identity}.pmpack"
            rows.append({"pack": manifest, "digest": digest, "source": source, "enabled": n < 2})
            policies[identity] = {"digest": digest, "source": source, "mode": "notify"}
        (folder / "installed.json").write_text(json.dumps(rows), "utf8")
        (folder / "updates.json").write_text(json.dumps(policies), "utf8")
        newest = dict(manifest, version="1.1.0")
        (root / "fixture.pmpack").write_text(json.dumps({"package": {"manifest": newest}}), "utf8")
        # Busy packages and publications are inconclusive. Neither revokes a
        # valid share or stops the other plugins' subscription checks.
        library = root / "AgentLibrary"
        library.mkdir(exist_ok=True)
        entries = []
        for row in rows[:2]:
            pack = row["pack"]
            identity = pack["id"]
            entry = library / f"shared-{identity}.jsonl"
            summary = {
                "api": 1,
                "id": identity,
                "name": pack["name"],
                "version": "1.0.0",
                "tools": [],
                "colors": 1,
                "canvases": 0,
            }
            shared_id = "shared.p" + hashlib.sha256(identity.encode()).hexdigest()[:24]
            exported = dict(pack, id=shared_id, description=identity)
            entry.write_bytes(
                json.dumps(summary, separators=(",", ":")).encode()
                + b"\n"
                + json.dumps({"package": {"manifest": exported}}).encode()
            )
            entries.append(entry)
        original = [entry.read_bytes() for entry in entries]
        with (
            (folder / (rows[0]["digest"] + ".pmpack")).open("r+b") as package,
            entries[1].open("r+b") as share,
        ):
            for handle in (package, share):
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            result = window(PLUGINS=19)
        assert [entry.read_bytes() for entry in entries] == original
        print("subscription batches", result, flush=True)
        recorded = json.loads((folder / "updates.json").read_bytes())
        assert sum(sub["failed"] for sub in recorded.values()) == 12
        last = newest["id"]
        assert recorded[last]["available"] == "1.1.0"
        assert not list(folder.glob("update-*.pmpack"))
        assert len(list(folder.glob("*.pmpack"))) == 13
        # A broken entry must disable the schedule, including earlier rows.
        recorded[last]["pending"] = "invalid"
        (folder / "updates.json").write_text(json.dumps(recorded), "utf8")
        result = window(PLUGINS=20)
        print("invalid schedule", result, flush=True)
        assert json.loads((folder / "updates.json").read_bytes()) == recorded
        # With no readable dictionary, an unrelated enable/disable operation
        # cannot re-check or repair the damaged schedule. Keep its warning.
        broken = b'{"example.schedule-0":'
        (folder / "updates.json").write_bytes(broken)
        print("truncated schedule", window(PLUGINS=20), flush=True)
        assert (folder / "updates.json").read_bytes() == broken


def profile(rounds: int, idle: int, count: int = 32, cycles: int = 0):
    """Compare the same empty profile with disabled, idle and visible extensions."""
    for number in range(rounds):
        scenarios = ("empty", "disabled", "enabled")
        for kind in scenarios if number % 2 == 0 else reversed(scenarios):
            with isolated_run() as root:
                folder = root / "plugins"
                if kind != "empty":
                    folder.mkdir()
                    rows = []
                    for n in range(count):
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
                result = window(PLUGINS=12, PLUGIN_IDLE=idle, PLUGIN_CYCLES=cycles)
                assert result["editor"]["workers"] == (6 if kind == "enabled" else 0)
                if cycles:
                    assert len(result["switches"]) == cycles
                    assert not result["settled"]["pluginGrants"]
                    # Grants are revoked synchronously. Process teardown drains
                    # in the background, so only check after a real idle sample.
                    if idle >= 3:
                        assert result["settled"]["pluginProcesses"] == 0
                print(
                    json.dumps(dict(case=kind, run=number + 1, count=count, **result)), flush=True
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--count", type=int, default=32, help="synthetic profile size (6 to 500)")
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
    parser.add_argument(
        "--cycles",
        type=int,
        help="with --profile, revisit the same canvas and return home up to 120 times",
    )
    parser.add_argument("--previous", type=Path, help="verify an earlier signed view without hints")
    parser.add_argument("--package", type=Path, help="also exercise an independently staged feed")
    parser.add_argument(
        "--candidate", type=Path, help="test one trusted .pmpack in a disposable desktop profile"
    )
    args = parser.parse_args()
    if args.cycles is not None and (not args.profile or not 0 <= args.cycles <= 120):
        parser.error("use --cycles 0..120 with --profile")
    if args.profile:
        if args.previous or args.package or args.candidate:
            parser.error("use --profile separately")
        if not 6 <= args.count <= 500:
            parser.error("--count must be 6 to 500")
        profile(args.profile, args.idle, args.count, args.cycles or 0)
        return
    if args.candidate:
        if args.previous or args.package:
            parser.error("use --candidate separately from catalog tests")
        check_candidate(args.candidate)
        return
    check_installed(package=args.package, previous=args.previous)


def check_installed(*, package=None, previous=None):
    candidate = package or ROOT / "plugins/photomind.collaboration.pmpack"
    if previous:
        upgrade_test(previous, candidate)
    runtime_rollback()
    subscription_test()
    assert not (APP / "www/collaboration.js").exists()
    assert not list(APP.rglob("*.pmpack"))
    with isolated_run(plugins=True) as root:
        if package:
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
        run(13)
        check_public_library(root)
        # An interrupted switch under an unreadable index must neither restore
        # nor discard the sole copy. The next successful startup restores it.
        original_index = index.read_bytes()
        installed = next(
            row for row in json.loads(original_index) if row["pack"]["id"] == "atelier.stroke"
        )
        canonical = json.dumps(installed, ensure_ascii=False, separators=(",", ":")).encode()
        assert canonical in original_index
        pin = hashlib.sha256(canonical).hexdigest().upper()
        shared = root / "AgentLibrary/shared-atelier.stroke.jsonl"
        # A pin that could not be withdrawn during a host downgrade must
        # remain manageable while the share is busy. Never orphan a live pin.
        future = json.loads(original_index)
        next(r for r in future if r["pack"]["id"] == "atelier.stroke")["pack"]["minHost"] = (
            "9999.0.0"
        )
        index.write_text(json.dumps(future), encoding="utf8")
        with shared.open("rb"):
            run(23)
        assert json.loads(index.read_bytes()) == future and shared.is_file()
        index.write_bytes(original_index)
        suspended = shared.rename(shared.with_name(f"withdrawn-atelier.stroke_{pin}.jsonl"))
        index.write_bytes(b"[")
        run(21)
        assert suspended.is_file() and not shared.exists()
        index.write_bytes(original_index)
        run(14)
        assert not list((root / "AgentLibrary").glob("*"))
        assert len(list(index.parent.glob("*.pmpack"))) == 4
        import msvcrt

        (history,) = index.parent.glob("*.prior.json")
        before = index.read_bytes(), history.read_bytes()
        with history.open("r+b") as handle:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            run(24)
        assert (index.read_bytes(), history.read_bytes()) == before
        assert len(list(index.parent.glob("*.pmpack"))) == 4
        run(15)
        assert not list(index.parent.glob("*.pmpack"))
        assert not list(index.parent.glob("*.prior.json"))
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
