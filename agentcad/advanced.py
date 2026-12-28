"""More shapes for AgentCAD: the ones agents reach for after the basics.

Ellipsoid, polygon prism, extrusion, revolve, loft, sweep, helix,
thread, gear, text, convex hull, chamfered box, and imported mesh
(STL or OBJ). Each shape has an analytic mesh builder and a signed
distance function, so every shape works with add, subtract, and
intersect, plus the rounding, smooth, hollow, and offset modifiers.
"""
from __future__ import annotations

import math
import os
import struct

from . import geometry as geo
from .geometry import Mesh, Vec, _Builder, _add, _cross, _dot, _len, \
    _scale, _sub, _transform

# ---------------------------------------------------------------- helpers


def _signed_area(points: list[tuple[float, float]]) -> float:
    total = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        total += x1 * y2 - x2 * y1
    return total / 2


def _ccw(points):
    pts = [(float(x), float(y)) for x, y in points]
    if _signed_area(pts) < 0:
        pts.reverse()
    return pts


def _ear_clip(points: list[tuple[float, float]]) -> list[tuple[int, int, int]]:
    """Triangulate a simple polygon (CCW). Returns index triples."""
    idx = list(range(len(points)))

    def cross2(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def inside(p, a, b, c):
        return cross2(a, b, p) >= -1e-9 and cross2(b, c, p) >= -1e-9 \
            and cross2(c, a, p) >= -1e-9

    tris = []
    guard = 0
    while len(idx) > 3:
        guard += 1
        if guard > 10000:
            break
        clipped = False
        for n in range(len(idx)):
            i0, i1, i2 = idx[n - 1], idx[n], idx[(n + 1) % len(idx)]
            a, b, c = points[i0], points[i1], points[i2]
            if cross2(a, b, c) <= 1e-12:
                continue
            if any(inside(points[j], a, b, c) for j in idx
                   if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            del idx[n]
            clipped = True
            break
        if not clipped:
            break
    if len(idx) == 3:
        tris.append((idx[0], idx[1], idx[2]))
    return tris


def _polygon_distance(points, x: float, y: float) -> float:
    """Signed distance to a CCW polygon. Negative inside."""
    best = float("inf")
    inside = True
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        dx, dy = x2 - x1, y2 - y1
        length2 = dx * dx + dy * dy or 1e-12
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / length2))
        best = min(best, math.hypot(x - (x1 + t * dx), y - (y1 + t * dy)))
        if dx * (y - y1) - dy * (x - x1) < 0:
            # Right of a CCW edge means outside for convex parts. For
            # concave polygons use the winding test below instead.
            pass
    # Even-odd ray cast for the sign, correct for concave polygons too.
    crossings = 0
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1]):
        if (y1 > y) != (y2 > y):
            x_at = x1 + (y - y1) / (y2 - y1) * (x2 - x1)
            if x_at > x:
                crossings += 1
    inside = crossings % 2 == 1
    return -best if inside else best


def _segment_distance(p: Vec, a: Vec, b: Vec) -> float:
    ab = _sub(b, a)
    denom = _dot(ab, ab) or 1e-12
    t = max(0.0, min(1.0, _dot(_sub(p, a), ab) / denom))
    return _len(_sub(p, _add(a, _scale(ab, t))))


def _transform_mesh(mesh: Mesh, part: dict) -> Mesh:
    out = Mesh()
    out.vertices = [_transform(part, v) for v in mesh.vertices]
    out.triangles = list(mesh.triangles)
    out.face_colors = list(mesh.face_colors)
    return out


# ---------------------------------------------------------------- ellipsoid


