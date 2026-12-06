"""Independent frozen fixture arithmetic for B-02; no CAD/Blender or producer import."""
from __future__ import annotations
import itertools
import json
import math
from pathlib import Path
import unittest

from tests.test_stock_case_math import EXTREMA, FROZEN

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
REMOTE = {
    "camera": ((0, 0, 0, 4, 3, 2), (4, 3, 2), "camera"),
    "floor": ((4096, 4095, 4094, 4098, 4099, 4097), (4, 3, 2), "floor"),
    "light": ((4096, 0, 4096, 4099, 2, 4100), (4, 3, 2), "light"),
}
REMOTE_EXTREMA = (0, 0, 0, 4099, 4099, 4100)
TIGHT = {"a":((4096,4096,4096,4097,4097,4097),(1,1,1),"ply"),
         "b":((4095,4096,4096,4096,4097,4097),(1,1,1),"ply"),
         "c":((4096,4095,4096,4097,4096,4097),(1,1,1),"ply")}
FROZEN_CASES = {**FROZEN, "remote": REMOTE, "tight": TIGHT}
FROZEN_EXTREMA = {**EXTREMA, "remote": REMOTE_EXTREMA, "tight": (4095,4095,4096,4097,4097,4097)}
FROZEN_ORIENTATIONS = {
    "cabinet": {"bottom":"xyz","left_side":"yzx","right_side":"yzx","shelf":"xyz","top":"xyz"},
    "alternate": {"bottom":"xyz","left_side":"yzx","right_side":"yzx","shelf":"zxy","top":"xyz"},
    "boundary": {"edge":"xyz","endpoint":"yzx",
                 **{f"p{i:02d}":"xyz" if i%2 else "zxy" for i in range(1,15)}},
    "remote": {"camera":"xyz","floor":"yzx","light":"zxy"},
    "tight": {pid:"xyz" for pid in TIGHT},
}

def shifted(box, displacement):
    return tuple(x + displacement[i % 3] for i, x in enumerate(box))

def oracle(case):
    """Output world mm and exact binary-representable half-mm displacements."""
    extrema = FROZEN_EXTREMA[case]
    out = {}
    for pid, (box, lwt, material) in FROZEN_CASES[case].items():
        delta = tuple((box[i] + box[i+3] - extrema[i] - extrema[i+3])/2 for i in range(3))
        perm = FROZEN_ORIENTATIONS[case][pid]
        out[pid] = {"assembled_bounds_mm": box, "exploded_bounds_mm": shifted(box,delta),
                    "displacement_mm": delta, "stock_dimensions_mm": lwt, "material_id": material,
                    "axis_permutation": list(perm), "grain_axis": perm[0], "volume_mm3": math.prod(lwt)}
    return out

class StockSceneFixtureMath(unittest.TestCase):
    def test_frozen_cabinet_deltas_and_inverse(self):
        result = oracle("cabinet")
        self.assertEqual(result["shelf"]["displacement_mm"],(0,0,-12))
        self.assertEqual(result["left_side"]["displacement_mm"],(-291,0,0))
        self.assertEqual(result["top"]["exploded_bounds_mm"],(18,0,873,582,300,891))
        for case in FROZEN_CASES:
            for row in oracle(case).values():
                self.assertEqual(shifted(row["exploded_bounds_mm"],[-v for v in row["displacement_mm"]]),
                                 row["assembled_bounds_mm"])
                for k in ("assembled_bounds_mm","exploded_bounds_mm"):
                    b=row[k]
                    self.assertEqual(math.prod(b[i+3]-b[i] for i in range(3)),row["volume_mm3"])

    def test_exploded_separation_preserves_all_original_separating_axes(self):
        contacts = 0
        for case in FROZEN_CASES:
            for a,b in itertools.combinations(oracle(case).values(),2):
                x,y=a["assembled_bounds_mm"],b["assembled_bounds_mm"]
                nx,ny=a["exploded_bounds_mm"],b["exploded_bounds_mm"]
                original_gaps=[max(x[i]-y[i+3],y[i]-x[i+3]) for i in range(3)]
                final_gaps=[max(nx[i]-ny[i+3],ny[i]-nx[i+3]) for i in range(3)]
                self.assertTrue(any(g>=0 for g in original_gaps))
                for old,new in zip(original_gaps,final_gaps):
                    if old>=0:
                        self.assertGreater(new,old)
                    contacts+=old==0
        self.assertGreater(contacts,0)

    def test_minimum_remote_reserved_fixture_and_mm_to_m(self):
        rows=json.loads((EXAMPLES/"stock-scene-remote.json").read_bytes())["parts"]
        self.assertEqual([r["part_id"] for r in rows],["camera","floor","light"])
        self.assertEqual({tuple(r["axis_permutation"]) for r in rows},
                         {("x","y","z"),("y","z","x"),("z","x","y")})
        expected=oracle("remote")
        self.assertEqual(expected["floor"]["assembled_bounds_mm"][0],4096)
        self.assertAlmostEqual(expected["floor"]["assembled_bounds_mm"][0]*0.001,4.096)
        self.assertGreater(expected["floor"]["exploded_bounds_mm"][0],4096)

if __name__ == "__main__":
    unittest.main()
