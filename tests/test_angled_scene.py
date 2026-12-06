"""Direct synthetics for the v7 planar certificate and v8 scene roster."""
from copy import deepcopy
import unittest

from design_factory.angled_mesh import certify
from design_factory.angled_scene_plan import TRACE, transport
from design_factory.angled_oracle import derive

DIGEST = "1"*64
FRAME = "right-handed z-up"


def concept():
    return dict(schema_version=1,unit="um",coordinate_frame=FRAME,label="Synthetic miter certificate",
                kind="straight_stock",specification=dict(parts=[
                    dict(part_id="blank",material_id="wood",stock_length_um=100000,
                         stock_width_um=30000,stock_thickness_um=10000,position_um=[10000,20000,30000],
                         axis_permutation=["x","y","z"],grain_axis="x",cut_family="miter",
                         ends=dict(min=dict(at_zero_um=10000,at_max_um=30000),
                                   max=dict(at_zero_um=80000,at_max_um=90000)))]))


def triangulated(poly, pid="blank"):
    # CCW work-plane footprint independently specified from straight end
    # intercepts; do not use the implementation's cells or face producer.
    lo = [(x,y,30000) for x,y in poly]
    hi = [(x,y,40000) for x,y in poly]
    triangles = [(lo[0],lo[i+1],lo[i]) for i in range(1,len(poly)-1)]
    triangles += [(hi[0],hi[i],hi[i+1]) for i in range(1,len(poly)-1)]
    for i in range(len(poly)):
        j = (i+1)%len(poly)
        triangles += [(lo[i],lo[j],hi[j]),(lo[i],hi[j],hi[i])]
    vertices = sorted(set(lo+hi))
    lookup = {v:i for i,v in enumerate(vertices)}
    ix=[]
    for t in triangles:
        order = [lookup[v] for v in t]
        i = order.index(min(order))
        ix.append(order[i:]+order[:i])
    return dict(schema_version=1,unit="um",coordinate_frame=FRAME,concept_sha256=DIGEST,
                parts=[dict(part_id=pid,vertices_um=list(map(list,vertices)),triangles=sorted(ix))])


class PlanarCertificate(unittest.TestCase):
    def setUp(self):
        self.source = concept()
        self.plan = derive(self.source)
        self.points = [(20000,20000),(90000,20000),(100000,50000),(40000,50000)]
        self.mesh = triangulated(self.points)

    def test_sloped_prism_and_solo_scene(self):
        proof = certify(self.mesh,self.plan,DIGEST)
        p = proof["components"]["blank"]
        self.assertEqual((p["vertices"],p["triangles"],p["planes"]),(8,12,6))
        self.assertEqual(p["mesh_volume_um3"],["19500000000000","1"])
        trace = dict.fromkeys(TRACE,DIGEST)
        scene = transport(self.plan,self.mesh,trace,proof)
        self.assertEqual(scene["states"]["exploded"],scene["states"]["assembled"])
        self.assertEqual(scene["parts"][0]["pivot_um"],[60000,35000,35000])

    def test_already_separated_multi_board_retains_identity_display_moves(self):
        parts = self.source["specification"]["parts"]
        right = deepcopy(parts[0])
        right["part_id"]="blank-right"
        right["position_um"][0]+=105000
        parts.append(right)
        mesh=deepcopy(self.mesh)
        mesh["parts"] += triangulated([(x+105000,y) for x,y in self.points],"blank-right")["parts"]
        plan=derive(self.source)
        proof=certify(mesh,plan,DIGEST)
        scene=transport(plan,mesh,dict.fromkeys(TRACE,DIGEST),proof)
        self.assertEqual(scene["layout"]["gap_um"],5000)
        self.assertEqual(scene["states"]["exploded"],scene["states"]["assembled"])

    def test_direct_missing_reversed_duplicate_and_degenerate_triangles(self):
        for fault in ("missing","reverse","duplicate","collapse"):
            with self.subTest(fault=fault):
                fixture = deepcopy(self.mesh)
                t = fixture["parts"][0]["triangles"]
                if fault=="missing": t.pop()
                if fault=="reverse": t[0][1],t[0][2] = t[0][2],t[0][1]
                if fault=="duplicate": t.append(t[0][:])
                if fault=="collapse": t[0][1] = t[0][2]
                t.sort()
                with self.assertRaises(ValueError):
                    certify(fixture,self.plan,DIGEST)

    def test_shifted_equal_volume_shape_does_not_pass(self):
        altered = [(x+100, y) for x,y in self.points]
        with self.assertRaisesRegex(ValueError,"analytic world envelope"):
            certify(triangulated(altered),self.plan,DIGEST)

    def test_same_bbox_and_volume_wrong_cut_angles(self):
        # Swap the assignment of intercept pairs to the y edges. Envelope
        # and trapezoid volume are identical, but the two sloping planes
        # are mirrored. Do not accept aggregate bounding-box/volume checks.
        altered = [(40000,20000),(100000,20000),(90000,50000),(20000,50000)]
        with self.assertRaisesRegex(ValueError,"analytic plane"):
            certify(triangulated(altered),self.plan,DIGEST)

    def test_forged_analytic_or_quantization_fields_are_not_wire_fields(self):
        for k,v in (("quantization_um",1000),("deviation_um",0),("cad_volume_um3",{})):
            with self.subTest(k=k):
                fixture = dict(self.mesh,**{k:v})
                with self.assertRaisesRegex(ValueError,"mesh header"):
                    certify(fixture,self.plan,DIGEST)


if __name__=="__main__":
    unittest.main()
