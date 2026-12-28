---
name: agentcad
description: Design 3D-printable and game models with AgentCAD. Use when an agent needs to create, copy from photos, validate, fix, or export a 3D model as STL, 3MF, OBJ, GLB, or PLY, instead of hand-writing mesh code and guessing whether the result prints.
---

# AgentCAD

AgentCAD turns a JSON description of named parts into a checked 3D
model. You describe the model. AgentCAD validates it, builds it, and
exports files for a printer or a game engine. When something is wrong,
it returns a plain error code, the part at fault, and a fix you can
apply directly.

Do not hand-write STL or mesh code when AgentCAD is available. That is
the slow path this tool replaces. Your job is to write a good spec,
read the report, fix what it names, and rebuild.

## Setup

Pick the first route that works in your environment.

### Route 1: you can run Python (best)

AgentCAD is pure Python 3.10 or newer with no dependencies.

Warning, name collision: there is an unrelated tool on PyPI called
`agentcad`. It is not this project. Never run `pip install agentcad`
and never run a bare `agentcad` command. If `agentcad --help` shows
commands like `account`, `cloud`, `check-spec`, or `subscribe`, you
installed the wrong tool. Fix it with `pip uninstall agentcad`, then
use the exact commands below. This project lives only on GitHub, and
its Python package is named `agentcad_forge` so the two cannot mix.

Clone it and run it from inside the clone:

```bash
git clone https://github.com/open-n-create/AgentCAD.git
cd AgentCAD
python3 -m agentcad_forge capabilities
```

That last command should print JSON listing shapes like `gear`,
`thread`, and `sweep`. If it prints a help menu instead, stop. You
are running the wrong tool.

No install step is needed from the repo folder. If you want a
command everywhere, install from your clone only (never PyPI) and
use the `agentcad-forge` command:

```bash
pip install .
agentcad-forge capabilities
```

### Route 2: you speak MCP

```bash
python3 -m agentcad_forge mcp
```

That runs a stdio MCP tool server with these tools:
`agentcad_forge_capabilities`, `agentcad_forge_validate`, `agentcad_forge_build`,
`agentcad_forge_templates`, `agentcad_forge_inspect`, and
`agentcad_forge_photo_check`. Point your harness at that command as an MCP
server. The tools take the same JSON specs described below.

### Route 3: HTTP only

```bash
python3 -m agentcad_forge serve --port 8765
```

Endpoints: `GET /capabilities`, `GET /templates`, `POST /validate`,
`POST /build`, `POST /inspect`, `POST /photo-check`. It binds to
127.0.0.1 by default. Keep it local. The build endpoint can write
files where it is told to, so do not expose it to a network.

### Route 4: you cannot run code at all

Write the spec JSON anyway and hand it to a human or another agent who
can run AgentCAD. A spec that follows this skill usually validates on
the first or second try. Say clearly that the model is unbuilt and
unverified until someone runs it. Never claim a model prints if no
build report exists.

## The workflow

Follow this order every time. Skipping step 1 is the number one cause
of failed attempts.

1. **Read capabilities first.** Run `python3 -m agentcad_forge capabilities`
   (or the MCP/HTTP equivalent). It lists every shape with a working
   example part, every field, every export format, and the honest
   limits. Copy field names from there. Do not guess them from memory
   of other CAD tools.
2. **Start from a template when one is close.** Run
   `python3 -m agentcad_forge templates` to list them (bracket, enclosure,
   knob, spacer, gear, sign, vase, pipe, bolt, spring, crate, cart),
   then `python3 -m agentcad_forge templates gear` to print one and edit the
   numbers. A working template beats a blank page.
3. **Write the spec.** One JSON file. Named parts, real sizes, in
   order. See the spec rules below.
4. **Validate before you build.** `python3 -m agentcad_forge validate spec.json`
   catches spec mistakes fast, without building geometry.
5. **Build.** `python3 -m agentcad_forge build spec.json -o out/`
   Exit code 0 means the model passed. Exit code 2 means the model has
   problems. Exit code 1 means something failed before checking, like
   a missing file.
