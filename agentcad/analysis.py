"""Mesh analysis + printability checks. Heuristics are labelled as such;
nothing here replaces a slicer, but it catches the failures agents make
blind: wrong outer size, paper-thin walls, huge overhangs, open shells."""
from __future__ import annotations

import math
from collections import Counter

from .geometry import Mesh, part_bbox, part_mesh, part_scale
from .spec import issue

DEFAULT_PRINTER = {"bed_mm": [220, 220, 250], "nozzle_mm": 0.4,
                   "min_wall_mm": 1.2}

# Density in g/cm3 for common materials. A spec can override any of it.
MATERIALS = {
    "PLA": 1.24, "PETG": 1.27, "ABS": 1.04, "ASA": 1.07,
    "TPU": 1.21, "NYLON": 1.14, "PC": 1.20, "RESIN": 1.10,
    "WOOD": 0.65, "ALUMINUM": 2.70, "STEEL": 7.85, "BRASS": 8.50,
}


def mesh_stats(mesh: Mesh) -> dict:
    lo, hi = mesh.bbox()
    edges: Counter = Counter()
    degenerate = 0
    for tri in mesh.triangles:
        va, vb, vc = (mesh.vertices[i] for i in tri)
        # Degenerate = (near) zero area.
        ux, uy, uz = (vb[0] - va[0], vb[1] - va[1], vb[2] - va[2])
        vx, vy, vz = (vc[0] - va[0], vc[1] - va[1], vc[2] - va[2])
        cx, cy, cz = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        if math.sqrt(cx * cx + cy * cy + cz * cz) < 1e-9:
            degenerate += 1
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            edges[(min(a, b), max(a, b))] += 1
    open_edges = sum(1 for c in edges.values() if c != 2)
    volume = mesh.signed_volume()
    # Centre of mass from tetrahedra between the origin and each face.
    centre = [0.0, 0.0, 0.0]
    for tri in mesh.triangles:
        va, vb, vc = (mesh.vertices[i] for i in tri)
        tet_volume = (va[0] * (vb[1] * vc[2] - vb[2] * vc[1])
                      - va[1] * (vb[0] * vc[2] - vb[2] * vc[0])
                      + va[2] * (vb[0] * vc[1] - vb[1] * vc[0])) / 6.0
        for axis in range(3):
            centre[axis] += tet_volume * (va[axis] + vb[axis]
                                           + vc[axis]) / 4.0
    if abs(volume) > 1e-9:
        centre = [round(c / volume, 3) for c in centre]
    else:
        centre = [0.0, 0.0, 0.0]
    return {
        "centre_of_mass_mm": centre,
        "bbox_mm": {"min": [round(v, 3) for v in lo],
                    "max": [round(v, 3) for v in hi]},
        "dimensions_mm": [round(v, 3) for v in mesh.dimensions()],
        "volume_mm3": round(abs(volume), 2),
        "surface_area_mm2": round(mesh.surface_area(), 2),
        "triangles": len(mesh.triangles),
        "vertices": len(mesh.vertices),
        # Watertight means topologically closed. A few sliver triangles
        # from sampled CSG are reported separately; slicers ignore them.
        "watertight": open_edges == 0,
        "open_edges": open_edges,
        "degenerate_triangles": degenerate,
        "winding_outward": volume > 0,
    }


def overhang_fraction(mesh: Mesh) -> float:
    """Fraction of surface area facing down steeper than 45 degrees,
    excluding the bed-contact layer. Heuristic support indicator."""
    lo, _ = mesh.bbox()
    total = 0.0
    overhang = 0.0
    for tri in mesh.triangles:
        va, vb, vc = (mesh.vertices[i] for i in tri)
        ux, uy, uz = (vb[0] - va[0], vb[1] - va[1], vb[2] - va[2])
        vx, vy, vz = (vc[0] - va[0], vc[1] - va[1], vc[2] - va[2])
        cx, cy, cz = (uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx)
        area2 = math.sqrt(cx * cx + cy * cy + cz * cz)
        if area2 < 1e-12:
            continue
        area = area2 / 2
        total += area
        nz = cz / area2
        centroid_z = (va[2] + vb[2] + vc[2]) / 3
        if nz < -math.cos(math.radians(45)) and centroid_z > lo[2] + 0.6:
            overhang += area
    return overhang / total if total else 0.0


