"""Exercise the real CLI, document stream, and a visible SwiftUI window on a Mac."""

import json
import os
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path


def check(engine, sample):
    def command(*args):
        return json.loads(subprocess.check_output([*engine, *args], timeout=60))

    env = os.environ.copy()
    env["IMPASTO_LIVE"] = "0"
    with tempfile.TemporaryDirectory() as folder:
        sample = Path(sample).resolve()
        path = Path(folder) / "手稿 01.photomind"
        with subprocess.Popen(
            [*engine, "--studio-stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env
        ) as child:

            def request(cmd, allow_error=False, **params):
                child.stdin.write(json.dumps(dict(cmd=cmd, **params)).encode() + b"\n")
                child.stdin.flush()
                data = json.loads(child.stdout.readline())
                assert allow_error == bool(data.get("error")), data.get("error")
                return data

            assert request("open", path=str(sample))["document"]["layers"]
            new = request("new", width=160, height=120, path=str(path))
            doc = request("layer", base=new["document"]["revision"], name="落笔")["document"]
            line = request(
                "stroke",
                base=doc["revision"],
                layer=doc["active"],
                color="#427db3",
                size=14,
                brush="oil",
                points=[[10, 8], [95, 90]],
            )
            assert line["image"] != new["image"]
            assert line["document"]["layers"][-1]["count"] == 1
            undone = request("undo", base=line["document"]["revision"])
            assert undone["image"] == new["image"]
            assert request("redo", base=undone["document"]["revision"])["image"] == line["image"]
            request(
                "visibility",
                base=doc["revision"],
                layer=doc["active"],
                visible=False,
                allow_error=True,
            )
            for ext in ("png", "psd", "ora", "jpg"):
                result = path.with_suffix("." + ext)
                request("export", path=str(result))
                assert result.stat().st_size > 30
            request("export", path=str(result), allow_error=True)
            request("export", path=str(result), replace=True)
            assert command("info", str(path))["revision"] == line["document"]["revision"]
            # A concurrent Agent saves before the desktop commits another gesture.
            from impasto import Canvas
            from PIL import ImageChops

            for ext in ("psd", "ora"):
                external = path.with_suffix("." + ext)
                dest = path.with_name(f"import-{ext}.photomind")
                before = external.read_bytes()
                result = request("import", source=str(external), path=str(dest))
                # RGB16 linear quantization can round a channel by one display
                # level. Check actual pixels in every channel, not PNG bytes.
                difference = ImageChops.difference(
                    Canvas.open(path).image(), Canvas.open(dest).image()
                )
                assert max(hi for _, hi in difference.getextrema()) <= (1 if ext == "psd" else 0)
                assert difference.getchannel("A").getbbox() is None
                assert result["image"]
                assert len(result["document"]["layers"]) == 2
                assert external.read_bytes() == before
                request("import", source=str(external), path=str(dest), allow_error=True)
            base = request("open", path=str(path))["document"]["revision"]
            assert request("review", path=str(external), base=base)["warnings"]
            from PIL import Image

            reference = path.with_name("reference.png")
            Image.new("RGB", (160, 120), "#568cad").save(reference)
            match = request("review", path=str(reference), base=base, reference=True)
            grade = match["review"]
            assert grade["candidate"]["mean_de76"] < grade["before"]["mean_de76"]
            corrected = request("receive", ticket=match["ticket"], base=base)
            assert corrected["image"] == match["image"] != line["image"]
            assert request("undo", base=corrected["document"]["revision"])["image"] == line["image"]
            edited = Canvas.open(path)
            edited.layer("Painter")
            edited.stroke([(15, 99), (122, 101)], "#ca3c26", 12)
            artist = path.with_name("returned.psd")
            edited.export(artist)
            proposal = request("review", path=str(artist), base=base)
            assert proposal["review"]["added"] == ["Painter"]
            request("discardReview")
            request("receive", ticket=proposal["ticket"], base=base, allow_error=True)
            assert command("info", str(path))["revision"] == base
            proposal = request("review", path=str(artist), base=base)
            accepted = request("receive", ticket=proposal["ticket"], base=base)
            assert accepted["image"] == proposal["image"] != line["image"]
            assert request("undo", base=accepted["document"]["revision"])["image"] == line["image"]

            other = Canvas.open(path)
            other.adjustment("Light", "brightness", 1.08)
            other.save(path)
            lost = request(
                "layer", base=line["document"]["revision"], name="Human", allow_error=True
            )
            assert lost["unsaved"]
            request("open", path=str(sample), allow_error=True)
            copy = path.with_name("Human copy.photomind")
            assert not request("copy", path=str(copy))["unsaved"]
            assert command("info", str(copy))["layers"][-1]["name"] == "Human"
            saved = request("open", path=str(path))
            assert saved["document"]["layers"][-1]["adjustment"] == "brightness"
            child.stdin.close()
            assert child.wait(timeout=10) == 0
        assert command("info", str(path))["revision"] == other.version
        assert command("info", str(sample))["layers"]
        print(
            "Native document, PSD/ORA import, color match, review and adoption, undo/redo, stale edit, four exports and CLI passed"
        )


if __name__ == "__main__":
    app = Path(sys.argv[1]).resolve() / "Contents"
    example = Path("gallery/koi.impasto").resolve()
    check([app / "Resources/bin/photomind"], example)
    subprocess.run(
        [
            sys.executable,
            "-I",
            "docs/examples/check_cli.py",
            "--tools",
            app / "Resources/bin/photomind",
        ],
        check=True,
        timeout=180,
    )
    for lang in ("en", "zh-Hans", "ja", "ko"):
        table = app / "Resources" / f"{lang}.lproj" / "Localizable.strings"
        label = plistlib.loads(table.read_bytes())["Open Project…"]
        output = subprocess.check_output(
            [app / "MacOS/PhotoMind", "-AppleLanguages", f'("{lang}")', "--smoke-test", example],
            timeout=65,
            encoding="utf-8",
        )
        assert f"PhotoMind window OK {label}" in output, (lang, label, output)
        print(lang, output.strip())
