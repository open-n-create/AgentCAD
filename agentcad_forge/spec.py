"""Spec validation with plain, agent-fixable error codes.

Every issue is {code, severity, path, message, fix}. An agent loop is:
build -> read report.json -> fix the named part -> rebuild. No guessing.
"""
from __future__ import annotations

import ast
import copy
import math
import os

from .geometry import SHAPES, compose_rotation_deg, parse_color, \
    rotation_matrix, apply_rot

OPS = ("add", "subtract", "intersect")
VIEWS = ("front", "back", "left", "right", "side", "top", "bottom", "iso")

# Required numeric fields per shape (besides position/rotation_deg).
SHAPE_FIELDS: dict[str, tuple[str, ...]] = {
    "box": ("size",),
    "rounded_box": ("size", "radius"),
    "cylinder": ("radius", "height"),
    "cone": ("height",),
    "sphere": ("radius",),
    "capsule": ("radius", "height"),
    "torus": ("major_radius", "minor_radius"),
    "wedge": ("size",),
    "tube": ("outer_radius", "inner_radius", "height"),
    "hex_prism": ("radius", "height"),
    "pyramid": ("size",),
    "ellipsoid": ("radii",),
    "polygon_prism": ("points", "height"),
    "extrusion": ("points", "height"),
    "revolve": ("profile",),
    "loft": ("sections",),
    "sweep": ("path", "radius"),
    "helix": ("radius", "wire_radius", "height", "turns"),
    "spring": ("radius", "wire_radius", "height", "turns"),
    "thread": ("radius", "height"),
    "gear": ("teeth", "radius", "height"),
    "text": ("text",),
    "convex_hull": ("points",),
    "chamfered_box": ("size",),
    "mesh": ("file",),
}

UNITS_TO_MM = {"mm": 1.0, "cm": 10.0, "m": 1000.0,
               "inch": 25.4, "in": 25.4}
FORMATS = ("stl", "obj", "3mf", "glb", "ply")


def issue(code: str, severity: str, path: str, message: str, fix: str) -> dict:
    return {"code": code, "severity": severity, "path": path,
            "message": message, "fix": fix}


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(float(v))


def _is_vec3(v: object) -> bool:
    return isinstance(v, (list, tuple)) and len(v) == 3 \
        and all(_is_number(x) for x in v)


def _is_point_list(value: object, dims: int, minimum: int) -> bool:
    return isinstance(value, list) and len(value) >= minimum and all(
        isinstance(p, (list, tuple)) and len(p) == dims
        and all(_is_number(v) for v in p) for p in value)


