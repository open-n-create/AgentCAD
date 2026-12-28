# AgentCAD

AgentCAD helps AI agents design 3D models that actually print.

If you have watched an agent try to make a model, you know how it usually
goes. It writes some code, exports a file, and only finds out the model
was wrong after a failed print. Then it tries again. And again. Each
attempt burns time and usage.

AgentCAD changes the loop. The agent describes the model in a simple
JSON file, with named parts and real sizes in millimetres. AgentCAD
checks the model before anything is exported. If something is wrong, it
says exactly what is wrong and how to fix it, in plain words an agent
can act on. When the model passes, you get files you can print or drop
into a game.

It is plain Python with no extra libraries to install. If an agent can
run Python, it can run this.

## Try it

```bash
python3 -m agentcad build examples/bracket.json -o out/
python3 -m agentcad build examples/enclosure.json -o out/
python3 -m agentcad build examples/phone-stand.json -o out/
python3 -m agentcad validate examples/bracket.json
python3 -m agentcad photo-check examples/photo-reference.json
python3 -m agentcad templates
python3 -m agentcad templates enclosure
python3 -m agentcad inspect out/bracket.stl
```

A build always writes `report.json`. If the model passes its checks, it
also writes an STL file, an OBJ file, a 3MF file, and a preview picture.
If the checks fail, you still get the report, and the report tells the
agent what to fix. There is a `--force` flag if you really want the
files anyway.

Exit codes are simple. `0` means fine, `2` means the model has problems,
and `1` means something went wrong before the model was even checked.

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

- Sizes are in millimetres. Z points up. A part's `position` is its
  centre, and `rotation_deg` turns it.
- For printing, the model should sit on the bed, so its lowest point
  should be at z = 0.
- Parts are applied in order. `add` joins a part to the model,
  `subtract` cuts it out, and `intersect` keeps only the overlap.
- `repeat` makes copies of a part. The example above makes two screw
  holes from one entry, which is much harder to mess up than writing
  both holes out by hand.
- Set `target` to `game` if the model is for a game engine instead of a
  printer. Print checks are skipped and the export is Y-up, the way
  Unity and Unreal expect.

The shapes you can use are `box`, `rounded_box`, `cylinder`, `cone`,
`sphere`, `capsule`, `torus`, `wedge`, `tube`, `hex_prism`, and
`pyramid`. A tube is a hollow cylinder, handy for spacers, rings, and
screw posts. A hex prism is what you want for nuts and bolt heads.

The full format is in `schemas/model-spec.schema.json`.

## Starting from a template

Nobody likes a blank page, agents included. AgentCAD ships with a few
small working models you can copy and change:

- `bracket`: a flat plate with two screw holes.
- `enclosure`: a hollow box with rounded corners and four screw posts.
- `knob`: a round knob with a shaft hole.
- `spacer`: a simple ring.

Run `python3 -m agentcad templates knob` to print one, then edit the
numbers.

## Using photos of a real object

An agent that can see can look at photos of a real object and write down
what it finds. AgentCAD does not do the looking itself. It checks the
notes.

That still helps a lot. Photos on their own cannot tell you how big
something is, so AgentCAD asks for at least one real measurement. Two or
three measurements, like length, width, and thickness, lock the size
down. If the finished model does not match those measurements, the build
fails and says by how much. Guesses with low confidence get flagged
instead of quietly built on.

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

Every problem comes back with a code, the part it belongs to, and a fix.
These are the main ones:

| Code | What it means |
|---|---|
| `DIMENSION_MISMATCH` | The model is not the size it was supposed to be |
| `WALL_TOO_THIN` | A part is thinner than your printer can handle |
| `FEATURE_TOO_SMALL` | A hole or slot is too narrow to print cleanly |
| `BED_TOO_SMALL` | The model does not fit on the printer bed |
| `OVERHANG_HIGH` | A lot of the model hangs in the air and will need support |
| `NOT_ON_BED` | The model floats above the bed instead of sitting on it |
| `NOT_WATERTIGHT` | The surface has gaps, so slicers will struggle with it |

The report also includes the model's size, volume, and surface area,
plus simple front, top, and side views written as text. An agent can
read those views and compare them with the object it is copying, before
anyone wastes filament.

For print models, the report estimates how much material the model
would use if it were printed solid: weight in grams, filament length,
and cost if you give a price per kilo. Real prints use infill, so the
true amount will be lower. Think of it as a worst case.

You can set your material like this:

```json
"material": {"name": "PETG", "density_g_cm3": 1.27,
             "filament_diameter_mm": 1.75, "price_per_kg": 30}
```

If you leave it out, AgentCAD assumes PLA.

## Checking a file you already have

The `inspect` command reads an STL file and reports its size, volume,
and whether it is watertight. It works on files from other tools too,
so an agent can sanity check a model before printing it, wherever the
model came from.

## Using it from Python

```python
from agentcad import build_report, get_template

report, mesh = build_report(get_template("knob"))
print(report["ok"], report["stats"]["dimensions_mm"])
```

## Running the tests

```bash
python3 -m unittest discover -s tests
```

## What it cannot do yet

Being honest about the limits matters, because agents will trust this
tool. So:

- It cannot look at photos. A vision agent reads the photos and fills in
  the measurements. AgentCAD checks those notes and builds from them.
- Cutting shapes out of other shapes uses a sampled surface. Very fine
  detail can be lost, files can get large, and builds take a few
  seconds. Models that only add parts stay sharp and fast.
- The wall thickness and overhang checks are educated guesses, not a
  full print simulation. They catch the mistakes agents make when they
  cannot see the model. They do not promise a perfect print.
- There are no threads, text, or fancy curved sweeps yet. The shape list
  covers common parts, and you combine them to make bigger things.
- Nothing here has been printed on a real machine yet. The files follow
  the formats, and the tests check them, but a first real print is still
  the real test.

## Why we built it

Agents are good at following a clear spec and fixing named problems.
They are bad at guessing what a model looks like from code alone.
AgentCAD gives them the spec, the checks, and the feedback in a form
they can use. Fewer failed attempts, less wasted usage, and a first
print that has a real chance of being the good one.
