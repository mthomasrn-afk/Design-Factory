"""Verify the supported geometry carried by v5 CSV and SVG documentation."""
from collections import Counter
from decimal import Decimal, InvalidOperation
from io import StringIO
from itertools import product
from pathlib import Path
import csv
import json
import re
from xml.etree import ElementTree

from .contracts import bounded

BOM = "component_kind material_id length_mm width_mm thickness_mm diameter_mm quantity".split()
CUTLIST = "component_id component_kind material_id length_mm width_mm thickness_mm diameter_mm grain_axis axis_permutation".split()
MACHINING = ("component_id feature_id pattern_id primitive_id feature_kind primitive_kind face datum u_mm v_mm "
             "width_mm height_mm diameter_mm pilot_diameter_mm mouth_diameter_mm depth_mm axial_start_mm "
             "recess_depth_mm included_angle_deg termination tool_id tool_kind tool_width_or_diameter_mm "
             "tool_max_depth_mm edit_parameters note").split()
DIMS=("stock_length_um","stock_width_um","stock_thickness_um")
SVG="{http://www.w3.org/2000/svg}"
RECT = ("x","y","width","height")
CIRCLE = ("cx","cy","r")
TITLE = "Nominal woodworking details — not fabrication release"
FACES=tuple(a+b for a in "lwt" for b in ("_min","_max"))

def want(ok,reason):
    if not ok:
        raise ValueError(reason)


def to_um(s):
    want(type(s) is str and re.fullmatch(r"-?[0-9]{1,6}\.[0-9]{3}",s) is not None,
         "malformed or unbounded supporting measurement")
    return int(Decimal(s)*1000)


def to_opt_um(s):
    return to_um(s) if s else None


def numeric(record,keys):
    return tuple(to_um(record.get(k)) for k in keys)


def table(out,name,columns,limit):
    inp=StringIO(bounded(out/name,1<<20).decode("utf-8"))
    reader=csv.reader(inp,strict=True)
    want(next(reader)==columns,"unexpected supporting CSV columns")
    result=[]
    for row in reader:
        want(len(result)<limit and len(row)==len(columns),"unexpected supporting CSV row")
        result.append(dict(zip(columns,row)))
    return result


def dimension_row(component):
    p=component["row"]
    if component["kind"]=="pin":
        return (p["length_um"],None,None,p["diameter_um"])
    return tuple(p[k] for k in DIMS)+(None,)


def verify_stock(out,components):
    observed_bom=table(out,"bom.csv",BOM,16)
    observed_cutlist=table(out,"cutlist.csv",CUTLIST,16)
    keys=("length_mm","width_mm","thickness_mm","diameter_mm")
    expected=Counter((p["kind"],p["row"]["material_id"],*dimension_row(p)) for p in components.values())
    want(len(expected)==len(observed_bom),"BOM inventory")
    for r in observed_bom:
        k=(r["component_kind"],r["material_id"],*(to_opt_um(r[x]) for x in keys))
        want(k in expected and r["quantity"]==str(expected.pop(k)),"BOM group/quantity")
    want([r["component_id"] for r in observed_cutlist]==sorted(components),"cutlist inventory/order")
    for r,(pid,p) in zip(observed_cutlist,sorted(components.items())):
        row=p["row"]
        want(r["component_kind"]==p["kind"] and r["material_id"]==row["material_id"]
             and tuple(to_opt_um(r[k]) for k in keys)==dimension_row(p)
             and r["grain_axis"]==row.get("grain_axis","")
             and r["axis_permutation"]==(row.get("axis") or ",".join(row["axis_permutation"])),
             "cutlist stock geometry/grain")


def local_endpoints(point,row):
    seen={}
    for local,world in zip("lwt",row["axis_permutation"]):
        i="xyz".index(world[-1])
        seen[local]=(point[i]-row["position_um"][i])*(-1 if world.startswith("-") else 1)
    return seen