def _validate_shape_fields(part: dict, shape: str, path: str) -> list[dict]:
    issues: list[dict] = []

    def bad(code: str, field_name: str, message: str, fix: str) -> None:
        issues.append(issue(code, "error", f"{path}.{field_name}",
                            message, fix))

    if shape in ("polygon_prism", "extrusion"):
        if not _is_point_list(part.get("points"), 2, 3):
            bad("POINTS_INVALID", "points",
                "points must be at least 3 [x, y] pairs outlining the shape",
                "list the outline corners in order, e.g. "
                "[[0,0],[20,0],[20,10],[0,10]]")
        if "scale_top" in part and (not _is_number(part["scale_top"])
                                    or float(part["scale_top"]) <= 0):
            bad("DIMENSION_INVALID", "scale_top",
                "scale_top must be a number above 0",
                "0.5 makes the top half the size of the bottom")
    elif shape == "convex_hull":
        if not _is_point_list(part.get("points"), 3, 4):
            bad("POINTS_INVALID", "points",
                "points must be at least 4 [x, y, z] points",
                "the hull wraps the outermost points; inner points are "
                "ignored")
        elif len(part["points"]) > 64:
            bad("POINTS_INVALID", "points",
                "convex_hull takes at most 64 points",
                "keep the outermost points only")
    elif shape == "revolve":
        profile = part.get("profile")
        if not _is_point_list(profile, 2, 2) or any(
                float(p[0]) < 0 for p in profile if isinstance(p, list)):
            bad("PROFILE_INVALID", "profile",
                "profile must be [radius, z] pairs with radius >= 0",
                "bottom to top, e.g. [[0,0],[14,0],[10,20],[0,24]] "
                "for a vase")
    elif shape == "loft":
        sections = part.get("sections")
        ok = isinstance(sections, list) and len(sections) >= 2 and all(
            isinstance(s, dict) and _is_number(s.get("z"))
            and (_is_number(s.get("radius"))
                 or (isinstance(s.get("size"), list)
                     and len(s["size"]) == 2)
                 or _is_point_list(s.get("points"), 2, 3))
            for s in sections)
        if not ok:
            bad("SECTIONS_INVALID", "sections",
                "sections must be 2 or more {z, radius} or {z, size} "
                "or {z, points} entries, bottom to top",
                "e.g. [{\"z\": 0, \"radius\": 14}, {\"z\": 20, "
                "\"radius\": 8}]")
        elif any(float(sections[i]["z"]) >= float(sections[i + 1]["z"])
                 for i in range(len(sections) - 1)):
            bad("SECTIONS_INVALID", "sections",
                "section z values must increase bottom to top",
                "sort sections by z")
        elif len({("radius" in s, "size" in s, "points" in s)
                  for s in sections}) > 1:
            bad("SECTIONS_INVALID", "sections",
                "all sections must use the same kind (radius, size, "
                "or points)",
                "pick one kind for the whole loft")
        elif all("points" in s for s in sections) and len(
                {len(s["points"]) for s in sections}) > 1:
            bad("SECTIONS_INVALID", "sections",
                "point sections must all have the same point count",
                "match corners up between sections")
    elif shape == "sweep":
        if not _is_point_list(part.get("path"), 3, 2):
            bad("PATH_INVALID", "path",
                "path must be at least 2 [x, y, z] points",
                "the tube centreline, e.g. [[0,0,5],[30,0,5],[40,15,5]]")
    elif shape == "gear":
        teeth = part.get("teeth")
        if not isinstance(teeth, int) or isinstance(teeth, bool) \
                or not 4 <= teeth <= 200:
            bad("TEETH_INVALID", "teeth",
                "teeth must be an integer from 4 to 200",
                "12 is a good starting gear")
        if "tooth_depth" in part and (
                not _is_number(part["tooth_depth"])
                or float(part["tooth_depth"]) <= 0
                or (_is_number(part.get("radius"))
                    and float(part["tooth_depth"])
                    >= 2 * float(part["radius"]))):
            bad("DIMENSION_INVALID", "tooth_depth",
                "tooth_depth must be above 0 and under twice the radius",
                "leave it out for a sensible default")
    elif shape == "thread":
        for f in ("pitch", "depth"):
            if f in part and (not _is_number(part[f])
                              or float(part[f]) <= 0):
                bad("DIMENSION_INVALID", f, f"{f} must be a number above 0",
                    "pitch is the distance between thread ridges in mm")
        if _is_number(part.get("pitch")) and _is_number(part.get("height")) \
                and float(part["pitch"]) > float(part["height"]):
            bad("DIMENSION_INVALID", "pitch",
                "pitch is larger than the thread height, so no ridge fits",
                "use a smaller pitch, like 2 for an M12-ish thread")
    elif shape == "text":
        text = part.get("text")
        if not isinstance(text, str) or not text.strip():
            bad("TEXT_INVALID", "text", "text must be a non-empty string",
                "letters, numbers and basic punctuation, e.g. \"OPEN\"")
        elif len(text) > 40:
            bad("TEXT_INVALID", "text", "text is limited to 40 characters",
                "split long text over two text parts")
        for f in ("height", "depth"):
            if f in part and (not _is_number(part[f])
                              or float(part[f]) <= 0):
                bad("DIMENSION_INVALID", f, f"{f} must be a number above 0",
                    "height is the letter height in mm")
    elif shape == "mesh":
        file_name = part.get("file")
        if not isinstance(file_name, str) or not file_name:
            bad("MESH_FILE_INVALID", "file",
                "mesh parts need a file path",
                "an STL, OBJ, or ASCII PLY file to import")
        else:
            base = part.get("_base_dir")
            full = os.path.join(str(base), file_name) \
                if base and not os.path.isabs(file_name) else file_name
            if not os.path.exists(full):
                bad("MESH_FILE_MISSING", "file",
                    f"mesh file {file_name!r} does not exist",
                    "check the path; it is relative to the spec file")
    elif shape == "chamfered_box":
        if "chamfer" in part and (not _is_number(part["chamfer"])
                                  or float(part["chamfer"]) <= 0):
            bad("DIMENSION_INVALID", "chamfer",
                "chamfer must be a number above 0",
                "how much of each edge to cut off, in mm")
    # Modifiers and presentation fields, valid on every shape.
    for f in ("rounding", "smooth"):
        if f in part and (not _is_number(part[f]) or float(part[f]) < 0):
            bad("MODIFIER_INVALID", f, f"{f} must be a number >= 0",
                "millimetres; 0 turns it off")
    if "hollow" in part and (not _is_number(part["hollow"])
                             or float(part["hollow"]) < 0):
        bad("MODIFIER_INVALID", "hollow",
            "hollow must be a wall thickness >= 0",
            "2 makes a 2mm shell; 0 keeps the part solid")
    if "offset" in part and not _is_number(part["offset"]):
        bad("MODIFIER_INVALID", "offset", "offset must be a number",
            "positive grows the part, negative shrinks it")
    if "color" in part and parse_color(part["color"]) is None:
        bad("COLOR_INVALID", "color",
            "color must be '#rrggbb' or [r, g, b]",
            "e.g. \"#e33f2e\" for a red part")
    if "scale" in part:
        scale = part["scale"]
        ok = (_is_number(scale) and float(scale) != 0) or (
            _is_vec3(scale) and all(float(v) != 0 for v in scale))
        if not ok:
            bad("SCALE_INVALID", "scale",
                "scale must be a non-zero number or [x, y, z]",
                "2 doubles the part; [1, 1, 0.5] squashes it flat")
    if "mirror" in part and part["mirror"] not in ("x", "y", "z"):
        bad("MIRROR_INVALID", "mirror", "mirror must be 'x', 'y', or 'z'",
            "adds a mirrored twin across that plane")
    return issues


