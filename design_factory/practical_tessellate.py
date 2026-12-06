"""Tessellate actual FreeCAD BRep faces, with common boundary vertices."""
import json
from collections import defaultdict
from math import floor
from .practical_mesh import round_surfaces, tag, certify, assess_reference

DEFLECTION_MM=.015
ANGULAR_DEFLECTION_RAD=.25

def q(vector):
    """Nearest um; exact half rounds away from zero (before path validation)."""
    return tuple((1 if v>=0 else -1)*floor(abs(v)*1000+.5) for v in vector)

def axis_of(vector):
    a=list(vector)
    k=max(range(3),key=lambda i:abs(a[i]))
    if abs(abs(a[k])-1)>1e-8 or any(abs(x)>1e-8 for i,x in enumerate(a) if i!=k):
        raise ValueError("unsupported native face axis")
    return k

def native_patch(f,v,component):
    typ=type(f.Surface).__name__.lower()
    k=axis_of(f.Surface.Axis)
    normal=f.normalAt(*[(a+b)/2 for a,b in zip(f.ParameterRange[::2],f.ParameterRange[1::2])])
    if typ=="plane":
        coord=v[0][k]
        if any(x[k]!=coord for x in v):
            raise ValueError("nonplanar native patch")
        return typ,dict(axis="xyz"[k],coord_um=coord,normal=1 if normal[k]>0 else -1)
    if typ not in ("cylinder","cone"):
        raise ValueError("unsupported native curved face")
    lo,hi=min(p[k] for p in v),max(p[k] for p in v)
    refs=[s for t,s in round_surfaces(component) if typ==t and s["axis"]=="xyz"[k]
          and s["center_um"][k]==lo and lo+s["length_um"]==hi
          and all(abs(f.Surface.Center[i]*1000-s["center_um"][i])<=.01
                  for i in range(3) if i!=k)]
    if len(refs)!=1:
        raise ValueError("unidentified/ambiguous native round patch")
    return typ,refs[0]

def extract(shapes,plan):
    """One shared OCC triangulation per solid. Face APIs reuse matched seam samples."""
    if set(shapes)!=set(plan["components"]):
        raise ValueError("native shape inventory differs from expected components")
    out=[]
    total_vertices=total_triangles=0
    for pid,component in sorted(plan["components"].items()):
        shape=shapes[pid]
        import MeshPart
        # Seed common OCC edge sampling instead of the face default angular grid,
        # which oversamples 1 mm bores into collinear 1 um vertices.
        MeshPart.meshFromShape(Shape=shape,LinearDeflection=DEFLECTION_MM,
                               AngularDeflection=ANGULAR_DEFLECTION_RAD,Relative=False)
        grouped={}
        vertices=set()
        triangle_count=0
        for face in shape.Faces:
            raw,tris=face.tessellate(DEFLECTION_MM)
            triangle_count+=len(tris)
            if triangle_count>16384 or total_triangles+triangle_count>65536:
                raise ValueError("native mesh triangle cap")
            coords=[q(p) for p in raw]
            t,s=native_patch(face,coords,component)
            key=tag(t,s)
            group=grouped.setdefault(key,(t,s,[]))
            for tri in tris:
                tt=tuple(coords[n] for n in tri)
                if len(set(tt))!=3:
                    raise ValueError("native quantization degenerates a triangle")
                start=tt.index(min(tt))
                group[2].append(tt[start:]+tt[:start])
                vertices.update(tt)
                if len(vertices)>8192 or total_vertices+len(vertices)>32768:
                    raise ValueError("native mesh vertex cap")
        total_vertices+=len(vertices)
        total_triangles+=triangle_count
        pts=sorted(vertices)
        index={p:i for i,p in enumerate(pts)}
        faces=[]; patches=[]
        for n,(t,s,triangles) in enumerate(grouped[k] for k in sorted(grouped)):
            patches.append(dict(patch_id=f"p{n:04d}",type=t,surface=s,triangle_start=len(faces),
                                triangle_count=len(triangles)))
            faces.extend(tuple(index[v] for v in tri) for tri in sorted(triangles))
        out.append(dict(part_id=pid,vertices_um=pts,triangles=faces,patches=patches))
    return out

def emit(shapes,plan,approved):
    value=dict(schema_version=1,unit="um",coordinate_frame="right-handed z-up",
               concept_sha256=approved,parts=extract(shapes,plan))
    raw=(json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
    if len(raw)>4<<20:
        raise ValueError("mesh transport exceeds 4 MiB")
    return raw

def check_native(decoded,reopened_shapes,plan):
    """Bind every patch and boundary to independently reopened native BRep."""
    reference=json.loads(emit(reopened_shapes,plan,decoded["concept_sha256"]))
    certify(reference,plan,decoded["concept_sha256"])
    assess_reference(decoded["parts"],reference["parts"])