def geometry(row,p):
    face=p["source"]["face"]
    n=face[0]; uv=[q for q in "lwt" if q!=n]
    d=dict(zip("lwt",[row[x] for x in DIMS]))
    b=p["bounds_um"]
    box={x:[v[x] for v in [local_endpoints(c,row) for c in (b[:3],b[3:])]] for x in "lwt"}
    for q in box:
        box[q].sort()
    start=box[n][0] if face.endswith("_min") else d[n]-box[n][1]
    depth=box[n][1]-box[n][0]
    axes="".join(uv)
    if p["kind"]=="box":
        xy=tuple(box[q][0] for q in uv)
        measures=tuple(box[q][1]-box[q][0] for q in uv)
    else:
        xy=tuple(local_endpoints(p["center_um"],row)[q] for q in uv)
        measures=()
    return xy,measures,start,depth,axes


def verify_machining(out,items,tools):
    rows=table(out,"machining.csv",MACHINING,64)
    want([(x["component_id"],x["primitive_id"]) for x in rows]==list(items),
         "machining primitive inventory/order")
    for r,(pid,pid_cut) in zip(rows,items):
        p,shape=items[(pid,pid_cut)]
        xy,wh,start,depth,axes=shape
        s=p["source"]
        note={"mortise":"square corners; not a router access claim",
              "tenon":"four shoulder regions; remaining tongue",
              "blind_hole":"nominal flat floor; no drill point",
              "counterbore":"coaxial stepped circular recess",
              "countersink":"nominal 90 degree included circular recess",
              "half_lap":"open rectangular lap; nominal dry fit"}.get(s["kind"],"nominal geometry only")
        termination={"blind_hole":"blind","mortise":"blind","through_hole":"through"}.get(
                    s["kind"],s.get("termination",""))
        tool=tools[p["tool_id"]]
        size=next(tool[t] for t in ("cut_width_um","diameter_um","max_diameter_um") if t in tool)
        recess=(s["mouth_diameter_um"]-s["pilot_diameter_um"])//2 if s["kind"]=="countersink" else s.get("recess_depth_um")
        want(r["feature_id"]==p["feature_id"] and r["pattern_id"]==(p["pattern_id"] or "") and
             r["feature_kind"]==s["kind"] and r["primitive_kind"]==p["kind"] and r["face"]==s["face"] and
             r["datum"]=="0,0" and numeric(r,("u_mm","v_mm","axial_start_mm","depth_mm"))==(*xy,start,depth) and
             tuple(to_opt_um(r[k]) for k in ("width_mm","height_mm"))==(wh or (None,None)) and
             to_opt_um(r["diameter_mm"])==(2*p["radius_um"] if p["kind"]!="box" else None) and
             to_opt_um(r["pilot_diameter_mm"])==s.get("pilot_diameter_um") and
             to_opt_um(r["mouth_diameter_mm"])==s.get("mouth_diameter_um") and
             to_opt_um(r["recess_depth_mm"])==recess and r["included_angle_deg"]==str(s.get("included_angle_deg","")) and
             r["termination"]==termination and r["tool_id"]==p["tool_id"] and r["tool_kind"]==tool["kind"] and
             numeric(r,("tool_width_or_diameter_mm","tool_max_depth_mm"))==(size,tool["max_depth_um"]) and
             r["edit_parameters"]==json.dumps(s,sort_keys=True,separators=(",",":")) and r["note"]==note,
             "machining datum, dimensions, primitive lineage or notes")


ALLOWED={
 "svg": {"data-unit","font-size","font-family","viewBox"},
 "g": {"data-component","data-face","data-axes","data-datum","data-section","data-depth-mm",
       "data-axial-start-mm","transform"},
 "title":set(),
 "text":{"x","y"},
 "rect":{*RECT,"fill","stroke","data-stock","data-primitive","data-feature","data-pattern","data-profile"},
 "circle":{*CIRCLE,"fill","stroke","data-primitive","data-feature","data-pattern","data-profile","data-exit-of"},
 "polygon":{"points","fill","stroke","data-profile"}}