def validate_spec(spec: object) -> list[dict]:
    issues: list[dict] = []
    if not isinstance(spec, dict):
        return [issue("SPEC_NOT_OBJECT", "error", "$",
                      "model spec must be a JSON object",
                      "send an object like {\"name\": ..., \"parts\": [...]}")]
    if spec.get("units", "mm") not in UNITS_TO_MM:
        issues.append(issue("UNITS_UNSUPPORTED", "error", "$.units",
                            f"units {spec.get('units')!r} not supported, "
                            f"use one of {tuple(UNITS_TO_MM)}",
                            "dimensions are converted to millimetres "
                            "for building and export"))
    formats = spec.get("formats")
    if formats is not None and (not isinstance(formats, list)
                                or not formats
                                or any(f not in FORMATS for f in formats)):
        issues.append(issue("FORMATS_INVALID", "error", "$.formats",
                            f"formats must be a list from {FORMATS}",
                            "stl and 3mf for printing, glb and obj "
                            "for games"))
    if spec.get("target", "print") not in ("print", "game"):
        issues.append(issue("TARGET_UNKNOWN", "error", "$.target",
                            "target must be 'print' or 'game'",
                            "set target to 'print' (Z-up, printability checks) "
                            "or 'game' (Y-up export, no print checks)"))
    parts = spec.get("parts")
    if not isinstance(parts, list) or not parts:
        issues.append(issue("PARTS_MISSING", "error", "$.parts",
                            "parts must be a non-empty list",
                            "add at least one part, e.g. a box"))
        return issues
    names: set[str] = set()
    has_add = False
    for n, part in enumerate(parts):
        path = f"$.parts[{n}]"
        if not isinstance(part, dict):
            issues.append(issue("PART_NOT_OBJECT", "error", path,
                                "part must be an object", "use {name, shape, ...}"))
            continue
        name = part.get("name")
        if not isinstance(name, str) or not name:
            issues.append(issue("PART_NAME_MISSING", "error", path + ".name",
                                "every part needs a name so errors can point at it",
                                "give the part a short name like 'base' or 'hole-1'"))
        elif name in names:
            issues.append(issue("PART_NAME_DUPLICATE", "error", path + ".name",
                                f"duplicate part name {name!r}",
                                "rename one of them; names must be unique"))
        else:
            names.add(name)
        op = part.get("op", "add")
        if op not in OPS:
            issues.append(issue("OP_UNKNOWN", "error", path + ".op",
                                f"op {op!r} unknown, use one of {OPS}",
                                "add = union, subtract = cut out, intersect = keep overlap"))
        elif op == "add":
            has_add = True
        shape = part.get("shape")
        if shape not in SHAPES:
            issues.append(issue("SHAPE_UNKNOWN", "error", path + ".shape",
                                f"shape {shape!r} unknown, use one of {SHAPES}",
                                "pick a supported shape; combine parts for complex forms"))
            continue
        for field_name in SHAPE_FIELDS[shape]:
            value = part.get(field_name)
            if field_name in ("size", "radii"):
                if not _is_vec3(value) or any(float(v) <= 0 for v in value):
                    issues.append(issue(
                        "SIZE_INVALID", "error", f"{path}.{field_name}",
                        f"{field_name} must be [x, y, z] in mm, all > 0",
                        "e.g. \"size\": [60, 40, 4]"))
            elif field_name in ("points", "profile", "path", "sections",
                                "text", "file", "teeth"):
                pass  # checked in the shape-specific block below
            elif not _is_number(value) or float(value) <= 0:
                issues.append(issue(
                    "DIMENSION_INVALID", "error", f"{path}.{field_name}",
                    f"{field_name} must be a number > 0 (mm)",
                    f"set a positive {field_name} in millimetres"))
        issues.extend(_validate_shape_fields(part, shape, path))
        if shape == "cone":
            for f in ("radius_bottom", "radius_top"):
                if f in part and (not _is_number(part[f]) or float(part[f]) < 0):
                    issues.append(issue("DIMENSION_INVALID", "error", f"{path}.{f}",
                                        f"{f} must be a number >= 0 (mm)",
                                        "0 makes a pointed cone"))
            if float(part.get("radius_bottom", 0) or 0) == 0 and \
                    float(part.get("radius_top", 0) or 0) == 0:
                issues.append(issue("DIMENSION_INVALID", "error", path,
                                    "cone needs radius_bottom and/or radius_top > 0",
                                    "set radius_bottom, e.g. 10"))
        if shape == "rounded_box" and _is_vec3(part.get("size")) \
                and _is_number(part.get("radius")):
            if float(part["radius"]) > min(float(v) for v in part["size"]) / 2:
                issues.append(issue(
                    "RADIUS_TOO_LARGE", "error", path + ".radius",
                    "radius is more than half the smallest side",
                    "reduce radius or increase the smallest size dimension"))
        if shape == "torus" and _is_number(part.get("major_radius")) \
                and _is_number(part.get("minor_radius")) \
                and float(part["minor_radius"]) >= float(part["major_radius"]):
            issues.append(issue("DIMENSION_INVALID", "error", path + ".minor_radius",
                                "minor_radius must be smaller than major_radius",
                                "increase major_radius or reduce minor_radius"))
        if shape == "tube" and _is_number(part.get("outer_radius")) \
                and _is_number(part.get("inner_radius")) \
                and float(part["inner_radius"]) >= float(part["outer_radius"]):
            issues.append(issue(
                "DIMENSION_INVALID", "error", path + ".inner_radius",
                "inner_radius must be smaller than outer_radius",
                "the wall is outer_radius minus inner_radius; "
                "for a solid rod use cylinder instead"))
        if "repeat" in part:
            repeat = part["repeat"]
            if not isinstance(repeat, dict):
                issues.append(issue(
                    "REPEAT_INVALID", "error", path + ".repeat",
                    "repeat must be an object",
                    "{\"count\": 4, \"spacing\": [20, 0, 0]}"))
            else:
                count = repeat.get("count")
                if not isinstance(count, int) or isinstance(count, bool) \
                        or not 1 <= count <= 100:
                    issues.append(issue(
                        "REPEAT_INVALID", "error", path + ".repeat.count",
                        "repeat count must be an integer from 1 to 100",
                        "how many copies, including the first one"))
                spacing = repeat.get("spacing", (0, 0, 0))
                if not _is_vec3(spacing):
                    issues.append(issue(
                        "REPEAT_INVALID", "error", path + ".repeat.spacing",
                        "repeat spacing must be [x, y, z] numbers in mm",
                        "offset added for each next copy"))
                step_deg = repeat.get("step_deg", 0)
                if not _is_number(step_deg):
                    issues.append(issue(
                        "REPEAT_INVALID", "error", path + ".repeat.step_deg",
                        "step_deg must be a number of degrees",
                        "30 with count 12 makes a full polar array"))
                if "axis" in repeat and repeat["axis"] not in ("x", "y", "z"):
                    issues.append(issue(
                        "REPEAT_INVALID", "error", path + ".repeat.axis",
                        "axis must be 'x', 'y', or 'z'",
                        "the axis the polar array turns around"))
                if "center" in repeat and not _is_vec3(repeat["center"]):
                    issues.append(issue(
                        "REPEAT_INVALID", "error", path + ".repeat.center",
                        "center must be [x, y, z] numbers in mm",
                        "the point the polar array turns around"))
                if isinstance(count, int) and count > 1 \
                        and _is_vec3(spacing) \
                        and all(float(v) == 0 for v in spacing) \
                        and not (_is_number(step_deg)
                                 and float(step_deg) != 0):
                    issues.append(issue(
                        "REPEAT_INVALID", "error", path + ".repeat.spacing",
                        "repeat spacing is zero and there is no step_deg, "
                        "so every copy lands in the same place",
                        "give spacing like [20, 0, 0], or step_deg for "
                        "a polar array"))
        for vec_field in ("position", "rotation_deg"):
            if vec_field in part and not _is_vec3(part[vec_field]):
                issues.append(issue("VECTOR_INVALID", "error", f"{path}.{vec_field}",
                                    f"{vec_field} must be [x, y, z] numbers",
                                    "position is the part centre in mm; "
                                    "rotation_deg is Euler XYZ degrees"))
        if "segments" in part and (not isinstance(part["segments"], int)
                                   or not 8 <= part["segments"] <= 256):
            issues.append(issue("SEGMENTS_INVALID", "error", path + ".segments",
                                "segments must be an integer 8..256",
                                "48 is a good default for round parts"))
    if parts and not has_add:
        issues.append(issue("NO_ADD_PART", "error", "$.parts",
                            "model has no 'add' part, nothing to build from",
                            "the first part should usually be op 'add'"))
    if isinstance(parts[0], dict) and parts[0].get("op", "add") != "add":
        issues.append(issue("FIRST_PART_NOT_ADD", "warning", "$.parts[0].op",
                            "first part is not 'add'; it contributes nothing",
                            "start with the main body as 'add', then cut/intersect"))
    printer = spec.get("printer")
    if printer is not None:
        if not isinstance(printer, dict):
            issues.append(issue("PRINTER_INVALID", "error", "$.printer",
                                "printer must be an object",
                                "{\"bed_mm\": [220,220,250], \"nozzle_mm\": 0.4, "
                                "\"min_wall_mm\": 1.2}"))
        else:
            if "bed_mm" in printer and not _is_vec3(printer["bed_mm"]):
                issues.append(issue("PRINTER_INVALID", "error", "$.printer.bed_mm",
                                    "bed_mm must be [x, y, z] numbers",
                                    "use your printer's build volume in mm"))
            for f in ("nozzle_mm", "min_wall_mm"):
                if f in printer and (not _is_number(printer[f])
                                     or float(printer[f]) <= 0):
                    issues.append(issue("PRINTER_INVALID", "error", f"$.printer.{f}",
                                        f"{f} must be a number > 0", "millimetres"))
    material = spec.get("material")
    if material is not None:
        if not isinstance(material, dict):
            issues.append(issue(
                "MATERIAL_INVALID", "error", "$.material",
                "material must be an object",
                "{\"name\": \"PLA\", \"density_g_cm3\": 1.24, "
                "\"filament_diameter_mm\": 1.75, \"price_per_kg\": 25}"))
        else:
            for f in ("density_g_cm3", "filament_diameter_mm",
                      "price_per_kg"):
                if f in material and (not _is_number(material[f])
                                      or float(material[f]) <= 0):
                    issues.append(issue(
                        "MATERIAL_INVALID", "error", f"$.material.{f}",
                        f"{f} must be a number above 0",
                        "used for the mass and filament estimate"))
    expected = spec.get("expected_dimensions_mm")
    if expected is not None and not _is_vec3(expected):
        issues.append(issue("EXPECTED_DIMS_INVALID", "error",
                            "$.expected_dimensions_mm",
                            "expected_dimensions_mm must be [x, y, z] numbers",
                            "the measured outer size the model must match"))
    if "resolution_mm" in spec and (not _is_number(spec["resolution_mm"])
                                    or not 0.1 <= float(spec["resolution_mm"]) <= 5):
        issues.append(issue("RESOLUTION_INVALID", "error", "$.resolution_mm",
                            "resolution_mm must be 0.1..5",
                            "smaller = finer CSG surface, slower; 0.8 is typical"))
    checks = spec.get("checks")
    if checks is not None:
        if not isinstance(checks, list):
            issues.append(issue("CHECKS_INVALID", "error", "$.checks",
                                "checks must be a list",
                                "[{\"type\": \"clearance\", \"a\": \"lid\", "
                                "\"b\": \"base\", \"min_mm\": 0.4}]"))
        else:
            for n, check in enumerate(checks):
                cpath = f"$.checks[{n}]"
                if not isinstance(check, dict) \
                        or check.get("type") not in ("clearance",):
                    issues.append(issue(
                        "CHECKS_INVALID", "error", cpath,
                        "check type must be 'clearance'",
                        "clearance checks the gap between two named parts"))
                elif not all(
                        any(name == ref or name.startswith(str(ref) + "/")
                            for name in names)
                        for ref in (check.get("a"), check.get("b"))):
                    issues.append(issue(
                        "CHECKS_INVALID", "error", cpath,
                        "clearance a and b must be part names in this spec",
                        f"parts here: {sorted(names)}"))
                elif not _is_number(check.get("min_mm")) \
                        or float(check["min_mm"]) < 0:
                    issues.append(issue(
                        "CHECKS_INVALID", "error", cpath + ".min_mm",
                        "min_mm must be a number >= 0",
                        "the smallest gap you will accept, in mm"))
    if "reference" in spec:
        issues.extend(validate_photo_reference(spec["reference"], "$.reference"))
    return issues


