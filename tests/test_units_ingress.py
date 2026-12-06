"""Equivalent representations across actual woodworking feature/tool/joint families."""
from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path
import unittest

from design_factory.contracts import JobError
from design_factory.units.ingress import (OPS, canonical, concept_projection,
    dimensional_slots, feature_fields, normalize, practical_edit_dimensions, verify_normalization)

ROOT=Path(__file__).resolve().parents[1]
EXAMPLES={1:["concept"],2:["stock-cabinet"],3:["joinery-cabinet"],5:[
    "practical-n1-drilling","practical-n2-recesses","practical-n3-tenon",
    "practical-n4-lap","practical-n5-dowels","practical-n6-mixed"]}

def load(name):
    return json.loads((ROOT/"examples"/(name+".json")).read_bytes())

def req(v,spec,mode="exact",budget=0):
    return dict(schema_version=1,request_id="ingress-test",target_operation=OPS[v],
                target_task_schema_version=v,rounding=dict(mode=mode,max_error_um=budget),concept=spec)

def change(c,path,v):
    for key in path[:-1]:
        c=c[key]
    c[path[-1]]=v

def frac(n):
    q=Fraction(n,25400)
    return f"{q.numerator}/{q.denominator} in"

class TestIngress(unittest.TestCase):
    def test_all_profiles_canonical_equivalence(self):
        total=0
        v5sites=set()
        kinds={k:set() for k in ("features","tools","joints")}
        for v, names in EXAMPLES.items():
            for name in names:
                with self.subTest(fixture=name):
                    c=load(name)
                    ref,m=normalize(req(v,c))
                    self.assertEqual(ref,canonical(c))
                    inch=deepcopy(c)
                    mm=deepcopy(c)
                    for path,rule,val in dimensional_slots(v,c):
                        quantity,unit,*_=rule
                        if quantity=="angle":
                            change(inch,path,f"{val} deg")
                            change(mm,path,f"+{val} deg")
                        else:
                            num=val*(1000 if unit=="mm" else 1)
                            change(inch,path,frac(num))
                            change(mm,path,f"{num} um")
                        total+=1
                        if v==5:
                            v5sites.add(path[-2] if type(path[-1]) is int else path[-1])
                    for d in (inch,mm):
                        observed,receipt=normalize(req(v,d))
                        self.assertEqual(observed,ref)
                        self.assertEqual(receipt["rounded_count"],0)
                        self.assertEqual(receipt["count"],m["count"])
                        self.assertTrue(verify_normalization(req(v,d),observed,receipt))
                    if v==5:
                        kinds["features"].update(f["kind"] for p in c["parts"] for f in p["features"])
                        kinds["tools"].update(t["kind"] for t in c["tools"])
                        kinds["joints"].update(j["kind"] for j in c["joints"])
        self.assertGreater(total,400)
        self.assertEqual(kinds["features"],{"dado","rabbet","blind_hole","through_hole","hole_pattern",
              "counterbore","countersink","mortise","half_lap","tenon"})
        self.assertEqual(len(kinds["joints"]),5)
        self.assertTrue({"tip_clearance_um","radial_clearance_um","side_clearance_um","start_center_um",
                         "included_angle_deg","row_pitch_um","column_pitch_um","recess_depth_um",
                         "pilot_diameter_um","mouth_diameter_um","max_diameter_um"}<=v5sites)

    def test_off_grid_and_receipt_mutation(self):
        c=load("practical-n1-drilling")
        c["parts"][0]["features"][0]["depth_um"]="1/16 in"
        with self.assertRaisesRegex(JobError,"NONREPRESENTABLE_DIMENSION"):
            normalize(req(5,c))
        with self.assertRaisesRegex(JobError,"ROUNDING_LIMIT"):
            normalize(req(5,c,"nearest-grid",2))
        request=req(5,c,"nearest-grid",3)
        norm,m=normalize(request)
        r=next(x for x in m["records"] if x["source_value"]=="1/16 in")
        self.assertEqual((r["normalized"],r["exact"],r["error"]),
                         (1590,{"numerator":"3175","denominator":"2"},{"numerator":"5","denominator":"2"}))
        self.assertTrue(verify_normalization(request,norm,m))
        r["error"]["numerator"]="4"
        with self.assertRaisesRegex(JobError,"NORMALIZATION_RECEIPT_MISMATCH"):
            verify_normalization(request,norm,m)

    def test_raw_min_rejected_before_snap(self):
        c=load("practical-n1-drilling")
        c["parts"][0]["stock_thickness_um"]="999 um"
        with self.assertRaisesRegex(JobError,"MEASUREMENT_RANGE"):
            normalize(req(5,c,"nearest-grid",10))
        c=load("stock-cabinet")
        c["parts"][0]["position_mm"][0]="-0.4 mm"
        with self.assertRaisesRegex(JobError,"MEASUREMENT_RANGE"):
            normalize(req(2,c,"nearest-grid",500))

    def test_diameter_tie_and_no_automatic_tool_repair(self):
        c=load("practical-n1-drilling")
        target=next(f for p in c["parts"] for f in p["features"] if f["kind"]=="through_hole")
        target["diameter_um"]="1/4 in"
        tool=next(t for t in c["tools"] if t["tool_id"]==target["tool_id"])
        tool["diameter_um"]="1/4 in"
        _,m=normalize(req(5,c,"nearest-grid",10))
        self.assertEqual(m["rounded_count"],2)
        self.assertEqual({r["normalized"] for r in m["records"] if r["rounded"]},{6360})
        tool["diameter_um"]=6340
        with self.assertRaisesRegex(JobError,"NORMALIZED_CONCEPT_INVALID") as e:
            normalize(req(5,c,"nearest-grid",10))
        self.assertEqual(e.exception.underlying_code,"INVALID_PRACTICAL_TOOL")

    def test_joint_fit_not_repaired(self):
        c=load("practical-n3-tenon")
        c["joints"][0]["side_clearance_um"][0]="185 um"
        with self.assertRaisesRegex(JobError,"NORMALIZED_CONCEPT_INVALID") as e:
            normalize(req(5,c,"nearest-grid",10))
        self.assertEqual(e.exception.underlying_code,"PRACTICAL_FIT_MISMATCH")

    def test_projection_is_branch_closed(self):
        for v in OPS:
            self.assertNotIn("$ref",json.dumps(concept_projection(v)))
        v5=concept_projection(5)
        b=v5["properties"]["parts"]["items"]
        f=b["properties"]["features"]["items"]["oneOf"]
        through=next(s for s in f if s["properties"]["kind"].get("const")=="through_hole")
        self.assertNotIn("depth_um",through["properties"])
        self.assertFalse(through["additionalProperties"])
        self.assertEqual(through["properties"]["diameter_um"]["oneOf"][0]["multipleOf"],20)
        d=next(p for p in f if p["properties"]["kind"].get("const")=="countersink")
        self.assertEqual(d["properties"]["included_angle_deg"]["oneOf"][0],{"const":90})
        self.assertEqual(b["properties"]["position_um"]["items"]["oneOf"][0]["multipleOf"],10)

    def test_edit_feature_registry(self):
        row=next(f for p in load("practical-n2-recesses")["parts"] for f in p["features"]
                 if f["kind"]=="countersink")
        self.assertEqual(feature_fields(row)["included_angle_deg"],"angle")
        self.assertIn((("included_angle_deg",),"angle",90),list(practical_edit_dimensions(row)))
        row["unplanned_dimension_um"]=25
        with self.assertRaisesRegex(JobError,"INVALID_MEASUREMENT_REQUEST"):
            feature_fields(row)

if __name__=="__main__":
    unittest.main()
