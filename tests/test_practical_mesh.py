"""Deterministic exact spatial proof tests; pinned native test lives in CI."""
import unittest
from design_factory.practical_mesh import triangles_disjoint, fan, check, intersections

class TestPracticalMesh(unittest.TestCase):
    def test_integer_sat_coplanar(self):
        a=((0,0,0),(10,0,0),(0,10,0))
        b=((8,8,0),(10,8,0),(8,10,0))
        self.assertTrue(triangles_disjoint(a,b)) # overlapping AABBs
        self.assertFalse(triangles_disjoint(a,((4,4,0),(6,4,0),(4,6,0))))
        self.assertFalse(triangles_disjoint(a,((10,0,0),(12,0,0),(12,-2,0))))

    def test_integer_sat_nonparallel(self):
        a=((0,0,0),(10,0,0),(0,10,0))
        self.assertFalse(triangles_disjoint(a,((5,0,-1),(5,0,1),(5,10,0))))
        self.assertTrue(triangles_disjoint(a,((8,8,-1),(8,8,1),(8,10,0))))
        with self.assertRaisesRegex(ValueError,"nonadjacent triangle intersection"):
            intersections([(0,1,2),(3,4,5)],a+((5,0,-1),(5,0,1),(5,10,0)),[-1,-1])

    def test_fan_requires_connected_closed_index_star(self):
        fan([(0,2,1),(0,1,3),(1,2,3),(2,0,3)],4)
        with self.assertRaisesRegex(ValueError,"nonmanifold|split"):
            fan([(0,2,1),(0,1,3),(1,2,3),(2,0,3),(0,5,4),(0,4,6),(4,5,6),(5,0,6)],7)
