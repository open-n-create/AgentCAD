# AgentCAD

A model-building tool designed for AI agents, not humans with a mouse.

Agents fail at 3D modelling because they write blind code, export, and only
learn it was wrong after a failed print — burning usage on attempt after
attempt. AgentCAD flips the loop:

1. The agent sends a **structured spec** (named parts, real millimetres).
2. AgentCAD **validates before export**: outer dimensions vs. measurements,
   wall thickness, bed fit, overhangs, watertightness.
3. The agent gets **plain error codes with fixes**
   (`WALL_TOO_THIN: part 'back' is 0.6mm, min 1.2mm`) plus **preview
   silhouettes** (SVG for humans, ASCII + numbers for language models).
4. Only a passing model exports **STL + OBJ**.

Pure Python 3.10+ standard library. No dependencies, no CAD kernel to
install — an agent sandbox can run it as-is.

## Quick start

```bash
python3 -m agentcad build examples/bracket.json -o out/
python3 -m agentcad build examples/phone-stand.json -o out/
python3 -m agentcad validate examples/bracket.json
python3 -m agentcad photo-check examples/photo-reference.json
```

`build` writes `report.json` always, and `<name>.stl`, `<name>.obj`,
`<name>-preview.svg` when checks pass (`--force` exports anyway, report
still says `ok: false`). Exit codes: `0` ok, `2` validation errors,
`1` usage/IO error.

## The spec

```json
{
  "name": "bracket",
  "units": "mm",
  "target": "print",
  "printer": {"bed_mm": [220, 220, 250], "nozzle_mm": 0.4, "min_wall_mm": 1.2},
  "expected_dimensions_mm": [60, 40, 4],
  "parts": [
    {"name": "plate", "op": "add", "shape": "rounded_box",
     "size": [60, 40, 4], "radius": 2, "position": [0, 0, 2]},
    {"name": "hole-left", "op": "subtract", "shape": "cylinder",
     "radius": 2.5, "height": 10, "position": [-20, 0, 2]}
  ]
}
```

- Coordinates: millimetres, Z-up, `position` is the part **centre**,
  `rotation_deg` is Euler XYZ. Print models should sit on `z = 0`.
- Shapes: `box`, `rounded_box`, `cylinder`, `cone`, `sphere`, `capsule`,
  `torus`, `wedge`. Round shapes take `segments` (default 48).
- Ops apply in order: `add` (union), `subtract` (cut), `intersect`.
  Add-only models use crisp analytic meshes (separate shells — slicers
  union them). Any subtract/intersect switches to true CSG via signed
  distance fields + marching tetrahedra at `resolution_mm`
  (auto: largest dimension / 64, clamped 0.4–2.0mm).
- `target: "game"` skips printability checks and exports Y-up.
- Full schema: `schemas/model-spec.schema.json`.

## Photo reference input

An agent with vision looks at photos of a real object and fills in a
reference block — AgentCAD validates it, it does **no computer vision
itself**. Photos alone cannot set scale, so at least one real measurement
is required; two or three (length/width/thickness) lock the model size,
and the build then fails with `DIMENSION_MISMATCH` if the model drifts
from them.

```json
"reference": {
  "photos": [
    {"path": "front.jpg", "view": "front",
     "scale_reference": {"type": "ruler", "length_mm": 100, "pixel_length": 812}},
    {"path": "side.jpg", "view": "side"}
  ],
  "measurements": [
    {"name": "width", "value_mm": 80, "axis": "x",
     "source": "manual", "confidence": 0.95}
  ],
  "features": ["angled back rest", "front lip", "cable slot"]
}
```

See `examples/phone-stand.json`, `examples/photo-reference.json`, and
`schemas/photo-reference.schema.json`. Low-confidence measurements and
missing front/side views are flagged, not silently built on.

## What gets checked

| Code | Meaning |
|---|---|
| `DIMENSION_MISMATCH` | outer size ≠ measured/expected size |
| `WALL_TOO_THIN` | a part's thinnest dimension < printer min wall |
| `FEATURE_TOO_SMALL` | a cut narrower than 2× nozzle |
| `BED_TOO_SMALL` | model exceeds the printer bed |
| `OVERHANG_HIGH` | >15% of surface is steep downward overhang |
| `NOT_ON_BED` | model bottom is not at z=0 |
| `NOT_WATERTIGHT` | open edges / degenerate triangles |
| `SHAPE_UNKNOWN`, `OP_UNKNOWN`, `PART_NAME_DUPLICATE`, … | spec errors, each with a fix |

`report.json` also carries dimensions, volume, surface area, triangle
count, overhang fraction, and front/top/side ASCII silhouettes so the
agent can compare shape against the reference before printing.

## Python API

```python
from agentcad import build_report
report, mesh = build_report(spec_dict)   # mesh is None if spec invalid
```

## Tests

```bash
python3 -m unittest discover -s tests
```

## Honest limits (v0.1)

- **No computer vision.** Photo handling is a validated input schema for a
  vision agent, not image analysis.
- **CSG is resolution-limited.** Subtract/intersect surfaces are sampled
  at `resolution_mm`; fine detail below that is lost, triangle counts are
  high (a 60mm bracket ≈ 67k triangles at 0.8mm), and builds take seconds
  in pure Python. Add-only models stay crisp and fast.
- **Wall/overhang checks are heuristics**, not true thickness analysis or
  a slicer. They catch blind-agent mistakes; they don't guarantee a print.
- **Primitive vocabulary only**: no threads, text, lofts, sweeps, or
  arbitrary fillets (rounded_box/capsule cover common cases).
- **No 3MF yet** (STL + OBJ only), no material/colour, no assembly joints.
- Overlapping add-only shells double-count volume in the report (noted in
  `stats.volume_note`); forcing CSG fixes the number.

## Why

Built for the loop an agent actually runs: spec → validate → preview →
fix the named part → export once. Fewer failed attempts, less usage
burned, first print is the good one.
