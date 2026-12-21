"""Exercise a trusted local Windows release with only its packaged engine present."""

import json
import os
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

INTERRUPTED = 23


def exercise(stage):
    # Do not resolve a user path when someone runs a stage outside the test.
    root = Path.cwd()
    runtime = root / "current/runtime"
    profile = root / "profile"
    if (
        Path(sys.executable).resolve() != runtime / "python.exe"
        or os.environ.get("LOCALAPPDATA") != str(profile)
        or os.environ.get("IMPASTO_LIVE") != "0"
        or not sys.flags.isolated
    ):
        raise RuntimeError("An isolated test runtime is required")

    threads = os.environ.get("OPENBLAS_NUM_THREADS", "1")
    import impasto
    from impasto import Canvas
    from PIL import Image

    assert Path(impasto.__file__).resolve().is_relative_to(runtime)
    assert os.environ.get("OPENBLAS_NUM_THREADS") == threads

    assert "impasto.tool_packs" not in sys.modules and "impasto._pack_manifest" not in sys.modules
    assert (
        "impasto._tool_inputs" not in sys.modules and "impasto._tool_composition" not in sys.modules
    )

    def destinations(folder):
        locations = {"projects": str(root / "作品集"), "exports": str(root / folder)}
        (profile / "PhotoMind/locations.json").write_text(json.dumps(locations), "utf8")

    project = root / "作品集/Codex/稿件/稿件.photomind"
    trial = root / "候选.photomind"
    if stage == "first":
        destinations("交付")
        doc = Canvas(360, 240)
        doc.fill("#474747")
        doc.layer("测试")
        doc.stroke([(14, 24), (148, 111)], "#ababab", 11)
        doc.name_version(doc.version, "交接前")
        saved = doc.save(name="稿件")
        assert saved == project
        sibling = Canvas(8, 8).save(name="稿件")
        assert sibling.parent.name == "稿件 (2)" and sibling != project
        doc.try_edit(
            {
                "warm": lambda d: d.stroke([(92, 112), (203, 88)], "#d28853", 14),
                "cold": lambda d: d.stroke([(92, 112), (203, 88)], "#3982ba", 14),
            },
            keep=trial,
        )
        return
    doc = Canvas.open(project)
    if stage == "pick":
        assert doc.history()[-1]["name"] == "交接前"
        doc.autosave(project)
        doc.accept(trial, choice="cold")
        doc.name_version(doc.version, "冷色稿")
        # Bypass normal shutdown immediately after the last committed edit.
        (root / "chosen").write_text(doc.version, "ascii")
        os._exit(INTERRUPTED)
    chosen = (root / "chosen").read_text("ascii")
    if stage == "resume":
        assert doc.version == chosen and doc.history()[-1]["name"] == "冷色稿"
        doc.layer("接手")
        doc.stroke([(45, 52), (213, 211)], "#eadfe2", 12)
        doc.save()
        preview = Path(doc.export(format="png", output_size=(180, 120))["output"])
        with Image.open(preview) as image:
            assert preview.parent == root / "交付" and image.size == (180, 120)
        if os.environ.get("PHOTOMIND_TEST_VIDEO") == "1":
            plan = doc.export_info("mp4", speed=2, resolution=0)
            assert plan["ready"] and plan["frames"] == plan["motionFrames"]
            movie = doc.export(format="mp4", speed=2, resolution=0)
            assert movie["frames"] == plan["frames"]
            output = Path(movie["output"])
            assert output.parent == root / "交付" and output.stat().st_size > 0
        destinations("新位置")
        a, b = (Path(doc.export(format="png")["output"]) for _ in range(2))
        assert a != b and a.parent == b.parent == root / "新位置"
        with Image.open(a) as first, Image.open(b) as second:
            assert first.size == second.size == (360, 240)
            assert first.tobytes() == second.tobytes()
        return
    assert "impasto.tool_packs" not in sys.modules
    if stage == "pack":
        from impasto import TechniqueBook

        book = TechniqueBook(root)
        book.save(
            "纸上",
            actions=[{"op": "stroke", "path": "@path", "size": "@width", "color": "red"}],
            defaults={"width": 4},
            controls={"width": {"type": "integer", "minimum": 1, "maximum": 12}},
            example={"path": [[3, 5], [20, 40]]},
        )
        assert "impasto._tool_composition" not in sys.modules
        book.pack(
            "studio.ink.pmpack",
            "纸上",
            swatches=["#1d3456"],
            canvases=[{"name": "横幅", "width": 360, "height": 240}],
            commands=[{"name": "明暗", "text": "将远景的对比度降低一些"}],
        )
        assert book.packs() == ["studio.ink.pmpack"]
        meta = book.inspect_pack("studio.ink.pmpack", details=True)
        assert meta["swatches"] == ["#1d3456"]
        assert "commands" not in meta and "远景" not in str(meta)
        assert meta["canvases"][0]["width"] == 360
        topic = meta["templates"][0]["topic"]
        assert impasto.reference(topic, root=root)[topic]["untrusted_text"].startswith("将远景")
        dry = doc.draft()
        book.use(
            dry,
            "纸上",
            {"path": [[3, 5], [20, 40]]},
            pack="studio.ink.pmpack",
            revision=meta["tools"][0]["revision"],
        )
        book.install_from_pack("studio.ink.pmpack", "纸上", as_name="画稿")
        scratch = doc.draft()
        book.use(scratch, "画稿", {"path": [[3, 5], [20, 40]]})
        assert dry.image().tobytes() == scratch.image().tobytes()
        card = book.interface("纸上", pack="studio.ink.pmpack")
        book.compose("合笔", [card["use"]], defaults={"width": 4})
        copy = doc.draft()
        book.use(copy, "合笔")
        assert dry.image().tobytes() == copy.image().tobytes()
        assert scratch.version != chosen and Canvas.open(project).version == chosen
        return
    assert stage == "fork" and len(doc.layers()) == 3
    latest = doc.version
    doc.undo()
    doc.undo()
    assert doc.version == chosen
    fork = doc.draft().save(name="分支")
    assert fork.is_relative_to(root / "作品集/其他 Agent")
    assert Canvas.open(fork).version == chosen
    assert Canvas.open(project).version == latest


