import copy
from fractions import Fraction as F
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ci'))
from profile_reference import arc, answers, blade, circle, fixtures, line, make, part, polygon, pt
sys.path.pop(0)

from design_factory.contracts import JobError
from design_factory.profile_contract import evaluate
from design_factory.profile_topology import make_edge, meetings, quadratic_sign

class ProfilePreflight(unittest.TestCase):
    def test_independent_area_volume_answers_all_ten_families(self):
        for tag,v in fixtures().items():
            with self.subTest(case=tag):
                r=evaluate(v)
                for result,spec,target in zip(r['parts'],v['parts'],answers()[tag],strict=True):
                    lo,hi=result['metrics']['area_um2']
                    e=F(target)*10**6
                    # Reference is rounded independently to 44 decimal digits,
                    # not an exact algebraic object. Tolerance is below even
                    # a millionth of one square micrometre.
                    self.assertLessEqual(abs((lo+hi)/2-e),F(1,10**12))
                    self.assertEqual(result['metrics']['volume_um3'],
                        (lo*spec['stock_thickness_um'],hi*spec['stock_thickness_um']))
                if tag=='P10':
                    self.assertEqual(r['segment_count'],128)
                    self.assertEqual(len(r['parts']),8)
                    self.assertLess(r['clearance_candidate_count'],100_000)
                    self.assertEqual(r['parts'][0]['loops'][0][8].radius2,2_000_000**2)

    def test_hole_boundary_and_blade_dispositions(self):
        v=fixtures()
        h=evaluate(v['P08'])['parts'][0]
        self.assertEqual(h['min_separation_um'],(1000,1000))
        self.assertEqual(h['blade_screen']['closed_opening'],'REQUIRE_ALTERNATE_PROCESS_OR_ACCESS_CUT')
        scenes=evaluate(v['P09'])['parts']
        self.assertEqual([p['blade_screen']['status'] for p in scenes],
            ['GEOMETRIC_SCREEN_PASS','GEOMETRIC_SCREEN_FAIL','NOT_ASSESSED'])
        self.assertTrue(all(p['metrics']==scenes[0]['metrics'] or p['metrics']['area_um2']==scenes[0]['metrics']['area_um2'] for p in scenes))
        p06=evaluate(v['P06'])['parts'][0]['metrics']
        self.assertTrue(all(a<=40000<=b for a,b in p06['centroid_um']))

    def test_model_denials(self):
        base=fixtures()
        def run(case,mut,code):
            with self.subTest(code=code):
                v=copy.deepcopy(base[case]);mut(v,v['parts'][0])
                with self.assertRaises(JobError) as e:evaluate(v)
                self.assertEqual(e.exception.code,code)
        run('P01',lambda v,p:p.update(extra=1),'PROFILE_INVALID_SCHEMA')
        run('P01',lambda v,p:v.update(unit='mm'),'PROFILE_INVALID_SCHEMA')
        run('P01',lambda v,p:p.update(stock_length_um=True),'PROFILE_INVALID_SCHEMA')
        run('P01',lambda v,p:p.update(stock_length_um=10_001),'PROFILE_INVALID_SCHEMA')
        run('P01',lambda v,p:p['outer'][0].update(end_um=pt(10,0)),'PROFILE_OPEN_LOOP')
        run('P01',lambda v,p:p['outer'][0].update(end_um=pt(0,0)),'PROFILE_ZERO_EDGE')
        run('P01',lambda v,p:p.update(outer=polygon([(0,0),(0,80),(100,80),(100,0)])),'PROFILE_LOOP_WINDING')
        run('P01',lambda v,p:p.update(outer=polygon([(0,0),(100,80),(100,0),(0,80)])),'PROFILE_SELF_INTERSECTION')
        run('P02',lambda v,p:p['outer'][2].update(via_um=pt(100,75)),'PROFILE_COLLINEAR_ARC')
        run('P02',lambda v,p:p['outer'][2].update(via_um=pt(90,75)),'PROFILE_OVERSWEEP')
        run('P04',lambda v,p:p.update(stock_width_um=89000),'PROFILE_ARC_EXTREMA')
        run('P07',lambda v,p:p.update(holes=[circle(30,40,10)]),'PROFILE_LOOP_WINDING')
        run('P08',lambda v,p:p['holes'].__setitem__(1,circle(50,40,10,True)),'PROFILE_LOOP_INTERSECTION')
        run('P08',lambda v,p:p['holes'].__setitem__(1,circle(50.99,40,10,True)),'PROFILE_MIN_FEATURE')
        run('P08',lambda v,p:p['holes'].__setitem__(1,circle(51,40,10,False)),'PROFILE_LOOP_WINDING')
        run('P08',lambda v,p:p['holes'].__setitem__(1,circle(10,40,10,True)),'PROFILE_LOOP_INTERSECTION')
        run('P07',lambda v,p:p.update(outer=polygon([(10,10),(60,10),(60,60),(10,60)]),
                                                     holes=[circle(80,40,10,True)]),'PROFILE_HOLE_OUTSIDE')
        run('P09',lambda v,p:v['parts'][1].update(position_um=pt(99.99,0,0)),'PROFILE_BLANK_OVERLAP')
        run('P09',lambda v,p:p['blade_screen'].update(kerf_um=99),'PROFILE_INVALID_BLADE_DATA')
        run('P09',lambda v,p:p['blade_screen'].update(feasible=True),'PROFILE_INVALID_BLADE_DATA')
        run('P10',lambda v,p:p['outer'].__setitem__(slice(0,1),[line((0,0),(250,0)),line((250,0),(500,0))]),'PROFILE_EDGE_CAP')

    def test_direct_intersection_algebra(self):
        # One distinct tangent with irrational coordinate x = sqrt(2)/2 in a
        # single quadratic extension; equality is tested algebraically.
        self.assertEqual(quadratic_sign(F(1,2),-F(1,2),1),0)
        a=make_edge(circle(40,40,10)[0])
        tangent=make_edge(line((25,50),(55,50)))
        cut=make_edge(line((25,45),(55,45)))
        same=make_edge(circle(40,40,10)[0])
        other_half=make_edge(circle(40,40,10)[1])
        self.assertEqual(len(meetings(a,tangent)[0]),1)
        self.assertEqual(len(meetings(a,cut)[0]),2)
        self.assertTrue(meetings(a,same)[1])
        self.assertEqual(len(meetings(a,other_half)[0]),2)
        self.assertFalse(meetings(a,other_half)[1])
if __name__=='__main__':unittest.main()
