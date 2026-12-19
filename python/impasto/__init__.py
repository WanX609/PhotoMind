"""Impasto: a programmable, headless painting studio."""

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import geometry
    from .bridge import reference
    from .brush import PRESETS, Brush, Conversion, import_myb
    from .canvas import Canvas, Snapshot, View
    from .document import ConflictError
    from .exporting import ExportError
    from .guide import guide_topics, painting_guide
    from .kit import Kit
    from .live import DrawingStopped
    from .techniques import TechniqueBook
    from .viewer import Viewer

__version__ = "0.9.0"
_EXPORTS = {
    "Brush": "brush",
    "Canvas": "canvas",
    "ConflictError": "document",
    "Conversion": "brush",
    "DrawingStopped": "live",
    "ExportError": "exporting",
    "Kit": "kit",
    "PRESETS": "brush",
    "Snapshot": "canvas",
    "TechniqueBook": "techniques",
    "View": "canvas",
    "Viewer": "viewer",
    "guide_topics": "guide",
    "import_myb": "brush",
    "painting_guide": "guide",
    "reference": "bridge",
    "geometry": "geometry",
}
__all__ = [
    "PRESETS",
    "Brush",
    "Canvas",
    "ConflictError",
    "Conversion",
    "DrawingStopped",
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


def __getattr__(name):
    """Keep CLI help, guide and individual SDK imports independent of the viewer."""
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(f".{_EXPORTS[name]}", __name__)
    value = module if name == "geometry" else getattr(module, name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()).union(__all__))
