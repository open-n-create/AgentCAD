import json
import math
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agentcad_forge import build_mesh, build_report, validate_photo_reference, validate_spec
from agentcad_forge.analysis import mesh_stats
from agentcad_forge.cli import main
from agentcad_forge.export import write_obj, write_stl
from agentcad_forge.preview import preview_metadata, write_preview_svg
from agentcad_forge.spec import photo_scale_summary


def box(name="base", size=(20, 10, 4), position=(0, 0, 2), **kw):
    return {"name": name, "op": "add", "shape": "box", "size": list(size),
            "position": list(position), **kw}


class TestGeometry(unittest.TestCase):
    def test_box_volume_dims_watertight(self):
        mesh, method = build_mesh([box()])
        stats = mesh_stats(mesh)
        self.assertEqual(method, "analytic")
        self.assertEqual(stats["dimensions_mm"], [20, 10, 4])
        self.assertAlmostEqual(stats["volume_mm3"], 800, places=1)
        self.assertTrue(stats["watertight"])
        self.assertTrue(stats["winding_outward"])

    def test_all_shapes_watertight_positive_volume(self):
        parts = [
            {"name": "a", "shape": "rounded_box", "size": [20, 14, 8],
             "radius": 3, "position": [0, 0, 4]},
            {"name": "b", "shape": "cylinder", "radius": 5, "height": 12,
             "position": [30, 0, 6]},
            {"name": "c", "shape": "cone", "radius_bottom": 8,
             "radius_top": 2, "height": 12, "position": [55, 0, 6]},
            {"name": "d", "shape": "sphere", "radius": 7,
             "position": [80, 0, 7]},
            {"name": "e", "shape": "capsule", "radius": 4, "height": 10,
             "position": [100, 0, 9]},
            {"name": "f", "shape": "torus", "major_radius": 9,
             "minor_radius": 3, "position": [125, 0, 3]},
            {"name": "g", "shape": "wedge", "size": [16, 10, 12],
             "position": [150, 0, 6]},
        ]
        for part in parts:
            with self.subTest(shape=part["shape"]):
                mesh, _ = build_mesh([part])
                stats = mesh_stats(mesh)
                self.assertTrue(stats["watertight"], stats)
                self.assertTrue(stats["winding_outward"], stats)
                self.assertGreater(stats["volume_mm3"], 0)

    def test_cylinder_volume_approx(self):
        mesh, _ = build_mesh([{"name": "c", "shape": "cylinder", "radius": 10,
                               "height": 20, "position": [0, 0, 10],
                               "segments": 96}])
        self.assertAlmostEqual(mesh.signed_volume(), math.pi * 100 * 20,
                               delta=30)

    def test_subtract_hole_csg(self):
        solid, _ = build_mesh([box(size=(30, 30, 6), position=(0, 0, 3))])
        holed, method = build_mesh([
            box(size=(30, 30, 6), position=(0, 0, 3)),
            {"name": "hole", "op": "subtract", "shape": "cylinder",
             "radius": 5, "height": 12, "position": [0, 0, 3]},
        ], resolution_mm=0.75)
        self.assertEqual(method, "sdf-csg")
        stats = mesh_stats(holed)
        self.assertTrue(stats["watertight"], stats)
        expected = solid.signed_volume() - math.pi * 25 * 6
        self.assertAlmostEqual(holed.signed_volume(), expected, delta=120)

    def test_intersect_csg(self):
        mesh, _ = build_mesh([
            box(size=(20, 20, 20), position=(0, 0, 10)),
            {"name": "ball", "op": "intersect", "shape": "sphere",
             "radius": 12, "position": [0, 0, 10]},
        ], resolution_mm=1.0)
        stats = mesh_stats(mesh)
        self.assertTrue(stats["watertight"], stats)
        self.assertLess(stats["volume_mm3"], 20 * 20 * 20)
        self.assertGreater(stats["volume_mm3"], 4000)

    def test_rotation(self):
        mesh, _ = build_mesh([box(size=(20, 4, 4), position=(0, 0, 10),
                                  rotation_deg=[0, 0, 90])])
        dims = mesh.dimensions()
        self.assertAlmostEqual(dims[0], 4, places=5)
        self.assertAlmostEqual(dims[1], 20, places=5)