def validate_photo_reference(ref: object, path: str = "$") -> list[dict]:
    """Photo reference input: the agent (vision model) extracts measurements
    from photos; AgentCAD validates scale/consistency. AgentCAD itself does
    no computer vision."""
    issues: list[dict] = []
    if not isinstance(ref, dict):
        return [issue("PHOTO_REF_NOT_OBJECT", "error", path,
                      "reference must be an object",
                      "{\"photos\": [...], \"measurements\": [...]}")]
    photos = ref.get("photos")
    if not isinstance(photos, list) or not photos:
        issues.append(issue("PHOTO_MISSING", "error", path + ".photos",
                            "at least one reference photo is required",
                            "add {\"path\": \"front.jpg\", \"view\": \"front\"}"))
        photos = []
    views_seen: set[str] = set()
    for n, photo in enumerate(photos):
        ppath = f"{path}.photos[{n}]"
        if not isinstance(photo, dict):
            issues.append(issue("PHOTO_NOT_OBJECT", "error", ppath,
                                "photo must be an object", "{\"path\":..., \"view\":...}"))
            continue
        if not photo.get("path") and not photo.get("url"):
            issues.append(issue("PHOTO_SOURCE_MISSING", "error", ppath,
                                "photo needs a path or url",
                                "point at the image the agent looked at"))
        view = photo.get("view")
        if view not in VIEWS:
            issues.append(issue("PHOTO_VIEW_UNKNOWN", "error", ppath + ".view",
                                f"view {view!r} unknown, use one of {VIEWS}",
                                "label which side of the object the photo shows"))
        else:
            views_seen.add(view)
        scale = photo.get("scale_reference")
        if scale is not None:
            if not isinstance(scale, dict) \
                    or not _is_number(scale.get("length_mm")) \
                    or float(scale.get("length_mm", 0)) <= 0 \
                    or not _is_number(scale.get("pixel_length")) \
                    or float(scale.get("pixel_length", 0)) <= 0:
                issues.append(issue(
                    "PHOTO_SCALE_INVALID", "error", ppath + ".scale_reference",
                    "scale_reference needs length_mm > 0 and pixel_length > 0",
                    "measure a known object in the photo (ruler, coin) in "
                    "pixels and give its real length in mm"))
    if photos and not ({"front", "back"} & views_seen):
        issues.append(issue("PHOTO_VIEW_GAP", "warning", path + ".photos",
                            "no front/back photo; width/height are weakly grounded",
                            "add a straight-on front photo"))
    if photos and not ({"left", "right", "side", "top", "bottom"} & views_seen):
        issues.append(issue("PHOTO_VIEW_GAP", "warning", path + ".photos",
                            "no side/top photo; depth is weakly grounded",
                            "add a side or top photo so thickness is measured, not guessed"))
    measurements = ref.get("measurements")
    if not isinstance(measurements, list) or not measurements:
        issues.append(issue("MEASUREMENTS_MISSING", "error", path + ".measurements",
                            "at least one real measurement is required; photos "
                            "alone cannot set scale",
                            "add {\"name\": \"length\", \"value_mm\": 160, "
                            "\"axis\": \"x\", \"source\": \"manual\"}"))
        measurements = []
    for n, meas in enumerate(measurements):
        mpath = f"{path}.measurements[{n}]"
        if not isinstance(meas, dict):
            issues.append(issue("MEASUREMENT_NOT_OBJECT", "error", mpath,
                                "measurement must be an object",
                                "{\"name\":..., \"value_mm\":..., \"axis\": \"x\"}"))
            continue
        if not meas.get("name"):
            issues.append(issue("MEASUREMENT_NAME_MISSING", "error", mpath + ".name",
                                "measurement needs a name", "e.g. 'length', 'thickness'"))
        if not _is_number(meas.get("value_mm")) or float(meas.get("value_mm", 0)) <= 0:
            issues.append(issue("MEASUREMENT_INVALID", "error", mpath + ".value_mm",
                                "value_mm must be a number > 0",
                                "real measured size in millimetres"))
        if meas.get("axis") not in ("x", "y", "z", None):
            issues.append(issue("MEASUREMENT_AXIS_UNKNOWN", "error", mpath + ".axis",
                                "axis must be 'x', 'y' or 'z'",
                                "which model axis this measurement constrains"))
        conf = meas.get("confidence")
        if conf is not None and (not _is_number(conf) or not 0 <= float(conf) <= 1):
            issues.append(issue("CONFIDENCE_INVALID", "error", mpath + ".confidence",
                                "confidence must be 0..1",
                                "how sure the agent is; low values get flagged"))
        elif _is_number(conf) and float(conf) < 0.6:
            issues.append(issue("MEASUREMENT_LOW_CONFIDENCE", "warning", mpath,
                                f"measurement {meas.get('name')!r} confidence "
                                f"{conf} is low",
                                "re-measure or ask the human; do not silently build on it"))
    axes = {m.get("axis") for m in measurements if isinstance(m, dict)}
    if measurements and len(axes & {"x", "y", "z"}) < 2:
        issues.append(issue("MEASUREMENTS_SPARSE", "warning", path + ".measurements",
                            "measurements cover fewer than 2 axes; other "
                            "dimensions will be guessed",
                            "measure length, width and thickness if you can"))
    return issues


