"""Impasto: a programmable, headless painting studio."""

from . import geometry
from .bridge import reference
from .brush import PRESETS, Brush, Conversion, import_myb
from .canvas import Canvas, Snapshot, View
from .document import ConflictError
from .exporting import ExportError
from .guide import guide_topics, painting_guide
from .kit import Kit
from .techniques import TechniqueBook
from .viewer import Viewer

__version__ = "0.9.0"
__all__ = [
    "PRESETS",
    "Brush",
    "Canvas",
    "ConflictError",
    "Conversion",
    "ExportError",
    "Kit",
    "Snapshot",
    "TechniqueBook",
    "View",
    "Viewer",
    "geometry",
    "guide_topics",
    "import_myb",
    "painting_guide",
    "reference",
]
