"""AgentCAD: a model building tool designed for AI agents.

A structured JSON spec goes in. A validated mesh, print and game
files, a preview, and plain error codes come out. That way an agent
can fix its own mistakes in one loop instead of burning attempts on
blind code. Ask for capabilities() to see everything it can do.
"""
from .capabilities import capabilities
from .cli import build_report, write_outputs
from .export import read_stl, write_glb, write_ply
from .geometry import build_mesh, expand_parts
from .spec import prepare_spec, validate_photo_reference, validate_spec
from .templates import get_template, list_templates

__version__ = "0.3.0"
__all__ = ["build_report", "build_mesh", "capabilities",
           "expand_parts", "prepare_spec", "read_stl", "validate_spec",
           "validate_photo_reference", "get_template", "list_templates",
           "write_glb", "write_outputs", "write_ply", "__version__"]