def photo_scale_summary(ref: dict) -> dict:
    """Derived scale info from a (valid) photo reference."""
    scales = []
    for photo in ref.get("photos", []):
        scale = photo.get("scale_reference") if isinstance(photo, dict) else None
        if scale and _is_number(scale.get("length_mm")) \
                and _is_number(scale.get("pixel_length")) \
                and float(scale["pixel_length"]) > 0:
            scales.append({
                "view": photo.get("view"),
                "mm_per_pixel": round(float(scale["length_mm"])
                                      / float(scale["pixel_length"]), 6),
            })
    measurements = [
        {"name": m.get("name"), "value_mm": m.get("value_mm"),
         "axis": m.get("axis"), "source": m.get("source", "manual"),
         "confidence": m.get("confidence")}
        for m in ref.get("measurements", []) if isinstance(m, dict)
    ]
    expected: list[float | None] = [None, None, None]
    for m in measurements:
        if m["axis"] in ("x", "y", "z") and _is_number(m["value_mm"]):
            expected["xyz".index(m["axis"])] = float(m["value_mm"])
    return {"scales": scales, "measurements": measurements,
            "expected_dimensions_mm": expected
            if all(v is not None for v in expected) else None}


# ------------------------------------------------------------ prepare a spec
#
# Three things happen before validation and building:
# 1. Parameters: "parameters": {"width": 60} and any string value like
#    "=width / 2" is replaced by its number. Agents change one number
#    and the whole model follows.
# 2. Units: cm, m, and inch specs are converted to millimetres.
# 3. Assembly: named components plus instances expand into plain parts,
#    so a model can be built from reusable pieces placed in space.

