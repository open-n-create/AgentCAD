"""AgentCAD: a model-building tool designed for AI agents.

Structured JSON spec in -> validated mesh + STL/OBJ + preview + plain
error codes out, so an agent can fix its own mistakes in one loop instead
of burning attempts on blind code.
"""
from .cli import build_report
from .geometry import build_mesh
from .spec import validate_photo_reference, validate_spec

__version__ = "0.1.0"
__all__ = ["build_report", "build_mesh", "validate_spec",
           "validate_photo_reference", "__version__"]