def _part_min_feature(part: dict) -> float | None:
    shape = part["shape"]
    hollow = float(part.get("hollow", 0) or 0)
    if hollow:
        return hollow
    scale = min(abs(s) for s in part_scale(part))
    feature: float | None = None
    if shape in ("box", "rounded_box", "wedge", "pyramid",
                 "chamfered_box"):
        feature = min(float(v) for v in part["size"])
    elif shape == "ellipsoid":
        feature = 2 * min(float(v) for v in part["radii"])
    elif shape == "tube":
        wall = float(part["outer_radius"]) - float(part["inner_radius"])
        feature = min(wall, float(part["height"]))
    elif shape in ("hex_prism", "gear"):
        feature = min(2 * float(part["radius"]), float(part["height"]))
    elif shape in ("cylinder", "sphere", "capsule", "sweep"):
        feature = min(2 * float(part["radius"]),
                      float(part.get("height",
                                     2 * float(part["radius"]))))
    elif shape in ("cone", "polygon_prism", "extrusion"):
        feature = float(part["height"])
    elif shape == "torus":
        feature = 2 * float(part["minor_radius"])
    elif shape in ("helix", "spring"):
        feature = 2 * float(part["wire_radius"])
    elif shape == "thread":
        feature = float(part.get("depth",
                                 float(part.get("pitch", 2)) * 0.6))
    elif shape == "text":
        feature = min(float(part.get("depth", 4)),
                      float(part.get("height", 20)) / 5)
    return feature * scale if feature is not None else None


def _bbox_gap(a_lo, a_hi, b_lo, b_hi) -> float:
    """Gap between two bounding boxes. 0 when they overlap."""
    squared = 0.0
    for axis in range(3):
        gap = max(b_lo[axis] - a_hi[axis], a_lo[axis] - b_hi[axis], 0.0)
        squared += gap * gap
    return math.sqrt(squared)


def part_summary(parts: list[dict]) -> tuple[list[dict], list[dict]]:
    """Per-part size and position, plus which add parts overlap.

    This is the table an agent reads to see where everything ended up,
    instead of guessing from the numbers it sent in.
    """
    summary = []
    boxes = []
    for part in parts:
        try:
            mesh = part_mesh(part)
            lo, hi = mesh.bbox()
            volume = abs(mesh.signed_volume())
        except Exception:
            continue
        entry = {
            "name": part.get("name"),
            "shape": part.get("shape"),
            "op": part.get("op", "add"),
            "bbox_mm": {"min": [round(v, 3) for v in lo],
                        "max": [round(v, 3) for v in hi]},
            "dimensions_mm": [round(hi[i] - lo[i], 3) for i in range(3)],
            "volume_mm3": round(volume, 2),
        }
        if part.get("color"):
            entry["color"] = part["color"]
        if part.get("material"):
            entry["material"] = part["material"]
        summary.append(entry)
        boxes.append((part, lo, hi))
    overlaps = []
    adds = [(p, lo, hi) for p, lo, hi in boxes
            if p.get("op", "add") == "add"]
    for i in range(len(adds)):
        for j in range(i + 1, len(adds)):
            if _bbox_gap(adds[i][1], adds[i][2],
                         adds[j][1], adds[j][2]) == 0:
                overlaps.append({"a": adds[i][0].get("name"),
                                 "b": adds[j][0].get("name")})
    return summary, overlaps