def _ellipsoid_mesh(part: dict) -> Mesh:
    rx, ry, rz = (float(v) for v in part["radii"])
    seg = int(part.get("segments", 48))
    rings = max(8, seg // 2)
    b = _Builder()
    grid: list[list[Vec]] = []
    for j in range(rings + 1):
        phi = -math.pi / 2 + math.pi * j / rings
        row = []
        for i in range(seg):
            theta = 2 * math.pi * i / seg
            row.append(_transform(part, (
                rx * math.cos(phi) * math.cos(theta),
                ry * math.cos(phi) * math.sin(theta),
                rz * math.sin(phi))))
        grid.append(row)
    for j in range(rings):
        for i in range(seg):
            nxt = (i + 1) % seg
            b.quad(grid[j][i], grid[j][nxt], grid[j + 1][nxt],
                   grid[j + 1][i])
    return b.mesh


def _ellipsoid_sdf(part: dict, p: Vec) -> float:
    rx, ry, rz = (float(v) for v in part["radii"])
    k0 = math.sqrt((p[0] / rx) ** 2 + (p[1] / ry) ** 2 + (p[2] / rz) ** 2)
    if k0 < 1e-9:
        return -min(rx, ry, rz)
    k1 = math.sqrt((p[0] / rx ** 2) ** 2 + (p[1] / ry ** 2) ** 2
                   + (p[2] / rz ** 2) ** 2)
    return k0 * (k0 - 1) / k1


# ------------------------------------------------- polygon prism / extrusion


def _prism_points(part: dict):
    return _ccw(part["points"])


def _polygon_prism_mesh(part: dict) -> Mesh:
    points = _prism_points(part)
    h = float(part["height"])
    taper = float(part.get("scale_top", 1) or 1)
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    top_points = [(cx + (x - cx) * taper, cy + (y - cy) * taper)
                  for x, y in points]
    bottom = [_transform(part, (x, y, -h / 2)) for x, y in points]
    top = [_transform(part, (x, y, h / 2)) for x, y in top_points]
    b = _Builder()
    for a, bb, c in _ear_clip(points):
        b.tri(bottom[a], bottom[c], bottom[bb])
        b.tri(top[a], top[bb], top[c])
    for i in range(len(points)):
        nxt = (i + 1) % len(points)
        b.quad(bottom[i], bottom[nxt], top[nxt], top[i])
    return b.mesh


def _polygon_prism_sdf(part: dict, p: Vec) -> float:
    points = _prism_points(part)
    h = float(part["height"]) / 2
    taper = float(part.get("scale_top", 1) or 1)
    if taper != 1:
        t = max(0.0, min(1.0, (p[2] + h) / (2 * h))) if h else 0.0
        s = 1 + (taper - 1) * t
        cx = sum(q[0] for q in points) / len(points)
        cy = sum(q[1] for q in points) / len(points)
        points = [(cx + (x - cx) * s, cy + (y - cy) * s) for x, y in points]
    d2 = _polygon_distance(points, p[0], p[1])
    dz = abs(p[2]) - h
    return min(max(d2, dz), 0.0) + math.hypot(max(d2, 0), max(dz, 0))


# ---------------------------------------------------------------- revolve


def _revolve_profile(part: dict) -> list[tuple[float, float]]:
    profile = [(float(r), float(z)) for r, z in part["profile"]]
    if part.get("closed"):
        return profile + [profile[0]]
    if profile[0][0] > 1e-9:
        profile = [(0.0, profile[0][1])] + profile
    if profile[-1][0] > 1e-9:
        profile = profile + [(0.0, profile[-1][1])]
    return profile


def _revolve_mesh(part: dict) -> Mesh:
    seg = int(part.get("segments", 64))
    return geo._lathe_mesh(part, _revolve_profile(part), seg)


def _revolve_sdf(part: dict, p: Vec) -> float:
    profile = _revolve_profile(part)
    radial = math.hypot(p[0], p[1])
    # Distance in the (radius, z) half-plane to the profile polyline,
    # signed by which side of the closed profile region we are on.
    best = float("inf")
    for a, b in zip(profile, profile[1:]):
        best = min(best, _segment_distance(
            (radial, p[2], 0), (a[0], a[1], 0), (b[0], b[1], 0)))
    inside = _polygon_distance(
        [(r, z) for r, z in profile], radial, p[2]) < 0 \
        if len(profile) > 2 else False
    return -best if inside else best


# ---------------------------------------------------------------- loft


def _loft_rings(part: dict) -> list[tuple[float, list[tuple[float, float]]]]:
    seg = int(part.get("segments", 48))
    rings = []
    for section in part["sections"]:
        z = float(section["z"])
        if "radius" in section:
            r = float(section["radius"])
            pts = [(r * math.cos(2 * math.pi * i / seg),
                    r * math.sin(2 * math.pi * i / seg))
                   for i in range(seg)]
        elif "size" in section:
            sx, sy = (float(v) / 2 for v in section["size"])
            pts = [(-sx, -sy), (sx, -sy), (sx, sy), (-sx, sy)]
        else:
            pts = _ccw(section["points"])
        rings.append((z, pts))
    return rings


def _loft_mesh(part: dict) -> Mesh:
    rings = _loft_rings(part)
    b = _Builder()
    grids = [[_transform(part, (x, y, z)) for x, y in pts]
             for z, pts in rings]
    count = len(grids[0])
    for lower, upper in zip(grids, grids[1:]):
        for i in range(count):
            nxt = (i + 1) % count
            b.quad(lower[i], lower[nxt], upper[nxt], upper[i])
    # Caps as fans around each end ring centroid.
    for ring, flip in ((grids[0], True), (grids[-1], False)):
        centre_local = tuple(sum(v[i] for v in ring) / len(ring)
                             for i in range(3))
        for i in range(count):
            nxt = (i + 1) % count
            if flip:
                b.tri(centre_local, ring[nxt], ring[i])
            else:
                b.tri(centre_local, ring[i], ring[nxt])
    return b.mesh


def _loft_sdf(part: dict, p: Vec) -> float:
    rings = _loft_rings(part)
    z0, z1 = rings[0][0], rings[-1][0]
    if p[2] <= z0:
        section, dz = rings[0][1], z0 - p[2]
    elif p[2] >= z1:
        section, dz = rings[-1][1], p[2] - z1
    else:
        dz = 0.0
        section = rings[-1][1]
        for (za, pa), (zb, pb) in zip(rings, rings[1:]):
            if za <= p[2] <= zb:
                t = (p[2] - za) / (zb - za) if zb > za else 0.0
                section = [(a[0] + (b[0] - a[0]) * t,
                            a[1] + (b[1] - a[1]) * t)
                           for a, b in zip(pa, pb)]
                break
    d2 = _polygon_distance(_ccw(section), p[0], p[1])
    if dz:
        return math.hypot(max(d2, 0), dz) if d2 > 0 else dz
    return d2


# ---------------------------------------------------------------- sweep


def _sweep_path(part: dict) -> list[Vec]:
    return [tuple(float(v) for v in point) for point in part["path"]]  # type: ignore[return-value]


def _tube_along_path(part: dict, path: list[Vec], radius: float,
                     closed: bool = False) -> Mesh:
    seg = int(part.get("segments", 24))
    points = list(path)
    if closed and points[0] != points[-1]:
        points.append(points[0])
    # Frames: start with any normal, then carry it along (parallel
    # transport by projection) so the tube does not twist wildly.
    tangents = []
    for i in range(len(points)):
        a = points[max(0, i - 1)]
        b = points[min(len(points) - 1, i + 1)]
        t = _sub(b, a)
        tangents.append(_scale(t, 1 / (_len(t) or 1)))
    seed = (0.0, 0.0, 1.0) if abs(tangents[0][2]) < 0.9 else (1.0, 0.0, 0.0)
    normal = _sub(seed, _scale(tangents[0], _dot(seed, tangents[0])))
    normal = _scale(normal, 1 / (_len(normal) or 1))
    b = _Builder()
    rings: list[list[Vec]] = []
    for point, tangent in zip(points, tangents):
        normal = _sub(normal, _scale(tangent, _dot(normal, tangent)))
        if _len(normal) < 1e-6:
            seed = (0.0, 1.0, 0.0) if abs(tangent[1]) < 0.9 else (1.0, 0, 0)
            normal = _sub(seed, _scale(tangent, _dot(seed, tangent)))
        normal = _scale(normal, 1 / (_len(normal) or 1))
        binormal = _cross(tangent, normal)
        ring = []
        for i in range(seg):
            ang = 2 * math.pi * i / seg
            offset = _add(_scale(normal, radius * math.cos(ang)),
                          _scale(binormal, radius * math.sin(ang)))
            ring.append(_transform(part, _add(point, offset)))
        rings.append(ring)
    for lower, upper in zip(rings, rings[1:]):
        for i in range(seg):
            nxt = (i + 1) % seg
            b.quad(lower[i], lower[nxt], upper[nxt], upper[i])
    if not closed:
        start = _transform(part, points[0])
        end = _transform(part, points[-1])
        for i in range(seg):
            nxt = (i + 1) % seg
            b.tri(start, rings[0][nxt], rings[0][i])
            b.tri(end, rings[-1][i], rings[-1][nxt])
    return b.mesh


def _sweep_mesh(part: dict) -> Mesh:
    return _tube_along_path(part, _sweep_path(part),
                            float(part["radius"]),
                            bool(part.get("closed")))


def _capped_tube_sdf(p: Vec, a: Vec, b: Vec, radius: float) -> float:
    """Tube around segment a-b with flat end caps, matching the
    analytic mesh (a pipe you cut to length, not a capsule)."""
    axis = _sub(b, a)
    length = _len(axis) or 1e-12
    direction = _scale(axis, 1 / length)
    rel = _sub(p, a)
    axial = _dot(rel, direction)
    radial = _len(_sub(rel, _scale(direction, axial)))
    d = (radial - radius, max(-axial, axial - length))
    return min(max(d), 0.0) + math.hypot(max(d[0], 0), max(d[1], 0))


def _sweep_sdf(part: dict, p: Vec) -> float:
    path = _sweep_path(part)
    pairs = list(zip(path, path[1:]))
    if part.get("closed") and len(path) > 2:
        pairs.append((path[-1], path[0]))
    return min(_capped_tube_sdf(p, a, b, float(part["radius"]))
               for a, b in pairs)


# ---------------------------------------------------------- helix and thread


def _helix_path(radius: float, height: float, turns: float,
                steps_per_turn: int = 24) -> list[Vec]:
    steps = max(8, int(turns * steps_per_turn))
    path = []
    for i in range(steps + 1):
        t = i / steps
        ang = 2 * math.pi * turns * t
        path.append((radius * math.cos(ang), radius * math.sin(ang),
                     -height / 2 + height * t))
    return path


def _helix_centreline_height(part: dict) -> float:
    # height is the total height including the wire, so the centreline
    # runs a wire diameter shorter.
    return max(0.1, float(part["height"]) - 2 * float(part["wire_radius"]))


def _helix_mesh(part: dict) -> Mesh:
    path = _helix_path(float(part["radius"]),
                       _helix_centreline_height(part),
                       float(part["turns"]))
    return _tube_along_path(part, path, float(part["wire_radius"]))


def _helix_distance(radius: float, height: float, turns: float,
                    p: Vec) -> float:
    """Approximate distance to the helix centreline. Checks the helix
    points at the same angle on nearby turns, which is where the
    closest point almost always sits."""
    def point_at(t: float) -> Vec:
        ang = 2 * math.pi * turns * t
        return (radius * math.cos(ang), radius * math.sin(ang),
                -height / 2 + height * t)

    def dist_at(t: float) -> float:
        return _len(_sub(p, point_at(max(0.0, min(1.0, t)))))

    # Start from the turn nearest the point's height and the turn
    # nearest its angle, then golden-section search each neighbourhood.
    # Checking only same-angle points makes the tube look fatter than
    # it is, which showed up as a 10 percent volume error in CSG.
    theta = math.atan2(p[1], p[0])
    if theta < 0:
        theta += 2 * math.pi
    starts = [(p[2] + height / 2) / height if height else 0.5,
              theta / (2 * math.pi * turns) if turns else 0.5]
    best = min(dist_at(0.0), dist_at(1.0))
    width = 1.0 / max(turns, 1.0)
    for start in starts:
        for offset in (-width, 0.0, width):
            lo, hi = start + offset - width / 2, start + offset + width / 2
            for _ in range(18):
                m1 = lo + 0.382 * (hi - lo)
                m2 = lo + 0.618 * (hi - lo)
                if dist_at(m1) < dist_at(m2):
                    hi = m2
                else:
                    lo = m1
            best = min(best, dist_at((lo + hi) / 2))
    return best


def _helix_sdf(part: dict, p: Vec) -> float:
    return _helix_distance(float(part["radius"]),
                           _helix_centreline_height(part),
                           float(part["turns"]), p) \
        - float(part["wire_radius"])


def _thread_params(part: dict) -> tuple[float, float, float, float]:
    radius = float(part["radius"])
    height = float(part["height"])
    pitch = float(part.get("pitch", 2.0))
    depth = float(part.get("depth", pitch * 0.6))
    return radius, height, pitch, depth


def _thread_mesh(part: dict) -> Mesh:
    radius, height, pitch, depth = _thread_params(part)
    core = dict(part, shape="cylinder", radius=radius - depth / 2,
                height=height)
    mesh = geo._cylinder_mesh(core)
    turns = height / pitch
    path = _helix_path(radius - depth / 2, max(0.1, height - depth), turns)
    ridge = _tube_along_path(part, path, depth / 2)
    mesh.add_mesh(ridge)
    return mesh


def _thread_sdf(part: dict, p: Vec) -> float:
    radius, height, pitch, depth = _thread_params(part)
    core_r = radius - depth / 2
    d = (math.hypot(p[0], p[1]) - core_r, abs(p[2]) - height / 2)
    core = min(max(d), 0.0) + math.hypot(max(d[0], 0), max(d[1], 0))
    ridge = _helix_distance(core_r, max(0.1, height - depth), height / pitch, p) - depth / 2
    return min(core, ridge)


# ---------------------------------------------------------------- gear


def _gear_outline(part: dict) -> list[tuple[float, float]]:
    teeth = int(part["teeth"])
    radius = float(part["radius"])
    depth = float(part.get("tooth_depth", radius * 0.18))
    root, tip = radius - depth / 2, radius + depth / 2
    points = []
    for tooth in range(teeth):
        base = 2 * math.pi * tooth / teeth
        step = 2 * math.pi / teeth
        for frac, r in ((0.0, root), (0.25, root), (0.4, tip),
                        (0.65, tip), (0.8, root)):
            ang = base + step * frac
            points.append((r * math.cos(ang), r * math.sin(ang)))
    return points


def _gear_mesh(part: dict) -> Mesh:
    outline = _gear_outline(part)
    return _polygon_prism_mesh(dict(part, points=outline))


def _gear_sdf(part: dict, p: Vec) -> float:
    outline = _gear_outline(part)
    d2 = _polygon_distance(outline, p[0], p[1])
    dz = abs(p[2]) - float(part["height"]) / 2
    return min(max(d2, dz), 0.0) + math.hypot(max(d2, 0), max(dz, 0))


# ---------------------------------------------------------------- text

# A tiny 3x5 block font. Rows top to bottom, '#' is a filled cell.
_FONT = {
    "A": (".#.", "#.#", "###", "#.#", "#.#"),
    "B": ("##.", "#.#", "##.", "#.#", "##."),
    "C": (".##", "#..", "#..", "#..", ".##"),
    "D": ("##.", "#.#", "#.#", "#.#", "##."),
    "E": ("###", "#..", "##.", "#..", "###"),
    "F": ("###", "#..", "##.", "#..", "#.."),
    "G": (".##", "#..", "#.#", "#.#", ".#."),
    "H": ("#.#", "#.#", "###", "#.#", "#.#"),
    "I": ("###", ".#.", ".#.", ".#.", "###"),
    "J": ("..#", "..#", "..#", "#.#", ".#."),
    "K": ("#.#", "#.#", "##.", "#.#", "#.#"),
    "L": ("#..", "#..", "#..", "#..", "###"),
    "M": ("#.#", "###", "###", "#.#", "#.#"),
    "N": ("#.#", "##.#", "#.##", "#.#", "#.#"),
    "O": (".#.", "#.#", "#.#", "#.#", ".#."),
    "P": ("##.", "#.#", "##.", "#..", "#.."),
    "Q": (".#.", "#.#", "#.#", "##.#", ".##"),
    "R": ("##.", "#.#", "##.", "#.#", "#.#"),
    "S": (".##", "#..", ".#.", "..#", "##."),
    "T": ("###", ".#.", ".#.", ".#.", ".#."),
    "U": ("#.#", "#.#", "#.#", "#.#", "###"),
    "V": ("#.#", "#.#", "#.#", "#.#", ".#."),
    "W": ("#.#", "#.#", "###", "###", "#.#"),
    "X": ("#.#", "#.#", ".#.", "#.#", "#.#"),
    "Y": ("#.#", "#.#", ".#.", ".#.", ".#."),
    "Z": ("###", "..#", ".#.", "#..", "###"),
    "0": ("###", "#.#", "#.#", "#.#", "###"),
    "1": (".#.", "##.", ".#.", ".#.", "###"),
    "2": ("##.", "..#", ".#.", "#..", "###"),
    "3": ("##.", "..#", ".#.", "..#", "##."),
    "4": ("#.#", "#.#", "###", "..#", "..#"),
    "5": ("###", "#..", "##.", "..#", "##."),
    "6": (".##", "#..", "##.", "#.#", ".#."),
    "7": ("###", "..#", ".#.", ".#.", ".#."),
    "8": (".#.", "#.#", ".#.", "#.#", ".#."),
    "9": (".#.", "#.#", ".##", "..#", "##."),
    " ": ("...", "...", "...", "...", "..."),
    "-": ("...", "...", "###", "...", "..."),
    "_": ("...", "...", "...", "...", "###"),
    ".": ("...", "...", "...", "...", ".#."),
    "!": (".#.", ".#.", ".#.", "...", ".#."),
    "?": ("##.", "..#", ".#.", "...", ".#."),
    "+": ("...", ".#.", "###", ".#.", "..."),
    "/": ("..#", "..#", ".#.", "#..", "#.."),
    ":": ("...", ".#.", "...", ".#.", "..."),
    "'": (".#.", ".#.", "...", "...", "..."),
    "(": ("..#", ".#.", ".#.", ".#.", "..#"),
    ")": ("#..", ".#.", ".#.", ".#.", "#.."),
    "#": ("#.#", "###", "#.#", "###", "#.#"),
    "*": ("#.#", ".#.", "#.#", "...", "..."),
    "=": ("...", "###", "...", "###", "..."),
    "<": ("..#", ".#.", "#..", ".#.", "..#"),
    ">": ("#..", ".#.", "..#", ".#.", "#.."),
    "&": (".#.", "#.#", ".#.", "#.#", ".##"),
    "%": ("#.#", "..#", ".#.", "#..", "#.#"),
    "$": (".##", "##.", ".#.", ".##", "##."),
    "@": (".#.", "#.#", "#.#", "#..", ".##"),
}
TEXT_CHARS = "".join(sorted(_FONT))


def _text_cells(part: dict) -> tuple[list[tuple[float, float]], float, float]:
    """Filled cell centres in local XY, plus cell size and depth."""
    text = str(part["text"]).upper()
    height = float(part.get("height", 20))
    cell = height / 5
    depth = float(part.get("depth", max(2.0, height * 0.2)))
    width = len(text) * 4 * cell - cell
    cells = []
    for n, char in enumerate(text):
        glyph = _FONT.get(char, _FONT["?"])
        for row, line in enumerate(glyph):
            for col, mark in enumerate(line[:3]):
                if mark == "#":
                    x = -width / 2 + (n * 4 + col) * cell + cell / 2
                    y = height / 2 - row * cell - cell / 2
                    cells.append((x, y))
    return cells, cell, depth


def _text_mesh(part: dict) -> Mesh:
    cells, cell, depth = _text_cells(part)
    mesh = Mesh()
    for x, y in cells:
        box = geo._box_mesh({
            "shape": "box", "size": [cell, cell, depth],
            "position": [x, y, 0]})
        mesh.add_mesh(box)
    return _transform_mesh(mesh, part)


def _text_sdf(part: dict, p: Vec) -> float:
    cells, cell, depth = _text_cells(part)
    best = float("inf")
    for x, y in cells:
        d = [abs(p[0] - x) - cell / 2, abs(p[1] - y) - cell / 2,
             abs(p[2]) - depth / 2]
        outside = _len(tuple(max(v, 0.0) for v in d))  # type: ignore[arg-type]
        best = min(best, outside + min(max(d), 0.0))
    return best


# ------------------------------------------------- convex hull, chamfered box


def _convex_hull_mesh(part: dict, points: list[Vec]) -> Mesh:
    """Hull by supporting planes. Fine for the point counts agents use
    (capped in validation), and exact for boxes with cut corners."""
    unique = list(dict.fromkeys(
        (round(x, 6), round(y, 6), round(z, 6)) for x, y, z in points))
    centre = tuple(sum(p[i] for p in unique) / len(unique) for i in range(3))
    planes: dict[tuple, tuple[Vec, float]] = {}
    for i in range(len(unique)):
        for j in range(i + 1, len(unique)):
            for k in range(j + 1, len(unique)):
                a, b, c = unique[i], unique[j], unique[k]
                normal = _cross(_sub(b, a), _sub(c, a))
                length = _len(normal)
                if length < 1e-9:
                    continue
                normal = _scale(normal, 1 / length)
                dist = _dot(normal, a)
                if _dot(normal, centre) > dist:
                    normal = _scale(normal, -1)
                    dist = -dist
                if all(_dot(normal, p) <= dist + 1e-6 for p in unique):
                    key = tuple(round(v, 4) for v in normal) \
                        + (round(dist, 4),)
                    planes[key] = (normal, dist)
    builder = _Builder()
    for normal, dist in planes.values():
        face = [p for p in unique if abs(_dot(normal, p) - dist) < 1e-5]
        if len(face) < 3:
            continue
        face_centre = tuple(sum(p[i] for p in face) / len(face)
                            for i in range(3))
        seed = _sub(face[0], face_centre)
        u = _scale(seed, 1 / (_len(seed) or 1))
        v = _cross(normal, u)
        face.sort(key=lambda p: math.atan2(
            _dot(_sub(p, face_centre), v), _dot(_sub(p, face_centre), u)))
        world = [_transform(part, p) for p in face]
        for n in range(1, len(world) - 1):
            builder.tri(world[0], world[n], world[n + 1])
    return builder.mesh


def _hull_mesh(part: dict) -> Mesh:
    points = [tuple(float(v) for v in p) for p in part["points"]]
    return _convex_hull_mesh(part, points)  # type: ignore[arg-type]


def _hull_sdf(part: dict, p: Vec) -> float:
    # Approximate: distance to the hull mesh surface, signed by ray cast.
    mesh = _hull_mesh({**part, "position": [0, 0, 0],
                       "rotation_deg": [0, 0, 0], "scale": [1, 1, 1]})
    return _mesh_signed_distance(mesh, p)


def _chamfered_box_points(part: dict) -> list[Vec]:
    half = [float(s) / 2 for s in part["size"]]
    c = min(float(part.get("chamfer", 2)), min(half) * 0.99)
    points = []
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        for sign in (-1, 1):
            for su in (-1, 1):
                for sv in (-1, 1):
                    point = [0.0, 0.0, 0.0]
                    point[axis] = sign * half[axis]
                    point[u] = su * (half[u] - c)
                    point[v] = sv * (half[v] - c)
                    points.append(tuple(point))
    return points  # type: ignore[return-value]


def _chamfered_box_mesh(part: dict) -> Mesh:
    return _convex_hull_mesh(part, _chamfered_box_points(part))


def _chamfered_box_sdf(part: dict, p: Vec) -> float:
    half = [float(s) / 2 for s in part["size"]]
    c = min(float(part.get("chamfer", 2)), min(half) * 0.99)
    d = [abs(p[i]) - half[i] for i in range(3)]
    box = min(max(d), 0.0) + _len(tuple(max(v, 0.0) for v in d))  # type: ignore[arg-type]
    # Corner cut planes: |x|+|y|+|z| style cuts at each corner, plus
    # edge cuts. The tightest plane wins.
    cuts = [box]
    for a, b in ((0, 1), (0, 2), (1, 2)):
        limit = half[a] + half[b] - c
        cuts.append((abs(p[a]) + abs(p[b]) - limit) / math.sqrt(2))
    return max(cuts)


# ------------------------------------------------------------ imported mesh

_MESH_CACHE: dict = {}


def read_mesh_file(path: str) -> Mesh:
    """Read an STL, OBJ, or ASCII PLY file into a welded Mesh."""
    stamp = (path, os.path.getmtime(path), os.path.getsize(path))
    if stamp in _MESH_CACHE:
        cached = _MESH_CACHE[stamp]
        out = Mesh(list(cached.vertices), list(cached.triangles),
                   list(cached.face_colors))
        return out
    lower = path.lower()
    if lower.endswith(".obj"):
        mesh = _read_obj(path)
    elif lower.endswith(".ply"):
        mesh = _read_ply(path)
    else:
        mesh = _read_stl(path)
    _MESH_CACHE[stamp] = mesh
    return Mesh(list(mesh.vertices), list(mesh.triangles),
                list(mesh.face_colors))


def _weld(triangles: list[tuple[Vec, Vec, Vec]]) -> Mesh:
    mesh = Mesh()
    index: dict[tuple[int, int, int], int] = {}
    for tri in triangles:
        ids = []
        for v in tri:
            key = (round(v[0] * 1e6), round(v[1] * 1e6),
                   round(v[2] * 1e6))
            if key not in index:
                index[key] = len(mesh.vertices)
                mesh.vertices.append(v)
            ids.append(index[key])
        if len(set(ids)) == 3:
            mesh.triangles.append((ids[0], ids[1], ids[2]))
    mesh.face_colors = [None] * len(mesh.triangles)
    return mesh


def _read_stl(path: str) -> Mesh:
    with open(path, "rb") as fh:
        data = fh.read()
    triangles: list[tuple[Vec, Vec, Vec]] = []
    is_binary = len(data) >= 84
    if is_binary:
        count = struct.unpack_from("<I", data, 80)[0]
        is_binary = len(data) == 84 + count * 50
    if is_binary:
        offset = 84
        for _ in range(count):
            values = struct.unpack_from("<12fH", data, offset)
            offset += 50
            triangles.append((
                (values[3], values[4], values[5]),
                (values[6], values[7], values[8]),
                (values[9], values[10], values[11]),
            ))
    else:
        verts: list[Vec] = []
        for line in data.decode("utf-8", "replace").splitlines():
            parts = line.split()
            if len(parts) == 4 and parts[0] == "vertex":
                verts.append((float(parts[1]), float(parts[2]),
                              float(parts[3])))
                if len(verts) == 3:
                    triangles.append((verts[0], verts[1], verts[2]))
                    verts = []
    if not triangles:
        raise ValueError(f"no triangles found in {path}")
    return _weld(triangles)


def _read_obj(path: str) -> Mesh:
    vertices: list[Vec] = []
    triangles: list[tuple[Vec, Vec, Vec]] = []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "v" and len(parts) >= 4:
                vertices.append((float(parts[1]), float(parts[2]),
                                 float(parts[3])))
            elif parts[0] == "f" and len(parts) >= 4:
                ids = []
                for token in parts[1:]:
                    raw = int(token.split("/")[0])
                    ids.append(raw - 1 if raw > 0
                               else len(vertices) + raw)
                for n in range(1, len(ids) - 1):
                    triangles.append((vertices[ids[0]],
                                      vertices[ids[n]],
                                      vertices[ids[n + 1]]))
    if not triangles:
        raise ValueError(f"no faces found in {path}")
    return _weld(triangles)


def _read_ply(path: str) -> Mesh:
    with open(path, encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    if not lines or lines[0].strip() != "ply":
        raise ValueError(f"{path} is not a PLY file")
    if any("format binary" in line for line in lines[:20]):
        raise ValueError("binary PLY is not supported yet, use ASCII PLY, "
                         "STL, or OBJ")
    vertex_count = face_count = 0
    header_end = 0
    for n, line in enumerate(lines):
        parts = line.split()
        if len(parts) == 3 and parts[:2] == ["element", "vertex"]:
            vertex_count = int(parts[2])
        elif len(parts) == 3 and parts[:2] == ["element", "face"]:
            face_count = int(parts[2])
        elif line.strip() == "end_header":
            header_end = n + 1
            break
    vertices = []
    for line in lines[header_end:header_end + vertex_count]:
        parts = line.split()
        vertices.append((float(parts[0]), float(parts[1]),
                         float(parts[2])))
    triangles = []
    for line in lines[header_end + vertex_count:
                      header_end + vertex_count + face_count]:
        parts = line.split()
        ids = [int(v) for v in parts[1:1 + int(parts[0])]]
        for n in range(1, len(ids) - 1):
            triangles.append((vertices[ids[0]], vertices[ids[n]],
                              vertices[ids[n + 1]]))
    if not triangles:
        raise ValueError(f"no faces found in {path}")
    return _weld(triangles)


def _mesh_path(part: dict) -> str:
    path = str(part.get("file") or part.get("path") or "")
    base = part.get("_base_dir")
    if base and path and not os.path.isabs(path):
        return os.path.join(str(base), path)
    return path


def _imported_mesh(part: dict) -> Mesh:
    return _transform_mesh(read_mesh_file(_mesh_path(part)), part)


def _point_triangle_distance(p: Vec, a: Vec, b: Vec, c: Vec) -> float:
    ab, ac, ap = _sub(b, a), _sub(c, a), _sub(p, a)
    d1, d2 = _dot(ab, ap), _dot(ac, ap)
    if d1 <= 0 and d2 <= 0:
        return _len(ap)
    bp = _sub(p, b)
    d3, d4 = _dot(ab, bp), _dot(ac, bp)
    if d3 >= 0 and d4 <= d3:
        return _len(bp)
    vc = d1 * d4 - d3 * d2
    if vc <= 0 and d1 >= 0 and d3 <= 0:
        t = d1 / (d1 - d3)
        return _len(_sub(p, _add(a, _scale(ab, t))))
    cp = _sub(p, c)
    d5, d6 = _dot(ab, cp), _dot(ac, cp)
    if d6 >= 0 and d5 <= d6:
        return _len(cp)
    vb = d5 * d2 - d1 * d6
    if vb <= 0 and d2 >= 0 and d6 <= 0:
        t = d2 / (d2 - d6)
        return _len(_sub(p, _add(a, _scale(ac, t))))
    va = d3 * d6 - d5 * d4
    if va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
        t = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return _len(_sub(p, _add(b, _scale(_sub(c, b), t))))
    normal = _cross(ab, ac)
    return abs(_dot(ap, normal)) / (_len(normal) or 1)


def _mesh_signed_distance(mesh: Mesh, p: Vec) -> float:
    best = float("inf")
    crossings = 0
    for tri in mesh.triangles:
        a, b, c = (mesh.vertices[i] for i in tri)
        best = min(best, _point_triangle_distance(p, a, b, c))
        # Ray cast in +x for the sign (Moller-Trumbore, simplified).
        e1, e2 = _sub(b, a), _sub(c, a)
        direction = (1.0, 0.0, 0.0)
        h = _cross(direction, e2)
        det = _dot(e1, h)
        if abs(det) < 1e-12:
            continue
        inv = 1 / det
        s = _sub(p, a)
        u = inv * _dot(s, h)
        if u < 0 or u > 1:
            continue
        q = _cross(s, e1)
        v = inv * _dot(direction, q)
        if v < 0 or u + v > 1:
            continue
        if inv * _dot(e2, q) > 1e-9:
            crossings += 1
    return -best if crossings % 2 == 1 else best


def _imported_sdf(part: dict, p: Vec) -> float:
    mesh = read_mesh_file(_mesh_path(part))
    return _mesh_signed_distance(mesh, p)


# ---------------------------------------------------------------- register

BUILDERS = {
    "ellipsoid": _ellipsoid_mesh,
    "polygon_prism": _polygon_prism_mesh,
    "extrusion": _polygon_prism_mesh,
    "revolve": _revolve_mesh,
    "loft": _loft_mesh,
    "sweep": _sweep_mesh,
    "helix": _helix_mesh,
    "spring": _helix_mesh,
    "thread": _thread_mesh,
    "gear": _gear_mesh,
    "text": _text_mesh,
    "convex_hull": _hull_mesh,
    "chamfered_box": _chamfered_box_mesh,
    "mesh": _imported_mesh,
}

SDFS = {
    "ellipsoid": _ellipsoid_sdf,
    "polygon_prism": _polygon_prism_sdf,
    "extrusion": _polygon_prism_sdf,
    "revolve": _revolve_sdf,
    "loft": _loft_sdf,
    "sweep": _sweep_sdf,
    "helix": _helix_sdf,
    "spring": _helix_sdf,
    "thread": _thread_sdf,
    "gear": _gear_sdf,
    "text": _text_sdf,
    "convex_hull": _hull_sdf,
    "chamfered_box": _chamfered_box_sdf,
    "mesh": _imported_sdf,
}


def register() -> None:
    geo._EXTRA_BUILDERS.update(BUILDERS)
    geo._EXTRA_SDF.update(SDFS)
    geo.SHAPES = tuple(geo._BUILDERS) + tuple(BUILDERS)
