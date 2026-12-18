"""Publish a trusted Python paint tool for the desktop, SDK, CLI and MCP."""

import argparse
from pathlib import Path

from impasto import Kit, TechniqueBook

kit = Kit()


@kit.tool
def gilded(c, path, color="#246777", size=24, *, highlight="#ffd27a"):
    """沿笔触加一道金边。拖动画出曲线，主色和金边可以分别调整。"""
    mark = c.stroke(path, color, size, brush="ink")
    c.follow_stroke(mark, highlight, 3, offset=-5, brush="ink")


def publish(root):
    return kit.publish("gilded", TechniqueBook(root), as_name="鎏金勾线")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workspace", type=Path, help="Folder containing the .impasto project")
    print(publish(parser.parse_args().workspace))
