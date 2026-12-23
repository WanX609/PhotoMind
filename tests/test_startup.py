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


def test_discovery_index_and_capabilities_do_not_load_the_renderer(tmp_path):
    from impasto import TechniqueBook

    TechniqueBook(tmp_path).save(
        "mist",
        [{"op": "stroke", "path": "@path", "size": 4, "color": "navy"}],
        description="test brush",
    )
    subprocess.run(
        [
            sys.executable,
            "-c",
            dedent("""
            import os
            import sys
            os.environ["IMPASTO_LIVE"] = "0"
            os.chdir(sys.argv[1])
            os.environ["IMPASTO_CONFIG_DIR"] = os.path.join(os.getcwd(), "preferences")
            os.environ["PHOTOMIND_AGENT_LIBRARY"] = ""
            from impasto import TechniqueBook, reference
            from impasto.cli import invoke

            light = ["index", "actions", "brush_groups", "canvas", "path", "capabilities:mist", "packs"]
            result = invoke("reference", {"topics": light})
            assert "stroke" in result["index"]["actions"]
            assert "round" in result["brush_groups"]["paint"]
            assert result["canvas"]["presets"]["hd"] == (1920, 1080)
            assert {"name":"mist", "inspect":"tool:mist"} in result["capabilities:mist"]["found"]
            assert reference(*light) == result
            assert not {
                "numpy","PIL.Image","impasto._native","impasto.canvas",
                "impasto.bridge","impasto.storage","impasto.render"
            } & sys.modules.keys()

            from impasto import Canvas, PRESETS
            from impasto.bridge import reference as legacy
            assert reference is legacy
            assert "signature" in reference("stroke")["stroke"]
            PRESETS["custom"] = PRESETS["fan"]
            assert "custom" in reference("index")["index"]["brushes"]
            recipe = reference("techniques:mist")["techniques:mist"]["found"][0]
            doc = Canvas(24, 16)
            TechniqueBook().use(doc, "mist", {"path":[[2, 6], [16, 6]]},revision=recipe["revision"])
            assert doc.sample(8, 6)[3] > 0
            """),
            str(tmp_path),
        ],
        check=True,
    )


def test_project_queries_can_precede_editing_without_loading_the_editor(tmp_path):
    from impasto import Canvas

    project = tmp_path / "query.photomind"
    canvas = Canvas(48, 32, ppi=156)
    with canvas.edit():
        line = canvas.stroke([(1, 4), (10, 4)], "navy", 3)
        canvas.tag("line", [line])
    canvas.name_version(canvas.version, "Base")
    canvas.fill("orange")
    canvas.undo()
    canvas.save(project)
    subprocess.run(
        [
            sys.executable,
            "-c",
            dedent("""
            import os
            import sys
            os.environ["IMPASTO_LIVE"] = "0"
            from impasto import ConflictError
            from impasto.cli import invoke

            path, revision, line = sys.argv[1:]
            args = {"project": path}
            info = invoke("info", {**args, "brief": True})
            assert info["ppi"] == 156 and info["size"] == (48, 32)
            assert info["layers"][0]["id"] == info["active"]
            assert info["revision"] == revision
            assert invoke("tags", args)["tags"] == {"line": (line,)}
            history = invoke("history", args)["history"]
            assert history[-2]["current"] and history[-2]["name"] == "Base"
            assert not {
                "numpy", "PIL.Image", "impasto.canvas", "impasto.drawing",
                "impasto.document", "impasto.render"
            } & sys.modules.keys()

            from impasto import Canvas
            from impasto.document import ConflictError as legacy
            assert legacy is ConflictError
            doc = Canvas.open(path)
            doc.redo()
            assert doc.version == history[-1]["id"]
            doc.undo()
            assert doc.version == revision
            doc.stroke([(1, 8), (10, 8)], "navy", 3)
            doc.save(path)
            assert invoke("info", args)["revision"] == doc.version != revision
            """),
            str(project),
            canvas.version,
            line,
        ],
        check=True,
    )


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
