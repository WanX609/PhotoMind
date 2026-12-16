"""Impasto: a programmable, headless painting studio."""

from . import geometry
from .brush import PRESETS, Brush, Conversion, import_myb
from .canvas import Canvas, Snapshot, View
from .document import ConflictError
from .viewer import Viewer

__version__ = "0.4.0"
__all__ = [
    "PRESETS",
    "Brush",
    "Canvas",
    "ConflictError",
    "Conversion",
    "Snapshot",
    "View",
    "Viewer",
    "geometry",
    "import_myb",
]
