"""Shared file types and atomic publication without loading the painting engine."""

import os
from pathlib import Path

NATIVE_FORMATS = ("photomind", "impasto")
PROJECT_SUFFIX = "." + NATIVE_FORMATS[0]


def project_stamp(modified_ns, size):
    """Match Windows file times (100 ns since Unix epoch) without JS rounding."""
    return f"{modified_ns // 100}-{size}"


def is_project(path):
    return path.suffix[1:].lower() in NATIVE_FORMATS


FORMATS = {
    "png": "PNG",
    "jpg": "JPEG",
    "jpeg": "JPEG",
    "webp": "WEBP",
    "tiff": "TIFF",
    "tif": "TIFF",
    "psd": "PSD",
    "ora": "ORA",
}
RENDER_FORMATS = (*FORMATS, "mp4")
EXPORT_FORMATS = (*RENDER_FORMATS, "photomind")


def publish(path, write, overwrite):
    """Publish a finished file. Exclusive creation must also win a concurrent race."""
    import tempfile

    if type(overwrite) is not bool:
        raise TypeError("overwrite must be bool")
    if not overwrite and path.exists():
        raise FileExistsError(f"{path} already exists")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as output:
            temporary = Path(output.name)
            write(output)
            output.flush()
            os.fsync(output.fileno())
        if overwrite:
            os.replace(temporary, path)
        elif os.name == "nt":
            os.rename(temporary, path)
        else:
            os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