6. **Read `out/report.json`.** Always. Even on success, check the
   dimensions, the part table, the overlaps, and the text preview
   views (front, top, side) against what you meant to make. On
   failure, each issue names a code, a part, and a fix.
7. **Fix one named problem at a time and rebuild.** Change the part
   the report names, in the direction the fix says. Do not rewrite the
   whole spec because one wall was thin. Small fixes keep the parts
   that already worked.
8. **Deliver the files plus the facts.** Report the final dimensions,
   the files written, any warnings left, and the material estimate if
   printing. If warnings remain, say so. Do not call a model verified
   if you forced the export with `--force`.

## Spec rules that prevent most failures

- Units are millimetres unless you set `"units"` to `cm`, `m`, or
  `inch`. Z points up. A part's `position` is its centre, not its
  corner. This is the most common agent mistake: a box of size
  `[60, 40, 4]` sitting on the bed needs `position: [0, 0, 2]`, half
  its height, so its bottom is at z = 0.
- For printing, the lowest point of the model should be at z = 0.
  Floating models fail with `NOT_ON_BED`. Sunk models waste material
  and confuse slicers.
- Parts apply in order. `add` joins a part, `subtract` cuts it out of
  everything so far, `intersect` keeps only the overlap. The first
  part must be an `add`. A hole cut before the plate exists cuts
  nothing.
- Give every part a unique, meaningful name. Error messages use these
  names. `screw-hole-left` tells you where to look. `part7` does not.
- Set `expected_dimensions_mm` when you know the final size, and
  always when copying a real object. AgentCAD then fails the build if
  the model drifts from the target, instead of letting a wrong size
  reach the printer.
- Set the printer when printing: `bed_mm`, `nozzle_mm`, and
  `min_wall_mm`. Walls thinner than `min_wall_mm` fail. As a rule of
  thumb, keep walls at 1.2 mm or more for a 0.4 mm nozzle, and holes
  and slots at 1 mm or wider unless you know the printer handles less.
- Use `repeat` for rows and arrays instead of writing each copy by
  hand. `{"count": 2, "spacing": [40, 0, 0]}` makes a row.
  `step_deg` with `center` makes a polar array, like bolt holes around
  a hub. Hand-written copies are where agents put one hole in the
  wrong place.
- Use `parameters` for numbers that must stay in sync, with
  expressions like `"=width - 2 * wall"`. Change the parameter once
  and the whole model follows. Expressions allow `+ - * /`, brackets,
  `min`, `max`, `abs`, and `sqrt`. Nothing else runs.
- Shapes: 25 of them, including `box`, `rounded_box`, `cylinder`,
  `tube`, `hex_prism`, `gear`, `thread`, `spring`, `sweep`, `loft`,
  `revolve`, `extrusion`, `text`, and `mesh` (import an existing STL,
  OBJ, or ASCII PLY as a part). Check capabilities for the exact
  fields of each shape before using it.
- Modifiers on any part: `rounding` rounds every edge, `smooth`
  blends a part into the model with a fillet-like neck, `hollow`
  shells a solid to a wall thickness, and `offset` grows or shrinks a
  part for clearances, like shrinking a lid so it fits its base.
- Assemblies: define a component once under `components`, then place
  instances under `assembly` with position, rotation, scale, colour,
  and repeat. The report includes a bill of materials. Set
  `split_components` to true to also get one STL per instance for
  printing pieces separately.
- Clearance checks: add
  `{"type": "clearance", "a": "lid", "b": "base", "min_mm": 0.4}`
  under `checks` when two parts must not touch. The gap is measured
  between bounding boxes, so it is a safe lower bound.
- Colour and material: a part `color` like `"#e33f2e"` flows into the
  OBJ material file, PLY face colours, GLB vertex colours, and the
  preview. A top-level `material` name (PLA, PETG, ABS, TPU, NYLON,
  and more) fills in density for the weight and filament estimate.
  That estimate assumes a solid print, so treat it as a worst case.

## Print target versus game target

- `"target": "print"` is the default. Z-up export, printability
  checks on, STL/OBJ/3MF by default.
