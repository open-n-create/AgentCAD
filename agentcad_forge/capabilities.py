"""A machine-readable description of everything AgentCAD can do.

An agent should not have to guess the format or read the README first.
It can ask for capabilities, get every shape with its fields and a
working example part, then write a spec that validates first time.
"""
from __future__ import annotations

from .analysis import MATERIALS
from .geometry import SHAPES
from .spec import FORMATS, SHAPE_FIELDS, UNITS_TO_MM
from .templates import list_templates

SHAPE_EXAMPLES = {
    "box": {"name": "base", "shape": "box", "size": [40, 30, 6],
            "position": [0, 0, 3]},
    "rounded_box": {"name": "shell", "shape": "rounded_box",
                    "size": [60, 40, 20], "radius": 4,
                    "position": [0, 0, 10]},
    "cylinder": {"name": "post", "shape": "cylinder", "radius": 5,
                 "height": 20, "position": [0, 0, 10]},
    "cone": {"name": "tip", "shape": "cone", "radius_bottom": 10,
             "radius_top": 2, "height": 16, "position": [0, 0, 8]},
    "sphere": {"name": "ball", "shape": "sphere", "radius": 10,
               "position": [0, 0, 10]},
    "capsule": {"name": "handle", "shape": "capsule", "radius": 6,
                "height": 24, "position": [0, 0, 18]},
    "torus": {"name": "ring", "shape": "torus", "major_radius": 16,
              "minor_radius": 4, "position": [0, 0, 4]},
    "wedge": {"name": "ramp", "shape": "wedge", "size": [40, 30, 18],
              "position": [0, 0, 9]},
    "tube": {"name": "spacer", "shape": "tube", "outer_radius": 10,
             "inner_radius": 4.2, "height": 10, "position": [0, 0, 5]},
    "hex_prism": {"name": "nut", "shape": "hex_prism", "radius": 8,
                  "height": 6, "position": [0, 0, 3]},
    "pyramid": {"name": "roof", "shape": "pyramid", "size": [30, 30, 16],
                "position": [0, 0, 8]},
    "ellipsoid": {"name": "egg", "shape": "ellipsoid",
                  "radii": [12, 9, 16], "position": [0, 0, 16]},
    "polygon_prism": {"name": "plate", "shape": "polygon_prism",
                      "points": [[-20, -12], [20, -12], [14, 14],
                                 [-14, 14]],
                      "height": 5, "position": [0, 0, 2.5]},
    "extrusion": {"name": "taper", "shape": "extrusion",
                  "points": [[-16, -16], [16, -16], [16, 16], [-16, 16]],
                  "height": 24, "scale_top": 0.55,
                  "position": [0, 0, 12]},
    "revolve": {"name": "vase", "shape": "revolve",
                "profile": [[0, 0], [16, 0], [20, 18], [11, 42],
                            [13, 52], [0, 52]]},
    "loft": {"name": "duct", "shape": "loft",
             "sections": [{"z": 0, "radius": 18}, {"z": 24, "radius": 11},
                          {"z": 40, "radius": 14}]},
    "sweep": {"name": "pipe", "shape": "sweep",
              "path": [[-30, 0, 8], [0, 0, 8], [24, 18, 8]],
              "radius": 8},
    "helix": {"name": "coil", "shape": "helix", "radius": 14,
              "wire_radius": 2.5, "height": 44, "turns": 6,
              "position": [0, 0, 22]},
    "spring": {"name": "spring", "shape": "spring", "radius": 12,
               "wire_radius": 2, "height": 40, "turns": 7,
               "position": [0, 0, 20]},
    "thread": {"name": "bolt-thread", "shape": "thread", "radius": 6,
               "height": 30, "pitch": 2.5, "position": [0, 0, 15]},
    "gear": {"name": "gear", "shape": "gear", "teeth": 14, "radius": 22,
             "height": 8, "position": [0, 0, 4]},
    "text": {"name": "label", "shape": "text", "text": "OPEN",
             "height": 18, "depth": 4, "position": [0, 0, 2]},
    "convex_hull": {"name": "blob", "shape": "convex_hull",
                    "points": [[-18, -12, 0], [18, -12, 0], [0, 18, 0],
                               [-10, 0, 26], [12, 4, 26]]},
    "chamfered_box": {"name": "block", "shape": "chamfered_box",
                      "size": [44, 32, 20], "chamfer": 5,
                      "position": [0, 0, 10]},
    "mesh": {"name": "imported", "shape": "mesh", "file": "part.stl",
             "position": [0, 0, 0]},
}

SHAPE_NOTES = {
    "capsule": "height is the straight middle section; total height "
               "is height + 2*radius",
    "revolve": "profile is [radius, z] pairs bottom to top; add "
               "\"closed\": true for a hollow ring profile",
    "loft": "sections share one kind: radius, size, or points",
    "sweep": "flat end caps; \"closed\": true joins the path into a loop",
    "helix": "height is the total height including the wire",
    "spring": "same as helix",
    "thread": "radius is the outer radius; pitch is ridge spacing; "
              "depth defaults to 0.6*pitch",
    "gear": "radius is the pitch radius; cut a centre hole with a "
            "subtract cylinder",
    "text": "block letters, A-Z 0-9 and basic punctuation; height is "
            "letter height, depth is extrusion depth",
    "mesh": "imports an STL, OBJ, or ASCII PLY file; path is relative "
            "to the spec file",
    "polygon_prism": "points outline the shape in XY, extruded in Z",
    "extrusion": "polygon prism with optional scale_top taper",
}


