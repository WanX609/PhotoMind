"""Exercise real display preferences across restarts, independently of the artist profile."""

import argparse
import json
from pathlib import Path

from check_runtime import ROOT, isolated_run, window

LANGUAGES = (
    ("zh-CN", "主会话"),
    ("en", "Main session"),
    ("ja", "メインセッション"),
    ("ko", "기본 세션"),
)


def run(previous=None):
    with isolated_run(plugins=True) as root:
        catalog = ROOT / "plugins" / "photomind.languages.pmpack"
        raw = catalog.read_bytes()
        feed = root / "catalog" / catalog.name
        if previous:
            feed.write_bytes(previous.read_bytes())
        package = None
        for stage, expected in enumerate((0, 1, 2, 3, 3, 1, 1, 2, 1, 0, 0, 1), 1):
            if previous and stage == 3:
                feed.write_bytes(raw)
                upgrade = window(LANGUAGE=13, UI_CULTURE="zh-CN")
                assert upgrade["locale"] == "ja" and upgrade["updated"]
                print(json.dumps(upgrade, ensure_ascii=False), flush=True)
            if stage == 7:
                package = next(
                    p for p in (root / "plugins").glob("*.pmpack") if p.read_bytes() == raw
                )
                package.write_bytes(raw.replace(b'"ko"', b'"zz"', 1))
            if stage == 8:
                package.write_bytes(raw)
            system = "ko-KR" if stage >= 4 else "zh-CN"
            if stage == 11:
                (root / "language.json").write_bytes(b'{"locale":')
                system = "zh-Hans-CN"
            if stage == 12:
                (root / "language.json").write_bytes(b'{"locale":"../../etc"}')
                system = "fr-CA"
            result = window(LANGUAGE=stage, UI_CULTURE=system)
            assert (result["locale"], result["heading"]) == LANGUAGES[expected], result
            if stage <= 4:
                path = Path(result.pop("file"))
                assert (
                    path.is_relative_to(root)
                    and path.is_file()
                    and path.parent.parent.name == "Codex"
                )
                assert (path.parent / "导出" / path.with_suffix(".png").name).is_file(), path
            if stage == 1:
                assert result["languages"] == ["system", "zh-CN", "en"]
            if stage in (2, 3, 4, 5):
                assert result["languages"] == ["system", "zh-CN", "en", "ja", "ko"]
            print(json.dumps(result, ensure_ascii=False), flush=True)

        # Start with the user's bundled pack, then install each language independently.
        split = (ROOT / "plugins/photomind.languages.ja.pmpack").read_bytes()
        for stage, expected in enumerate((0, 2, 2, 3), 14):
            if stage == 16:
                package = next(
                    p for p in (root / "plugins").glob("*.pmpack") if p.read_bytes() == split
                )
                package.write_bytes(split.replace(b'"ja"', b'"zz"', 1))
            if stage == 17:
                package.write_bytes(split)
            result = window(LANGUAGE=stage, UI_CULTURE="zh-CN")
            assert (result["locale"], result["heading"]) == LANGUAGES[expected], result
            choices = result["languages"]
            assert len(choices) == len(set(choices)) and "ko" in choices
            print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, help="older signed pack to upgrade and roll back")
    run(parser.parse_args().previous)