def parse_drawing(out):
    raw=bounded(out/"drawing.svg",1<<20)
    want(b"<!" not in raw and b"<?" not in raw,"nonlocal or extensible SVG declaration")
    root=ElementTree.fromstring(raw)
    want(root.tag==SVG+"svg" and root.get("data-unit")=="mm" and
         root.findtext(SVG+"title")==TITLE,"drawing namespace/units/disposition")
    for el in root.iter():
        tag=el.tag.removeprefix(SVG)
        want(tag in ALLOWED and el.tag==SVG+tag and set(el.attrib)<=ALLOWED[tag],
             "unsafe SVG tag or attribute")
        for k in ("fill","stroke"):
            if k in el.attrib:
                want(re.fullmatch(r"none|#[0-9a-f]{6}",el.attrib[k]) is not None,"unsafe SVG paint")
    view=root.get("viewBox","").split()
    want(len(view)==4 and view[:2]==["0","0"] and all(to_um(x)>0 for x in view[2:]),"drawing viewBox")
    return root


def verify_profile(g,p,geom):
    xy,wh,start,depth,_=geom
    key=p["id"]
    sections=[x for x in g if x.get("data-section")==key]
    faces=[x for x in g if x.get("data-primitive")==key]
    want(len(sections)==len(faces)==1,"face/axial profile inventory")
    section,face=sections[0],faces[0]
    want(face.get("data-feature")==p["feature_id"] and face.get("data-pattern")== (p["pattern_id"] or ""),
         "drawing primitive feature binding")
    want(section.tag==SVG+"g" and numeric(section.attrib,("data-depth-mm","data-axial-start-mm"))==(depth,start),
         "drawing axial section depth/start")
    visible=[x for x in section if x.tag!=SVG+"text"]
    want(len(visible)==1,"unexpected section geometry")
    section_shape=visible[0]
    if wh:
        want(face.tag==SVG+"rect" and numeric(face.attrib,RECT)==(*xy,*wh)
             and section_shape.tag==SVG+"rect" and section_shape.get("data-profile")=="rectangle" and
             numeric(section_shape.attrib,RECT)==(0,0,wh[0],depth),"wrong rectangular model projection")
    else:
        r0,r1=p["radius_um"],p["end_radius_um"]
        want(face.tag==SVG+"circle" and numeric(face.attrib,CIRCLE)==(*xy,r0),"wrong circular model projection")
        if p["kind"]=="cylinder":
            want(section_shape.tag==SVG+"rect" and section_shape.get("data-profile")=="cylinder" and
                 numeric(section_shape.attrib,RECT)==(-r0,0,2*r0,depth),"wrong cylindrical axial profile")
        else:
            pts=[tuple(to_um(v) for v in pair.split(",")) for pair in section_shape.get("points","").split()]
            want(section_shape.tag==SVG+"polygon" and section_shape.get("data-profile")=="cone" and
                 pts==[(-r0,0),(r0,0),(r1,depth),(-r1,depth)],"wrong cone axial profile")


def fitting_transforms(root):
    view=[to_um(x) for x in root.get("viewBox").split()[2:]]
    def walk(el,x,y):
        transform=el.get("transform")
        if transform:
            m=re.fullmatch(r"translate\(([-0-9.]+) ([-0-9.]+)\)",transform)
            want(m is not None,"scaled or unsafe drawing transform")
            x+=to_um(m.group(1)); y+=to_um(m.group(2))
        # Independently check actual part/profile shapes fit in the viewbox.
        if el.tag==SVG+"rect":
            lx,ly,w,h=numeric(el.attrib,RECT)
            coords=[(lx,ly),(lx+w,ly+h)]
        elif el.tag==SVG+"circle":
            cx,cy,r=numeric(el.attrib,CIRCLE)
            coords=[(cx-r,cy-r),(cx+r,cy+r)]
        elif el.tag==SVG+"polygon":
            coords=[tuple(to_um(v) for v in pair.split(",")) for pair in el.get("points","").split()]
        else:
            coords=[]
        want(all(0<=a+x<=view[0] and 0<=b+y<=view[1] for a,b in coords),"drawing clipped geometry")
        for ch in el:
            walk(ch,x,y)
    walk(root,0,0)


