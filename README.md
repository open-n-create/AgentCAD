# AgentCAD

AgentCAD helps AI agents design 3D models that actually print, and
game models that actually load.

If you have watched an agent try to make a model, you know how it
usually goes. It writes some code, exports a file, and only finds out
the model was wrong after a failed print. Then it tries again. And
again. Each attempt burns time and usage.

AgentCAD changes the loop. The agent describes the model in a simple
JSON file, with named parts and real sizes. AgentCAD checks the model
before anything is exported. If something is wrong, it says exactly
what is wrong and how to fix it, in plain words an agent can act on.
When the model passes, you get files you can print or drop into a
game.

It is plain Python with no extra libraries to install. If an agent can
run Python, it can run this. Agents that cannot run code can still use
it through the built in MCP tool server or the local HTTP API.

## Get it (read this first)

There is an unrelated tool on PyPI also called `agentcad`. It is not
this one. Do not run `pip install agentcad`, and do not run a bare
`agentcad` command. If `--help` shows commands like `account`,
`cloud`, or `check-spec`, you have the wrong tool. Uninstall it with
`pip uninstall agentcad` and use the commands below instead.

This project is only on GitHub. Clone it and run it from the clone.
The Python package is called `agentcad_forge` on purpose, so it
cannot collide with that other tool:

```bash
git clone https://github.com/open-n-create/AgentCAD.git
cd AgentCAD
python3 -m agentcad_forge capabilities
```

No install step is needed. It is pure Python with no dependencies.
If you want a command you can run from anywhere, install from your
clone (never from PyPI) and use the `agentcad-forge` command:

```bash
pip install .
agentcad-forge capabilities
```

## Try it

From inside the clone:

```bash
python3 -m agentcad_forge capabilities
python3 -m agentcad_forge build examples/bracket.json -o out/
python3 -m agentcad_forge build examples/cart.json -o out/
python3 -m agentcad_forge build examples/crate.json -o out/
python3 -m agentcad_forge validate examples/gear.json
python3 -m agentcad_forge photo-check examples/photo-reference.json
python3 -m agentcad_forge templates
python3 -m agentcad_forge templates gear
python3 -m agentcad_forge inspect out/bracket.stl
```

Start with `capabilities`. It prints everything AgentCAD can do as
JSON: every shape with a working example part, every field, every
format, and the honest limits. An agent that reads that first can
write a spec that validates the first time, instead of guessing.

A build always writes `report.json`. If the model passes its checks,
it also writes the model files and a preview picture. Print models get
STL, OBJ, and 3MF by default. Game models get GLB, OBJ, and PLY. You
can pick your own list with `--formats stl,glb` or a `formats` field
in the spec. If the checks fail, you still get the report, and the
report tells the agent what to fix. There is a `--force` flag if you
really want the files anyway.

Exit codes are simple. `0` means fine, `2` means the model has
problems, and `1` means something went wrong before the model was
even checked.

## How a model is described

Here is a small bracket with two screw holes:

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

A few things worth knowing:

- Sizes are in millimetres unless you set `units` to `cm`, `m`, or
  `inch`. Z points up. A part's `position` is its centre, and
  `rotation_deg` turns it. `scale` stretches it.
- For printing, the model should sit on the bed, so its lowest point
  should be at z = 0.
- Parts are applied in order. `add` joins a part to the model,
  `subtract` cuts it out, and `intersect` keeps only the overlap.
- `repeat` makes copies of a part. Give it a `spacing` for a row, or
  a `step_deg` and `center` for a polar array, like spokes or bolt
  holes around a hub. `mirror` adds a mirrored twin across a plane.
- Set `target` to `game` if the model is for a game engine instead of
  a printer. Print checks are skipped, GLB export is in metres and
  Y-up, and part colours become vertex colours with simple UVs.

## Shapes

There are 25 shapes. The basics are `box`, `rounded_box`, `cylinder`,
`cone`, `sphere`, `capsule`, `torus`, `wedge`, `tube`, `hex_prism`,
and `pyramid`.

The newer ones cover most of what agents used to fake badly:

- `ellipsoid` for eggs and squashed balls.
- `polygon_prism` and `extrusion` for any flat outline pushed up into
  3D, with an optional taper.
