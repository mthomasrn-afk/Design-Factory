"""Concept-derived B-01 exchange oracle, independent of the native producer."""
from __future__ import annotations
from collections import Counter
import csv
import io
from itertools import product
import math
import re
import xml.etree.ElementTree as ET

from .contracts import bounded, json_load
from .oracle import NS, XYZ_TOL, ABS_VOL, REL_VOL

def ck(ok, reason):
    if not ok:
        raise ValueError(reason)

def expected(spec):
    rows=[]
    for p in sorted(spec["parts"],key=lambda row:row["part_id"]):
        raw=[p["stock_length_mm"],p["stock_width_mm"],p["stock_thickness_mm"]]
        dims=dict(zip(p["axis_permutation"],raw))
        x,y,z=p["position_mm"]
        rows.append(dict(p,bounds_mm=[x,y,z,x+dims["x"],y+dims["y"],z+dims["z"]],
                         volume_mm3=math.prod(raw)))
    return rows

def wire(data,rows):
    ck(type(data) is dict and set(data)=={"schema_version","unit","coordinate_frame","parts"} and
       type(data["schema_version"]) is int and data["schema_version"]==1 and data["unit"]=="mm" and
       data["coordinate_frame"]=="right-handed z-up" and type(data["parts"]) is list and
       len(data["parts"])==len(rows),"wire header")
    return data["parts"]

def same_metadata(part,ref):
    # Exact value + numeric type: JSON booleans must not compare equal to 0 or 1.
    ck(part==ref and all(type(part[k]) is int for k in
          ("stock_length_mm","stock_width_mm","stock_thickness_mm","volume_mm3")) and
       all(type(v) is int for v in part["position_mm"]+part["bounds_mm"]),"part metadata mismatch")

def check_mesh(part,ref):
    ck(type(part) is dict and set(part)==set(ref)|{"vertices","triangles"},"mesh part shape")
    same_metadata({k:part[k] for k in ref},ref)
    bounds=ref["bounds_mm"]
    vs=part["vertices"]
    ck(type(vs) is list and len(vs)==8,"mesh vertices")
    remain=list(product(*[(bounds[i],bounds[i+3]) for i in range(3)]))
    for v in vs:
        ck(type(v) is list and len(v)==3 and all(type(a) in (float,int) and -0.01<=a<=8192.01 for a in v),
           "mesh vertex values")
        picks=[t for t in remain if all(abs(a-b)<=XYZ_TOL for a,b in zip(v,t))]
        ck(len(picks)==1,"mesh bounds")
        remain.remove(picks[0])
    fs=part["triangles"]
    ck(type(fs) is list and len(fs)==12,"triangle count")
    covered=Counter()
    directed=Counter()
    unique=set()
    orient=0
    for t in fs:
        ck(type(t) is list and len(t)==3 and all(type(i) is int and 0<=i<8 for i in t) and len(set(t))==3,
           "triangle indices")
        undirected=tuple(sorted(t))
        ck(undirected not in unique,"duplicate triangle")
        unique.add(undirected)
        p,q,r=(vs[i] for i in t)
        sides=[(i,e) for i in range(3) for e in (0,3)
               if all(abs(v[i]-bounds[i+e])<=XYZ_TOL for v in (p,q,r))]
        ck(len(sides)==1,"nonplanar surface")
        covered.update(sides)
        directed.update(zip(t,t[1:]+t[:1]))
        # Use a local origin to avoid cancellation with remote small boards.
        p,q,r=([v[i]-bounds[i] for i in range(3)] for v in (p,q,r))
        orient+=(p[0]*(q[1]*r[2]-q[2]*r[1])+p[1]*(q[2]*r[0]-q[0]*r[2])+p[2]*(q[0]*r[1]-q[1]*r[0]))/6
    ck(len(covered)==6 and set(covered.values())=={2} and
       all(n==1 and directed[b,a]==1 for (a,b),n in directed.items()) and
       math.isclose(orient,ref["volume_mm3"],abs_tol=ABS_VOL,rel_tol=REL_VOL),"mesh surface coverage or volume")