class TestValidation(unittest.TestCase):
    def codes(self, spec):
        return {i["code"] for i in validate_spec(spec)}

    def test_good_spec_no_issues(self):
        self.assertEqual(validate_spec({"name": "x", "parts": [box()]}), [])

    def test_unknown_shape_and_op(self):
        spec = {"parts": [{"name": "a", "shape": "blob", "op": "glue"}]}
        self.assertIn("SHAPE_UNKNOWN", self.codes(spec))
        self.assertIn("OP_UNKNOWN", self.codes(spec))

    def test_duplicate_names(self):
        spec = {"parts": [box("a"), box("a", position=(30, 0, 2))]}
        self.assertIn("PART_NAME_DUPLICATE", self.codes(spec))

    def test_bad_dimensions(self):
        spec = {"parts": [{"name": "a", "shape": "cylinder", "radius": -1,
                           "height": 5}]}
        self.assertIn("DIMENSION_INVALID", self.codes(spec))
        spec = {"parts": [{"name": "a", "shape": "rounded_box",
                           "size": [10, 10, 4], "radius": 5}]}
        self.assertIn("RADIUS_TOO_LARGE", self.codes(spec))

    def test_no_add_part(self):
        spec = {"parts": [{"name": "a", "op": "subtract", "shape": "box",
                           "size": [5, 5, 5]}]}
        self.assertIn("NO_ADD_PART", self.codes(spec))


class TestReport(unittest.TestCase):
    def test_wall_too_thin(self):
        report, _ = build_report({"name": "thin",
                                  "parts": [box(size=(20, 10, 0.6),
                                                position=(0, 0, 0.3))]})
        self.assertFalse(report["ok"])
        self.assertIn("WALL_TOO_THIN", {i["code"] for i in report["issues"]})

    def test_dimension_mismatch(self):
        report, _ = build_report({"name": "x", "parts": [box()],
                                  "expected_dimensions_mm": [25, 10, 4]})
        self.assertFalse(report["ok"])
        self.assertIn("DIMENSION_MISMATCH",
                      {i["code"] for i in report["issues"]})

    def test_bed_too_small(self):
        report, _ = build_report({
            "name": "big", "printer": {"bed_mm": [30, 30, 30]},
            "parts": [box(size=(40, 10, 4), position=(0, 0, 2))]})
        self.assertIn("BED_TOO_SMALL", {i["code"] for i in report["issues"]})

    def test_game_target_skips_print_checks(self):
        report, _ = build_report({"name": "g", "target": "game",
                                  "parts": [box(size=(20, 10, 0.6),
                                                position=(0, 0, 0.3))]})
        self.assertTrue(report["ok"], report["issues"])

    def test_preview_metadata(self):
        mesh, _ = build_mesh([box()])
        meta = preview_metadata(mesh)
        self.assertEqual(set(meta["views"]), {"front", "top", "side"})
        self.assertTrue(any("#" in row
                            for row in meta["views"]["front"]["ascii"]))


class TestPhotoReference(unittest.TestCase):
    GOOD = {
        "photos": [
            {"path": "front.jpg", "view": "front",
             "scale_reference": {"type": "ruler", "length_mm": 100,
                                 "pixel_length": 500}},
            {"path": "side.jpg", "view": "side"},
        ],
        "measurements": [
            {"name": "length", "value_mm": 160, "axis": "x",
             "source": "manual", "confidence": 0.95},
            {"name": "width", "value_mm": 75, "axis": "y",
             "source": "manual", "confidence": 0.95},
            {"name": "thickness", "value_mm": 9, "axis": "z",
             "source": "photo", "confidence": 0.8},
        ],
    }

    def test_good_reference(self):
        issues = validate_photo_reference(self.GOOD)
        self.assertEqual([i for i in issues if i["severity"] == "error"], [])
        summary = photo_scale_summary(self.GOOD)
        self.assertEqual(summary["expected_dimensions_mm"], [160, 75, 9])
        self.assertAlmostEqual(summary["scales"][0]["mm_per_pixel"], 0.2)

    def test_missing_measurement_is_error(self):
        ref = {"photos": [{"path": "f.jpg", "view": "front"}],
               "measurements": []}
        codes = {i["code"] for i in validate_photo_reference(ref)}
        self.assertIn("MEASUREMENTS_MISSING", codes)

    def test_bad_scale_and_low_confidence(self):
        ref = {"photos": [{"path": "f.jpg", "view": "front",
                           "scale_reference": {"length_mm": 0,
                                               "pixel_length": 10}}],
               "measurements": [{"name": "l", "value_mm": 10, "axis": "x",
                                 "confidence": 0.3}]}
        codes = {i["code"] for i in validate_photo_reference(ref)}
        self.assertIn("PHOTO_SCALE_INVALID", codes)
        self.assertIn("MEASUREMENT_LOW_CONFIDENCE", codes)


