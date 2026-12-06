"""Independent nominal anchors and woodworking domain boundaries."""
from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import unittest

from design_factory.contracts import JobError
from design_factory.practical_oracle import evaluate, exchange

ROOT=Path(__file__).resolve().parents[1]/"examples"

def example(n):
    return json.loads(next(ROOT.glob(f"practical-n{n}-*.json")).read_bytes())

def volume(plan,pid):
    a,b,c=map(int,plan["components"][pid]["volume"])
    return Fraction(a,10**9),Fraction(b,c*10**9)

class TestPracticalOracle(unittest.TestCase):
    def test_anchor_volumes_and_limits(self):
        cases={
            1:{"panel":(1080000,-738),"endgrain":(43200,-32)},
            2:{"panel":(518400,Fraction(-836,3)),"companion":(43200,0)},
            3:{"host":(172800,0),"guest":(Fraction("64685.888"),0)},
            4:{"first":(112000,0),"second":(112000,0)},
            5:{"first":(108000,Fraction("-403.44")),"second":(108000,Fraction("-403.44")),
               "dowel-1":(0,Fraction("377.6")),"dowel-2":(0,Fraction("377.6"))},
        }
        for n,expected in cases.items():
            with self.subTest(n=n):
                plan=evaluate(example(n))
                for pid,want in expected.items():
                    self.assertEqual(volume(plan,pid),want)
        mixed=evaluate(example(6))
        self.assertEqual((mixed["counts"]["components"],mixed["counts"]["primitives"]),(16,64))

    def test_fit_and_signed_rotation(self):
        mt=evaluate(example(3))
        self.assertEqual(mt["joints"][0]["engagement_um"],[11800])
        self.assertEqual(mt["joints"][0]["engagement_bounds_um"],[[35200,20200,18200,64800,39800,30000]])
        lap=evaluate(example(4))
        self.assertEqual(lap["components"]["second"]["stock_bounds_um"],[60000,0,0,100000,160000,20000])
        self.assertEqual(lap["joints"][0]["contact"][0]["area_um2"],["1600000000","0","1"])
        dowels=evaluate(example(5))
        self.assertEqual([[11800,11800],[11800,11800]],[j["engagement_um"] for j in dowels["joints"]])
        self.assertEqual(3*2,len(dowels["pairs"]))

    def test_same_approved_identity_independent_of_row_order(self):
        q=example(6)
        p=deepcopy(q)
        for key in ("parts","tools","joints","pins"):
            p[key].reverse()
        for row in p["parts"]:
            row["features"].reverse()
        self.assertEqual(exchange(evaluate(p),"0"*64),exchange(evaluate(q),"0"*64))

    def test_depth_changes_only_expected_component(self):
        q=example(2)
        p=deepcopy(q)
        f=next(x for row in p["parts"] for x in row["features"] if x["kind"]=="counterbore"
               and x["face"]=="t_max")
        self.assertEqual(f["recess_depth_um"],4000)
        f["recess_depth_um"]=5000
        before,after=evaluate(q),evaluate(p)
        self.assertEqual(before["components"]["companion"],after["components"]["companion"])
        self.assertEqual(volume(before,"panel")[1]-volume(after,"panel")[1],12)
        cutters=next(x["cuts"] for x in after["components"].values() if x["row"]["part_id"]=="panel")
        pilot=next(x for x in cutters if x["id"]==f["feature_id"]+"-p02")
        self.assertEqual((pilot["center_um"][2],pilot["length_um"]),(13000,13000))

    def test_strict_type_and_fit_denials(self):
        q=example(3)
        q["joints"][0]["tip_clearance_um"]=[200,200]
        with self.assertRaisesRegex(JobError,"INVALID_PRACTICAL_JOINT"):
            evaluate(q)
        q=example(3)
        q["joints"][0]["tip_clearance_um"]=210
        with self.assertRaisesRegex(JobError,"PRACTICAL_FIT_MISMATCH"):
            evaluate(q)
        q=example(4)
        q["parts"][1]["axis_permutation"]=["y","x","z"]
        with self.assertRaisesRegex(JobError,"INVALID_PRACTICAL_CONCEPT"):
            evaluate(q)
        q=example(5)
        q["pins"][0]["start_center_um"][1]+=10
        with self.assertRaisesRegex(JobError,"PRACTICAL_FIT_MISMATCH"):
            evaluate(q)
