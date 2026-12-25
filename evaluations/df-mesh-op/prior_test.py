"""Deterministic synthetic qualification. Requires both Trimesh and FCL."""
import json
import pathlib
import tempfile
import unittest

import numpy as np
import trimesh

from design_factory.mesh_engineering import evaluate


class SyntheticMeshQualification(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.box = trimesh.creation.box(extents=[2, 2, 2])
        self.box.export(self.root / "box.stl")

    def tearDown(self):
        self.tmp.cleanup()

    def pair(self, delta, mesh_name="box.stl"):
        m = np.eye(4)
        m[0, 3] = delta
        return evaluate({
            "unit": "mm",
            "tolerance": 1e-5,
            "parts": [
                {"id": "a", "file": "box.stl"},
                {"id": "b", "file": mesh_name, "transform": m.tolist()},
            ],
        }, self.root)["pairs"]["a|b"]

    def test_separated_known_clearance(self):
        result = self.pair(3)
        self.assertEqual(result["classification"], "SEPARATED")
        self.assertAlmostEqual(result["minimum_distance"], 1, delta=1e-5)

    def test_contact_no_false_penetration(self):
        result = self.pair(2)
        self.assertNotEqual(result["classification"], "SEPARATED")
        self.assertFalse(result.get("penetration_depth_qualified", False))

    def test_overlap_not_certified_as_penetration(self):
        result = self.pair(1)
        self.assertTrue(result["fcl_collision"])
        self.assertEqual(result["classification"], "CONTACT_OR_PENETRATION_UNRESOLVED")

    def test_containment_not_certified(self):
        smaller = trimesh.creation.box(extents=[1, 1, 1])
        smaller.export(self.root / "small.stl")
        result = self.pair(0, "small.stl")
        self.assertNotEqual(result["classification"], "SEPARATED")

    def test_open_mesh_indeterminate(self):
        open_mesh = self.box.copy()
        open_mesh.update_faces(np.arange(len(open_mesh.faces) - 1))
        open_mesh.export(self.root / "open.stl")
        result = self.pair(3, "open.stl")
        self.assertEqual(result["classification"], "INDETERMINATE_OPEN_GEOMETRY")

    def test_reproducible(self):
        self.assertEqual(self.pair(3), self.pair(3))

    def test_rigid_transform_guard(self):
        m = np.eye(4)
        m[0, 0] = 2
        with self.assertRaises(ValueError):
            evaluate({"unit": "mm", "tolerance": 1e-5, "parts": [
                {"id": "a", "file": "box.stl", "transform": m.tolist()}
            ]}, self.root)

    def test_edge_tangency_no_false_clearance(self):
        m = np.eye(4)
        m[0, 3] = 2
        m[1, 3] = 2
        result = evaluate({"unit": "mm", "tolerance": 1e-5, "parts": [
            {"id": "a", "file": "box.stl"},
            {"id": "b", "file": "box.stl", "transform": m.tolist()},
        ]}, self.root)
        self.assertNotEqual(result["pairs"]["a|b"]["classification"], "SEPARATED")

    def test_nested_assembly_transform(self):
        parent = np.eye(4)
        parent[0, 3] = 4
        local = np.eye(4)
        local[1, 3] = 3
        result = evaluate({"unit": "mm", "tolerance": 1e-5, "parts": [
            {"id": "frame", "file": "box.stl", "transform": parent.tolist()},
            {"id": "part", "file": "box.stl", "parent": "frame", "transform": local.tolist()},
        ]}, self.root)
        self.assertAlmostEqual(result["parts"]["part"]["bounds"][0][0], 3.0, places=5)
        self.assertAlmostEqual(result["parts"]["part"]["bounds"][0][1], 2.0, places=5)

    def test_parent_cycle_rejected(self):
        with self.assertRaisesRegex(ValueError, "cyclic"):
            evaluate({"unit": "mm", "tolerance": 1e-5, "parts": [
                {"id": "a", "file": "box.stl", "parent": "b"},
                {"id": "b", "file": "box.stl", "parent": "a"},
            ]}, self.root)

    def test_multipart_all_pairs(self):
        spec = {"unit": "mm", "tolerance": 1e-5, "parts": []}
        for i in range(3):
            m = np.eye(4)
            m[0, 3] = 4 * i
            spec["parts"].append({"id": "p" + str(i), "file": "box.stl", "transform": m.tolist()})
        report = evaluate(spec, self.root)
        self.assertEqual(len(report["pairs"]), 3)
        self.assertTrue(all(x["classification"] == "SEPARATED" for x in report["pairs"].values()))

    def test_repeated_positions_not_ccd(self):
        self.assertEqual(self.pair(3)["classification"], "SEPARATED")
        self.assertEqual(self.pair(1)["classification"], "CONTACT_OR_PENETRATION_UNRESOLVED")

    def test_degenerate_face_indeterminate(self):
        degenerate = self.box.copy()
        degenerate.faces = np.vstack((degenerate.faces, [[0, 0, 0]]))
        degenerate.export(self.root / "degenerate.stl")
        result = self.pair(3, "degenerate.stl")
        self.assertEqual(result["classification"], "INDETERMINATE_DEGENERATE_GEOMETRY")

    def test_path_escape_guard(self):
        with self.assertRaises(ValueError):
            evaluate({"unit": "mm", "tolerance": 1e-5, "parts": [
                {"id": "bad", "file": "../outside.stl"}
            ]}, self.root)

    def test_import_export_and_topology(self):
        result = evaluate({"unit": "mm", "tolerance": 1e-5, "parts": [
            {"id": "a", "file": "box.stl"}
        ]}, self.root)
        self.assertTrue(result["parts"]["a"]["watertight"])
        self.assertEqual(result["parts"]["a"]["degenerate_faces"], 0)


if __name__ == "__main__":
    unittest.main()
