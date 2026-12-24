#!/usr/bin/env python3
"""No dependency regression for D07 strict triangle surface crossing."""
from mesh_clearance_d07 import surfaces_cross,bounds,overlaps
a=((0,0,0),(2,0,0),(0,2,0))
b=((.5,.5,-1),(.5,.5,1),(.5,1.5,.5))
far=((10,10,-1),(10,10,1),(10,11,.5))
assert overlaps(bounds(a),bounds(b))
assert surfaces_cross(a,b)
assert not overlaps(bounds(a),bounds(far))
assert not surfaces_cross(a,far)
assert not surfaces_cross(a,a) # planar coincidence not strict transverse crossing
print("PASS D07 mesh probe: transverse crossing positive, remote and coplanar negative")
