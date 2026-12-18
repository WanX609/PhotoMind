"""Exercise public imports and the actual module entry point in clean interpreters."""

import subprocess
import sys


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


def test_lazy_public_exports():
    import impasto

    assert set(impasto.__all__) == set(impasto._EXPORTS)
    for name in impasto.__all__:
        assert name in dir(impasto)
        assert getattr(impasto, name) is getattr(impasto, name)
    assert impasto.Canvas.__name__ == "Canvas"
    assert impasto.geometry.__name__ == "impasto.geometry"
