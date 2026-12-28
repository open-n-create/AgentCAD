"""STL (binary) and OBJ export. Print target keeps Z-up; game target
converts to Y-up (x, z, -y) which matches Unity/Unreal-style import."""
from __future__ import annotations

import struct

from .geometry import Mesh, Vec


def _convert(v: Vec, target: str) -> Vec:
    if target == "game":
        return (v[0], v[2], -v[1])
    return v


def write_stl(mesh: Mesh, path: str, target: str = "print",
              name: str = "agentcad") -> None:
    header = f"AgentCAD {name}".encode()[:80].ljust(80, b"\0")
    with open(path, "wb") as fh:
        fh.write(header)
        fh.write(struct.pack("<I", len(mesh.triangles)))
        for tri in mesh.triangles:
            n = mesh.triangle_normal(tri)
            if target == "game":
                n = _convert(n, target)
            fh.write(struct.pack("<3f", *n))
            for idx in tri:
                fh.write(struct.pack("<3f", *_convert(mesh.vertices[idx], target)))
            fh.write(struct.pack("<H", 0))


def write_obj(mesh: Mesh, path: str, target: str = "print",
              name: str = "agentcad") -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# AgentCAD {name} (units: mm, "
                 f"{'Y-up' if target == 'game' else 'Z-up'})\n")
        fh.write(f"o {name}\n")
        for v in mesh.vertices:
            x, y, z = _convert(v, target)
            fh.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
        for tri in mesh.triangles:
            a, b, c = (i + 1 for i in tri)
            fh.write(f"f {a} {b} {c}\n")
