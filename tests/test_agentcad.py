import json
import math
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from agentcad import build_mesh, build_report, validate_photo_reference, validate_spec
from agentcad.analysis import mesh_stats
from agentcad.cli import main
from agentcad.export import write_obj, write_stl
from agentcad.preview import preview_metadata, write_preview_svg
from agentcad.spec import photo_scale_summary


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
        from agentcad import expand_parts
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
        from agentcad.export import read_stl, write_3mf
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
        from agentcad import get_template, list_templates
        self.assertEqual(list_templates(),
                         ["bracket", "enclosure", "knob", "spacer"])
        for name in ("bracket", "knob", "spacer"):
            report, _ = build_report(get_template(name))
            self.assertTrue(report["ok"], (name, report["issues"]))
        # Enclosure is CSG and slower; check the spec at least.
        self.assertEqual(validate_spec(get_template("enclosure")), [])
