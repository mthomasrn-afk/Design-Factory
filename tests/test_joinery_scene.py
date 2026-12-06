"""Fast woodworking visualization math, routing and schema-freeze tests."""
from itertools import combinations
from pathlib import Path
import subprocess
import sys
import unittest

from design_factory.contracts import JobError
from design_factory.joinery_scene import INPUT_LIMITS, OP, OUTPUTS, grid, validate_task


class TestGrid(unittest.TestCase):
    def test_counts_order_gap_and_inverse(self):
        for n,c,r in ((2,2,1),(3,2,2),(5,3,2),(16,4,4)):
            with self.subTest(n=n):
                # Same starting centres model overlapping raw envelopes in projection.
                source={f"part-{i:02}":[0,0,0,20210,1110,1010] for i in reversed(range(n))}
                layout,deltas=grid(source)
                self.assertEqual((c,r,1020),(layout["columns"],layout["rows"],layout["gap_um"]))
                self.assertEqual(sorted(source),layout["order"])
                self.assertEqual((layout,deltas),grid(dict(reversed(tuple(source.items())))))
                actual={pid:[x+deltas[pid][i%3] for i,x in enumerate(b)] for pid,b in source.items()}
                self.assertTrue(any(a<0 for box in actual.values() for a in box))
                for a,b in combinations(actual.values(),2):
                    self.assertGreaterEqual(max(max(a[d]-b[d+3],b[d]-a[d+3]) for d in range(2)),1020)
                for pid,b in actual.items():
                    self.assertEqual(source[pid],[x-deltas[pid][i%3] for i,x in enumerate(b)])

    def test_half_grid_and_remote(self):
        start={"a":[0,0,100,1010,1200,1200],"b":[0,0,170,1000,1200,1210]}
        layout,shift=grid(start)
        self.assertEqual(layout["gap_um"],1000)
        self.assertEqual(shift,{"a":[-1005,0,0],"b":[1010,0,-70]})
        offset=4_096_000
        raised={k:[v+offset for v in row] for k,row in start.items()}
        self.assertEqual((layout,shift),grid(raised))


class TestTask(unittest.TestCase):
    def setUp(self):
        self.task={"schema_version":4,"task_id":"wood","operation":OP,"concept_sha256":"a"*64,
                   "parameters":{"unit":"um"},
                   "inputs":[dict(role=r,path=r+".json",sha256="a"*64) for r in INPUT_LIMITS],
                   "outputs":list(OUTPUTS),"limits":{"seconds":90,"memory_mib":6144,"artifact_mib":64}}

    def test_freeze_and_order(self):
        task=self.task
        task["inputs"].reverse()
        task["outputs"].reverse()
        self.assertIs(task,validate_task(task,"task.json"))
        root=Path(__file__).resolve().parents[1]
        subprocess.run([sys.executable,"-B","ci/schema_joinery_scene.py"],cwd=root,check=True)

    def test_no_task_alias_or_boolean_limits(self):
        task=self.task
        task["inputs"][0]["path"]="task.json"
        with self.assertRaisesRegex(JobError,"INVALID_SCHEMA"):
            validate_task(task,"task.json")
        task["inputs"][0]["path"]="concept.json"
        task["limits"]["seconds"]=True
        with self.assertRaisesRegex(JobError,"INVALID_LIMIT"):
            validate_task(task,"task.json")


class TestReceiptBounds(unittest.TestCase):
    def test_contrast_rounding_and_invalid_reports(self):
        from design_factory.joinery_scene_adapter import valid_contrast
        self.assertTrue(valid_contrast([.1,.134999,5]))
        self.assertTrue(valid_contrast([.1,.5,256]))
        for bad in ([.5,.5,1], [.9,.1,5], [.1,.134998,5], [.1,.5,4],
                    [.1,.5,5.0], [0.,float("inf"),5], None):
            self.assertFalse(valid_contrast(bad), bad)

    def test_volume_receipt_ceiling(self):
        from design_factory.joinery_scene_adapter import volume_receipt_ceiling
        part={"stock_bounds_um":[0,0,0,100000,200000,20000],
              "pivot_um":[50000,100000,10000],
              "finished_volume_um3":"400000000000000"}
        ceiling=volume_receipt_ceiling(part,12)
        # Independently computed worst-case expansion of axis products.
        expected=12*((50+.005)*(100+.005)*(10+.005)-50*100*10)
        self.assertGreaterEqual(ceiling, expected-1e-9)
        self.assertLess(ceiling, expected+1e-6)
        self.assertLess(ceiling, 1e12)