def capabilities() -> dict:
    return {
        "name": "AgentCAD",
        "summary": "Describe a 3D model as JSON parts. AgentCAD checks "
                   "it, builds it, and exports print or game files. "
                   "Problems come back as plain codes with fixes.",
        "coordinates": "millimetres after unit conversion, Z up, part "
                       "position is the part centre, rotation_deg is "
                       "Euler XYZ degrees",
        "units": sorted(UNITS_TO_MM),
        "targets": {
            "print": "Z-up export, printability checks, material "
                     "estimate",
            "game": "Y-up export in metres for GLB, no print checks",
        },
        "ops": {
            "add": "join this part to the model",
            "subtract": "cut this part out of the model so far",
            "intersect": "keep only the overlap with the model so far",
        },
        "shapes": {
            shape: {
                "required_fields": list(SHAPE_FIELDS[shape]),
                "example": SHAPE_EXAMPLES[shape],
                **({"note": SHAPE_NOTES[shape]}
                   if shape in SHAPE_NOTES else {}),
            }
            for shape in SHAPES
        },
        "part_fields": {
            "name": "unique name, used in error messages",
            "op": "add (default), subtract, or intersect",
            "position": "[x, y, z] centre in mm",
            "rotation_deg": "[x, y, z] Euler degrees",
            "scale": "number or [x, y, z]; negative mirrors",
            "segments": "roundness of curved parts, 8 to 256",
            "color": "'#rrggbb' or [r, g, b]; used in OBJ, PLY, GLB",
            "material": "material name for the part, e.g. PETG",
            "repeat": "{\"count\": n, \"spacing\": [x,y,z]} for a row, "
                      "or {\"count\": n, \"step_deg\": 30, "
                      "\"axis\": \"z\", \"center\": [0,0,0]} for a "
                      "polar array",
            "mirror": "'x', 'y', or 'z' adds a mirrored twin",
            "rounding": "grow and round every edge by this radius (mm)",
            "smooth": "blend into the model so far with a fillet-like "
                      "neck of about this radius (mm)",
            "hollow": "turn the part into a shell of this wall "
                      "thickness (mm)",
            "offset": "grow (positive) or shrink (negative) by mm",
        },
        "spec_fields": {
            "name": "model name, used for output files",
            "units": "mm (default), cm, m, inch",
            "target": "print (default) or game",
            "parameters": "{\"width\": 60} plus \"=width / 2\" string "
                          "values anywhere a number goes",
            "parts": "the part list, applied in order",
            "components": "named reusable part lists for assemblies",
            "assembly": "instances of components with position, "
                        "rotation_deg, scale, color, repeat",
            "printer": "{\"bed_mm\": [220,220,250], \"nozzle_mm\": 0.4, "
                       "\"min_wall_mm\": 1.2}",
            "material": "{\"name\": \"PETG\", \"price_per_kg\": 30}; "
                        "density is filled in for known materials",
            "expected_dimensions_mm": "outer size the model must match",
            "dimension_tolerance_mm": "how close is close enough",
            "resolution_mm": "CSG surface detail; smaller is finer "
                             "and slower",
            "formats": list(FORMATS),
            "checks": "[{\"type\": \"clearance\", \"a\": part, "
                      "\"b\": part, \"min_mm\": 0.4}]",
            "reference": "photo measurements from a vision agent; "
                         "checked against the finished size",
            "split_components": "true writes one STL per assembly "
                                "instance as well as the whole model",
        },
        "materials": MATERIALS,
        "formats": {
            "stl": "binary STL, printing",
            "3mf": "3MF with units stated, printing",
            "obj": "OBJ plus MTL colours, games and printing",
            "glb": "binary glTF with normals, vertex colours, UVs, "
                   "metres, Y-up; games",
            "ply": "ASCII PLY with face colours",
        },
        "templates": list_templates(),
        "commands": [
            "python3 -m agentcad_forge capabilities",
            "python3 -m agentcad_forge templates [name]",
            "python3 -m agentcad_forge validate spec.json",
            "python3 -m agentcad_forge build spec.json -o out/ [--formats stl,glb] "
            "[--force]",
            "python3 -m agentcad_forge inspect model.stl (also .obj and .ply)",
            "python3 -m agentcad_forge photo-check reference.json",
            "python3 -m agentcad_forge mcp (stdio tool server for agents)",
            "python3 -m agentcad_forge serve [--port 8765] (local HTTP JSON API)",
        ],
        "exit_codes": {"0": "ok, warnings allowed",
                       "2": "validation errors, read the issues",
                       "1": "usage or file error"},
        "limits": [
            "No computer vision. A vision agent supplies photo "
            "measurements; AgentCAD checks them.",
            "Subtract, intersect, and modifiers use a sampled surface. "
            "Fine detail under resolution_mm can be lost.",
            "Wall and overhang checks are heuristics, not a slicer.",
            "Text is a block font, not a real typeface.",
            "Imported mesh CSG is exact but slow on large meshes.",
            "No STEP export yet; meshes only.",
        ],
    }