def svg(p):
    raw=bounded(p,65536)
    ck(b"<!" not in raw and b"<?" not in raw,"SVG active declarations")
    root=ET.fromstring(raw)
    ck(root.tag==NS+"svg","SVG tag")
    attrs={"viewBox","data-unit","data-part","data-view","data-overall","x","y","height",
           "width","transform","fill","stroke","stroke-width","fill-opacity","points"}
    for node in root.iter():
        ck(node.tag in {NS+n for n in ("svg","g","polygon","rect","text","title")} and
           set(node.attrib)<=attrs and not any(re.search(r"url\s*\(",v,re.I) for v in node.attrib.values()),
           "SVG active content")
        if "transform" in node.attrib:
            ck(node.tag==NS+"g" and re.fullmatch(r"translate\(\d+ \d+\)",node.get("transform")),
               "SVG transform")
    return root

def structural_drawing(out,rows):
    mins=[min(r["bounds_mm"][i] for r in rows) for i in range(3)]
    dims=[max(r["bounds_mm"][i+3] for r in rows)-mins[i] for i in range(3)]
    x,y,z=dims
    passage=44+max(y,z)
    vb=(max(680,2*x+120),passage+42+18*len(rows))
    root=svg(out/"drawing.svg")
    ck(root.attrib=={"data-unit":"mm","viewBox":f"0 0 {vb[0]} {vb[1]}"},"drawing sheet")
    ck([e.tag for e in root]==[NS+tag for tag in ("title","text","text","g","g","text",*(["text"]*len(rows)))],"drawing hierarchy")
    ck(root[0].text=="Stock assembly orthographic outline; not for fabrication" and not root[0].attrib and len(root[0])==0,"drawing title")
    groups=root.findall(NS+"g")
    ck(len(groups)==2 and len(list(root.iter(NS+"rect")))==2*len(rows) and
       len(list(root.iter(NS+"polygon")))==0,"drawing views")
    for g,view,j,offset in zip(groups,("front","top"),(2,1),(20,x+80)):
        ck(g.attrib=={"transform":f"translate({offset} 34)","fill":"none","stroke":"#26384a","stroke-width":"1"} and
           all(e.tag==NS+"rect" for e in g) and len(g)==len(rows),"drawing panel")
        for e,row in zip(g,rows):
            b=row["bounds_mm"]
            rect=tuple(e.get(k) for k in ("x","y","width","height"))
            exp=(b[0]-mins[0],b[j]-mins[j],b[3]-b[0],b[j+3]-b[j])
            ck(set(e.attrib)=={"data-part","data-view","x","y","width","height"} and len(e)==0 and
               e.get("data-part")==row["part_id"] and e.get("data-view")==view and
               rect==tuple(map(str,exp)),"drawing dimensions")
    labels=list(root.iter(NS+"text"))
    expected_labels=[("20","20","Front X/Z (+Z down)"),(str(x+80),"20","Top X/Y (+Y down)"),
                     ("20",str(passage+12),f"Overall: {x} × {y} × {z} mm")]
    ck(len(labels)==len(rows)+3 and labels[2].get("data-overall")=="true" and
       all(len(e)==0 and set(e.attrib)==({"x","y"} if i<2 else {"x","y","data-overall"} if i==2 else {"x","y","data-part"}) for i,e in enumerate(labels)),"dimension label inventory")
    for i,(e,row) in enumerate(zip(labels[3:],rows)):
        ck(e.get("data-part")==row["part_id"],"drawing label identity")
        a,b,c=(row["stock_"+u+"_mm"] for u in ("length","width","thickness"))
        expected_labels.append(("20",str(passage+30+18*i),f'{row["part_id"]}: {a} × {b} × {c} mm'))
    ck([(e.get("x"),e.get("y"),e.text) for e in labels]==expected_labels,"drawing dimensions")