def analyse(spec: dict, mesh: Mesh, method: str) -> tuple[dict, list[dict]]:
    stats = mesh_stats(mesh)
    issues: list[dict] = []
    target = spec.get("target", "print")
    printer = {**DEFAULT_PRINTER, **(spec.get("printer") or {})}

    if not stats["watertight"]:
        issues.append(issue(
            "NOT_WATERTIGHT", "error", "$.parts",
            f"mesh is not watertight ({stats['open_edges']} open edges, "
            f"{stats['degenerate_triangles']} degenerate triangles)",
            "check for zero-size parts or extreme CSG resolution; "
            "try a smaller resolution_mm"))
    if not stats["winding_outward"]:
        issues.append(issue(
            "WINDING_INWARD", "error", "$.parts",
            "triangle winding points inward (negative volume)",
            "this is an AgentCAD bug for this shape combo; report the spec"))

    expected = spec.get("expected_dimensions_mm")
    if expected:
        tol = float(spec.get("dimension_tolerance_mm", 0.5))
        for axis, (got, want) in enumerate(zip(stats["dimensions_mm"], expected)):
            if abs(got - float(want)) > tol:
                issues.append(issue(
                    "DIMENSION_MISMATCH", "error", "$.expected_dimensions_mm",
                    f"{'xyz'[axis]} dimension is {got}mm, expected {want}mm "
                    f"(tolerance {tol}mm)",
                    "resize/reposition parts so the outer size matches the "
                    "measurement; do not just change expected_dimensions_mm"))

    if target == "print":
        bed = printer["bed_mm"]
        for axis, (dim, bed_dim) in enumerate(zip(stats["dimensions_mm"], bed)):
            if dim > float(bed_dim):
                issues.append(issue(
                    "BED_TOO_SMALL", "error", "$.printer.bed_mm",
                    f"model {'xyz'[axis]} size {dim}mm exceeds bed {bed_dim}mm",
                    "shrink the model, split it into parts, or rotate it"))
        min_wall = float(printer["min_wall_mm"])
        nozzle = float(printer["nozzle_mm"])
        for n, part in enumerate(spec["parts"]):
            feature = _part_min_feature(part)
            if feature is None:
                continue
            if part.get("op", "add") == "add" and feature < min_wall:
                issues.append(issue(
                    "WALL_TOO_THIN", "error", f"$.parts[{n}]",
                    f"part {part.get('name')!r} thinnest dimension "
                    f"{feature:.2f}mm < min wall {min_wall}mm",
                    f"thicken {part.get('name')!r} to at least {min_wall}mm "
                    f"(heuristic: smallest part dimension, not a true "
                    f"wall-thickness analysis)"))
            if part.get("op") == "subtract" and feature < 2 * nozzle:
                issues.append(issue(
                    "FEATURE_TOO_SMALL", "warning", f"$.parts[{n}]",
                    f"cut {part.get('name')!r} is {feature:.2f}mm, under "
                    f"2x nozzle ({2 * nozzle}mm); it may not print cleanly",
                    "enlarge the hole/slot or accept a rough feature"))
        frac = overhang_fraction(mesh)
        stats["overhang_area_fraction"] = round(frac, 4)
        if frac > 0.15:
            issues.append(issue(
                "OVERHANG_HIGH", "warning", "$.parts",
                f"{frac:.0%} of surface is steep downward overhang",
                "add supports in the slicer, rotate the part, or add "
                "chamfer-like wedge/cone parts under floating faces"))
        lo_z = stats["bbox_mm"]["min"][2]
        if abs(lo_z) > 0.01:
            issues.append(issue(
                "NOT_ON_BED", "warning", "$.parts",
                f"model bottom is at z={lo_z}mm, not z=0",
                "shift parts down so the bottom sits at z=0, or let the "
                "slicer drop it (floating parts will fail)"))
    summary, overlaps = part_summary(spec["parts"])
    stats["parts"] = summary
    stats["overlapping_add_parts"] = overlaps
    for check in spec.get("checks") or []:
        if not isinstance(check, dict) or check.get("type") != "clearance":
            continue

        def find(ref):
            matches = [entry for entry in summary
                       if entry["name"] == ref
                       or str(entry["name"]).startswith(str(ref) + "/")]
            if not matches:
                return None
            lo = [min(e["bbox_mm"]["min"][i] for e in matches)
                  for i in range(3)]
            hi = [max(e["bbox_mm"]["max"][i] for e in matches)
                  for i in range(3)]
            return lo, hi

        box_a, box_b = find(check.get("a")), find(check.get("b"))
        if box_a and box_b:
            gap = _bbox_gap(box_a[0], box_a[1], box_b[0], box_b[1])
            if gap < float(check["min_mm"]):
                issues.append(issue(
                    "CLEARANCE_TOO_SMALL", "error", "$.checks",
                    f"gap between {check['a']!r} and {check['b']!r} is "
                    f"{gap:.2f}mm (bounding boxes), under the "
                    f"{check['min_mm']}mm you asked for",
                    "move the parts apart or shrink one of them; "
                    "bounding box gap is a lower bound on the real gap"))
    if target == "print":
        # Solid volume estimate. A real print with infill uses less, so
        # treat this as an upper bound, not a slicer quote.
        material = spec.get("material") or {}
        preset = MATERIALS.get(str(material.get("name", "PLA")).upper(),
                               1.24)
        density = float(material.get("density_g_cm3", preset))
        filament_d = float(material.get("filament_diameter_mm", 1.75))
        mass_g = stats["volume_mm3"] / 1000.0 * density
        filament_area = math.pi * (filament_d / 2) ** 2
        estimate = {
            "material": material.get("name", "PLA"),
            "density_g_cm3": density,
            "mass_g_solid": round(mass_g, 2),
            "filament_length_m_solid": round(
                stats["volume_mm3"] / filament_area / 1000.0, 2),
            "note": "solid volume upper bound; infill prints use less",
        }
        if material.get("price_per_kg"):
            estimate["material_cost_solid"] = round(
                mass_g / 1000.0 * float(material["price_per_kg"]), 2)
        stats["material_estimate"] = estimate
    stats["method"] = method
    stats["target"] = target
    if method == "analytic" and len(spec["parts"]) > 1:
        stats["shells"] = len(spec["parts"])
        stats["volume_note"] = ("add-only model exported as separate shells; "
                                "slicers/game engines union them, but volume "
                                "double-counts overlaps. Add a subtract/"
                                "intersect part to force true CSG.")
    return stats, issues
