"""Independent source-of-truth oracle, evaluated without producer code."""
from __future__ import annotations
from collections import Counter
import csv
import math
from pathlib import Path
import xml.etree.ElementTree as ET

XYZ_TOL=0.001
ABS_VOL=0.001
REL_VOL=1e-7

def expect(spec,edit=0):
    width=spec["top_width"]
    depth=spec["top_depth"]
    height=spec["leg_height"]
    thick=spec["top_thickness"]
    l=spec["leg_width"]
    x=spec["inset"]
    result={"Top":([0,0,height,width+edit,depth,height+thick],spec["top_material"])}
    for n in range(4):
        i=width-x-l if n&1 else x
        j=depth-x-l if n&2 else x
        result[f"Leg{n+1}"]=([i,j,0,i+l,j+l,height],spec["leg_material"])
    return result

def approx(a,b,tol=XYZ_TOL):
    return len(a)==len(b) and all(math.isfinite(x) and abs(x-y)<=tol for x,y in zip(a,b))

def corners(bounds):
    a,b,c,d,e,f=bounds
    return [(x,y,z) for x in (a,d) for y in (b,e) for z in (c,f)]

def mesh_checks(mesh,spec):
    if (type(mesh) is not dict or set(mesh)!={"schema_version","unit","axes","parts"}
        or type(mesh["schema_version"]) is not int or mesh["schema_version"]!=1
        or mesh["unit"]!="mm" or mesh["axes"]!="right-handed z-up"
        or type(mesh["parts"]) is not list or len(mesh["parts"])!=5):
        raise ValueError("mesh header")
    expected=expect(spec)
    found=set()
    for part in mesh["parts"]:
        if (type(part) is not dict or set(part)!={"id","material","vertices","triangles"}
            or type(part["id"]) is not str or part["id"] in found or part["id"] not in expected):
            raise ValueError("mesh identity")
        found.add(part["id"])
        bounds,mat=expected[part["id"]]
        if part["material"]!=mat or type(part["vertices"]) is not list or len(part["vertices"])!=8:
            raise ValueError("mesh material or vertices")
        remaining=corners(bounds)
        for v in part["vertices"]:
            if type(v) is not list or len(v)!=3 or any(type(c) not in (int,float) or abs(c)>4096 for c in v):
                raise ValueError("mesh coordinates")
            matched=[i for i,c in enumerate(remaining) if approx(v,c)]
            if len(matched)!=1:
                raise ValueError("wrong mesh dimensions")
            remaining.pop(matched[0])
        faces=part["triangles"]
        if type(faces) is not list or len(faces)!=12:
            raise ValueError("mesh face count")
        coverage=Counter()
        edges=Counter()
        seen=set()
        oriented=0.0
        for face in faces:
            if (type(face) is not list or len(face)!=3 or any(type(i) is not int or not 0<=i<8 for i in face)
                or len(set(face))!=3 or tuple(sorted(face)) in seen):
                raise ValueError("mesh face index")
            seen.add(tuple(sorted(face)))
            p,q,r=(part["vertices"][i] for i in face)
            planes=[(k,side) for k in range(3) for side in (0,3)
                    if all(abs(v[k]-bounds[k+side])<=XYZ_TOL for v in (p,q,r))]
            if len(planes)!=1:
                raise ValueError("mesh face diagonal plane")
            coverage.update(planes)
            edges.update([(face[0],face[1]),(face[1],face[2]),(face[2],face[0])])
            oriented+=(p[0]*(q[1]*r[2]-q[2]*r[1])+p[1]*(q[2]*r[0]-q[0]*r[2])+p[2]*(q[0]*r[1]-q[1]*r[0]))/6
        volume=math.prod(bounds[k+3]-bounds[k] for k in range(3))
        if (len(coverage)!=6 or set(coverage.values())!={2} or any(n!=1 or edges[b,a]!=1 for (a,b),n in edges.items())
             or not math.isclose(oriented,volume,rel_tol=REL_VOL,abs_tol=ABS_VOL)):
            raise ValueError("mesh not consistently closed with expected volume")
    return sorted(found)

