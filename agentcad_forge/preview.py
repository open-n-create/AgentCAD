"""Preview metadata an agent can actually read: orthographic silhouettes
(front/top/side) as SVG for humans, plus ASCII occupancy grids and numbers
for language models that cannot see the SVG."""
from __future__ import annotations

from .geometry import Mesh

VIEWS = {
    # view: (horizontal axis, vertical axis, depth axis)
    "front": (0, 2, 1),
    "top": (0, 1, 2),
    "side": (1, 2, 0),
}


def _project(mesh: Mesh, view: str) -> list[tuple[tuple[float, float], ...]]:
    h, v, _ = VIEWS[view]
    polys = []
    for tri in mesh.triangles:
        polys.append(tuple((mesh.vertices[i][h], mesh.vertices[i][v])
                           for i in tri))
    return polys


def _occupancy(polys, cols: int = 48, rows: int = 24) -> tuple[list[str], dict]:
    xs = [p[0] for poly in polys for p in poly]
    ys = [p[1] for poly in polys for p in poly]
    min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
    width = max(max_x - min_x, 1e-9)
    height = max(max_y - min_y, 1e-9)
    grid = [[" "] * cols for _ in range(rows)]

    def inside(px: float, py: float, poly) -> bool:
        # Barycentric sign test.
        (x1, y1), (x2, y2), (x3, y3) = poly
        d = (y2 - y3) * (x1 - x3) + (x3 - x2) * (y1 - y3)
        if abs(d) < 1e-12:
            return False
        a = ((y2 - y3) * (px - x3) + (x3 - x2) * (py - y3)) / d
        b = ((y3 - y1) * (px - x3) + (x1 - x3) * (py - y3)) / d
        c = 1 - a - b
        return a >= 0 and b >= 0 and c >= 0

    # Rasterise per-triangle over only the cells its bbox covers.
    for poly in polys:
        pxs = [p[0] for p in poly]
        pys = [p[1] for p in poly]
        c0 = max(0, int((min(pxs) - min_x) / width * cols))
        c1 = min(cols - 1, int((max(pxs) - min_x) / width * cols))
        r0 = max(0, int((max_y - max(pys)) / height * rows))
        r1 = min(rows - 1, int((max_y - min(pys)) / height * rows))
        for r in range(r0, r1 + 1):
            py = max_y - (r + 0.5) / rows * height
            for c in range(c0, c1 + 1):
                if grid[r][c] == "#":
                    continue
                px = min_x + (c + 0.5) / cols * width
                if inside(px, py, poly):
                    grid[r][c] = "#"
    filled = sum(row.count("#") for row in grid)
    meta = {
        "width_mm": round(width, 3),
        "height_mm": round(height, 3),
        "silhouette_fill_fraction": round(filled / (cols * rows), 4),
    }
    return ["".join(row).rstrip() for row in grid], meta


def preview_metadata(mesh: Mesh) -> dict:
    views = {}
    for view in VIEWS:
        polys = _project(mesh, view)
        xs = [p[0] for poly in polys for p in poly]
        ys = [p[1] for poly in polys for p in poly]
        aspect = (max(ys) - min(ys)) / max(max(xs) - min(xs), 1e-9)
        # Character cells are ~2x taller than wide; compensate.
        rows = max(6, min(40, round(24 * aspect)))
        ascii_grid, meta = _occupancy(polys, cols=48, rows=rows)
        views[view] = {**meta, "ascii": ascii_grid}
    return {"views": views,
            "note": "ASCII silhouettes: '#' = model occupies that cell in "
                    "orthographic projection. Compare against the reference "
                    "photo shape before printing."}


