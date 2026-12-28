"""Starter specs an agent can copy and edit.

Starting from a blank page is where agents waste attempts. Each template
is a small, working model with sensible sizes. Change the numbers, keep
the structure, and the checks will tell you if a change broke something.
"""
from __future__ import annotations

import copy

TEMPLATES: dict[str, dict] = {
    "bracket": {
        "name": "bracket",
        "units": "mm",
        "target": "print",
        "expected_dimensions_mm": [60, 40, 4],
        "parts": [
            {"name": "plate", "op": "add", "shape": "rounded_box",
             "size": [60, 40, 4], "radius": 2, "position": [0, 0, 2]},
            {"name": "screw-hole", "op": "subtract", "shape": "cylinder",
             "radius": 2.5, "height": 10, "position": [-20, 0, 2],
             "repeat": {"count": 2, "spacing": [40, 0, 0]}},
        ],
    },
    "enclosure": {
        "name": "enclosure",
        "units": "mm",
        "target": "print",
        "expected_dimensions_mm": [80, 50, 30],
        "parts": [
            {"name": "shell", "op": "add", "shape": "rounded_box",
             "size": [80, 50, 30], "radius": 3, "position": [0, 0, 15]},
            {"name": "cavity", "op": "subtract", "shape": "box",
             "size": [74, 44, 27], "position": [0, 0, 16.5]},
            {"name": "screw-post-front", "op": "add", "shape": "tube",
             "outer_radius": 4, "inner_radius": 1.6, "height": 24,
             "position": [-34, -19, 12],
             "repeat": {"count": 2, "spacing": [68, 0, 0]}},
            {"name": "screw-post-back", "op": "add", "shape": "tube",
             "outer_radius": 4, "inner_radius": 1.6, "height": 24,
             "position": [-34, 19, 12],
             "repeat": {"count": 2, "spacing": [68, 0, 0]}},
        ],
    },
    "knob": {
        "name": "knob",
        "units": "mm",
        "target": "print",
        "expected_dimensions_mm": [36, 36, 22],
        "parts": [
            {"name": "grip", "op": "add", "shape": "cylinder",
             "radius": 18, "height": 16, "position": [0, 0, 8]},
            {"name": "top", "op": "add", "shape": "cone",
             "radius_bottom": 18, "radius_top": 12, "height": 6,
             "position": [0, 0, 19]},
            {"name": "shaft-hole", "op": "subtract", "shape": "cylinder",
             "radius": 3.1, "height": 14, "position": [0, 0, 7]},
        ],
    },
    "spacer": {
        "name": "spacer",
        "units": "mm",
        "target": "print",
        "expected_dimensions_mm": [20, 20, 10],
        "parts": [
            {"name": "ring", "op": "add", "shape": "tube",
             "outer_radius": 10, "inner_radius": 4.2, "height": 10,
             "position": [0, 0, 5]},
        ],
    },
}


def list_templates() -> list[str]:
    return sorted(TEMPLATES)


def get_template(name: str) -> dict:
    """A deep copy, so callers can edit it without changing the original."""
    return copy.deepcopy(TEMPLATES[name])
