"""Pure arithmetic and bounded concept checks, independent of native kernels."""
from copy import deepcopy
from decimal import Decimal as D, localcontext
from fractions import Fraction as Q
import json
from pathlib import Path
import unittest

from design_factory.angled_oracle import derive, bounds, finished_faces
from design_factory.contracts import JobError

EXAMPLES = Path(__file__).resolve().parents[1]/"examples"/"angled"


def sample(n):
    return json.loads((EXAMPLES/f"a{n:02d}.json").read_text())


def signed_volume(faces):
    """Signed tetrahedral integral, not the cut/area producer formula."""
    def triple(a,b,c):
        return sum(a[i]*(b[(i+1)%3]*c[(i+2)%3]-b[(i+2)%3]*c[(i+1)%3]) for i in range(3))
    return Q(1,6)*sum(triple(f[0],a,b) for f in faces for a,b in zip(f[1:],f[2:]))


class TestAngledGeometry(unittest.TestCase):
    def test_every_fixture(self):
        expected = [(3,6),(4,8),(6,12),(8,16),(5,10),(2,4),(1,2),(2,7),(2,7),(16,32)]
        for n,(parts,cuts) in enumerate(expected,1):
            with self.subTest(fixture=n):
                g=derive(sample(n))
                self.assertEqual(parts,len(g["parts"]))
                self.assertEqual(cuts,sum(len(p["cuts"]) for p in g["parts"]))
                for p in g["parts"]:
                    self.assertEqual(len(p["cuts"])+1,len(p["stages"]))
                    lo,hi=bounds(signed_volume(finished_faces(p))-p["volume"])
                    self.assertLessEqual(lo,0); self.assertGreaterEqual(hi,0)
                    self.assertLess(hi-lo,1) # µm³, independent of native tolerance
                    for lo,hi in p["raw_bounds"]+p["finished_bounds"]:
                        self.assertGreaterEqual(bounds(lo)[0],0)
                        self.assertLessEqual(bounds(hi)[1],4096000)

    def test_hexagon_closed_form(self):
        d=derive(sample(3))
        g=d["fit"]
        with localcontext() as ctx:
            ctx.prec=58
            inner=D(200000)-2*25000/D(3).sqrt()
            ring=6*(inner+200000)*25000/2
            vol=ring*19050
            for value,expected in ((g["inner_lengths_um"][0],inner),(g["ring_area_um2"],ring),
                                   (g["ring_volume_um3"],vol)):
                a,b=bounds(value)
                self.assertLessEqual(D(a.numerator)/D(a.denominator),expected)
                self.assertGreaterEqual(D(b.numerator)/D(b.denominator),expected)
        self.assertEqual(g["closure"],"regular-symbolic-direction-closure")
        self.assertEqual(len(g["seams"]),6)
        self.assertTrue(all(x["exterior_deg"]==60 and x["interior_deg"]==120 for x in g["seams"]))
        for p in d["parts"]:
            self.assertEqual([30,-30],[r["angle_deg"] for r in p["features"]])
            self.assertEqual([0,200000],[r["long_point_um"] for r in p["features"]])

    def test_independent_dovetail_exact(self):
        for n,s,c in ((8,8,0),(9,6,200)):
            d=derive(sample(n))
            self.assertEqual(d["fit"]["pitch_um"],32000)
            self.assertEqual(d["fit"]["root_width_um"],12000)
            self.assertEqual(d["fit"]["tip_width_um"],12000+Q(36000,s))
            self.assertEqual(d["fit"]["pin_webs_um"][0][3],12000-Q(18000,s)-c)
            self.assertEqual(d["fit"]["pin_webs_um"][1][3]-d["fit"]["pin_webs_um"][1][2],
                             32000-12000-Q(36000,s)-2*c)
            self.assertEqual(d["parts"][0]["volume"],
                (70000*100000+3*Q(12000+12000+Q(36000,s),2)*18000)*19050)
            self.assertEqual(d["parts"][1]["volume"],
                85000*18000*100000 + 18000*19050*(100000-3*(12000+Q(18000,s)+2*c)))
            with localcontext() as ctx:
                ctx.prec=55
                x=D(c)/(1+(D(1)/s)**2).sqrt()
                lo,hi=bounds(d["fit"]["normal_gap_um"])
                self.assertLessEqual(D(lo.numerator)/D(lo.denominator),x)
                self.assertGreaterEqual(D(hi.numerator)/D(hi.denominator),x)

    def test_independent_angles_and_order(self):
        c=sample(6)
        g=derive(c)
        east,north=g["parts"]
        self.assertEqual(("east","north"),(east["id"],north["id"]))
        lo,hi=bounds(north["features"][0]["angle_deg"])
        # atan(21000/45000) * 180/pi to twelve decimal places.
        self.assertAlmostEqual(float((lo+hi)/2),25.016893478100,places=10)
        self.assertLess(hi-lo,Q(1,100000))
        c["specification"]["parts"].reverse()
        self.assertEqual(g,derive(c))
        self.assertEqual(east["raw_bounds"],((155000,200000),(85000,335000),(0,19050)))

    def test_geometry_denials(self):
        def f(n,**updates):
            c=sample(n)
            c["specification"].update(updates)
            return c
        def s(**updates):
            c=sample(6)
            c["specification"]["parts"][0].update(updates)
            return c
        cases=[
            (f(1,sides=5),"INVALID_FRAME_GEOMETRY"),
            (f(1,first_edge_direction="+y"),"INVALID_FRAME_GEOMETRY"),
            (f(1,origin_um=[0,0,0]),"ANGLED_WORLD_ENVELOPE"),
            (f(1,member_width_um=100000),"INVALID_FRAME_GEOMETRY"),
            (f(1,outer_side_um=4096010),"INVALID_FRAME_GEOMETRY"),
            (f(2,member_width_um=True),"INVALID_FRAME_GEOMETRY"),
            (f(2,thickness_um=5000.0),"INVALID_FRAME_GEOMETRY"),
            (f(2,thickness_um=19051),"INVALID_FRAME_GEOMETRY"),
            (f(5,vertices_um=[[0,0],[0,120000],[100000,180000],[250000,100000],[200000,0]]),
             "INVALID_FRAME_GEOMETRY"),
            (f(5,vertices_um=[[0,0],[250000,100000],[200000,0],[0,120000],[100000,180000]]),
             "INVALID_FRAME_GEOMETRY"),
            (f(5,vertices_um=[[0,0],[200000,0],[50000,50000],[100000,180000],[0,120000]]),
             "INVALID_FRAME_GEOMETRY"),
            (f(5,vertices_um=[[0,0],[100000,0],[200000,0],[100000,180000],[0,120000]]),
             "INVALID_FRAME_GEOMETRY"),
            (f(5,vertices_um=[[0,0],[100000,0],[100000,0],[100000,180000],[0,120000]]),
             "INVALID_FRAME_GEOMETRY"),
            (f(5,vertices_um=[[200000,0],[250000,100000],[100000,180000],[0,120000],[0,0]]),
             "INVALID_FRAME_GEOMETRY"),
            (s(part_id="../escape"),"INVALID_ANGLED_ID"),
            (s(part_id="east"),"DUPLICATE_PART_ID"),
            (s(cut_family="compound"),"INVALID_END_CUT"),
            (s(grain_axis="z"),"INVALID_GRAIN"),
            (s(axis_permutation=["x","z","y"]),"INVALID_ORIENTATION"),
            (s(position_um=[180000,85000,0]),"ANGLED_RAW_INTERSECTION"),
            (s(ends={"min":{"at_zero_um":-10,"at_max_um":31000},
                     "max":{"at_zero_um":245000,"at_max_um":220000}}),"INVALID_END_CUT"),
            (s(ends={"min":{"at_zero_um":241000,"at_max_um":244000},
                     "max":{"at_zero_um":245000,"at_max_um":220000}}),"INVALID_END_CUT"),
            (s(ends={"min":{"at_zero_um":10000,"at_max_um":245000},
                     "max":{"at_zero_um":245000,"at_max_um":250000}}),"INVALID_END_CUT"),
            (f(7,parts=[]),"ANGLED_PART_LIMIT"),
            (f(8,tail_count=9),"INVALID_DOVETAIL"),
            (f(8,tail_count=1),"INVALID_DOVETAIL"),
            (f(8,slope_numerator=2),"INVALID_DOVETAIL"),
            (f(8,slope_denominator=13),"INVALID_DOVETAIL"),
            (f(8,end_margin_um=3010),"INVALID_DOVETAIL"),
            (f(9,clearance_um=510),"INVALID_DOVETAIL"),
            (f(9,root_width_um=42000),"INVALID_DOVETAIL"),
            (f(9,origin_um=[4090000,0,0]),"ANGLED_WORLD_ENVELOPE"),
        ]
        for i,(c,code) in enumerate(cases):
            with self.subTest(case=i,expected=code):
                original=deepcopy(c)
                with self.assertRaises(JobError) as e:
                    derive(c)
                self.assertEqual(e.exception.code,code)
                self.assertEqual(c,original)


if __name__ == "__main__":
    unittest.main()