- `revolve` for vases, knobs, and anything round with a profile.
- `loft` for ducts and transitions between sections.
- `sweep` for pipes, handles, and tubes along a path.
- `helix` and `spring` for coils.
- `thread` for bolt threads, with `pitch` and `depth`.
- `gear` with a tooth count. Cut the centre hole with a cylinder.
- `text` for block letters on signs and labels.
- `convex_hull` wraps a set of points.
- `chamfered_box` is a box with its edges cut off.
- `mesh` imports an STL, OBJ, or ASCII PLY file as a part, so an
  agent can cut holes in a model it already has.

Every shape works with `add`, `subtract`, and `intersect`. Run
`python3 -m agentcad_forge capabilities` for the fields and an example of each one.

## Modifiers

Four fields change how a part blends into the model:

- `rounding` grows the part and rounds every edge by that radius.
  Good for soft corners on anything.
- `smooth` blends the part into what is already there with a
  fillet-like neck. Good where a post meets a plate.
- `hollow` turns a solid into a shell with that wall thickness,
  keeping the outside where it was. A hollow vase is one line.
- `offset` grows or shrinks the part by a set amount. Handy for
  clearances, like shrinking a lid so it fits.

Modifiers use the sampled CSG surface, so builds take a few seconds.
Models that only add plain parts stay sharp and fast.

## Parameters

Name your numbers once, then use them everywhere:

```json
{
  "parameters": {"width": 80, "wall": 3},
  "parts": [
    {"name": "shell", "shape": "box",
     "size": ["=width", 50, 30], "position": [0, 0, 15]},
    {"name": "cavity", "op": "subtract", "shape": "box",
     "size": ["=width - 2 * wall", 44, 27], "position": [0, 0, 16.5]}
  ]
}
```

Change `width` and the whole model follows. Expressions can use
`+ - * /`, brackets, and `min`, `max`, `abs`, `sqrt`. Nothing else
runs, so a spec file cannot smuggle in code.

## Assemblies

Bigger models are built from pieces. Define a component once, then
place it as many times as you need:

```json
{
  "components": {
    "wheel": {"parts": [
      {"name": "tyre", "shape": "torus", "major_radius": 11,
       "minor_radius": 4, "rotation_deg": [90, 0, 0],
       "position": [0, 0, 15], "color": "#222222"}
    ]}
  },
  "assembly": [
    {"name": "wheel-front", "component": "wheel",
     "position": [42, 30, 0],
     "repeat": {"count": 2, "spacing": [0, -60, 0]}}
  ],
  "parts": [
    {"name": "deck", "shape": "rounded_box", "size": [110, 72, 8],
     "radius": 3, "position": [0, 0, 34]}
  ]
}
```

Instances can be rotated, scaled, coloured, and repeated. The report
includes a bill of materials and a table of every part with its size
and position, so the agent can see where things actually ended up.
Set `split_components` to true and each instance also gets its own
STL file, ready to print separately. See `examples/cart.json`.

You can also ask for a minimum gap between two parts:

```json
"checks": [{"type": "clearance", "a": "lid", "b": "base", "min_mm": 0.4}]
```

If the gap is smaller, the build fails and says by how much. The gap
is measured between bounding boxes, so it is a safe lower bound.

## Colour and materials

Give a part a `color` like `"#e33f2e"` and it shows up in the OBJ
material file, the PLY face colours, the GLB vertex colours, and the
preview picture. Give a part a `material` name for your own records.

For the whole model, set `material` to a known name and AgentCAD
fills in the density: PLA, PETG, ABS, ASA, TPU, NYLON, PC, RESIN,
WOOD, ALUMINUM, STEEL, and BRASS are built in.

```json
"material": {"name": "PETG", "price_per_kg": 30}
```

The report estimates weight, filament length, and cost if the model
were printed solid. Real prints use infill, so the true amount will
be lower. Think of it as a worst case. It also reports the centre of
mass, which matters for anything that has to balance.

## Starting from a template

Nobody likes a blank page, agents included. AgentCAD ships with
working models you can copy and change: `bracket`, `enclosure`,
`knob`, `spacer`, `gear`, `sign`, `vase`, `pipe`, `bolt`, `spring`,
`crate` for games, and `cart` for assemblies.

Run `python3 -m agentcad_forge templates gear` to print one, then edit the
numbers.

## Using photos of a real object

An agent that can see can look at photos of a real object and write
down what it finds. AgentCAD does not do the looking itself. It checks
the notes.