_EXPR_FUNCS = {"min": min, "max": max, "abs": abs, "sqrt": math.sqrt}


def _eval_expression(text: str, env: dict) -> float:
    tree = ast.parse(text[1:], mode="eval")

    def walk(node):
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Constant) and _is_number(node.value):
            return float(node.value)
        if isinstance(node, ast.Name) and node.id in env:
            return float(env[node.id])
        if isinstance(node, ast.UnaryOp) and isinstance(
                node.op, (ast.USub, ast.UAdd)):
            value = walk(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div,
                          ast.FloorDiv, ast.Mod, ast.Pow)):
            left, right = walk(node.left), walk(node.right)
            op = node.op
            if isinstance(op, ast.Add):
                return left + right
            if isinstance(op, ast.Sub):
                return left - right
            if isinstance(op, ast.Mult):
                return left * right
            if isinstance(op, ast.Div):
                return left / right
            if isinstance(op, ast.FloorDiv):
                return left // right
            if isinstance(op, ast.Mod):
                return left % right
            return left ** right
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in _EXPR_FUNCS and not node.keywords:
            return float(_EXPR_FUNCS[node.func.id](
                *[walk(arg) for arg in node.args]))
        raise ValueError(f"unsupported expression {text!r}; use numbers, "
                         "parameter names, + - * / and min/max/abs/sqrt")

    result = walk(tree)
    if not math.isfinite(result):
        raise ValueError(f"expression {text!r} is not a finite number")
    return result


