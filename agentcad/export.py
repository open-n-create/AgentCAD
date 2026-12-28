"""STL (binary) and OBJ export. Print target keeps Z-up; game target
converts to Y-up (x, z, -y) which matches Unity/Unreal-style import."""
from __future__ import annotations

import struct
import zipfile
from xml.sax.saxutils import escape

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


def write_3mf(mesh: Mesh, path: str, target: str = "print",
              name: str = "agentcad") -> None:
    """Write a minimal, valid 3MF package.

    3MF is a zip holding one XML model file. Modern slicers prefer it
    over STL because the units are stated in the file instead of guessed.
    """
    vertices = "".join(
        f'<vertex x="{x:.6f}" y="{y:.6f}" z="{z:.6f}"/>'
        for x, y, z in (_convert(v, target) for v in mesh.vertices))
    triangles = "".join(
        f'<triangle v1="{a}" v2="{b}" v3="{c}"/>'
        for a, b, c in mesh.triangles)
    model = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<model unit="millimeter" xml:lang="en-US" '
        'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        f'<metadata name="Title">{escape(name)}</metadata>'
        '<resources><object id="1" type="model"><mesh>'
        f'<vertices>{vertices}</vertices>'
        f'<triangles>{triangles}</triangles>'
        '</mesh></object></resources>'
        '<build><item objectid="1"/></build></model>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/'
        'content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxml'
        'formats-package.relationships+xml"/>'
        '<Default Extension="model" ContentType="application/vnd.ms-'
        'package.3dmanufacturing-3dmodel+xml"/></Types>'
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Relationships xmlns="http://schemas.openxmlformats.org/'
        'package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://'
        'schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
        '</Relationships>'
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("3D/3dmodel.model", model)


def read_stl(path: str) -> Mesh:
    """Read a binary or ASCII STL back into a Mesh.

    Lets an agent check a file it already has, including one made by
    some other tool, with the same stats AgentCAD reports for its own.
    Vertices are welded so edge counts mean something.
    """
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
    return mesh
