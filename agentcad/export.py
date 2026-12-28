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
    """Read an STL, OBJ, or ASCII PLY file back into a Mesh.

    Lets an agent check a file it already has, including one made by
    some other tool, with the same stats AgentCAD reports for its own.
    Vertices are welded so edge counts mean something.
    """
    from .advanced import read_mesh_file

    return read_mesh_file(path)


def _face_color(mesh: Mesh, n: int):
    if n < len(mesh.face_colors):
        return mesh.face_colors[n]
    return None


def write_obj_with_materials(mesh: Mesh, path: str, target: str = "print",
                             name: str = "agentcad") -> str:
    """OBJ plus a .mtl file, grouped by part colour. Returns the mtl
    path, or an empty string when no part has a colour."""
    colors = []
    for n in range(len(mesh.triangles)):
        color = _face_color(mesh, n)
        if color is not None and color not in colors:
            colors.append(color)
    if not colors:
        write_obj(mesh, path, target, name)
        return ""
    mtl_path = path[:-4] + ".mtl" if path.lower().endswith(".obj") \
        else path + ".mtl"
    mtl_name = mtl_path.replace("\\", "/").split("/")[-1]
    with open(mtl_path, "w", encoding="utf-8") as fh:
        for n, (r, g, b) in enumerate(colors):
            fh.write(f"newmtl color{n}\nKd {r:.4f} {g:.4f} {b:.4f}\n"
                     "Ka 0.1 0.1 0.1\nKs 0.2 0.2 0.2\nNs 40\n\n")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# AgentCAD {name} (units: mm, "
                 f"{'Y-up' if target == 'game' else 'Z-up'})\n")
        fh.write(f"mtllib {mtl_name}\no {name}\n")
        for v in mesh.vertices:
            x, y, z = _convert(v, target)
            fh.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
        current = object()
        for n, tri in enumerate(mesh.triangles):
            color = _face_color(mesh, n)
            if color != current:
                current = color
                if color is None:
                    fh.write("usemtl none\n")
                else:
                    fh.write(f"usemtl color{colors.index(color)}\n")
            a, b, c = (i + 1 for i in tri)
            fh.write(f"f {a} {b} {c}\n")
    return mtl_path


def write_ply(mesh: Mesh, path: str, target: str = "print",
              name: str = "agentcad") -> None:
    """ASCII PLY with per-face colours when parts have them."""
    has_color = any(_face_color(mesh, n) is not None
                    for n in range(len(mesh.triangles)))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("ply\nformat ascii 1.0\n")
        fh.write(f"comment AgentCAD {name} units mm\n")
        fh.write(f"element vertex {len(mesh.vertices)}\n")
        fh.write("property float x\nproperty float y\n"
                 "property float z\n")
        fh.write(f"element face {len(mesh.triangles)}\n")
        fh.write("property list uchar int vertex_indices\n")
        if has_color:
            fh.write("property uchar red\nproperty uchar green\n"
                     "property uchar blue\n")
        fh.write("end_header\n")
        for v in mesh.vertices:
            x, y, z = _convert(v, target)
            fh.write(f"{x:.6f} {y:.6f} {z:.6f}\n")
        for n, tri in enumerate(mesh.triangles):
            line = f"3 {tri[0]} {tri[1]} {tri[2]}"
            if has_color:
                color = _face_color(mesh, n) or (0.8, 0.8, 0.8)
                line += " " + " ".join(
                    str(max(0, min(255, round(c * 255)))) for c in color)
            fh.write(line + "\n")


def write_glb(mesh: Mesh, path: str, target: str = "game",
              name: str = "agentcad",
              metallic: float = 0.0, roughness: float = 0.6) -> None:
    """Binary glTF (GLB) for game engines.

    Flat-shaded with computed normals, per-vertex colours from part
    colours, and simple planar UVs so a texture can be dropped on.
    Units are millimetres converted to metres, as glTF expects.
    """
    import json as _json

    positions: list[float] = []
    normals: list[float] = []
    colors: list[float] = []
    uvs: list[float] = []
    indices: list[int] = []
    lo, hi = mesh.bbox()
    span = [max(hi[i] - lo[i], 1e-9) for i in range(3)]
    for n, tri in enumerate(mesh.triangles):
        normal = _convert(mesh.triangle_normal(tri), target)
        color = _face_color(mesh, n) or (0.8, 0.8, 0.8)
        for idx in tri:
            v = mesh.vertices[idx]
            x, y, z = _convert(v, target)
            positions.extend((x / 1000.0, y / 1000.0, z / 1000.0))
            normals.extend(normal)
            colors.extend((*color, 1.0))
            uvs.extend(((v[0] - lo[0]) / span[0],
                        (v[2] - lo[2]) / span[2]))
            indices.append(len(indices))
    vertex_count = len(indices)
    blobs = [
        ("POSITION", "VEC3", 5126, positions),
        ("NORMAL", "VEC3", 5126, normals),
        ("COLOR_0", "VEC4", 5126, colors),
        ("TEXCOORD_0", "VEC2", 5126, uvs),
    ]
    binary = bytearray()
    buffer_views = []
    accessors = []
    attributes = {}
    for attr, kind, comp, values in blobs:
        offset = len(binary)
        binary.extend(struct.pack(f"<{len(values)}f", *values))
        while len(binary) % 4:
            binary.append(0)
        buffer_views.append({"buffer": 0, "byteOffset": offset,
                             "byteLength": len(values) * 4})
        accessor = {"bufferView": len(buffer_views) - 1,
                    "componentType": comp, "count": vertex_count,
                    "type": kind}
        if attr == "POSITION":
            xs, ys, zs = positions[0::3], positions[1::3], positions[2::3]
            accessor["min"] = [min(xs), min(ys), min(zs)]
            accessor["max"] = [max(xs), max(ys), max(zs)]
        accessors.append(accessor)
        attributes[attr] = len(accessors) - 1
    offset = len(binary)
    binary.extend(struct.pack(f"<{len(indices)}I", *indices))
    buffer_views.append({"buffer": 0, "byteOffset": offset,
                         "byteLength": len(indices) * 4})
    accessors.append({"bufferView": len(buffer_views) - 1,
                      "componentType": 5125, "count": len(indices),
                      "type": "SCALAR"})
    gltf = {
        "asset": {"version": "2.0", "generator": "AgentCAD"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0, "name": name}],
        "meshes": [{"name": name, "primitives": [{
            "attributes": attributes,
            "indices": len(accessors) - 1,
            "material": 0,
        }]}],
        "materials": [{
            "name": "agentcad",
            "pbrMetallicRoughness": {
                "baseColorFactor": [1, 1, 1, 1],
                "metallicFactor": metallic,
                "roughnessFactor": roughness,
            },
        }],
        "buffers": [{"byteLength": len(binary)}],
        "bufferViews": buffer_views,
        "accessors": accessors,
    }
    json_bytes = _json.dumps(gltf).encode()
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    total = 12 + 8 + len(json_bytes) + 8 + len(binary)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<III", 0x46546C67, 2, total))
        fh.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        fh.write(json_bytes)
        fh.write(struct.pack("<II", len(binary), 0x004E4942))
        fh.write(binary)
