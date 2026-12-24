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

    def test_import_export_and_topology(self):
        result = evaluate({"unit": "mm", "tolerance": 1e-5, "parts": [
            {"id": "a", "file": "box.stl"}
        ]}, self.root)
        self.assertTrue(result["parts"]["a"]["watertight"])
        self.assertEqual(result["parts"]["a"]["degenerate_faces"], 0)


if __name__ == "__main__":
    unittest.main()
