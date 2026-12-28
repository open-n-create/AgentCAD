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
    "gear": {
        "name": "gear",
        "units": "mm",
        "target": "print",
        "resolution_mm": 0.8,
        "parts": [
            {"name": "teeth", "op": "add", "shape": "gear", "teeth": 14,
             "radius": 22, "height": 8, "position": [0, 0, 4]},
            {"name": "hub", "op": "add", "shape": "cylinder",
             "radius": 9, "height": 12, "position": [0, 0, 6]},
            {"name": "shaft-hole", "op": "subtract", "shape": "cylinder",
             "radius": 3.1, "height": 20, "position": [0, 0, 6]},
        ],
    },
    "sign": {
        "name": "sign",
        "units": "mm",
        "target": "print",
        "parts": [
            {"name": "board", "op": "add", "shape": "rounded_box",
             "size": [92, 34, 4], "radius": 2, "position": [0, 0, 2],
             "color": "#243b53"},
            {"name": "words", "op": "add", "shape": "text",
             "text": "OPEN", "height": 20, "depth": 3,
             "position": [0, 0, 5.5], "color": "#f5c542"},
        ],
    },
    "vase": {
        "name": "vase",
        "units": "mm",
        "target": "print",
        "resolution_mm": 1.0,
        "parts": [
            {"name": "body", "op": "add", "shape": "revolve",
             "profile": [[0, 0], [17, 0], [21, 16], [13, 40],
                         [15, 52], [0, 52]],
             "hollow": 2.4},
        ],
    },
    "pipe": {
        "name": "pipe",
        "units": "mm",
        "target": "print",
        "resolution_mm": 1.0,
        "parts": [
            {"name": "elbow", "op": "add", "shape": "sweep",
             "path": [[-34, 0, 10], [-6, 0, 10], [16, 16, 10],
                      [16, 42, 10]],
             "radius": 10},
            {"name": "bore", "op": "subtract", "shape": "sweep",
             "path": [[-36, 0, 10], [-6, 0, 10], [16, 16, 10],
                      [16, 44, 10]],
             "radius": 7.6},
        ],
    },
    "bolt": {
        "name": "bolt",
        "units": "mm",
        "target": "print",
        "parts": [
            {"name": "head", "op": "add", "shape": "hex_prism",
             "radius": 9, "height": 7, "position": [0, 0, 3.5]},
            {"name": "thread", "op": "add", "shape": "thread",
             "radius": 5, "height": 30, "pitch": 2.2,
             "position": [0, 0, 22]},
        ],
    },
    "spring": {
        "name": "spring",
        "units": "mm",
        "target": "print",
        "parts": [
            {"name": "coil", "op": "add", "shape": "spring",
             "radius": 13, "wire_radius": 2.2, "height": 46,
             "turns": 7, "position": [0, 0, 23]},
        ],
    },
    "crate": {
        "name": "crate",
        "units": "mm",
        "target": "game",
        "formats": ["glb", "obj"],
        "parts": [
            {"name": "body", "op": "add", "shape": "chamfered_box",
             "size": [60, 60, 60], "chamfer": 4, "position": [0, 0, 30],
             "color": "#8a5a33", "material": "WOOD"},
            {"name": "band-front", "op": "add", "shape": "box",
             "size": [62, 4, 10], "position": [0, -30, 30],
             "color": "#5d3d22"},
            {"name": "band-back", "op": "add", "shape": "box",
             "size": [62, 4, 10], "position": [0, 30, 30],
             "color": "#5d3d22"},
            {"name": "label", "op": "add", "shape": "text",
             "text": "FRAGILE", "height": 10, "depth": 2,
             "rotation_deg": [90, 0, 0], "position": [0, -31, 46],
             "color": "#f2e3c6"},
        ],
    },
    "cart": {
        "name": "cart",
        "units": "mm",
        "target": "print",
        "parameters": {"wheel_x": 42, "wheel_y": 30},
        "components": {
            "wheel": {"parts": [
                {"name": "tyre", "op": "add", "shape": "torus",
                 "major_radius": 11, "minor_radius": 4,
                 "rotation_deg": [90, 0, 0], "position": [0, 0, 15],
                 "color": "#222222"},
                {"name": "hub", "op": "add", "shape": "cylinder",
                 "radius": 5, "height": 7, "rotation_deg": [90, 0, 0],
                 "position": [0, 0, 15], "color": "#c0c6cc"},
            ]},
        },
        "assembly": [
            {"name": "wheel-front", "component": "wheel",
             "position": ["=wheel_x", "=wheel_y", 0],
             "repeat": {"count": 2, "spacing": [0, "=-2 * wheel_y", 0]}},
            {"name": "wheel-back", "component": "wheel",
             "position": ["=-wheel_x", "=wheel_y", 0],
             "repeat": {"count": 2, "spacing": [0, "=-2 * wheel_y", 0]}},
        ],
        "parts": [
            {"name": "deck", "op": "add", "shape": "rounded_box",
             "size": [110, 72, 8], "radius": 3, "position": [0, 0, 34],
             "color": "#2e7d6b"},
            {"name": "handle", "op": "add", "shape": "sweep",
             "path": [[-52, 0, 38], [-66, 0, 62], [-52, 0, 86]],
             "radius": 4, "color": "#c0c6cc"},
        ],
    },
}


def list_templates() -> list[str]:
    return sorted(TEMPLATES)


def get_template(name: str) -> dict:
    """A deep copy, so callers can edit it without changing the original."""
    return copy.deepcopy(TEMPLATES[name])
