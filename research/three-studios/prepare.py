"""Prepare a single independent participant directory. The reference stays outside it."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def prepare(lab, label, engine):
    work = lab / "trials" / label
    work.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    python = lab / ("pm-env" if engine == "pm" else "driver-env") / "Scripts/python.exe"
    assert python.is_file()
    config = {"engine": engine}
    if engine == "kl":
        config["exe"] = str(lab / "klad/target/release/klad.exe")
        sources = [
            lab / "klad/docs/skill/SKILL.md",
            lab / "klad/docs/skill/drawing/SKILL.md",
            lab / "klad/docs/cli.md",
        ]
    elif engine == "ar":
        console = next((lab / "arc-verified").glob("*/resources/workspace/workbench/console"))
        config.update(exe=str(console / "arachne.exe"), console=str(console))
        sources = []
    else:
        sources = [
            REPO / "docs" / name
            for name in ("QUICK_PAINT.md", "QUICK_EDIT.md", "SDK.md", "PAINT_TOOLS.md", "KIT.md")
        ]
    text = (
        (HERE / "prompt.txt").read_text(encoding="utf-8")
        + "\n"
        + (HERE / f"{engine}.txt").read_text(encoding="utf-8")
    )
    (work / "brief.txt").write_text(text, encoding="utf-8")
    notes = [s.read_text(encoding="utf-8") for s in sources]
    if engine == "ar":
        for sub in ("create", "layers", "add-layer", "stroke", "export"):
            notes.append(
                subprocess.check_output([config["exe"], "image", sub, "--help"], encoding="utf-8")
            )
        native = lab / "arachne/workbench/console/native-paint/cli/delivery_cli.rs"
        notes.append(
            native.read_text(encoding="utf-8")
            .split("pub enum Image", 1)[1]
            .split("pub fn image(", 1)[0]
        )
        notes.append((lab / "arachne/manual/en/teaching.md").read_text(encoding="utf-8"))
    (work / "REFERENCE.md").write_text("\n\n".join(notes), encoding="utf-8")
    (work / "runtime.json").write_text(json.dumps(config), encoding="utf-8")
    for name in ("run.py", "studio.py", "gpu.py"):
        shutil.copyfile(HERE / name, work / name)
    (work / "paint.cmd").write_text(
        f'@echo off\n"{python}" -I -X utf8 "%~dp0run.py" %1\n', encoding="utf-8"
    )
    return work


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lab", type=Path)
    parser.add_argument("label")
    parser.add_argument("engine", choices=["pm", "kl", "ar"])
    args = parser.parse_args()
    print(prepare(args.lab.resolve(), args.label, args.engine))