def supporting_files(out,spec):
    with (out/"bom.csv").open(newline="",encoding="utf8") as f:
        rows=list(csv.reader(f))
    expected=expect(spec)
    entries=[[p,"1",*(str(b[j+3]-b[j]) for j in range(3)),m] for p,(b,m) in expected.items()]
    if rows!=[["id","quantity","x_mm","y_mm","z_mm","material"],*entries]:
        raise ValueError("incorrect BOM")
    root=ET.parse(out/"drawing.svg").getroot()
    checks={"width":spec["top_width"],"depth":spec["top_depth"],"height":spec["leg_height"]+spec["top_thickness"],
            "leg-width":spec["leg_width"],"leg-height":spec["leg_height"],"inset":spec["inset"]}
    if any(root.get(f"data-{k}-mm")!=str(v) for k,v in checks.items()):
        raise ValueError("wrong dimension annotations")
    validate_drawing(root,spec)
    validate_preview(ET.parse(out/"preview.svg").getroot(),spec)
    return ["bom-consistent","drawing-consistent","preview-framing"]

NS="{http://www.w3.org/2000/svg}"

def validate_drawing(root,spec):
    w,d,t,l,h,i=(spec[k] for k in ("top_width","top_depth","top_thickness","leg_width","leg_height","inset"))
    overall=h+t
    paper=(2*w+145,max(d,overall)+95)
    if (root.tag!=NS+"svg" or root.get("viewBox")!=f"0 0 {paper[0]} {paper[1]}"
            or (root.get("width"),root.get("height"))!=(f"{paper[0]}mm",f"{paper[1]}mm")):
        raise ValueError("incorrect paper scale")
    wanted=[(25,32,w,t),(25+i,32+t,l,h),(25+w-i-l,32+t,l,h),(w+68,32,w,d)]
    rect=[tuple(float(x.get(k)) for k in ("x","y","width","height")) for x in root.iter(NS+"rect")]
    if rect!=wanted:
        raise ValueError("drawing geometry or placement mismatch")
    # Independent dimension line endpoints, including ticks.
    paths=list(root.iter(NS+"path"))
    expected=[(25,20,"h",w),(25,16,"v",8),(25+w,16,"v",8),
              (w+68,20,"h",w),(w+68,16,"v",8),(2*w+68,16,"v",8),
              (2*w+78,32,"v",d),(2*w+74,32,"h",8),(2*w+74,32+d,"h",8),
              (15,32,"v",overall),(11,32,"h",8),(11,32+overall,"h",8)]
    if len(paths)!=1 or paths[0].get("d")!=" ".join(f"M{x} {y} {axis}{n}" for x,y,axis,n in expected):
        raise ValueError("incorrect dimension lines")
    texts=[(float(e.get("x")),float(e.get("y")),e.text) for e in root.iter(NS+"text")]
    if texts!=[(25+w/2,15,f"{w} mm"),(w+68+w/2,15,f"{w} mm"),
               (2*w+84,30+d/2,f"{d} mm"),(22,70+max(d,overall),
               f"Front height {overall} mm; leg {l} × {l} × {h} mm; inset {i} mm"),
               (w+68,47+d,"Plan")]:
        raise ValueError("drawing annotations or positions mismatch")
    if any(e.get("transform") is not None for e in root.iter()):
        raise ValueError("unexpected drawing transform")


def validate_preview(root,spec):
    if root.tag!=NS+"svg" or root.get("viewBox")!="0 0 520 320":
        raise ValueError("preview not expected SVG")
    polygons=list(root.iter(NS+"polygon"))
    if Counter(p.get("data-part") for p in polygons)!={name:3 for name in expect(spec)}:
        raise ValueError("missing preview faces")
    all_points=[]
    for p in polygons:
        points=[tuple(map(float,xy.split(","))) for xy in p.get("points", "").split()]
        if len(points)!=4 or any(len(v)!=2 or not (26<=v[0]<=494 and 13.5<=v[1]<=256.5) for v in points):
            raise ValueError("preview clipping")
        if len(set(points))!=4:
            raise ValueError("degenerate preview face")
        all_points.extend(points)
    lo=[min(v[i] for v in all_points) for i in range(2)]
    hi=[max(v[i] for v in all_points) for i in range(2)]
    if not approx([(lo[0]+hi[0])/2,(lo[1]+hi[1])/2],[260,135],.002):
        raise ValueError("preview not centered")
    # At least one axis should use the full target 88% of its framing span.
    if not any(abs((b-a)/size-.88)<.001 for a,b,size in zip(lo,hi,(520,270))):
        raise ValueError("preview unexpectedly undersized")
    w,d,h=spec["top_width"],spec["top_depth"],spec["leg_height"]+spec["top_thickness"]
    labels=list(root.iter(NS+"text"))
    if len(labels)!=1 or labels[0].text!=f"{w} × {d} × {h} mm · synthetic only" or labels[0].get("y")!="298":
        raise ValueError("incorrect preview caption")
