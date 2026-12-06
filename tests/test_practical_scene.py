"""Fast, independent transport/metadata checks; not native qualification."""
from fractions import Fraction
import unittest

from design_factory.practical_scene_plan import CHECKS, OP, POLICY, TRACE, transport


def example():
    """An intentionally faceted pin whose mesh extrema differ from analytic CAD."""
    board = dict(kind="board", row=dict(material_id="ash",position_um=[0,0,0],
                                       axis_permutation=["x","y","z"],grain_axis="x"),
                 stock_bounds_um=[0,0,0,10000,10000,10000],
                 finished_bounds_um=[0,0,0,10000,10000,10000], cuts=[],
                 stock_volume=["1000000000000","0","1"],volume=["1000000000000","0","1"],
                 joint_ids=["seat"])
    pin = dict(kind="pin", row=dict(pin_id="pin",material_id="oak",start_center_um=[20000,2000,2000],
                                    axis="x",diameter_um=3000,length_um=5000),
               stock_bounds_um=[20000,500,500,25000,3500,3500],
               finished_bounds_um=[20000,500,500,25000,3500,3500], cuts=[],
               stock_volume=["0","11250000000","1"],volume=["0","11250000000","1"],
               joint_ids=["seat"])
    mesh = {"parts":[dict(part_id="pin",vertices_um=[[20000,510,501],[25000,3495,3494]],triangles=[]),
                     dict(part_id="board",vertices_um=[[0,0,0],[10000,10000,10000]],triangles=[])]}
    proof = {"components":{p:dict(cad_volume_um3=["1","2"],mesh_volume_um3=["31","3"],
                                  max_deviation_um=10,allowed_volume_difference_um3="25")
                           for p in ("pin","board")}}
    return {"components":{"pin":pin,"board":board}},mesh,{k:"a"*64 for k in TRACE},proof


class PracticalSceneTransport(unittest.TestCase):
    def test_distinct_cad_and_mesh(self):
        t = transport(*example())
        self.assertEqual(["board","pin"],t["layout"]["order"])
        self.assertEqual(["board","pin"],[p["part_id"] for p in t["mesh"]["parts"]])
        pin = t["parts"][1]
        self.assertEqual("pin",pin["kind"])
        self.assertEqual("x",pin["pin"]["axis"])
        self.assertEqual(["seat"],pin["joint_ids"])
        self.assertEqual([20000,2000,2000],pin["original_position_um"])
        self.assertEqual(Fraction(31,3),Fraction(pin["mesh_volume_um3"]))
        self.assertEqual(["0","11250000000","1"],pin["volume"])
        self.assertNotEqual(pin["finished_bounds_um"],pin["mesh_bounds_um"])

    def test_transform_inverse_and_scope(self):
        t = transport(*example())
        part = t["parts"][1]
        row = t["states"]["exploded"][1]
        # Independent coordinates from limits: union x center=12500, pitch 11000,
        # right slot centre=18000; pin x centre=22500. Union y centre=5000.
        self.assertEqual([-4500,3000,-500],row["displacement_um"])
        self.assertEqual(part["mesh_bounds_um"],[v+row["inverse_displacement_um"][i%3]
                                                for i,v in enumerate(row["mesh_bounds_um"])])
        self.assertEqual(50,POLICY["max_chord_um"])
        self.assertEqual(5,POLICY["max_transfer_um"])
        self.assertEqual("FreeCAD",POLICY["cad_authority"])
        self.assertEqual(13,len(CHECKS))
        self.assertEqual("blender.render-practical-joinery-assembly",OP)