def _iso_panel(mesh: Mesh, ox: float, oy: float, panel: float) -> list[str]:
    """Shaded isometric view. Triangles are depth sorted and shaded by
    how much they face the light, using part colours when present.
    Large meshes are stride sampled so the SVG stays small."""
    import math

    cos30, sin30 = math.cos(math.radians(30)), 0.5

    def project(v):
        return ((v[0] - v[1]) * cos30,
                (v[0] + v[1]) * sin30 - v[2],
                v[0] + v[1] + v[2])

    stride = max(1, len(mesh.triangles) // 5000)
    drawn = []
    light = (-0.4, -0.6, 0.8)
    for n in range(0, len(mesh.triangles), stride):
        tri = mesh.triangles[n]
        points = [project(mesh.vertices[i]) for i in tri]
        normal = mesh.triangle_normal(tri)
        shade = 0.35 + 0.65 * max(
            0.0, normal[0] * light[0] + normal[1] * light[1]
            + normal[2] * light[2])
        color = mesh.face_colors[n] if n < len(mesh.face_colors) \
            else None
        base = color or (0.3, 0.6, 1.0)
        fill = "#%02x%02x%02x" % tuple(
            max(0, min(255, round(c * shade * 255))) for c in base)
        drawn.append((sum(p[2] for p in points) / 3, points, fill))
    xs = [p[0] for _, points, _ in drawn for p in points]
    ys = [p[1] for _, points, _ in drawn for p in points]
    scale = panel / max(max(xs) - min(xs), max(ys) - min(ys), 1e-9)
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    out = [f'<text x="{ox}" y="{oy - 6}" fill="#9cf" '
           f'font-family="sans-serif" font-size="12">iso</text>']
    for _, points, fill in sorted(drawn, key=lambda d: d[0]):
        coords = " ".join(
            f"{ox + panel / 2 + (p[0] - cx) * scale:.1f},"
            f"{oy + panel / 2 + (p[1] - cy) * scale:.1f}"
            for p in points)
        out.append(f'<polygon points="{coords}" fill="{fill}"/>')
    return out


def write_preview_svg(mesh: Mesh, path: str, name: str = "agentcad") -> None:
    """Silhouette SVG (occupancy runs, not every triangle) so the file
    stays small even for fine CSG meshes, plus a shaded iso view."""
    panel = 260
    margin = 30
    width = panel * 4 + margin * 5
    height = panel + margin * 2 + 24
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">',
        f'<rect width="{width}" height="{height}" fill="#111"/>',
        f'<text x="{margin}" y="20" fill="#eee" font-family="sans-serif" '
        f'font-size="14">AgentCAD preview: {name} (mm)</text>',
    ]
    parts.extend(_iso_panel(mesh, margin, margin + 24, panel))
    cols, rows = 96, 96
    for n, view in enumerate(VIEWS, start=1):
        polys = _project(mesh, view)
        grid, meta = _occupancy(polys, cols=cols, rows=rows)
        ox = margin + n * (panel + margin)
        oy = margin + 24
        cell = panel / cols
        parts.append(f'<text x="{ox}" y="{oy - 6}" fill="#9cf" '
                     f'font-family="sans-serif" font-size="12">{view} '
                     f'{meta["width_mm"]:.1f} x {meta["height_mm"]:.1f} mm</text>')
        # Preserve aspect: scale by the larger dimension, centre the rest.
        aspect = meta["height_mm"] / max(meta["width_mm"], 1e-9)
        draw_h = panel * min(1.0, aspect)
        draw_w = panel * min(1.0, 1.0 / max(aspect, 1e-9))
        cell_w, cell_h = draw_w / cols, draw_h / rows
        base_x = ox + (panel - draw_w) / 2
        base_y = oy + (panel - draw_h) / 2
        for r, row in enumerate(grid):
            run_start = None
            for c in range(cols + 1):
                filled = c < cols and c < len(row) and row[c] == "#"
                if filled and run_start is None:
                    run_start = c
                elif not filled and run_start is not None:
                    parts.append(
                        f'<rect x="{base_x + run_start * cell_w:.1f}" '
                        f'y="{base_y + r * cell_h:.1f}" '
                        f'width="{(c - run_start) * cell_w:.1f}" '
                        f'height="{cell_h + 0.5:.1f}" fill="#4da3ff"/>')
                    run_start = None
    parts.append("</svg>")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts))