def _resolve_expressions(node, env: dict, path: str,
                         issues: list[dict]):
    if isinstance(node, dict):
        return {k: _resolve_expressions(v, env, f"{path}.{k}", issues)
                for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve_expressions(v, env, f"{path}[{n}]", issues)
                for n, v in enumerate(node)]
    if isinstance(node, str) and node.startswith("="):
        try:
            return _eval_expression(node, env)
        except (ValueError, ZeroDivisionError, SyntaxError) as exc:
            issues.append(issue(
                "PARAMETER_INVALID", "error", path, str(exc),
                "check the parameter name and the maths; parameters "
                "are defined under \"parameters\""))
            return 0
    return node


_SCALE_KEYS = {
    "size", "radii", "position", "spacing", "center", "bed_mm",
    "expected_dimensions_mm", "radius", "radius_bottom", "radius_top",
    "major_radius", "minor_radius", "outer_radius", "inner_radius",
    "wire_radius", "height", "depth", "pitch", "tooth_depth", "chamfer",
    "rounding", "smooth", "hollow", "offset", "nozzle_mm",
    "min_wall_mm", "resolution_mm", "dimension_tolerance_mm", "min_mm",
    "value_mm", "length_mm", "filament_diameter_mm", "z",
}


def _scale_units(node, factor: float, key: str = ""):
    if factor == 1.0:
        return node
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k in ("points", "path", "profile") and isinstance(v, list):
                out[k] = [[float(c) * factor for c in point]
                          if isinstance(point, list) else point
                          for point in v]
            elif k == "sections" and isinstance(v, list):
                out[k] = [_scale_units(s, factor) for s in v]
            else:
                out[k] = _scale_units(v, factor, k)
        return out
    if isinstance(node, list):
        return [_scale_units(v, factor, key) for v in node]
    if key in _SCALE_KEYS and _is_number(node):
        return float(node) * factor
    return node