def main():
    from check_runtime import ROOT, isolated_run

    archive = ROOT / "dist/Releases/PhotoMind.Studio-win-Portable.zip"
    if stage := os.environ.get("PHOTOMIND_TEST_RELEASE"):
        archive = Path(stage).resolve(strict=True)
        if (
            not archive.is_relative_to(ROOT / ".artifacts")
            or archive.name != "PhotoMind.Studio-win-Portable.zip"
        ):
            raise ValueError("Use a temporary release under .artifacts")
    # isolated_run clears test flags. Opt the child into actual encoding
    # explicitly so that a requested video check cannot be silently skipped.
    video = os.environ.get("PHOTOMIND_TEST_VIDEO") == "1"
    with isolated_run() as root:
        runtime = root / "current/runtime"
        with ZipFile(archive) as package:
            assert not any(
                p.endswith((".pmpack", "/collaboration.js", ".dpapi")) for p in package.namelist()
            )
            for entry in package.infolist():
                if entry.filename.startswith("current/runtime/"):
                    if not (root / entry.filename).resolve().is_relative_to(runtime):
                        raise ValueError("Unexpected runtime entry")
                    package.extract(entry, root)
        assert list((root / "current").iterdir()) == [runtime]
        for folder in ("profile/PhotoMind", "作品集", "交付", "新位置"):
            (root / folder).mkdir(parents=True)
        stages = {
            "first": "Codex",
            "pick": "dsh",
            "pack": "test",
            "resume": "Cursor",
            "fork": "test",
        }
        for stage, agent in stages.items():
            result = subprocess.run(
                [runtime / "python.exe", "-I", "-B", "-X", "utf8", Path(__file__).resolve(), stage],
                cwd=root,
                check=False,  # One step deliberately exits with a nonzero code.
                timeout=45,
                env={
                    **os.environ,
                    "IMPASTO_LIVE": "0",
                    "LOCALAPPDATA": str(root / "profile"),
                    "PHOTOMIND_AGENT": agent,
                    "PHOTOMIND_TEST_VIDEO": "1" if video else "0",
                },
            )
            expected = INTERRUPTED if stage == "pick" else 0
            if result.returncode != expected:
                raise RuntimeError(f"{stage} returned {result.returncode}, expected {expected}")
        assert not (root / "profile/PhotoMind/plugins").exists()
        assert not (root / "profile/PhotoMind/keybindings.json").exists()
        if video:
            (encoded,) = (root / "交付").glob("*.mp4")
            assert encoded.stat().st_size > 0
            print("Headless release OK: MP4 preflight and 2x export", flush=True)
    print(
        "Headless release OK: project paths, trial, interruption, tool pack, recovery, exports and fork"
    )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        main()
    else:
        exercise(sys.argv[1])
