"""Separate Latin-square control workload: same 1,000 segments, each software's plain tip."""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from prepare import prepare

# Integer coordinates, identical endpoints, colours and nominal diameter. Never import a renderer.
COMMON = """
from random import Random
rng=Random(52994)
marks=[]
for i in range(1000):
    x,y=rng.randrange(45,W-45),rng.randrange(45,H-45)
    marks.append((x,y,x+rng.randrange(8,36),y+rng.randrange(-18,19),
                  rng.choice(["#576e83","#af926a","#537853","#dbb280"]),rng.choice([4,8,12])))
"""
CODE = {
    "pm": """
with c.edit("1000 segments"):
    for x,y,X,Y,color,d in marks:
        c.stroke([(x,y),(X,Y)],color,d,brush="round")
""",
    "kl": """
apply([{"op":"stroke","layer":"l1","brush":"ink","size":d,"taper":[0,0],"color":color,
        "path":f"M{x} {y} L{X} {Y}","pressure":[1,1]} for x,y,X,Y,color,d in marks])
""",
    "ar": """
paint(layers[0]["id"],[{"points":[[x/W,y/H],[X/W,Y/H]],"radius":d/2,"hardness":1,"color":color,
                         "opacity":1} for x,y,X,Y,color,d in marks])
""",
}
SEQUENCE = ("kl", "ar", "pm")


def run(lab, cycles):
    for i in range(cycles):
        j = i % 3
        for engine in SEQUENCE[j:] + SEQUENCE[:j]:
            label = f"control-{i + 1:02d}-{engine}"
            folder = lab / "trials" / label
            if (folder / "stage1.json").exists():
                continue
            if not folder.exists():
                prepare(lab, label, engine)
            (folder / "s1.py").write_text(COMMON + CODE[engine], encoding="utf-8")
            python = lab / ("pm-env" if engine == "pm" else "driver-env") / "Scripts/python.exe"
            subprocess.run(
                [python, "-I", "-X", "utf8", "run.py", "1"],
                cwd=folder,
                check=True,
                stdout=subprocess.PIPE,
            )
            info = json.loads((folder / "stage1.json").read_bytes())
            print(label, round(info["duration"], 3), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("lab", type=Path)
    p.add_argument("--cycles", type=int, default=6)
    a = p.parse_args()
    run(a.lab.resolve(), a.cycles)
