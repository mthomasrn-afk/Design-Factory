"""Exact nominal oracle fixtures and compatibility guards."""
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from ci.joinery_cases import ANCHORS, CASES
from design_factory.contracts import JobError
from design_factory.joinery_contract import validate, validate_task, ROLES, OP
from design_factory.joinery_oracle import canonical, evaluate, preflight, verify_drawing

ROOT=Path(__file__).resolve().parents[1]

class JoineryOracleTests(unittest.TestCase):
    def test_cabinet_anchors(self):
        a=ANCHORS["cabinet"]
        return_scale=10**9
        data=evaluate(validate(CASES["cabinet"]()))
        for pid in ("left","right"):
            p=data["parts"][pid]
            self.assertEqual(p["stages"][0]["volume"],a["side_stock_mm3"]*return_scale)
            self.assertEqual(p["volume"],a["side_final_mm3"]*return_scale)
            self.assertEqual(p["stages"][0]["volume"]-p["volume"],a["side_removed_mm3"]*return_scale)
        for fit in data["joints"]:
            guest=fit["guest_id"]
            self.assertEqual(fit["finished_intersection_volume_um3"],"0")
            if guest=="shelf":
                self.assertEqual(fit["penetration_um"],a["shelf_engagement_um"])
                self.assertEqual(int(fit["raw_overlap_volume_um3"]),a["shelf_raw_overlap_mm3"]*return_scale)
                self.assertTrue(all(w["contact_area_um2"]==0 for w in fit["walls"].values()))
            else:
                self.assertEqual(int(fit["raw_overlap_volume_um3"]),a["rabbet_raw_overlap_mm3"]*return_scale)
                self.assertEqual(fit["walls"]["bottom"]["contact_area_um2"],a["rabbet_bottom_mm2"]*10**6)
                self.assertEqual([w["contact_area_um2"] for k,w in fit["walls"].items() if k!="bottom" and w["present"]],
                                 [a["rabbet_flank_mm2"]*10**6])

    def test_fixture_identity_and_order(self):
        for name,make in CASES.items():
            orig=make()
            path=ROOT/"examples"/f"joinery-{name}.json"
            self.assertEqual(json.loads(path.read_bytes()),orig)
            before=preflight(evaluate(validate(orig)),"0"*64)
            for key in ("parts","tools","joints"):
                orig[key].reverse()
            for p in orig["parts"]:
                p["features"].reverse()
            self.assertEqual(before,preflight(evaluate(validate(orig)),"0"*64))

    def test_remote_exact_thresholds(self):
        for name in ("distributed","maximal"):
            case=validate(CASES[name]())
            result=evaluate(case)
            if name=="distributed":
                self.assertEqual((len(case["parts"]),sum(len(p["features"]) for p in case["parts"])),(16,32))
                self.assertEqual(max(len(p["features"]) for p in case["parts"]),8)
                self.assertEqual(result["joints"][0]["walls"]["bottom"]["gap_um"],10)
            else:
                self.assertEqual(max(result["parts"]["host"]["bounds"][3:]),8192000)
                self.assertGreater(result["parts"]["host"]["stages"][0]["volume"],2**53)

    def test_complexity_guard_direct_only(self):
        case=CASES["cabinet"]()
        # Installed bounds are wider than the current accepted low-dimensional
        # domain; exercise guards by lowering a test-only in-process threshold.
        for key in ("cells_part","cells","cuboids_part","cuboids","triangles","vertices"):
            with patch.dict("design_factory.joinery_oracle.CAPS",{key:1}):
                with self.assertRaisesRegex(JobError,"JOINERY_COMPLEXITY_LIMIT"): evaluate(case)

    def test_task_exact_typed_boundary(self):
        task=dict(schema_version=3,task_id="cabinet",operation=OP,concept_sha256="a"*64,
                  parameters={"unit":"um"},inputs=[dict(role="concept",path="c.json",sha256="a"*64)],
                  outputs=list(ROLES),limits=dict(seconds=90,memory_mib=6144,artifact_mib=64))
        self.assertIs(validate_task(task),task)
        task["limits"]["seconds"]=True
        with self.assertRaisesRegex(JobError,"INVALID_LIMIT"): validate_task(task)

    def test_active_svg_rejected(self):
        wanted=evaluate(CASES["cabinet"]())
        with self.assertRaises(ValueError):
            verify_drawing(b'<!DOCTYPE svg><svg/>',wanted)
