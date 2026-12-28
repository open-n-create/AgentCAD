"""AgentCAD: a model building tool designed for AI agents.

A structured JSON spec goes in. A validated mesh, STL, OBJ and 3MF
files, a preview, and plain error codes come out. That way an agent can
fix its own mistakes in one loop instead of burning attempts on blind
code.
"""
from .cli import build_report
from .export import read_stl
from .geometry import build_mesh, expand_parts
from .spec import validate_photo_reference, validate_spec
from .templates import get_template, list_templates

__version__ = "0.2.0"
__all__ = ["build_report", "build_mesh", "expand_parts", "read_stl",
           "validate_spec", "validate_photo_reference",
           "get_template", "list_templates", "__version__"]