That still helps a lot. Photos on their own cannot tell you how big
something is, so AgentCAD asks for at least one real measurement. Two
or three measurements, like length, width, and thickness, lock the
size down. If the finished model does not match those measurements,
the build fails and says by how much. Guesses with low confidence get
flagged instead of quietly built on.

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

See `examples/phone-stand.json` for a full example.

## What gets checked

Every problem comes back with a code, the part it belongs to, and a
fix. These are the main ones:

| Code | What it means |
|---|---|
| `DIMENSION_MISMATCH` | The model is not the size it was supposed to be |
| `WALL_TOO_THIN` | A part is thinner than your printer can handle |
| `FEATURE_TOO_SMALL` | A hole or slot is too narrow to print cleanly |
| `BED_TOO_SMALL` | The model does not fit on the printer bed |
| `OVERHANG_HIGH` | A lot of the model hangs in the air and will need support |
| `NOT_ON_BED` | The model floats above the bed instead of sitting on it |
| `NOT_WATERTIGHT` | The surface has gaps, so slicers will struggle with it |
| `CLEARANCE_TOO_SMALL` | Two parts are closer than the gap you asked for |
| `PARAMETER_INVALID` | An expression or parameter name is wrong |

The report also includes the model's size, volume, surface area,
centre of mass, a table of every part, which parts overlap, and
front, top, and side views written as text. The preview picture adds
a shaded isometric view. An agent can read the text views and compare
them with the object it is copying, before anyone wastes filament.

## Checking a file you already have

The `inspect` command reads an STL, OBJ, or ASCII PLY file and
reports its size, volume, and whether it is watertight. It works on
files from other tools too, so an agent can sanity check a model
before printing it, wherever the model came from.

## For agents: MCP and HTTP

`python3 -m agentcad_forge mcp` runs a tool server over stdio for agent
harnesses that speak MCP. The tools are `agentcad_forge_capabilities`,
`agentcad_forge_validate`, `agentcad_forge_build`, `agentcad_forge_templates`,
`agentcad_forge_inspect`, and `agentcad_forge_photo_check`.

`python3 -m agentcad_forge serve` runs a small HTTP JSON API on your own
machine: `GET /capabilities`, `GET /templates`, `POST /validate`,
`POST /build`, `POST /inspect`, and `POST /photo-check`. It binds to
127.0.0.1 by default. Keep it that way unless you know why you are
changing it, because build can write files where it is told to.

## Teach your agent

There is a skill for agents in `skills/agentcad/SKILL.md`. Give it to
your agent (Grok, Muse, or any harness that reads skills) and it
covers setup, the build workflow, copying objects from photos, and
what every error code means and how to fix it. If your agent does not
read skills, paste the file into its instructions instead. The short
version it teaches: read `capabilities` first, start from a template,
validate, build, read `report.json`, fix the named part, rebuild.

## Using it from Python

```python
from agentcad_forge import build_report, capabilities, get_template

print(capabilities()["shapes"]["gear"]["example"])
report, mesh = build_report(get_template("cart"))
print(report["ok"], report["stats"]["dimensions_mm"])
print(report["assembly"])
```

## Running the tests

```bash
python3 -m unittest discover -s tests
```

## What it cannot do yet

Being honest about the limits matters, because agents will trust this
tool. So:

- It cannot look at photos. A vision agent reads the photos and fills
  in the measurements. AgentCAD checks those notes and builds from
  them.
- Cutting shapes out of other shapes, and the modifiers, use a
  sampled surface. Very fine detail can be lost, files can get large,
  and builds take a few seconds. Models that only add parts stay
  sharp and fast.
- The wall thickness, overhang, and clearance checks are educated
  guesses, not a full print simulation. They catch the mistakes
  agents make when they cannot see the model. They do not promise a
  perfect print.
- Text is a block font, not a real typeface. It reads well on signs
  and labels, and that is about it.
- Imported mesh parts can be cut and joined, but the maths is exact
  and slow on large meshes. Keep imports small or coarse.
- There is no STEP export. Everything is meshes: STL, 3MF, OBJ, GLB,
  and PLY. That covers printers and game engines, not machining.
- Nothing here has been printed on a real machine yet. The files
  follow the formats, and the tests check them, but a first real
  print is still the real test.

## Why we built it

Agents are good at following a clear spec and fixing named problems.
They are bad at guessing what a model looks like from code alone.
AgentCAD gives them the spec, the checks, and the feedback in a form
they can use. Fewer failed attempts, less wasted usage, and a first
print that has a real chance of being the good one.