def verify_drawing(out,components,items):
    root=parse_drawing(out)
    indexed={}
    for el in root:
        if el.tag==SVG+"g":
            key=(el.get("data-component"),el.get("data-face"))
            want(key not in indexed,"duplicate component/face projection")
            indexed[key]=el
    required={(c,f) for c,p in components.items() for f in (FACES if p["kind"]=="board" else ("pin",))}
    want(set(indexed)==required,"complete component/face projection inventory")
    for (pid,face),g in indexed.items():
        p=components[pid]; row=p["row"]
        shapes=[x for x in g if x.tag!=SVG+"text"]
        if face=="pin":
            want(len(shapes)==2,"pin section inventory")
            rect=[r for r in shapes if r.get("data-profile")=="pin-axial"]
            circle=[r for r in shapes if r.get("data-profile")=="pin-end"]
            d,h=row["diameter_um"],row["length_um"]
            want(len(rect)==len(circle)==1 and rect[0].tag==SVG+"rect" and circle[0].tag==SVG+"circle" and
                 numeric(rect[0].attrib,RECT)==(0,0,h,d) and
                 numeric(circle[0].attrib,CIRCLE)==(h+d+5000,d//2,d//2),"pin outline/end projection geometry")
        else:
            in_plane=[x for x in "lwt" if x!=face[0]]
            w,h=(row[DIMS["lwt".index(x)]] for x in in_plane)
            outline=[a for a in shapes if a.get("data-stock")=="outline"]
            wanted_items=[(p,g) for (part,prim),(p,g) in items.items() if part==pid and p["source"]["face"]==face]
            exits=[]
            for (part,ident),(pc,geom) in items.items():
                xy,wh,start,depth,_=geom
                original=pc["source"]["face"]
                opposite=original[0]+("_max" if original.endswith("_min") else "_min")
                n=DIMS["lwt".index(original[0])]
                if part==pid and not wh and opposite==face and start+depth==row[n]:
                    exits.append((ident,pc["feature_id"],(*xy,pc["end_radius_um"])))
            actual_exits=[(r.get("data-exit-of"),r.get("data-feature"),numeric(r.attrib,CIRCLE))
                          for r in shapes if "data-exit-of" in r.attrib]
            want(sorted(actual_exits)==sorted(exits),"wrong through-bore exit projection")
            want(g.get("data-datum")=="0,0" and g.get("data-axes")=="".join(in_plane) and len(outline)==1 and
                 outline[0].tag==SVG+"rect" and numeric(outline[0].attrib,RECT)==(0,0,w,h) and
                 len(shapes)==1+2*len(wanted_items)+len(exits),"board projection datum, outline or profile count")
            for part,geom in wanted_items:
                verify_profile(g,part,geom)
    fitting_transforms(root)


def check_schedules(out:Path,plan,raw=None):
    components=plan["components"]
    tools=plan.get("tools") or (raw["tools"] if raw is not None else None)
    want(tools is not None,"tool inventory unavailable")
    if type(tools) is list:
        tools={t["tool_id"]:t for t in tools}
    items={(pid,p["id"]):(p,geometry(c["row"],p))
           for pid,c in sorted(components.items()) for p in c["cuts"]}
    verify_stock(out,components)
    verify_machining(out,items,tools)
    verify_drawing(out,components,items)
