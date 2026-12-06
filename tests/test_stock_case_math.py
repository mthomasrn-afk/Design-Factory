"""Fixture arithmetic independent of CAD, mesh producers and implementation validators."""
from __future__ import annotations
from collections import Counter
import itertools
import json
from pathlib import Path
import unittest

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
CABINET = {
    "bottom": ((18, 0, 0, 582, 300, 18), (564, 300, 18), "plywood"),
    "left_side": ((0, 0, 0, 18, 300, 600), (300, 600, 18), "plywood"),
    "right_side": ((582, 0, 0, 600, 300, 600), (300, 600, 18), "plywood"),
    "shelf": ((18, 0, 280, 582, 300, 296), (564, 300, 16), "shelf_stock"),
    "top": ((18, 0, 582, 582, 300, 600), (564, 300, 18), "plywood"),
}
ALTERNATE = {
    "bottom": ((15, 0, 0, 465, 260, 15), (450, 260, 15), "birch"),
    "left_side": ((0, 0, 0, 15, 260, 540), (260, 540, 15), "birch"),
    "right_side": ((465, 0, 0, 480, 260, 540), (260, 540, 15), "birch"),
    "shelf": ((30, 10, 211, 450, 250, 223), (12, 420, 240), "maple"),
    "top": ((15, 0, 525, 465, 260, 540), (450, 260, 15), "birch"),
}
BOUNDARY = {
    "edge": ((0, 0, 0, 4096, 1, 1), (4096, 1, 1), "boundary_stock"),
    "endpoint": ((4095, 1, 0, 4096, 2, 1), (1, 1, 1), "small_stock"),
    **{f"p{i:02d}": ((i - 1, 1, 0, i, 2, 1), (1, 1, 1), "small_stock") for i in range(1, 15)},
}
FROZEN = {"cabinet": CABINET, "alternate": ALTERNATE, "boundary": BOUNDARY}
EXTREMA = {"cabinet": (0, 0, 0, 600, 300, 600), "alternate": (0, 0, 0, 480, 260, 540),
           "boundary": (0, 0, 0, 4096, 2, 1)}
MATERIAL = {"cabinet": Counter(plywood=4, shelf_stock=1), "alternate": Counter(birch=4, maple=1),
            "boundary": Counter(boundary_stock=1, small_stock=15)}

def actual_oracle(concept):
    result = {}
    for p in concept["parts"]:
        dims = tuple(p[f"stock_{field}_mm"] for field in ("length", "width", "thickness"))
        p0 = p["position_mm"]
        d = dict(zip(p["axis_permutation"], dims, strict=True))
        bounds = (*p0, p0[0] + d["x"], p0[1] + d["y"], p0[2] + d["z"])
        assert p["grain_axis"] == p["axis_permutation"][0]
        assert p["part_id"] not in result
        result[p["part_id"]] = bounds, dims, p["material_id"]
    return result

class TestFrozenFixtures(unittest.TestCase):
    def test_independent_expected_boxes_dimensions_and_material(self):
        for name, expected in FROZEN.items():
            with self.subTest(name=name):
                data = json.loads((EXAMPLES / f"stock-{name}.json").read_bytes())
                self.assertEqual(actual_oracle(data), expected)

    def test_volume_and_board_count(self):
        for name, expected in FROZEN.items():
            with self.subTest(name=name):
                self.assertEqual(Counter(row[2] for row in expected.values()), MATERIAL[name])
                for b, d, _ in expected.values():
                    self.assertEqual((b[3]-b[0])*(b[4]-b[1])*(b[5]-b[2]), d[0]*d[1]*d[2])

    def test_extrema(self):
        for name, expected in FROZEN.items():
            with self.subTest(name=name):
                boxes = tuple(r[0] for r in expected.values())
                self.assertEqual(tuple(min(b[i] for b in boxes) for i in range(3)) +
                                 tuple(max(b[i] for b in boxes) for i in range(3, 6)), EXTREMA[name])

    def test_pairwise_overlap_and_abutment(self):
        for name, expected in FROZEN.items():
            with self.subTest(name=name):
                faces = 0
                for (a, _, _), (b, _, _) in itertools.combinations(expected.values(), 2):
                    d = [min(a[i+3], b[i+3])-max(a[i], b[i]) for i in range(3)]
                    self.assertFalse(all(v > 0 for v in d))
                    faces += (d.count(0) == 1 and min(d) == 0)
                self.assertGreater(faces, 0)

if __name__ == "__main__":
    unittest.main()
