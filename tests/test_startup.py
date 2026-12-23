"""Exercise public imports and the actual module entry point in clean interpreters."""

import subprocess
import sys
from textwrap import dedent


def test_lightweight_cli_imports():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys;from impasto.cli import parser;parser().format_help();"
                "assert not {'numpy','PIL.Image','http.server','impasto.canvas'} & sys.modules.keys()"
            ),
        ],
        check=False,
        capture_output=True,
    )
    assert result.returncode == 0, result.stderr


def test_no_executor_import_if_no_layer_pair_fits():
    subprocess.run(
        [
            sys.executable,
            "-c",
            dedent("""
            import os
            import sys
            os.environ["IMPASTO_LIVE"] = "0"
            from impasto import Canvas

            canvas = Canvas(512, 512, tile_size=128, cache_mb=5)
            canvas.fill("black")
            canvas.layer("dots")
            canvas.strokes([[(128, 128)], [(384, 384)]] * 256, "white", 3)
            assert canvas._renderer._layer_capacity() == 1
            loaded = set(sys.modules)
            assert canvas.read()[128, 128, 0] == 255
            assert "concurrent.futures.thread" not in sys.modules.keys() - loaded
            """),
        ],
        check=True,
    )


def test_lazy_public_exports():
    import impasto

    assert set(impasto.__all__) == set(impasto._EXPORTS)
    for name in impasto.__all__:
        assert name in dir(impasto)
        assert getattr(impasto, name) is getattr(impasto, name)
    assert impasto.Canvas.__name__ == "Canvas"
    assert impasto.geometry.__name__ == "impasto.geometry"


def test_listing_tools_does_not_construct_generated_brushes():
    subprocess.run(
        [
            sys.executable,
            "-c",
            dedent("""
            from unittest.mock import patch
            import numpy as np
            with patch.object(np, "mgrid", None):
                from impasto import Brush, Canvas
                from impasto.bridge import compact_reference
                from impasto.brush import preset_names
                names = list(preset_names())
                ranked = compact_reference()["brushes"]
                assert sorted(ranked) == sorted(names)
                assert ranked[:3] == ["round", "soft", "flat"]
                from impasto.brush import preset_groups
                assert "fan" in preset_groups()["texture"]
                c = Canvas(24, 16)
                c.stroke([[6, 6], [19, 9]], "red", 4)
                assert c.sample(8, 6)[0] > 0
                assert c.brush_usage()[0]["preset"] == "round"

            fan = Brush.preset("fan")
            assert fan.tip and fan is Brush.preset("fan")
            from impasto import PRESETS
            assert isinstance(PRESETS, dict) and list(PRESETS) == names
            assert fan is PRESETS["fan"]
            assert all(isinstance(b, Brush) for b in PRESETS.values())
            PRESETS["custom"] = fan
            assert Brush.preset("custom") is fan
            """),
        ],
        check=True,
    )
