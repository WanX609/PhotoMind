"""Evaluate only anonymous image attachments. The key lives outside the judge's working tree."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import subprocess
from pathlib import Path

from artist import dump, generate

DIMENSIONS = ["composition", "color", "detail", "stroke", "expression"]
LABELS = "ABC"
PROMPT = """你是独立视觉评审。本次只能参考本条消息附图，不调用任何工具，不搜索，不猜作者、软件或价格。
图 1 是参考照片，图 2、3、4 依次是作品 A、B、C。目标是把照片画成一幅可独立欣赏的油画。
逐一评价，五项等权，每项 0 到 10 分的整数。0 为没有呈现，3 为明显偏离，5 为基本成立，
7 为有说服力但有可见缺点，9 为高度完成，10 为罕见的完成度。相当的表现给相同分，无须强行排序。
composition 看地平线、谷仓、树和山脊的空间比例与视线组织。color 看冷暖、明度和晨光的还原。
detail 看近处木板、围栏、草丛和远山雪线的可信度与取舍。stroke 看笔触的方向、层次、
边缘和材质变化，不能以细碎噪点冒充质感。expression 看整体的气氛、视觉焦点和绘画表现力。
允许有意的笔触概括。每幅的 evidence 和 caveat 各用一句短中文描述具体位置的一项长处和一项弱点，
没有代号、引号、分数、排名或泛泛评价。不参考其他会话。"""
SCORE = {"type": "integer", "minimum": 0, "maximum": 10}
ITEM = {
    "type": "object",
    "properties": {
        **dict.fromkeys(DIMENSIONS, SCORE),
        "evidence": {"type": "string"},
        "caveat": {"type": "string"},
    },
    "additionalProperties": False,
    "required": [*DIMENSIONS, "evidence", "caveat"],
}
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": list(LABELS),
    "properties": dict.fromkeys(LABELS, ITEM),
}


def evaluate(lab, number, codex):
    # Each project occupies all three positions once. Derive permutation from raw image hashes.
    group = sorted((lab / "trials").glob("0?-*"))[3 * (number - 1) : 3 * number]
    if len(group) != 3 or {p.name[-2:] for p in group} != {"pm", "ar", "kl"}:
        raise ValueError("Expected all three participants")
    images = {p.name: max(p.glob("stage[1-4].png")) for p in group}
    fingerprint = hashlib.sha256(b"".join(p.read_bytes() for p in images.values())).hexdigest()
    labels = list(images)
    random.Random(fingerprint).shuffle(labels)
    root = lab / "judging" / f"round-{number}"
    root.mkdir(parents=True, exist_ok=True)
    for n in range(3):
        case = root / f"panel-{n + 1}"
        order = labels[n:] + labels[:n]
        key = dict(zip(LABELS, order))
        if case.exists():
            if json.loads((case / "key.json").read_text()) != key:
                raise ValueError("Inputs changed")
            if any(case.glob("call-*/answer.json")):
                continue
        else:
            case.mkdir()
            dump(case / "key.json", key)
        gallery = case / "images"
        gallery.mkdir(exist_ok=True)
        subprocess.run(["git", "init", "-q"], cwd=gallery, check=True)
        prompt_files = []
        for alias, src in [
            ("original", lab / "references/teton.jpg"),
            *((k, images[v]) for k, v in key.items()),
        ]:
            dst = gallery / (alias + src.suffix)
            shutil.copyfile(src, dst)
            prompt_files.append(dst)
        attempt = 1 + len(list(case.glob("call-*")))
        if attempt > 3:
            raise RuntimeError("Inspect judge failures")
        packet = case / f"call-{attempt}"
        result = generate(codex, gallery, packet, PROMPT, prompt_files, SCHEMA, 360)
        for v in result.values():
            if any(not 0 <= v[k] <= 10 for k in DIMENSIONS):
                raise ValueError("Score outside scale")
        print(number, n + 1, "saved", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("lab", type=Path)
    parser.add_argument("round", type=int, choices=range(1, 4))
    parser.add_argument("codex", type=Path)
    args = parser.parse_args()
    evaluate(args.lab.resolve(), args.round, args.codex)
