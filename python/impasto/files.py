"""Shared file types and atomic publication without loading the painting engine."""

import os
import re
from pathlib import Path, PureWindowsPath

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


_DEVICE = re.compile(r"(?i)^(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[1-9¹²³]) *(?:\.|$)")


class WorkspacePaths:
    """Apply the same file boundary to paint requests and data-only tool discovery."""

    def __init__(self, root):
        self.root = None if root is None else Path(root).resolve(strict=True)
        if self.root is not None and not self.root.is_dir():
            raise NotADirectoryError(str(root))

    def path(self, value, extensions=NATIVE_FORMATS):
        path = Path(value)
        if self.root is not None:
            # Check raw components before resolving. Exclude drives, UNC, ADS and DOS devices.
            win = PureWindowsPath(value)
            if (
                win.anchor
                or path.anchor
                or ":" in str(value)
                or ".." in win.parts
                or any(p.endswith((" ", ".")) or _DEVICE.match(p) for p in win.parts)
            ):
                raise ValueError("use a relative file path under the workspace")
            path = (self.root / path).resolve()
            if not path.is_relative_to(self.root) or (path.exists() and path.stat().st_nlink > 1):
                raise ValueError("path leaves the workspace or has multiple hard links")
        if extensions is not None and path.suffix[1:].lower() not in extensions:
            raise ValueError(f"expected a file of type {', '.join(sorted(extensions))}")
        return path