class TestExportAndCli(unittest.TestCase):
    def test_stl_obj_svg_written(self):
        mesh, _ = build_mesh([box()])
        with tempfile.TemporaryDirectory() as tmp:
            stl = os.path.join(tmp, "m.stl")
            obj = os.path.join(tmp, "m.obj")
            svg = os.path.join(tmp, "m.svg")
            write_stl(mesh, stl)
            write_obj(mesh, obj, target="game")
            write_preview_svg(mesh, svg)
            with open(stl, "rb") as fh:
                data = fh.read()
            (count,) = struct.unpack("<I", data[80:84])
            self.assertEqual(count, len(mesh.triangles))
            self.assertEqual(len(data), 84 + count * 50)
            with open(obj) as fh:
                text = fh.read()
            self.assertIn("Y-up", text)
            self.assertEqual(text.count("\nf "), len(mesh.triangles))
            with open(svg) as fh:
                self.assertIn("<svg", fh.read())

    def test_cli_build_example(self):
        example = os.path.join(os.path.dirname(__file__), "..",
                               "examples", "bracket.json")
        with tempfile.TemporaryDirectory() as tmp:
            rc = main(["build", example, "-o", tmp])
            self.assertEqual(rc, 0)
            for name in ("bracket.stl", "bracket.obj",
                         "bracket-preview.svg", "report.json"):
                self.assertTrue(os.path.exists(os.path.join(tmp, name)), name)
            with open(os.path.join(tmp, "report.json")) as fh:
                report = json.load(fh)
            self.assertTrue(report["ok"])
            self.assertTrue(report["stats"]["watertight"])

    def test_cli_validate_rejects_bad_spec(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = os.path.join(tmp, "bad.json")
            with open(bad, "w") as fh:
                json.dump({"parts": [{"name": "a", "shape": "nope"}]}, fh)
            self.assertEqual(main(["validate", bad]), 2)


if __name__ == "__main__":
    unittest.main()


class TestNewFeatures(unittest.TestCase):
    def test_tube_hex_pyramid_watertight(self):
        parts = [
            {"name": "ring", "shape": "tube", "outer_radius": 10,
             "inner_radius": 4, "height": 8, "position": [0, 0, 4]},
            {"name": "nut", "shape": "hex_prism", "radius": 8,
             "height": 6, "position": [30, 0, 3]},
            {"name": "roof", "shape": "pyramid", "size": [20, 16, 10],
             "position": [60, 0, 5]},
        ]
        for part in parts:
            mesh, _ = build_mesh([part])
            stats = mesh_stats(mesh)
            self.assertTrue(stats["watertight"], part["shape"])
            self.assertTrue(stats["winding_outward"], part["shape"])
        ring, _ = build_mesh([parts[0]])
        expected = math.pi * (100 - 16) * 8
        self.assertAlmostEqual(mesh_stats(ring)["volume_mm3"],
                               expected, delta=expected * 0.02)

    def test_tube_and_hex_in_csg(self):
        spec = {"name": "plate", "parts": [
            box(size=(40, 30, 4), position=(0, 0, 2)),
            {"name": "hex-hole", "op": "subtract", "shape": "hex_prism",
             "radius": 5, "height": 10, "position": [0, 0, 2]},
        ], "resolution_mm": 1.0}
        report, mesh = build_report(spec)
        self.assertTrue(report["ok"], report["issues"])
        self.assertTrue(report["stats"]["watertight"])

    def test_repeat_expands_and_validates(self):
        from agentcad_forge import expand_parts
        part = {"name": "hole", "op": "subtract", "shape": "cylinder",
                "radius": 2, "height": 10, "position": [-10, 0, 2],
                "repeat": {"count": 3, "spacing": [10, 0, 0]}}
        expanded = expand_parts([part])
        self.assertEqual([p["position"][0] for p in expanded],
                         [-10, 0, 10])
        self.assertEqual([p["name"] for p in expanded],
                         ["hole-1", "hole-2", "hole-3"])
        bad = {"parts": [box(), {**part, "repeat":
                                 {"count": 3, "spacing": [0, 0, 0]}}]}
        codes = [i["code"] for i in validate_spec(bad)]
        self.assertIn("REPEAT_INVALID", codes)

    def test_tube_wall_validation(self):
        spec = {"parts": [{"name": "ring", "shape": "tube",
                           "outer_radius": 5, "inner_radius": 5,
                           "height": 4, "position": [0, 0, 2]}]}
        codes = [i["code"] for i in validate_spec(spec)]
        self.assertIn("DIMENSION_INVALID", codes)

    def test_material_estimate(self):
        spec = {"name": "block", "material": {
                    "name": "PETG", "density_g_cm3": 1.27,
                    "filament_diameter_mm": 1.75, "price_per_kg": 30},
                "parts": [box(size=(10, 10, 10), position=(0, 0, 5))]}
        report, _ = build_report(spec)
        est = report["stats"]["material_estimate"]
        self.assertEqual(est["material"], "PETG")
        self.assertAlmostEqual(est["mass_g_solid"], 1.27, places=2)
        self.assertIn("material_cost_solid", est)

    def test_3mf_and_stl_round_trip(self):
        import zipfile
        from agentcad_forge.export import read_stl, write_3mf
        mesh, _ = build_mesh([box()])
        with tempfile.TemporaryDirectory() as tmp:
            mf = os.path.join(tmp, "m.3mf")
            write_3mf(mesh, mf, "print", "block")
            with zipfile.ZipFile(mf) as zf:
                names = zf.namelist()
                model = zf.read("3D/3dmodel.model").decode()
            self.assertIn("[Content_Types].xml", names)
            self.assertIn('unit="millimeter"', model)
            stl = os.path.join(tmp, "m.stl")
            write_stl(mesh, stl)
            back = read_stl(stl)
            stats = mesh_stats(back)
            self.assertTrue(stats["watertight"])
            self.assertEqual(stats["dimensions_mm"], [20, 10, 4])
            self.assertEqual(main(["inspect", stl]), 0)

    def test_templates_build(self):
        from agentcad_forge import get_template, list_templates
        self.assertEqual(list_templates(),
                         ["bolt", "bracket", "cart", "crate",
                          "enclosure", "gear", "knob", "pipe", "sign",
                          "spacer", "spring", "vase"])
        for name in ("bracket", "knob", "spacer"):
            report, _ = build_report(get_template(name))
            self.assertTrue(report["ok"], (name, report["issues"]))
        # Enclosure is CSG and slower; check the spec at least.
        self.assertEqual(validate_spec(get_template("enclosure")), [])


class TestEverything(unittest.TestCase):
    """0.3: agents can do everything, or at least a lot more."""

    def test_advanced_shapes_watertight(self):
        from agentcad_forge.capabilities import SHAPE_EXAMPLES
        from agentcad_forge.geometry import part_mesh
        for shape, example in SHAPE_EXAMPLES.items():
            if shape == "mesh":
                continue
            stats = mesh_stats(part_mesh(dict(example)))
            self.assertTrue(stats["watertight"], (shape, stats))
            self.assertGreater(stats["volume_mm3"], 0, shape)

    def test_capabilities_cover_every_shape(self):
        from agentcad_forge import capabilities
        from agentcad_forge.geometry import SHAPES
        caps = capabilities()
        self.assertEqual(sorted(caps["shapes"]), sorted(SHAPES))
        for shape in SHAPES:
            self.assertIn("example", caps["shapes"][shape])

    def test_gear_text_sweep_csg(self):
        spec = {"name": "mix", "resolution_mm": 1.0, "parts": [
            {"name": "gear", "shape": "gear", "teeth": 10,
             "radius": 18, "height": 6, "position": [0, 0, 3]},
            {"name": "hole", "op": "subtract", "shape": "cylinder",
             "radius": 3, "height": 20, "position": [0, 0, 3]},
        ]}
        report, _ = build_report(spec)
        self.assertTrue(report["ok"], report["issues"])
        self.assertTrue(report["stats"]["watertight"])

    def test_smooth_hollow_rounding(self):
        spec = {"name": "blob", "resolution_mm": 1.2, "parts": [
            {"name": "base", "shape": "box", "size": [34, 24, 10],
             "position": [0, 0, 5], "rounding": 2},
            {"name": "dome", "shape": "sphere", "radius": 10,
             "position": [12, 0, 10], "smooth": 5},
        ]}
        report, _ = build_report(spec)
        self.assertTrue(report["ok"], report["issues"])
        hollow = {"name": "shell", "resolution_mm": 1.2, "parts": [
            {"name": "ball", "shape": "sphere", "radius": 14,
             "position": [0, 0, 14], "hollow": 3}]}
        report, _ = build_report(hollow)
        self.assertTrue(report["ok"], report["issues"])
        self.assertLess(report["stats"]["volume_mm3"], 7000)

    def test_parameters_and_units(self):
        spec = {"name": "param", "units": "cm",
                "parameters": {"w": 6, "half": "=w / 2"},
                "parts": [{"name": "a", "shape": "box",
                           "size": ["=w", "=half", 1],
                           "position": [0, 0, 0.5]}]}
        report, _ = build_report(spec)
        self.assertTrue(report["ok"], report["issues"])
        self.assertEqual(report["stats"]["dimensions_mm"],
                         [60, 30, 10])
        bad = {"parameters": {"w": 6}, "parts": [
            {"name": "a", "shape": "box", "size": ["=nope", 4, 4],
             "position": [0, 0, 2]}]}
        report, _ = build_report(bad)
        self.assertFalse(report["ok"])
        self.assertIn("PARAMETER_INVALID",
                      {i["code"] for i in report["issues"]})

    def test_assembly_and_bom(self):
        from agentcad_forge import get_template
        report, _ = build_report(get_template("cart"))
        self.assertTrue(report["ok"], report["issues"])
        self.assertEqual(len(report["assembly"]), 4)
        names = [p["name"] for p in report["stats"]["parts"]]
        self.assertIn("wheel-front-1/tyre", names)
        self.assertIn("deck", names)

    def test_polar_repeat_and_mirror(self):
        spec = {"name": "array", "parts": [
            {"name": "hub", "shape": "cylinder", "radius": 6,
             "height": 6, "position": [0, 0, 3]},
            {"name": "spoke", "shape": "box", "size": [16, 4, 4],
             "position": [14, 0, 3],
             "repeat": {"count": 6, "step_deg": 60, "axis": "z",
                        "center": [0, 0, 0]}},
            {"name": "foot", "shape": "box", "size": [8, 8, 4],
             "position": [20, 20, 2], "mirror": "x"},
        ]}
        report, _ = build_report(spec)
        self.assertTrue(report["ok"], report["issues"])
        names = [p["name"] for p in report["stats"]["parts"]]
        self.assertIn("spoke-6", names)
        self.assertIn("foot-mirror", names)

    def test_clearance_check(self):
        spec = {"name": "gap", "parts": [
            box("a", (20, 20, 10), (-14, 0, 5)),
            box("b", (20, 20, 10), (14, 0, 5)),
        ], "checks": [{"type": "clearance", "a": "a", "b": "b",
                       "min_mm": 12}]}
        report, _ = build_report(spec)
        self.assertFalse(report["ok"])
        self.assertIn("CLEARANCE_TOO_SMALL",
                      {i["code"] for i in report["issues"]})

    def test_glb_ply_obj_colors(self):
        from agentcad_forge.export import read_stl, write_glb, \
            write_obj_with_materials, write_ply
        spec = {"name": "crate", "target": "game", "parts": [
            {"name": "a", "shape": "box", "size": [20, 10, 10],
             "position": [0, 0, 5], "color": "#e33f2e"}]}
        report, mesh = build_report(spec)
        self.assertTrue(report["ok"], report["issues"])
        with tempfile.TemporaryDirectory() as tmp:
            glb = os.path.join(tmp, "m.glb")
            write_glb(mesh, glb)
            data = open(glb, "rb").read()
            magic, version, total = struct.unpack_from("<III", data, 0)
            self.assertEqual((magic, version, total),
                             (0x46546C67, 2, len(data)))
            jlen, _ = struct.unpack_from("<II", data, 12)
            gltf = json.loads(data[20:20 + jlen])
            self.assertIn("COLOR_0",
                          gltf["meshes"][0]["primitives"][0]
                          ["attributes"])
            ply = os.path.join(tmp, "m.ply")
            write_ply(mesh, ply)
            self.assertEqual(len(read_stl(ply).triangles),
                             len(mesh.triangles))
            obj = os.path.join(tmp, "m.obj")
            mtl = write_obj_with_materials(mesh, obj)
            self.assertTrue(os.path.exists(mtl))
            self.assertEqual(main(["inspect", obj]), 0)
            self.assertEqual(main(["inspect", ply]), 0)

    def test_imported_mesh_part(self):
        with tempfile.TemporaryDirectory() as tmp:
            stl = os.path.join(tmp, "imported.stl")
            mesh, _ = build_mesh([box("src", (16, 16, 8), (0, 0, 4))])
            write_stl(mesh, stl)
            spec = {"name": "reuse", "resolution_mm": 1.2, "parts": [
                {"name": "imported", "shape": "mesh",
                 "file": "imported.stl"},
                {"name": "hole", "op": "subtract", "shape": "cylinder",
                 "radius": 3, "height": 20, "position": [0, 0, 4]},
            ]}
            report, _ = build_report(spec, base_dir=tmp)
            self.assertTrue(report["ok"], report["issues"])
            self.assertEqual(report["stats"]["dimensions_mm"][:2],
                             [16, 16])
            missing = {"parts": [{"name": "x", "shape": "mesh",
                                  "file": "nope.stl"}]}
            report, _ = build_report(missing, base_dir=tmp)
            self.assertIn("MESH_FILE_MISSING",
                          {i["code"] for i in report["issues"]})

    def test_material_preset_and_centre_of_mass(self):
        spec = {"name": "heavy", "material": {"name": "STEEL"},
                "parts": [box("a", (10, 10, 10), (0, 0, 5))]}
        report, _ = build_report(spec)
        estimate = report["stats"]["material_estimate"]
        self.assertAlmostEqual(estimate["mass_g_solid"], 7.85, places=2)
        self.assertEqual(report["stats"]["centre_of_mass_mm"],
                         [0, 0, 5])

    def test_mcp_tools(self):
        from agentcad_forge.server import call_tool, handle_mcp_message
        listed = handle_mcp_message(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        names = {t["name"] for t in listed["result"]["tools"]}
        self.assertIn("agentcad_forge_build", names)
        self.assertIn("shapes", call_tool("agentcad_forge_capabilities", {}))
        result = call_tool("agentcad_forge_build", {"spec": {
            "name": "mcp", "parts": [box()]}})
        self.assertTrue(result["ok"], result["issues"])
        called = handle_mcp_message({
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "agentcad_forge_validate",
                       "arguments": {"spec": {"parts": []}}}})
        payload = json.loads(called["result"]["content"][0]["text"])
        self.assertFalse(payload["ok"])

    def test_http_api(self):
        import threading
        import urllib.request
        from agentcad_forge.server import make_http_server
        server = make_http_server(port=0)
        thread = threading.Thread(target=server.serve_forever,
                                  daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/capabilities",
                    timeout=5) as response:
                caps = json.load(response)
            self.assertIn("gear", caps["shapes"])
            request = urllib.request.Request(
                f"http://127.0.0.1:{port}/validate",
                data=json.dumps({"spec": {"parts": [box()]}}).encode(),
                headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=5) as response:
                self.assertTrue(json.load(response)["ok"])
        finally:
            server.shutdown()

    def test_cli_formats_and_split(self):
        from agentcad_forge import get_template
        spec = get_template("cart")
        spec["split_components"] = True
        with tempfile.TemporaryDirectory() as tmp:
            spec_path = os.path.join(tmp, "cart.json")
            with open(spec_path, "w") as fh:
                json.dump(spec, fh)
            out = os.path.join(tmp, "out")
            rc = main(["build", spec_path, "-o", out,
                       "--formats", "stl,glb,ply"])
            self.assertEqual(rc, 0)
            for name in ("cart.stl", "cart.glb", "cart.ply",
                         "cart-preview.svg", "report.json",
                         "wheel-front-1.stl"):
                self.assertTrue(os.path.exists(os.path.join(out, name)),
                                name)
            with open(os.path.join(out, "cart-preview.svg")) as fh:
                self.assertIn("iso", fh.read())

    def test_new_templates_validate(self):
        from agentcad_forge import get_template, list_templates, prepare_spec
        for name in list_templates():
            prepared, issues = prepare_spec(get_template(name))
            self.assertEqual(issues, [], name)
            self.assertEqual(validate_spec(prepared), [], name)


if __name__ == "__main__":
    unittest.main()