- `"target": "game"` skips print checks and exports GLB, OBJ, and PLY
  by default. GLB is in metres and Y-up, with vertex colours, normals,
  and simple planar UVs. Use this for game engines, not printers.
- Pick formats explicitly with `--formats stl,glb` or a `formats`
  field in the spec when the defaults are not what you need.

## Copying a real object from photos

AgentCAD cannot look at photos. You do the looking. AgentCAD checks
your notes and builds from them, which is what stops a guess from
becoming a failed print.

1. Get at least a front view and a side view. A top view helps.
2. Get real measurements. Photos alone cannot tell size. Two or three
   measurements (length, width, height) lock the model down. A ruler
   or coin in frame works as a scale reference.
3. Write the reference into the spec under `reference`, or as its own
   file checked with `python3 -m agentcad_forge photo-check reference.json`.
   Include photo paths with view labels, measurements with axis and
   confidence, and a feature list in plain words ("angled back rest",
   "cable slot at the rear").
4. Measurements on all three axes become expected dimensions. If the
   built model does not match, the build fails and says by how much.
5. Be honest with confidence. Low confidence measurements get flagged
   instead of quietly built on. If you are guessing a size, say so and
   ask for a measurement rather than inventing one.
6. After building, compare the report's text preview views and part
   table against the photos. If the silhouette is wrong, the spec is
   wrong, even if every check passed.

See `examples/phone-stand.json` and `examples/photo-reference.json`
in the repo for a complete example.

## Reading the report

`report.json` is written on every build, pass or fail. The parts you
need:

- `ok`: whether the model passed.
- `issues`: each problem with a code, the part it belongs to, a plain
  message, and a fix. Warnings do not block export. Errors do.
- `stats`: dimensions, volume, surface area, centre of mass, and the
  material estimate.
- The part table: every part with its final size and position. Use it
  to confirm parts ended up where you intended.
- Overlaps: which parts intersect. Overlap is fine for joined parts.
  It is a bug when two parts that should be separate are inside each
  other.
- Preview views: front, top, and side silhouettes as text grids, plus
  a preview picture with a shaded isometric view. Read the text views
  yourself. They are there so a language model can see the shape.

Model files are written only when there are no errors, unless you
pass `--force`. Forcing is for inspection, not delivery. A forced
export of a failing model is still a failing model.

## Error codes and what to do

Fix the named part. Rebuild. Repeat until clean. These are the codes
you will actually meet:

| Code | Meaning | Fix |
|---|---|---|
| `DIMENSION_MISMATCH` | Model size differs from `expected_dimensions_mm` or photo measurements | Find which part sets that extent in the part table and resize or move it. Do not just edit the expected size to match a wrong model. |
| `NOT_ON_BED` | Model floats above z = 0 | Lower parts so the lowest point is z = 0. Remember position is the centre. |
| `BED_TOO_SMALL` | Model exceeds `printer.bed_mm` | Shrink the model, split it into components, or correct the bed size if it was wrong. |
| `WALL_TOO_THIN` | A part is thinner than `min_wall_mm` | Thicken that part, or lower `min_wall_mm` only if the real printer and nozzle support it. |
| `FEATURE_TOO_SMALL` | A hole, slot, or detail is too narrow to print cleanly | Widen the feature. Sub-millimetre detail usually vanishes or blobs. |
| `OVERHANG_HIGH` | Much of the model hangs in the air | Add support-friendly angles (45 degrees or steeper), split the part, or accept supports in the slicer and say so. This is a warning about print difficulty, not always a redesign order. |
| `NOT_WATERTIGHT` | The surface has gaps | Usually a subtract or intersect left a sliver, or an imported mesh was open. Nudge the cutting part so it fully passes through, and check imported files with `inspect`. |
| `CLEARANCE_TOO_SMALL` | Two parts are closer than your clearance check allows | Move them apart or shrink one, often with a small negative `offset` on a lid or insert. |
| `FIRST_PART_NOT_ADD` / `NO_ADD_PART` | The spec starts with a cut, or never adds anything | Make the first part an `add`. |
| `SHAPE_UNKNOWN` | Shape name not recognised | Copy the exact name from capabilities. Do not invent shape names. |
| `PART_NAME_DUPLICATE` / `PART_NAME_MISSING` | Part names clash or are absent | Rename so every part is unique and meaningful. |
| `SIZE_INVALID` / `RADIUS_TOO_LARGE` / `DIMENSION_INVALID` | A size or radius cannot work, like a rounding radius bigger than the part | Check that part's numbers against its capabilities example. |
| `REPEAT_INVALID` | Repeat count or spacing is wrong, like zero spacing | Give a count of 2 or more and non-zero spacing, or a real `step_deg`. |
| `PARAMETER_INVALID` | A parameter name or expression is wrong | Check spelling. Expressions use `=name` and only the allowed operators and functions. |
| `UNITS_UNSUPPORTED` / `TARGET_UNKNOWN` / `FORMATS_INVALID` | A top-level field has a bad value | Use `mm`, `cm`, `m`, or `inch`; target `print` or `game`; formats from capabilities. |
| `MESH_FILE_MISSING` / `MESH_FILE_INVALID` | An imported mesh part points at a missing or unreadable file | Fix the path, or inspect the file first. Keep imports small or coarse; cutting big meshes is slow. |
| `MEASUREMENTS_MISSING` / `MEASUREMENTS_SPARSE` | Photo reference has too few real measurements | Add measured length, width, and height. Do not invent them. |
| `MEASUREMENT_LOW_CONFIDENCE` / `PHOTO_VIEW_GAP` | A measurement is a guess, or a needed view is missing | Get a better photo or a real measurement, or state the uncertainty to the user. |
| `BUILD_FAILED` | Geometry building itself failed | Simplify the offending part, check for extreme sizes, and retry. Report the spec if it keeps failing. |

If an issue code is not listed here, read its message and fix fields
in the report. They are written to be acted on directly.

## Checking a model you already have

```bash
python3 -m agentcad_forge inspect model.stl
```

This reads STL, OBJ, and ASCII PLY files from any tool and reports
size, volume, and watertightness. Use it before printing a file from
somewhere else, and after exporting, as a sanity check that the file
on disk is the model you built.

## Habits that save attempts

- Capabilities first, template second, blank spec last.
- Validate, then build. Validation is cheap.
- One fix per rebuild, aimed at the part the report names.
- Check dimensions and preview views even when the build passes.
  Passing checks means printable, not correct. A bracket can pass
  every check and still be the wrong bracket.
- Keep the first version simple. Get a plain model passing, then add
  rounding, text, and detail. Detail added to a broken base hides the
  break.
- Models that only add plain parts build sharp and fast. Subtract,
  intersect, and modifiers use a sampled surface, take a few seconds,
  and can lose detail finer than the sample resolution. That is
  normal, not a hang. Wait for the build to finish.
- State your uncertainty. Guessed measurements, forced exports, and
  unbuilt specs are fine to hand over when labelled. They are not fine
  when presented as verified.

## Honest limits

Tell the user these when they matter:

- AgentCAD cannot see photos. A vision agent reads them and supplies
  measurements. AgentCAD checks the notes.
- Wall thickness, overhang, and clearance checks are educated
  guesses, not a print simulation. They catch blind mistakes. They do
  not promise a perfect print.
- Text is a block font. Good for signs and labels, not typography.
- There is no STEP export. Output is meshes: STL, 3MF, OBJ, GLB, PLY.
  That covers printers and game engines, not machining.
- GLB UVs are planar, not unwrapped. Fine for solid colours and
  simple materials.
- A model is only proven when it has been printed or loaded in the
  target engine. A passing report is strong evidence, not proof.

## A complete small example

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
    {"name": "screw-hole", "op": "subtract", "shape": "cylinder",
     "radius": 2.5, "height": 10, "position": [-20, 0, 2],
     "repeat": {"count": 2, "spacing": [40, 0, 0]}}
  ]
}
```

Validate it, build it, read the report, and only then deliver the
STL. That loop, done honestly, is the whole skill.