def preview(out,rows):
    root=svg(out/"preview.svg")
    ck(root.attrib=={"viewBox":"0 0 680 420"} and
       [e.tag for e in root]==[NS+"title",NS+"g",NS+"text"],"preview hierarchy")
    title,group,caption=root
    ck(title.text=="Stock assembly provisional preview; not for fabrication" and not title.attrib and len(title)==0,"preview title")
    ck(group.attrib=={"fill":"#7aa2bf","fill-opacity":"0.45","stroke":"#26384a","stroke-width":"1"},"preview visibility")
    ck(caption.attrib=={"x":"30","y":"400"} and caption.text=="Provisional preview; not for fabrication" and len(caption)==0,"preview caption")
    p=list(group)
    ck(len(p)==len(rows) and all(e.tag==NS+"polygon" and set(e.attrib)=={"data-part","points"} and len(e)==0 for e in p),"preview inventory")
    # Independent perimeter criterion: polygon matches all eight projected
    # corners after uniform fit, is convex, and encloses the full projection.
    projects=[]
    for row in rows:
        b=row["bounds_mm"]
        projects.append([(a-c,(a+c)*.5-e) for a,c,e in product(*[(b[i],b[i+3]) for i in range(3)])])
    coords=[w for group in projects for w in group]
    lo=[min(v[i] for v in coords) for i in range(2)]
    hi=[max(v[i] for v in coords) for i in range(2)]
    sc=min(620/(hi[0]-lo[0]),340/(hi[1]-lo[1]))
    center=[(lo[i]+hi[i])*.5 for i in range(2)]
    def cross(a,b,c):
        return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    for elem,row,raw in zip(p,rows,projects):
        allowed=[(340+(u-center[0])*sc,200+(v-center[1])*sc) for u,v in raw]
        points=[tuple(map(float,xy.split(","))) for xy in elem.get("points","").split()]
        ck(elem.get("data-part")==row["part_id"] and len(points) in range(3,9) and len(set(points))==len(points),
           "preview part identity")
        for w in points:
            ck(len(w)==2 and all(math.isfinite(i) for i in w) and 29.999<=w[0]<=650.001 and
               29.999<=w[1]<=370.001 and any(math.dist(w,v)<2e-5 for v in allowed),"preview coordinates")
        edges=list(zip(points,points[1:]+points[:1]))
        ck(all(cross(a,b,c)>=-0.002 for a,b in edges for c in allowed) and
           all(cross(a,b,c)>0 for (a,b),(_,c) in zip(edges,edges[1:]+edges[:1])),"preview coverage")

def verify_exchange(out,spec):
    rows=expected(spec)
    for act,ref in zip(wire(json_load(out/"parts.json",65536),rows),rows):
        same_metadata(act,ref)
    for part,ref in zip(wire(json_load(out/"parts-mesh.json",1<<20),rows),rows):
        check_mesh(part,ref)
    columns=("material_id","stock_length_mm","stock_width_mm","stock_thickness_mm")
    counts=Counter(tuple(str(row[k]) for k in columns) for row in rows)
    cut=("part_id",*columns,"grain_axis")
    for name,header,wanted in (("bom.csv",(*columns,"quantity"),[(*g,str(counts[g])) for g in
                                  sorted(counts,key=lambda x:(x[0],*map(int,x[1:])))]),
                               ("cutlist.csv",cut,[tuple(str(r[k]) for k in cut) for r in rows])):
        f=io.StringIO(bounded(out/name,65536).decode("utf8"),newline="")
        ck(list(map(tuple,csv.reader(f)))==[header,*wanted],"stock CSV")
    structural_drawing(out,rows)
    preview(out,rows)
    return ["stock-metadata","stock-mesh-closed-volume","stock-bom","stock-cutlist","stock-drawing","stock-preview"]
