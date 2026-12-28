"""Spec validation with plain, agent-fixable error codes.

Every issue is {code, severity, path, message, fix}. An agent loop is:
build -> read report.json -> fix the named part -> rebuild. No guessing.
"""
from __future__ import annotations

import math

from .geometry import SHAPES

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
}


def issue(code: str, severity: str, path: str, message: str, fix: str) -> dict:
    return {"code": code, "severity": severity, "path": path,
            "message": message, "fix": fix}


def _is_number(v: object) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) \
        and math.isfinite(float(v))


def _is_vec3(v: object) -> bool:
    return isinstance(v, (list, tuple)) and len(v) == 3 \
        and all(_is_number(x) for x in v)


def validate_spec(spec: object) -> list[dict]:
    issues: list[dict] = []
    if not isinstance(spec, dict):
        return [issue("SPEC_NOT_OBJECT", "error", "$",
                      "model spec must be a JSON object",
                      "send an object like {\"name\": ..., \"parts\": [...]}")]
    if spec.get("units", "mm") != "mm":
        issues.append(issue("UNITS_UNSUPPORTED", "error", "$.units",
                            f"units {spec.get('units')!r} not supported, only 'mm'",
                            "convert all dimensions to millimetres"))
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
            if field_name == "size":
                if not _is_vec3(value) or any(float(v) <= 0 for v in value):
                    issues.append(issue(
                        "SIZE_INVALID", "error", f"{path}.size",
                        "size must be [x, y, z] in mm, all > 0",
                        "e.g. \"size\": [60, 40, 4]"))
            elif not _is_number(value) or float(value) <= 0:
                issues.append(issue(
                    "DIMENSION_INVALID", "error", f"{path}.{field_name}",
                    f"{field_name} must be a number > 0 (mm)",
                    f"set a positive {field_name} in millimetres"))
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
                elif isinstance(count, int) and count > 1 \
                        and all(float(v) == 0 for v in spacing):
                    issues.append(issue(
                        "REPEAT_INVALID", "error", path + ".repeat.spacing",
                        "repeat spacing is zero, so every copy lands in "
                        "the same place",
                        "give the offset between copies, e.g. [20, 0, 0]"))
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
