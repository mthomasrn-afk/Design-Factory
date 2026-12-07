"""Independent reference and evidence-rejection regressions."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path
import unittest

from ci.angled_independent import (CONCEPT_EXPECT, angle_certificate, analytic_closure,
                                   concept_faults, fixture_receipts, prove_pi, reference, verify)
from design_factory.angled_oracle import Interval, derive


FIXTURES=Path(__file__).resolve().parents[1]/"examples"/"angled"


def read(i):
    return json.loads((FIXTURES/f"a{i:02d}.json").read_bytes())


class IndependentAngles(unittest.TestCase):
    def test_closed_forms(self):
        prove_pi()
        for n in (3,4,6,8):
            self.assertEqual(len(analytic_closure(n)[1]),n)
        parts,fit=reference(read(3))
        self.assertAlmostEqual(float(parts["member-01"]["inner"])/1000,171.1324865405,9)
        self.assertAlmostEqual(float(fit["ring_volume"])/10**9,530255.54014477,7)
        _,fit=reference(read(9))
        self.assertEqual((fit["pitch"],fit["tip"],fit["webs"]["outer-tip"],fit["webs"]["inner-tip"]),
                         (32000,18000,8800,13600))
        self.assertEqual(fit["normal_gap_squared"],Fraction(200**2*36,37))
        self.assertGreater(fit["normal_gap"],Decimal("197.27"))
        self.assertLess(fit["normal_gap"],Decimal("197.28"))

    def test_exact_oracle_fixture_matrix(self):
        self.assertEqual(len(fixture_receipts(FIXTURES)),10)

    def test_signed_interval_quotient_exact_endpoint_enclosure(self):
        Q = Fraction
        for a, b in ((Q(1), Q(2)), (Q(-2), Q(-1)), (Q(-2), Q(3))):
            for c, d in ((Q(300000), Q(300001)), (Q(-300001), Q(-300000))):
                result = Interval(a, b) / Interval(c, d)
                extrema = [x / y for x in (a, b) for y in (c, d)]
                self.assertLessEqual(result.lo, min(extrema))
                self.assertGreaterEqual(result.hi, max(extrema))
                self.assertLess(min(extrema) - result.lo, Q(1, 10**24))
                self.assertLess(result.hi - max(extrema), Q(1, 10**24))

    def test_maximum_frame_members_and_tail_count(self):
        frame = read(5)
        frame["specification"]["vertices_um"] = [
            [-300000, 0], [-259810, -150000], [-150000, -259810],
            [0, -300000], [150000, -259810], [259810, -150000],
            [300000, 0], [259810, 150000], [150000, 259810],
            [0, 300000], [-150000, 259810], [-259810, 150000],
        ]
        plan = derive(frame)
        self.assertEqual(len(plan["parts"]), 12)
        verify(frame, plan)
        dovetail = read(9)
        dovetail["specification"].update(tail_count=8, width_um=300000)
        plan = derive(dovetail)
        self.assertEqual(len(plan["fit"]["tail_bands_um"]), 8)
        verify(dovetail, plan)

    def test_swapped_short_long_points(self):
        c=read(6)
        result=derive(c)
        end=result["parts"][0]["features"][0]
        end["long_point_um"],end["short_point_um"]=end["short_point_um"],end["long_point_um"]
        with self.assertRaises(AssertionError):
            verify(c,result)

    def test_forged_or_inward_angle_interval(self):
        c=read(7)
        result=derive(c)
        end=result["parts"][0]["features"][0]
        a=end["angle_deg"]
        with self.assertRaises(AssertionError):
            end["angle_deg"]=Interval(-a.hi,-a.lo)
            verify(c,result)
        exact=(a.lo+a.hi)/2
        with self.assertRaises(AssertionError):
            angle_certificate(Interval(exact,exact),Fraction(1,3))

    def test_forged_same_volume_shifted_member(self):
        c=read(3)
        result=derive(c)
        p=result["parts"][0]
        ox,oy,oz=p["origin"]
        p["origin"]=(ox+100,oy,oz)
        with self.assertRaises(AssertionError):
            verify(c,result)

    def test_coherently_reversed_seam_endpoint(self):
        c=read(3)
        result=derive(c)
        s=result["fit"]["seams"][0]
        s["inner"],s["outer"]=s["outer"],s["inner"]
        with self.assertRaises(AssertionError):
            verify(c,result)

    def test_dovetail_slot_schedule_matches_independent_cut_widths(self):
        import csv, io
        from design_factory.angled_emit import build_documents
        for fixture,expected in ((8,[(12000,9750),(20000,15500),(20000,15500),(12000,9750)]),
                                 (9,[(12000,9000),(20000,14000),(20000,14000),(12000,9000)])):
            c=read(fixture)
            plan=derive(c)
            verify(c,plan)
            tail=next(p for p in plan["parts"] if p["id"]=="tail-board")
            self.assertEqual([(f["root_width_um"],f["tip_width_um"]) for f in tail["features"]],expected)
            rows=csv.DictReader(io.StringIO(build_documents(c,plan)["machining"].decode()))
            def q(s):
                d=json.loads(s)
                return Fraction(d["numerator"],d["denominator"])
            self.assertEqual([(q(r["root_width_um"]),q(r["tip_width_um"])) for r in rows
                              if r["part_id"]=="tail-board"],expected)
            bad=deepcopy(plan)
            f=next(p for p in bad["parts"] if p["id"]=="tail-board")["features"][1]
            f["root_width_um"],f["tip_width_um"]=12000,18000
            with self.assertRaises(AssertionError):
                verify(c,bad)
            # A producer and its feature metadata may agree yet disagree with
            # the actual cutter. The measurement boundary must reject that too.
            from design_factory.units import angled_presentation as u
            from design_factory.contracts import JobError
            docs=build_documents(c,bad)
            tables={r:u._csv(docs[r]) for r in u.TABLES}
            with self.assertRaises(JobError):
                u._reference_tables(bad,tables)

    def test_fault_matrix_inventory(self):
        rows=concept_faults(dict(regular=read(3),explicit_convex=read(5),straight_stock=read(6),
                                 through_dovetail=read(9)))
        self.assertEqual(rows.keys(),CONCEPT_EXPECT.keys())
        self.assertEqual(len(rows),len(set(rows.values())))
        self.assertGreater(len(rows),50)
