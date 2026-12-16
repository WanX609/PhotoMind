"""Interactive brush atlas, rendered with Impasto. Pillow is used only to set type."""

from math import pi, sin
from pathlib import Path

import numpy as np
from impasto import Brush, Canvas
from PIL import Image, ImageDraw, ImageFont


def font(size, serif=False):
    for name in ("georgia.ttf", "DejaVuSerif.ttf") if serif else ("segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def label(c, xy, text, size, color, serif=False):
    f = font(size, serif)
    x, y, r, b = f.getbbox(text)
    im = Image.new("RGBA", (r - x + 6, b - y + 6))
    ImageDraw.Draw(im).text((3 - x, 3 - y), text, font=f, fill=color)
    c.paste(im, xy)


def render():
    c = Canvas(1440, 1120)
    ink = "#242d34"
    muted = "#6b716f"
    with c.edit("Atlas paper"):
        c.fill("#f8f6ef")
        label(c, (58, 36), "Impasto", 58, ink, True)
        label(c, (62, 111), "01     /     BRUSH STUDIES", 18, muted)
        label(c, (1058, 58), "Pressure, texture & pigment", 24, ink, True)
        label(c, (1103, 104), "13 presets   +   1 custom tip", 18, muted)
        c.stroke([(62, 159), (1378, 159)], ink, 2)
        for row in range(1, 7):
            c.stroke([(63, 159 + row * 130), (1377, 159 + row * 130)], "#d6d4cc", 1)
    u, v = np.meshgrid(np.linspace(-1, 1, 100), np.linspace(-1, 1, 100))
    tip = np.abs(np.hypot(u, v) - 0.72 - 0.11 * np.sin(5 * np.arctan2(u, v))) < 0.083
    custom = Brush.from_tip(np.uint8(tip) * 255, spacing=1.3, jitter=0.29)
    rows = [
        [("Round", "round", 54), ("Soft", "soft", 73)],
        [("Ink", "ink", 36), ("Pencil", "pencil", 33)],
        [("Flat", "flat", 72), ("Filbert", "filbert", 74)],
        [("Dry brush", "dry", 77), ("Oil", "oil", 69)],
        [("Smudge", "smudge", 65), ("Blender", "blender", 70)],
        [("Airbrush", "airbrush", 70), ("Scatter", "scatter", 16)],
        [("Eraser", "eraser", 36), ("Custom tip", custom, 33)],
    ]
    palette = [
        "#204957",
        "#c6573c",
        "#272b35",
        "#715b65",
        "#2e5757",
        "#b66d32",
        "#a1382a",
        "#285578",
        "#313d4c",
        "#313d4c",
        "#476560",
        "#b1562c",
        "#f0ebdb",
        "#374953",
    ]
    for row, pair in enumerate(rows):
        for col, (name, brush, size) in enumerate(pair):
            x = 62 + 676 * col
            y = 223 + 130 * row
            i = row * 2 + col
            c.layer(name)
            with c.batch(name):
                label(c, (x, y - 11), name, 23, ink, True)
                if name in ("Smudge", "Blender", "Eraser", "Oil"):
                    shades = ["#203849", "#617e83", "#c9c1a7", "#d69465", "#c66043"]
                    for k, hex_color in enumerate(shades):
                        xx = x + 168 + 85 * k
                        c.stroke(
                            [(xx, y + 4), (xx + 94, y - 3)],
                            hex_color,
                            68,
                            brush="flat",
                            aspect=0.96,
                            angle=5,
                            seed=i,
                        )
                path = []
                for j in range(161):
                    t = j / 160
                    path.append(
                        (
                            x + 151 + 430 * t,
                            y + 15 * sin(2.6 * pi * t + 0.5),
                            0.13 + 0.87 * sin(t * pi) ** 0.68,
                        )
                    )
                c.stroke(path, palette[i], size, brush=brush, seed=i * 197 + 4)
    return c


if __name__ == "__main__":
    out = Path("gallery")
    out.mkdir(exist_ok=True)
    image = render()
    image.export(out / "brushes.png")
    print(image.render_stats())