def _expand_assembly(spec: dict, issues: list[dict]) -> dict:
    components = spec.get("components") or {}
    assembly = spec.get("assembly") or []
    if not assembly or "_bom" in spec:
        return spec
    if not isinstance(components, dict) or not isinstance(assembly, list):
        issues.append(issue(
            "ASSEMBLY_INVALID", "error", "$.assembly",
            "components must be an object and assembly a list",
            "{\"components\": {\"wheel\": {\"parts\": [...]}}, "
            "\"assembly\": [{\"name\": \"wheel-fl\", \"component\": "
            "\"wheel\", \"position\": [40, 30, 10]}]}"))
        return spec
    parts = list(spec.get("parts") or [])
    bom = []
    for n, instance in enumerate(assembly):
        ipath = f"$.assembly[{n}]"
        if not isinstance(instance, dict) \
                or instance.get("component") not in components:
            issues.append(issue(
                "ASSEMBLY_INVALID", "error", ipath,
                f"component {instance.get('component')!r} is not defined"
                if isinstance(instance, dict) else
                "assembly entries must be objects",
                f"defined components: {sorted(components)}"))
            continue
        component = components[instance["component"]]
        subparts = component.get("parts") if isinstance(component, dict) \
            else None
        if not isinstance(subparts, list) or not subparts:
            issues.append(issue(
                "ASSEMBLY_INVALID", "error", ipath,
                f"component {instance['component']!r} has no parts",
                "give the component a parts list like a normal spec"))
            continue
        repeat = instance.get("repeat") or {}
        count = int(repeat.get("count", 1)) \
            if isinstance(repeat, dict) else 1
        spacing = repeat.get("spacing", (0, 0, 0)) \
            if isinstance(repeat, dict) else (0, 0, 0)
        for copy_n in range(max(1, count)):
            name = str(instance.get("name")
                       or f"{instance['component']}-{n + 1}")
            if count > 1:
                name = f"{name}-{copy_n + 1}"
            origin = [float(instance.get("position", (0, 0, 0))[i])
                      + float(spacing[i]) * copy_n for i in range(3)]
            rotation = tuple(instance.get("rotation_deg", (0, 0, 0)))
            matrix = rotation_matrix(rotation)  # type: ignore[arg-type]
            inst_scale = instance.get("scale", 1)
            scale_vec = [float(inst_scale)] * 3 \
                if _is_number(inst_scale) else \
                [float(v) for v in inst_scale]
            bom.append({"instance": name,
                        "component": instance["component"],
                        "position": origin, "rotation_deg": list(rotation),
                        "scale": scale_vec,
                        "parts": len(subparts)})
            for sub in subparts:
                part = copy.deepcopy(sub)
                part["name"] = f"{name}/{sub.get('name', 'part')}"
                sub_pos = [float(sub.get("position", (0, 0, 0))[i])
                           * scale_vec[i] for i in range(3)]
                rotated = apply_rot(matrix, tuple(sub_pos))  # type: ignore[arg-type]
                part["position"] = [origin[i] + rotated[i]
                                    for i in range(3)]
                part["rotation_deg"] = list(compose_rotation_deg(
                    rotation,  # type: ignore[arg-type]
                    tuple(sub.get("rotation_deg", (0, 0, 0)))))  # type: ignore[arg-type]
                sub_scale = sub.get("scale", 1)
                sub_vec = [float(sub_scale)] * 3 \
                    if _is_number(sub_scale) else \
                    [float(v) for v in sub_scale]
                combined = [sub_vec[i] * scale_vec[i] for i in range(3)]
                if combined != [1.0, 1.0, 1.0]:
                    part["scale"] = combined
                if "color" in instance and "color" not in part:
                    part["color"] = instance["color"]
                if "material" in instance and "material" not in part:
                    part["material"] = instance["material"]
                parts.append(part)
    spec = {**spec, "parts": parts, "_bom": bom}
    return spec


def prepare_spec(spec: object, base_dir: str | None = None
                 ) -> tuple[object, list[dict]]:
    """Resolve parameters, convert units, expand assemblies.

    Returns (prepared_spec, issues). The prepared spec is plain parts in
    millimetres, ready for validate_spec and build_mesh.
    """
    issues: list[dict] = []
    if not isinstance(spec, dict):
        return spec, issues
    spec = copy.deepcopy(spec)
    env: dict[str, float] = {}
    parameters = spec.get("parameters") or {}
    if isinstance(parameters, dict):
        for name, value in parameters.items():
            if isinstance(value, str) and value.startswith("="):
                try:
                    env[name] = _eval_expression(value, env)
                except (ValueError, ZeroDivisionError, SyntaxError) as exc:
                    issues.append(issue(
                        "PARAMETER_INVALID", "error",
                        f"$.parameters.{name}", str(exc),
                        "parameters can use earlier parameters"))
            elif _is_number(value):
                env[name] = float(value)
            else:
                issues.append(issue(
                    "PARAMETER_INVALID", "error", f"$.parameters.{name}",
                    "parameter values must be numbers or =expressions",
                    "{\"width\": 60, \"half\": \"=width / 2\"}"))
    if env:
        spec = _resolve_expressions(spec, env, "$", issues)
        spec["parameters"] = env
    factor = UNITS_TO_MM.get(spec.get("units", "mm"), 1.0)
    if factor != 1.0:
        spec = _scale_units(spec, factor)
        spec["units"] = "mm"
    spec = _expand_assembly(spec, issues)
    if base_dir and isinstance(spec.get("parts"), list):
        for part in spec["parts"]:
            if isinstance(part, dict) and part.get("shape") == "mesh":
                part["_base_dir"] = base_dir
    return spec, issues
