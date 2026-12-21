"""Prepare PhotoMind exports for the OpenFilm spot. Originals stay read-only."""

import sys
from pathlib import Path
from shutil import copyfile

from PIL import Image
from psd_tools import PSDImage

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"
ASSETS.mkdir(exist_ok=True)
root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Documents/PhotoMind/Codex"
for source, name in [("春日湖畔", "lake"), ("苔痕之间", "moss"), ("潮声渐远", "sea")]:
    for ext in ("mp4", "png"):
        copyfile(next((root / source).rglob(f"{source}.{ext}")), ASSETS / f"{name}.{ext}")

Image.open(HERE.parents[1] / "desktop/PhotoMind.ico").save(ASSETS / "mark.png")
doc = PSDImage.open(root / "春日湖畔/春日湖畔.psd")
assert len(doc) == 20 and doc.size == (2400, 1600)
# Retain the reflection with the boat and the final glints above the foreground.
for name, start, end in [("shore", 1, 7), ("boat", 7, 12), ("garden", 12, 17), ("light", 17, 20)]:
    plane = Image.new("RGBA", doc.size)
    for layer in list(doc)[start:end]:
        plane.alpha_composite(layer.topil().convert("RGBA"), layer.offset)
    plane.save(ASSETS / f"{name}.png")
