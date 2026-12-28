"""Mesh generation for AgentCAD.

Two paths:
- Analytic: crisp triangulated primitives (add-only models).
- SDF + marching tetrahedra: real add/subtract/intersect CSG, resolution
  limited. Used automatically when a model contains subtract/intersect parts.

Coordinates: millimetres, Z up, part ``position`` is the part centre.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

Vec = tuple[float, float, float]


def _add(a: Vec, b: Vec) -> Vec:
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _sub(a: Vec, b: Vec) -> Vec:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _scale(a: Vec, s: float) -> Vec:
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a: Vec, b: Vec) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1],
            a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def _len(a: Vec) -> float:
    return math.sqrt(_dot(a, a))


def rotation_matrix(deg: Vec) -> tuple[Vec, Vec, Vec]:
    """Euler XYZ rotation (degrees), returned as rows."""
    rx, ry, rz = (math.radians(d) for d in deg)
    cx, sx, cy, sy, cz, sz = (math.cos(rx), math.sin(rx), math.cos(ry),
                              math.sin(ry), math.cos(rz), math.sin(rz))
    # R = Rz * Ry * Rx
    return (
        (cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx),
        (sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx),
        (-sy, cy * sx, cy * cx),
    )


def apply_rot(m: tuple[Vec, Vec, Vec], v: Vec) -> Vec:
    return (_dot(m[0], v), _dot(m[1], v), _dot(m[2], v))


def apply_rot_transpose(m: tuple[Vec, Vec, Vec], v: Vec) -> Vec:
    return (m[0][0] * v[0] + m[1][0] * v[1] + m[2][0] * v[2],
            m[0][1] * v[0] + m[1][1] * v[1] + m[2][1] * v[2],
            m[0][2] * v[0] + m[1][2] * v[1] + m[2][2] * v[2])


@dataclass
class Mesh:
    vertices: list[Vec] = field(default_factory=list)
    triangles: list[tuple[int, int, int]] = field(default_factory=list)
    # Optional per-triangle colour as (r, g, b) floats 0..1, or None.
    face_colors: list[tuple[float, float, float] | None] = field(
        default_factory=list)

    def add_mesh(self, other: "Mesh") -> None:
        base = len(self.vertices)
        self.vertices.extend(other.vertices)
        self.triangles.extend((a + base, b + base, c + base)
                               for a, b, c in other.triangles)
        colors = list(other.face_colors)
        if len(colors) < len(other.triangles):
            colors.extend([None] * (len(other.triangles) - len(colors)))
        self.face_colors.extend(colors[:len(other.triangles)])

    def bbox(self) -> tuple[Vec, Vec]:
        xs = [v[0] for v in self.vertices]
        ys = [v[1] for v in self.vertices]
        zs = [v[2] for v in self.vertices]
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))

    def dimensions(self) -> Vec:
        lo, hi = self.bbox()
        return _sub(hi, lo)

    def signed_volume(self) -> float:
        total = 0.0
        for a, b, c in self.triangles:
            va, vb, vc = self.vertices[a], self.vertices[b], self.vertices[c]
            total += _dot(va, _cross(vb, vc)) / 6.0
        return total

    def surface_area(self) -> float:
        total = 0.0
        for a, b, c in self.triangles:
            va, vb, vc = self.vertices[a], self.vertices[b], self.vertices[c]
            total += _len(_cross(_sub(vb, va), _sub(vc, va))) / 2.0
        return total

    def triangle_normal(self, tri: tuple[int, int, int]) -> Vec:
        va, vb, vc = (self.vertices[i] for i in tri)
        n = _cross(_sub(vb, va), _sub(vc, va))
        length = _len(n)
        return _scale(n, 1.0 / length) if length else (0.0, 0.0, 0.0)


class _Builder:
    def __init__(self) -> None:
        self.mesh = Mesh()
        self._index: dict[tuple[int, int, int], int] = {}

    def vertex(self, v: Vec) -> int:
        key = (round(v[0] * 1e6), round(v[1] * 1e6), round(v[2] * 1e6))
        idx = self._index.get(key)
        if idx is None:
            idx = len(self.mesh.vertices)
            self._index[key] = idx
            self.mesh.vertices.append(v)
        return idx

    def tri(self, a: Vec, b: Vec, c: Vec) -> None:
        ia, ib, ic = self.vertex(a), self.vertex(b), self.vertex(c)
        if len({ia, ib, ic}) == 3:
            self.mesh.triangles.append((ia, ib, ic))

    def quad(self, a: Vec, b: Vec, c: Vec, d: Vec) -> None:
        self.tri(a, b, c)
        self.tri(a, c, d)


def part_scale(part: dict) -> Vec:
    scale = part.get("scale", (1, 1, 1))
    if isinstance(scale, (int, float)):
        return (float(scale),) * 3  # type: ignore[return-value]
    return tuple(float(v) for v in scale)  # type: ignore[return-value]


def _transform(part: dict, local: Vec) -> Vec:
    scale = part_scale(part)
    scaled = (local[0] * scale[0], local[1] * scale[1],
              local[2] * scale[2])
    m = rotation_matrix(tuple(part.get("rotation_deg", (0, 0, 0))))
    return _add(apply_rot(m, scaled), tuple(part.get("position", (0, 0, 0))))


def compose_rotation_deg(outer: Vec, inner: Vec) -> Vec:
    """Euler XYZ degrees for applying inner rotation then outer."""
    mo = rotation_matrix(outer)
    mi = rotation_matrix(inner)
    # R = Mo * Mi, rows of R are Mo rows applied to Mi columns.
    r = tuple(tuple(sum(mo[i][k] * mi[k][j] for k in range(3))
                    for j in range(3)) for i in range(3))
    # R = Rz * Ry * Rx, so R[2][0] = -sin(ry).
    ry = math.asin(max(-1.0, min(1.0, -r[2][0])))
    if abs(math.cos(ry)) > 1e-6:
        rx = math.atan2(r[2][1], r[2][2])
        rz = math.atan2(r[1][0], r[0][0])
    else:
        rx = math.atan2(-r[1][2], r[1][1])
        rz = 0.0
    return (math.degrees(rx), math.degrees(ry), math.degrees(rz))


def parse_color(value: object) -> tuple[float, float, float] | None:
    """'#rrggbb' or [r, g, b] 0..255 (or 0..1) to (r, g, b) floats."""
    if isinstance(value, str) and len(value) == 7 and value[0] == "#":
        try:
            return tuple(int(value[i:i + 2], 16) / 255.0
                         for i in (1, 3, 5))  # type: ignore[return-value]
        except ValueError:
            return None
    if isinstance(value, (list, tuple)) and len(value) == 3:
        vals = [float(v) for v in value]
        if max(vals) > 1.0:
            vals = [v / 255.0 for v in vals]
        return (vals[0], vals[1], vals[2])
    return None


def _box_mesh(part: dict) -> Mesh:
    sx, sy, sz = (s / 2 for s in part["size"])
    corners = [(x, y, z) for z in (-sz, sz) for y in (-sy, sy) for x in (-sx, sx)]
    # index: z*4 + y*2 + x  (each 0/1)
    faces = [
        (0, 2, 3, 1),  # bottom -z
        (4, 5, 7, 6),  # top +z
        (0, 1, 5, 4),  # front -y
        (2, 6, 7, 3),  # back +y
        (0, 4, 6, 2),  # left -x
        (1, 3, 7, 5),  # right +x
    ]
    b = _Builder()
    pts = [_transform(part, c) for c in corners]
    for a, bb, c, d in faces:
        b.quad(pts[a], pts[bb], pts[c], pts[d])
    return b.mesh


def _rounded_box_mesh(part: dict) -> Mesh:
    size = part["size"]
    half = tuple(s / 2 for s in size)
    r = min(float(part.get("radius", 2.0)), min(half))
    inner = tuple(h - r for h in half)
    seg = int(part.get("segments", 10))
    b = _Builder()

    def surface(p: Vec) -> Vec:
        q = tuple(max(-inner[i], min(inner[i], p[i])) for i in range(3))
        d = _sub(p, q)
        length = _len(d)
        if length < 1e-9:
            return _transform(part, p)
        return _transform(part, _add(q, _scale(d, r / length)))

    # Six faces, each a grid over the full box face, projected to rounded surface.
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        for sign in (-1, 1):
            grid: list[list[Vec]] = []
            for j in range(seg + 1):
                row = []
                for i in range(seg + 1):
                    p = [0.0, 0.0, 0.0]
                    p[axis] = sign * half[axis]
                    p[u] = -half[u] + 2 * half[u] * i / seg
                    p[v] = -half[v] + 2 * half[v] * j / seg
                    row.append(surface(tuple(p)))  # type: ignore[arg-type]
                grid.append(row)
            for j in range(seg):
                for i in range(seg):
                    a, bb = grid[j][i], grid[j][i + 1]
                    c, d = grid[j + 1][i + 1], grid[j + 1][i]
                    # Winding chosen so normals point away from centre.
                    if (axis, sign) in ((0, 1), (1, -1), (2, 1)):
                        b.quad(a, bb, c, d)
                    else:
                        b.quad(a, d, c, bb)
    return b.mesh


def _lathe_mesh(part: dict, profile: list[tuple[float, float]],
                segments: int) -> Mesh:
    """Revolve (radius, z) profile around Z. Profile runs bottom to top;
    radius 0 entries become poles."""
    b = _Builder()
    rings: list[list[Vec]] = []
    for radius, z in profile:
        if radius <= 1e-9:
            rings.append([_transform(part, (0.0, 0.0, z))])
        else:
            rings.append([
                _transform(part, (radius * math.cos(2 * math.pi * i / segments),
                                  radius * math.sin(2 * math.pi * i / segments), z))
                for i in range(segments)
            ])
    for lower, upper in zip(rings, rings[1:]):
        if len(lower) == 1 and len(upper) > 1:
            for i in range(segments):
                b.tri(lower[0], upper[(i + 1) % segments], upper[i])
        elif len(upper) == 1 and len(lower) > 1:
            for i in range(segments):
                b.tri(lower[i], lower[(i + 1) % segments], upper[0])
        elif len(lower) > 1 and len(upper) > 1:
            for i in range(segments):
                nxt = (i + 1) % segments
                b.quad(lower[i], lower[nxt], upper[nxt], upper[i])
    return b.mesh


def _cylinder_mesh(part: dict) -> Mesh:
    r, h = float(part["radius"]), float(part["height"])
    seg = int(part.get("segments", 48))
    return _lathe_mesh(part, [(0, -h / 2), (r, -h / 2), (r, h / 2), (0, h / 2)], seg)


def _cone_mesh(part: dict) -> Mesh:
    rb = float(part.get("radius_bottom", part.get("radius", 5)))
    rt = float(part.get("radius_top", 0))
    h = float(part["height"])
    seg = int(part.get("segments", 48))
    return _lathe_mesh(part, [(0, -h / 2), (rb, -h / 2), (rt, h / 2), (0, h / 2)], seg)


def _sphere_mesh(part: dict) -> Mesh:
    r = float(part["radius"])
    seg = int(part.get("segments", 48))
    rings = max(8, seg // 2)
    profile = []
    for j in range(rings + 1):
        phi = -math.pi / 2 + math.pi * j / rings
        profile.append((r * math.cos(phi), r * math.sin(phi)))
    return _lathe_mesh(part, profile, seg)


def _capsule_mesh(part: dict) -> Mesh:
    r = float(part["radius"])
    h = float(part["height"])  # cylindrical mid-section length
    seg = int(part.get("segments", 48))
    rings = max(6, seg // 4)
    profile: list[tuple[float, float]] = []
    for j in range(rings + 1):  # bottom hemisphere
        phi = -math.pi / 2 + (math.pi / 2) * j / rings
        profile.append((r * math.cos(phi), -h / 2 + r * math.sin(phi)))
    for j in range(1, rings + 1):  # top hemisphere
        phi = (math.pi / 2) * j / rings
        profile.append((r * math.cos(phi), h / 2 + r * math.sin(phi)))
    return _lathe_mesh(part, profile, seg)


def _torus_mesh(part: dict) -> Mesh:
    major = float(part["major_radius"])
    minor = float(part["minor_radius"])
    seg = int(part.get("segments", 64))
    rings = max(12, seg // 2)
    b = _Builder()
    grid: list[list[Vec]] = []
    for j in range(rings):
        theta = 2 * math.pi * j / rings
        row = []
        for i in range(seg):
            phi = 2 * math.pi * i / seg
            ring_r = major + minor * math.cos(theta)
            row.append(_transform(part, (ring_r * math.cos(phi),
                                         ring_r * math.sin(phi),
                                         minor * math.sin(theta))))
        grid.append(row)
    for j in range(rings):
        for i in range(seg):
            a = grid[j][i]
            bb = grid[j][(i + 1) % seg]
            c = grid[(j + 1) % rings][(i + 1) % seg]
            d = grid[(j + 1) % rings][i]
            b.quad(a, bb, c, d)
    return b.mesh


def _wedge_mesh(part: dict) -> Mesh:
    """Triangular prism: right triangle in XZ, extruded along Y."""
    sx, sy, sz = (s / 2 for s in part["size"])
    # Triangle corners (x, z): (-sx,-sz), (sx,-sz), (-sx,sz)
    tri = [(-sx, -sz), (sx, -sz), (-sx, sz)]
    front = [_transform(part, (x, -sy, z)) for x, z in tri]
    back = [_transform(part, (x, sy, z)) for x, z in tri]
    b = _Builder()
    b.tri(front[0], front[1], front[2])
    b.tri(back[0], back[2], back[1])
    for i in range(3):
        nxt = (i + 1) % 3
        b.quad(front[i], back[i], back[nxt], front[nxt])
    return b.mesh


def _tube_mesh(part: dict) -> Mesh:
    """Hollow cylinder (pipe, ring, spacer). Wall is outer minus inner."""
    outer = float(part["outer_radius"])
    inner = float(part["inner_radius"])
    h = float(part["height"])
    seg = int(part.get("segments", 48))
    profile = [(inner, -h / 2), (outer, -h / 2), (outer, h / 2),
               (inner, h / 2), (inner, -h / 2)]
    return _lathe_mesh(part, profile, seg)


def _hex_prism_mesh(part: dict) -> Mesh:
    """Six sided prism for nuts, bolt heads and knobs. radius is the
    distance from centre to a corner."""
    r, h = float(part["radius"]), float(part["height"])
    return _lathe_mesh(part, [(0, -h / 2), (r, -h / 2), (r, h / 2),
                              (0, h / 2)], 6)


def _pyramid_mesh(part: dict) -> Mesh:
    """Rectangular pyramid, apex centred over the base."""
    sx, sy, sz = (s / 2 for s in part["size"])
    corners = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz),
               (-sx, sy, -sz)]
    apex = (0.0, 0.0, sz)
    pts = [_transform(part, c) for c in corners]
    top = _transform(part, apex)
    b = _Builder()
    b.quad(pts[0], pts[3], pts[2], pts[1])  # base, normal down
    for i in range(4):
        b.tri(pts[i], pts[(i + 1) % 4], top)
    return b.mesh


_BUILDERS = {
    "box": _box_mesh,
    "rounded_box": _rounded_box_mesh,
    "cylinder": _cylinder_mesh,
    "cone": _cone_mesh,
    "sphere": _sphere_mesh,
    "capsule": _capsule_mesh,
    "torus": _torus_mesh,
    "wedge": _wedge_mesh,
    "tube": _tube_mesh,
    "hex_prism": _hex_prism_mesh,
    "pyramid": _pyramid_mesh,
}


def expand_parts(parts: list[dict]) -> list[dict]:
    """Expand repeat blocks into plain parts.

    A part may carry repeat: {count, spacing}. Copy 0 stays where the
    part is, copy 1 is offset by spacing, and so on. This saves an agent
    from writing out ten identical screw holes by hand and getting one
    of them wrong.
    """
    expanded: list[dict] = []
    for part in parts:
        repeat = part.get("repeat")
        copies: list[dict] = []
        if not isinstance(repeat, dict):
            copies.append(dict(part))
        else:
            count = int(repeat.get("count", 1))
            spacing = repeat.get("spacing", (0, 0, 0))
            base = tuple(part.get("position", (0, 0, 0)))
            step_deg = float(repeat.get("step_deg", 0) or 0)
            axis = str(repeat.get("axis", "z")).lower()
            axis_i = "xyz".index(axis) if axis in ("x", "y", "z") else 2
            center = tuple(repeat.get("center", (0, 0, 0)))
            for i in range(count):
                copy = {k: v for k, v in part.items() if k != "repeat"}
                copy["name"] = f"{part.get('name', 'part')}-{i + 1}" \
                    if count > 1 else part.get("name", "part")
                pos = [base[j] + float(spacing[j]) * i for j in range(3)]
                if step_deg:
                    # Polar array: rotate the copy around an axis through
                    # center, and turn the part itself by the same step.
                    ang = math.radians(step_deg * i)
                    u, v = (axis_i + 1) % 3, (axis_i + 2) % 3
                    du, dv = pos[u] - center[u], pos[v] - center[v]
                    pos[u] = center[u] + du * math.cos(ang) \
                        - dv * math.sin(ang)
                    pos[v] = center[v] + du * math.sin(ang) \
                        + dv * math.cos(ang)
                    rot = list(copy.get("rotation_deg", (0, 0, 0)))
                    rot[axis_i] = float(rot[axis_i]) + step_deg * i
                    copy["rotation_deg"] = rot
                copy["position"] = pos
                copies.append(copy)
        for copy in copies:
            mirror = copy.pop("mirror", None)
            expanded.append(copy)
            if mirror in ("x", "y", "z"):
                # A mirrored twin across the named plane through origin.
                twin = dict(copy)
                twin["name"] = f"{copy.get('name', 'part')}-mirror"
                axis_i = "xyz".index(mirror)
                pos = list(copy.get("position", (0, 0, 0)))
                pos[axis_i] = -float(pos[axis_i])
                twin["position"] = pos
                scale = list(part_scale(copy))
                scale[axis_i] = -scale[axis_i]
                twin["scale"] = scale
                expanded.append(twin)
    return expanded

SHAPES = tuple(_BUILDERS)

# Extra shapes register themselves here at import time (see advanced.py).
_EXTRA_BUILDERS: dict = {}
_EXTRA_SDF: dict = {}


def part_mesh(part: dict) -> Mesh:
    builder = _BUILDERS.get(part["shape"]) or _EXTRA_BUILDERS[part["shape"]]
    mesh = builder(part)
    scale = part_scale(part)
    if scale[0] * scale[1] * scale[2] < 0:
        # Mirrored part: flip winding back so normals point outward.
        mesh.triangles = [(a, c, b) for a, b, c in mesh.triangles]
    color = parse_color(part.get("color"))
    if color is not None:
        mesh.face_colors = [color] * len(mesh.triangles)
    elif len(mesh.face_colors) < len(mesh.triangles):
        mesh.face_colors.extend(
            [None] * (len(mesh.triangles) - len(mesh.face_colors)))
    return mesh


def part_bbox(part: dict) -> tuple[Vec, Vec]:
    return part_mesh(part).bbox()


# ---------------------------------------------------------------- SDF / CSG

def _sdf_local(part: dict, p: Vec) -> float:
    shape = part["shape"]
    x, y, z = p
    if shape in ("box", "rounded_box"):
        r = float(part.get("radius", 0)) if shape == "rounded_box" else 0.0
        half = [s / 2 - r for s in part["size"]]
        d = [abs(p[i]) - half[i] for i in range(3)]
        outside = _len(tuple(max(v, 0.0) for v in d))  # type: ignore[arg-type]
        inside = min(max(d), 0.0)
        return outside + inside - r
    if shape == "sphere":
        return _len(p) - float(part["radius"])
    if shape == "cylinder":
        r, h = float(part["radius"]), float(part["height"]) / 2
        d = (math.hypot(x, y) - r, abs(z) - h)
        return min(max(d), 0.0) + math.hypot(max(d[0], 0), max(d[1], 0))
    if shape == "capsule":
        r, h = float(part["radius"]), float(part["height"]) / 2
        cz = max(-h, min(h, z))
        return _len((x, y, z - cz)) - r
    if shape == "torus":
        q = (math.hypot(x, y) - float(part["major_radius"]), z)
        return math.hypot(*q) - float(part["minor_radius"])
    if shape == "cone":
        # Approximate frustum SDF (exact on the sloped wall / caps near axis).
        rb = float(part.get("radius_bottom", part.get("radius", 5)))
        rt = float(part.get("radius_top", 0))
        h = float(part["height"])
        t = max(0.0, min(1.0, (z + h / 2) / h)) if h else 0.0
        radius_at = rb + (rt - rb) * t
        radial = math.hypot(x, y) - radius_at
        cap = abs(z) - h / 2
        slope = math.hypot(h, rb - rt) / h if h else 1.0
        return max(radial / slope, cap)
    if shape == "tube":
        outer = float(part["outer_radius"])
        inner = float(part["inner_radius"])
        h = float(part["height"]) / 2
        radial = math.hypot(x, y)
        # Distance to the rectangular ring cross section.
        dx = max(inner - radial, radial - outer)
        dz = abs(z) - h
        return min(max(dx, dz), 0.0) + math.hypot(max(dx, 0), max(dz, 0))
    if shape == "hex_prism":
        r = float(part["radius"])
        h = float(part["height"]) / 2
        # Hexagon with a corner on +x, matching the analytic mesh.
        px, py = abs(x), abs(y)
        hex_d = max(px * 0.8660254 + py * 0.5, py) - r * 0.8660254
        dz = abs(z) - h
        return min(max(hex_d, dz), 0.0) + math.hypot(max(hex_d, 0),
                                                      max(dz, 0))
    if shape == "pyramid":
        sx, sy, sz = (s / 2 for s in part["size"])
        # Approximate: three planes (base and the two sloping pairs).
        side_x = (abs(x) / sx + z / (2 * sz) - 0.5) * sx if sx else 0.0
        side_y = (abs(y) / sy + z / (2 * sz) - 0.5) * sy if sy else 0.0
        return max(-z - sz, side_x, side_y)
    if shape == "wedge":
        sx, sy, sz = (s / 2 for s in part["size"])
        # Half-planes: bottom, back, hypotenuse from (sx,-sz) to (-sx,sz)
        hyp = ((x - sx) * sz + (z + sz) * sx) / math.hypot(sx, sz) * 1.0
        # Normalise hypotenuse plane properly:
        # line through (sx,-sz) direction (-2sx, 2sz); distance:
        hyp = ((z + sz) * sx + (x - sx) * sz) / math.hypot(sx, sz)
        return max(-z - sz, -x - sx, hyp, abs(y) - sy)
    if shape in _EXTRA_SDF:
        return _EXTRA_SDF[shape](part, p)
    raise ValueError(f"unknown shape {shape!r}")


def _prepare(parts: list[dict]) -> list[tuple]:
    return [(part, rotation_matrix(tuple(part.get("rotation_deg", (0, 0, 0)))),
             tuple(part.get("position", (0, 0, 0)))) for part in parts]


def _smooth_min(a: float, b: float, k: float) -> float:
    """Polynomial smooth minimum. Blends two solids with a fillet-like
    neck of radius about k where they meet."""
    if k <= 0:
        return min(a, b)
    h = max(0.0, min(1.0, 0.5 + 0.5 * (b - a) / k))
    return b * (1 - h) + a * h - k * h * (1 - h)


def part_sdf(part: dict, m: tuple, pos: Vec, point: Vec) -> float:
    """Signed distance to one part, with scale and modifiers applied.

    Modifiers (all in mm, all optional):
    - rounding: grows the part and rounds every edge by this radius.
    - offset: grows (positive) or shrinks (negative) the part.
    - hollow: turns a solid into a shell of this wall thickness,
      keeping the outer surface where it was.
    """
    local = apply_rot_transpose(m, _sub(point, pos))
    scale = part_scale(part)
    if scale != (1.0, 1.0, 1.0):
        local = (local[0] / scale[0], local[1] / scale[1],
                 local[2] / scale[2])
        d = _sdf_local(part, local) * min(abs(s) for s in scale)
    else:
        d = _sdf_local(part, local)
    d -= float(part.get("rounding", 0) or 0)
    d -= float(part.get("offset", 0) or 0)
    hollow = float(part.get("hollow", 0) or 0)
    if hollow > 0:
        d = abs(d + hollow / 2) - hollow / 2
    return d


def _sdf_prepared(prepared: list[tuple], point: Vec) -> float:
    result: float | None = None
    for part, m, pos in prepared:
        d = part_sdf(part, m, pos, point)
        op = part.get("op", "add")
        smooth = float(part.get("smooth", 0) or 0)
        if result is None:
            result = d if op == "add" else float("inf")
        elif op == "add":
            result = _smooth_min(result, d, smooth)
        elif op == "subtract":
            result = -_smooth_min(-result, d, smooth)
        elif op == "intersect":
            result = -_smooth_min(-result, -d, smooth)
    return result if result is not None else float("inf")


def sdf(parts: list[dict], point: Vec) -> float:
    """Combined signed distance. Parts apply in order: add = union,
    subtract = difference, intersect = intersection."""
    return _sdf_prepared(_prepare(parts), point)


# 6-tetrahedra decomposition of a cube (corner indices 0..7, x + 2y + 4z).
_TETS = ((0, 1, 3, 7), (0, 1, 5, 7), (0, 4, 5, 7),
         (0, 4, 6, 7), (0, 2, 6, 7), (0, 2, 3, 7))


def csg_mesh(parts: list[dict], resolution_mm: float) -> Mesh:
    adds = [p for p in parts if p.get("op", "add") == "add"]
    lo = [float("inf")] * 3
    hi = [float("-inf")] * 3
    for part in adds:
        plo, phi = part_bbox(part)
        for i in range(3):
            lo[i] = min(lo[i], plo[i])
            hi[i] = max(hi[i], phi[i])
    grow = max((abs(float(p.get("rounding", 0) or 0))
                + abs(float(p.get("offset", 0) or 0))
                + float(p.get("smooth", 0) or 0) for p in parts),
               default=0.0)
    pad = resolution_mm * 1.5 + grow
    # Offset the sample grid by a fraction of a cell. Grid nodes landing
    # exactly on a flat surface (a sweep along an axis, text cells)
    # produce degenerate triangles and open edges.
    jitter = (0.317, 0.211, 0.173)
    lo = [lo[i] - pad - jitter[i] * resolution_mm for i in range(3)]
    hi = [hi[i] + pad for i in range(3)]
    counts = [max(2, math.ceil((hi[i] - lo[i]) / resolution_mm) + 1)
              for i in range(3)]
    nx, ny, nz = counts
    step = [(hi[i] - lo[i]) / (counts[i] - 1) for i in range(3)]

    def node(i: int, j: int, k: int) -> Vec:
        return (lo[0] + i * step[0], lo[1] + j * step[1], lo[2] + k * step[2])

    prepared = _prepare(parts)
    values = [0.0] * (nx * ny * nz)
    for k in range(nz):
        for j in range(ny):
            base = (k * ny + j) * nx
            for i in range(nx):
                values[base + i] = _sdf_prepared(prepared, node(i, j, k))

    def idx(i: int, j: int, k: int) -> int:
        return (k * ny + j) * nx + i

    mesh = Mesh()
    welded: dict[tuple[int, int], int] = {}

    def edge_vertex(a_idx: int, a_pos: Vec, a_val: float,
                    b_idx: int, b_pos: Vec, b_val: float) -> int:
        key = (min(a_idx, b_idx), max(a_idx, b_idx))
        existing = welded.get(key)
        if existing is not None:
            return existing
        t = a_val / (a_val - b_val) if a_val != b_val else 0.5
        pos = _add(a_pos, _scale(_sub(b_pos, a_pos), t))
        welded[key] = len(mesh.vertices)
        mesh.vertices.append(pos)
        return welded[key]

    for k in range(nz - 1):
        for j in range(ny - 1):
            for i in range(nx - 1):
                corners = []
                for dz in (0, 1):
                    for dy in (0, 1):
                        for dx in (0, 1):
                            ci, cj, ck = i + dx, j + dy, k + dz
                            corners.append((idx(ci, cj, ck), node(ci, cj, ck),
                                            values[idx(ci, cj, ck)]))
                # corners ordered z,y,x loops -> remap to x+2y+4z index
                ordered = [None] * 8
                n = 0
                for dz in (0, 1):
                    for dy in (0, 1):
                        for dx in (0, 1):
                            ordered[dx + 2 * dy + 4 * dz] = corners[n]
                            n += 1
                for tet in _TETS:
                    pts = [ordered[t] for t in tet]
                    inside = [p for p in pts if p[2] < 0]
                    outside = [p for p in pts if p[2] >= 0]
                    if not inside or not outside:
                        continue
                    inside_centroid = _scale(
                        (sum(p[1][0] for p in inside),
                         sum(p[1][1] for p in inside),
                         sum(p[1][2] for p in inside)), 1.0 / len(inside))
                    # Intersection polygon, vertices in cycle order.
                    # 1-in or 1-out: triangle. 2-in/2-out: quad
                    # a-c, b-c, b-d, a-d (a,b inside; c,d outside).
                    def ev(a, bpt):
                        return edge_vertex(a[0], a[1], a[2],
                                           bpt[0], bpt[1], bpt[2])
                    if len(inside) == 2:
                        a, bpt = inside
                        c, d = outside
                        seen = [ev(a, c), ev(bpt, c), ev(bpt, d), ev(a, d)]
                    elif len(inside) == 1:
                        seen = [ev(inside[0], o) for o in outside]
                    else:  # 3 inside, 1 outside
                        seen = [ev(i, outside[0]) for i in inside]
                    tris = [(seen[0], seen[t], seen[t + 1])
                            for t in range(1, len(seen) - 1)]
                    for tri in tris:
                        va, vb, vc = (mesh.vertices[t] for t in tri)
                        normal = _cross(_sub(vb, va), _sub(vc, va))
                        centroid = _scale(_add(_add(va, vb), vc), 1 / 3)
                        if _dot(normal, _sub(centroid, inside_centroid)) < 0:
                            tri = (tri[0], tri[2], tri[1])
                        mesh.triangles.append(tri)
    colored = [(p, m, pos) for (p, m, pos) in prepared
               if p.get("op", "add") == "add"
               and parse_color(p.get("color")) is not None]
    if colored:
        # Colour each face by the coloured part whose surface is nearest.
        for tri in mesh.triangles:
            centroid = _scale(_add(_add(mesh.vertices[tri[0]],
                                         mesh.vertices[tri[1]]),
                                   mesh.vertices[tri[2]]), 1 / 3)
            best = min(colored,
                       key=lambda pm: abs(part_sdf(pm[0], pm[1], pm[2],
                                                   centroid)))
            mesh.face_colors.append(parse_color(best[0].get("color")))
    else:
        mesh.face_colors = [None] * len(mesh.triangles)
    return mesh


def _needs_csg(parts: list[dict]) -> bool:
    for p in parts:
        if p.get("op", "add") != "add":
            return True
        if any(float(p.get(k, 0) or 0) for k in
               ("rounding", "offset", "hollow", "smooth")):
            return True
    return False


def build_mesh(parts: list[dict], resolution_mm: float | None = None) -> tuple[Mesh, str]:
    """Returns (mesh, method) where method is 'analytic' or 'sdf-csg'."""
    parts = expand_parts(parts)
    if _needs_csg(parts):
        if resolution_mm is None:
            lo = [float("inf")] * 3
            hi = [float("-inf")] * 3
            for part in parts:
                if part.get("op", "add") != "add":
                    continue
                plo, phi = part_bbox(part)
                for i in range(3):
                    lo[i] = min(lo[i], plo[i])
                    hi[i] = max(hi[i], phi[i])
            max_dim = max(hi[i] - lo[i] for i in range(3))
            resolution_mm = max(0.4, min(2.0, max_dim / 64))
        return csg_mesh(parts, resolution_mm), "sdf-csg"
    mesh = Mesh()
    for part in parts:
        mesh.add_mesh(part_mesh(part))
    return mesh, "analytic"


# Register the advanced shapes (ellipsoid, sweep, text, gear, ...).
from . import advanced as _advanced  # noqa: E402

_advanced.register()
