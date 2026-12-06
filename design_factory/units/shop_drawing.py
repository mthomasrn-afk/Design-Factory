"""Derive measurement callouts without changing verified SVG geometry or scale."""
import csv
from fractions import Fraction
from io import StringIO
import re
from textwrap import wrap
from xml.etree import ElementTree as ET

from ..contracts import JobError, bounded
from ..oracle import validate_drawing as check_table
from ..joinery_oracle import verify_drawing as check_joinery
from ..practical_verify_schedules import geometry as practical_geometry
from .numbers import views

SVG="http://www.w3.org/2000/svg"
NS="{"+SVG+"}"
MAX_LABELS=4096
RECORD_PREFIX="/drawing"
TEMPLATE="Face coordinates use local stock datum (0,0). Axial depth inward. Dimensions in mm."
TITLE="Nominal woodworking details — not fabrication release"
ALLOWED={
    "svg":{"width","height","viewBox","data-unit","data-width-mm","data-depth-mm","data-height-mm",
           "data-leg-width-mm","data-leg-height-mm","data-inset-mm","font-size","font-family"},
    "g":{"fill","stroke","stroke-width","font-family","font-size","transform","fill-opacity","data-part","data-face",
         "data-component","data-axes","data-datum","data-section","data-depth-mm","data-axial-start-mm"},
    "title":set(),
    "text":{"x","y","data-part","data-overall","data-feature"},
    "rect":{"x","y","width","height","fill","stroke","data-part","data-view","data-stock",
            "data-primitive","data-feature","data-pattern","data-profile"},
    "path":{"d"},
    "circle":{"cx","cy","r","fill","stroke","data-primitive","data-feature","data-pattern","data-profile","data-exit-of"},
    "polygon":{"points","fill","stroke","data-profile","data-part"},
}
NUMBER=r"-?[0-9]{1,8}(?:\.[0-9]{1,6})?"
RE_NUM=re.compile(NUMBER)
RE_ID=re.compile(r"[A-Za-z0-9_.-]{0,70}")
RE_COLOR=re.compile(r"none|#[0-9A-Fa-f]{6}")
RE_VIEW=re.compile(rf"{NUMBER}(?: {NUMBER}){{3}}")
RE_TRANS=re.compile(rf"translate\({NUMBER} {NUMBER}\)")
RE_POINTS=re.compile(rf"{NUMBER},{NUMBER}(?: {NUMBER},{NUMBER}){{2,15}}")
RE_PATH=re.compile(rf"M{NUMBER} {NUMBER} [hv]{NUMBER}(?: M{NUMBER} {NUMBER} [hv]{NUMBER}){{0,31}}")
META={"data-width-mm","data-depth-mm","data-height-mm","data-leg-width-mm","data-leg-height-mm",
      "data-inset-mm","data-depth-mm","data-axial-start-mm"}

def want(test,code="MEASUREMENT_SOURCE_MISMATCH"):
    if not test:
        raise JobError("invalid_input",code)

def safe_svg(raw,version,preview=False):
    """Early, bounded passive SVG admission before the inherited parsers run."""
    unsafe="UNSAFE_SVG"
    want(type(raw) is bytes and 0<len(raw)<=(1<<20 if version in (3,5) else 65536),unsafe)
    want(not any(mark in raw for mark in (b"<!",b"<?",b"&",b"\x00")),unsafe)
    try:
        root=ET.fromstring(raw.decode("utf-8"))
    except (ET.ParseError,UnicodeError):
        raise JobError("invalid_input",unsafe) from None
    stack=[(root,0)]
    n=0
    while stack:
        node,depth=stack.pop()
        tag=node.tag.removeprefix(NS)
        n+=1
        want(n<=24000 and depth<=12 and tag in ALLOWED and node.tag==NS+tag,unsafe)
        want(tag!="svg" or node is root,unsafe)
        want(set(node.attrib)<=ALLOWED[tag],unsafe)
        want(not (node.tail or "").strip(),unsafe)
        if tag in ("text","title"):
            want(len(node)==0 and 0<len(node.text or "")<=512 and all(ord(c)>=32 for c in node.text),unsafe)
        else:
            want(not (node.text or "").strip(),unsafe)
        for key,value in node.attrib.items():
            if key in ("fill","stroke"):
                valid=RE_COLOR.fullmatch(value)
            elif key=="transform":
                valid=RE_TRANS.fullmatch(value)
            elif key=="viewBox":
                valid=RE_VIEW.fullmatch(value)
            elif key=="points":
                valid=RE_POINTS.fullmatch(value)
            elif key=="d":
                valid=RE_PATH.fullmatch(value)
            elif key=="font-family":
                valid=value=="sans-serif"
            elif key=="data-datum":
                valid=value=="0,0"
            elif key.startswith("data-") and key not in META:
                valid=RE_ID.fullmatch(value)
            else:
                suffix_ok=tag=="svg" and version==1 and key in ("width","height") and value.endswith("mm")
                valid=RE_NUM.fullmatch(value[:-2] if suffix_ok else value)
            want(bool(valid),unsafe)
        stack.extend((x,depth+1) for x in node)
    want(root.tag==NS+"svg" and "viewBox" in root.attrib,unsafe)
    return root

def mm(value):
    q,r=divmod(abs(value),1000)
    return f"{'-' if value<0 else ''}{q}.{r:03d}"

def at(node,x,y):
    want(node.tag==NS+"text" and node.attrib=={"x":mm(x),"y":mm(y)})

def v1(root,spec):
    check_table(root,spec)
    w,d,t,l,h,i=(spec[k] for k in ("top_width","top_depth","top_thickness","leg_width","leg_height","inset"))
    dimensions=dict(zip(("width","depth","height","leg-width","leg-height","inset"),(w,d,t+h,l,h,i)))
    want(root.attrib=={"width":f"{2*w+145}mm","height":f"{max(d,t+h)+95}mm",
                       "viewBox":f"0 0 {2*w+145} {max(d,t+h)+95}",
                       **{f"data-{key}-mm":str(x) for key,x in dimensions.items()}})
    want([e.tag for e in root]==[NS+x for x in ("title","g","g")])
    want(root[0].text=="Orthographic elevations at 1:1 mm. Synthetic, not for fabrication.")
    want(root[1].attrib=={"fill":"none","stroke":"#202936","stroke-width":"1"}
         and root[2].attrib=={"font-family":"sans-serif","font-size":"9"})
    want([e.tag for e in root[1]]==[NS+"rect"]*4+[NS+"path"]
         and [e.tag for e in root[2]]==[NS+"text"]*5)
    for e in root[1][:4]:
        want(set(e.attrib)=={"x","y","width","height"})
    want(set(root[1][4].attrib)=={"d"} and all(set(e.attrib)=={"x","y"} for e in root[2]))
    nodes=list(root.iter(NS+"text"))
    yield nodes[0],"front/width","{}", [("top-width",w*1000)]
    yield nodes[1],"plan/width","{}", [("top-width",w*1000)]
    yield nodes[2],"plan/depth","{}", [("top-depth",d*1000)]
    yield nodes[3],"front/dimensions","Front height {}; leg {} × {} × {}; inset {}",[
        ("overall-height",(t+h)*1000),("leg-width",l*1000),("leg-depth",l*1000),
        ("leg-height",h*1000),("inset",i*1000)]

def v2(root,plan):
    # The stock structural validator has checked every original text/position.
    overall=list(root.iter(NS+"text"))[2:]
    dims=tuple(max(r["bounds_mm"][i+3] for r in plan)-min(r["bounds_mm"][i] for r in plan) for i in range(3))
    want(len(overall)==1+len(plan))
    want(overall[0].text==f"Overall: {dims[0]} × {dims[1]} × {dims[2]} mm")
    yield overall[0],"overall","Overall: {} × {} × {}",[(axis,v*1000) for axis,v in zip("xyz",dims)]
    for e,p in zip(overall[1:],plan):
        ident=p["part_id"]
        a,b,c=[p[f"stock_{d}_mm"] for d in ("length","width","thickness")]
        want(e.get("data-part")==ident and e.text==f"{ident}: {a} × {b} × {c} mm")
        yield e,f"part/{ident}","{0}: {{}} × {{}} × {{}}".format(ident), [
            ("length",a*1000),("width",b*1000),("thickness",c*1000)]

def v3(root,raw,plan):
    check_joinery(raw,plan)
    for i,p in enumerate(plan["parts"].values()):
        r=p["row"]; ident=r["part_id"]; base=2+i*3
        context=f"part/{ident}"
        yield root[base],context+"/stock",f"{ident}: stock {{}} x {{}} x {{}}; grain {r['grain_axis']}",[
            (d,r[f"stock_{d}_um"]) for d in ("length","width","thickness")]
        for j,face in enumerate(("t_min","t_max")):
            group=root[base+j+1]
            by_face=[f for f in r["features"] if f["face"]==face]
            for k,f in enumerate(by_face):
                fid=f["feature_id"]
                yield group[3+2*k],f"{context}/{face}/{fid}",f"{fid}: start {{}}; width {{}}; depth {{}}",[
                    (key,f[key+"_um"]) for key in ("cross_start","width","depth")]

def v5(root,plan):
    """Independent source-label/layout oracle; existing verifier checks marked profiles."""
    comps=plan["components"]
    dkeys=("stock_length_um","stock_width_um","stock_thickness_um")
    axes="lwt"
    span=max(max(c["row"][k] for k in (("diameter_um","length_um") if c["kind"]=="pin" else dkeys))
             for c in comps.values())+240000
    cursor=3; y=55000
    want(root.attrib.keys()=={"data-unit","font-size","font-family","viewBox"}
         and root.get("data-unit")=="mm" and root.get("font-size")=="7")
    want(len(root)>=3 and root[0].tag==NS+"title" and root[0].text==root[1].text==TITLE and root[2].text==TEMPLATE)
    for shape in root.iter():
        tag=shape.tag.removeprefix(NS)
        if tag not in {"rect","circle","polygon"}:
            continue
        if ((tag=="rect" and "data-stock" in shape.attrib) or
            (tag=="circle" and shape.get("data-profile")!="pin-end")):
            fill="none"
        else:
            fill="#acd2e5"
        want(shape.get("fill")==fill and shape.get("stroke")=="#283e4b")
    at(root[1],12000,15000);at(root[2],12000,29000)
    def group(el,context,x,y):
        want(el.tag==NS+"g" and el.attrib==dict(context,transform=f"translate({mm(x)} {mm(y)})"))
    for ident,c in sorted(comps.items()):
        row=c["row"]; el=root[cursor]; cursor+=1
        context=f"component/{ident}"
        if c["kind"]=="pin":
            d,length=row["diameter_um"],row["length_um"]
            group(el,{"data-component":ident,"data-face":"pin"},15000,y)
            want(len(el)==3)
            t=el[0];at(t,0,-6000)
            want(t.text==f"{ident}: wooden pin {mm(d)} mm diameter, length {mm(length)} mm, axis {row['axis']}")
            yield t,context+"/pin",f"{ident}: wooden pin {{}} diameter, length {{}}, axis {row['axis']}",[
                ("diameter",d),("length",length)]
            y+=d+40000
            continue
        sizes=tuple(row[k] for k in dkeys)
        tail=f"; grain {row['grain_axis']}; axes {'/'.join(row['axis_permutation'])}"
        at(el,15000,y)
        want(el.text==f"{ident}: blank {mm(sizes[0])} × {mm(sizes[1])} × {mm(sizes[2])} mm"+tail)
        yield el,context+"/blank",f"{ident}: blank {{}} × {{}} × {{}}"+tail,list(zip(("length","width","thickness"),sizes))
        y+=25000
        for norm,axis in enumerate(axes):
            u,v=[i for i in range(3) if i!=norm]; high=0
            for col,side in enumerate(("min","max")):
                face=f"{axis}_{side}"
                panel=root[cursor];cursor+=1
                group(panel,{"data-component":ident,"data-face":face,"data-axes":axes[u]+axes[v],"data-datum":"0,0"},
                      15000+col*span,y)
                t=panel[0];at(t,0,-7000)
                prefix=f"{face}: {axes[u].upper()} right, {axes[v].upper()} down, datum (0,0); "
                want(t.text==prefix+f"{mm(sizes[u])} × {mm(sizes[v])} mm")
                yield t,context+f"/{face}/stock",prefix+"{} × {}",[(axes[u]+"-width",sizes[u]),(axes[v]+"-height",sizes[v])]
                cuts=[p for p in c["cuts"] if p["source"]["face"]==face]
                sections=[p for p in panel if "data-section" in p.attrib]
                want(len([e for e in panel if e.tag==NS+"text"])==1 and len(sections)==len(cuts))
                depth_y=sizes[v]+14000
                for p,sec in zip(cuts,sections):
                    _,wh,start,depth,_=practical_geometry(row,p)
                    radius=0 if wh else p["radius_um"]
                    size=wh[0] if wh else 2*radius
                    group(sec,{"data-section":p["id"],"data-depth-mm":mm(depth),"data-axial-start-mm":mm(start)},
                          radius,depth_y)
                    want(len(sec)==2)
                    t=sec[1];at(t,0,-2000)
                    desc=f"{p['id']}: {p['source']['kind']}; width/diameter "
                    want(t.text==desc+f"{mm(size)} mm; entry +{mm(start)} mm, depth {mm(depth)} mm")
                    yield t,context+f"/{face}/{p['id']}",desc+"{}; entry {}, depth {}",[
                        ("width-or-diameter",size),("axial-start",start),("depth",depth)]
                    depth_y+=depth+14000
                high=max(high,depth_y)
            y+=high+22000
    want(cursor==len(root) and root.get("viewBox")==f"0 0 {mm(2*span+30000)} {mm(y+20000)}")

def annotation_pairs(version,root,raw,model):
    if version==1:
        return v1(root,model["concept"])
    if version==2:
        return v2(root,model["plan"])
    if version==3:
        return v3(root,raw,model["plan"])
    return v5(root,model["plan"])

def signature(root):
    return tuple((e.tag, tuple(e.attrib.items()), len(e), e.text, e.tail) for e in root.iter())

def verify_derived(before,after,expectations):
    """Verify unchanged geometry, style, placement and all unmodified texts."""
    a,b=signature(before),signature(after)
    if len(a)!=len(b) or not all(
        x[:3]==y[:3] and x[4:]==y[4:] and y[3]==expectations.get(i,x[3])
        for i,(x,y) in enumerate(zip(a,b))
    ):
        raise JobError("failed","MEASUREMENT_DRAWING_VERIFY")
    found=[]
    for i,(_,_,_,s,_) in enumerate(b):
        if i in expectations:
            found.extend(re.findall(r"\bD[0-9]{4}\b",s))
    if len(found)!=len(set(found)) or found!=[f"D{i:04d}" for i in range(1,len(found)+1)]:
        raise JobError("failed","MEASUREMENT_DRAWING_VERIFY")

def csv_bytes(rows):
    f=StringIO(newline="")
    csv.writer(f,lineterminator="\n").writerows(rows)
    return f.getvalue().encode("utf-8")

def legend(rows,physical):
    unit_scope=("Original drawing keeps declared 1:1 SVG paper units." if physical else
                "Original drawing has no declared physical print calibration.")
    lines=[
        "Drawing measurement index | derived shop documents only",
        unit_scope,
        "Geometry and scale remain as the canonical metric drawing. ~ means approximate.",
        "Read exact mm fallback for a nonzero value rounded to zero.",
        "Nominal geometry; not a fabrication release.",
    ]
    for ident,path,orig,*formatted in rows:
        for s in (f"{ident} | {path}",f"     exact {orig} | "+" | ".join(formatted)):
            lines.extend(wrap(s,width=105,break_long_words=True,break_on_hyphens=False))
    if len(rows)>MAX_LABELS or len(lines)>2+8*MAX_LABELS:
        raise JobError("invalid_input","MEASUREMENT_LIMIT")
    root=ET.Element("svg",{"xmlns":SVG,"viewBox":f"0 0 1040 {len(lines)*20+35}",
                           "font-family":"monospace","font-size":"14"})
    ET.SubElement(root,"title").text="Drawing measurement index"
    for i,line in enumerate(lines):
        ET.SubElement(root,"text",{"x":"18","y":str(24+20*i)}).text=line
    return ET.tostring(root,encoding="utf-8")+b"\n"

def drawings(version,staged,model,ledger):
    raw=bounded(staged["drawing"],1<<20 if version in (3,5) else 65536)
    original=safe_svg(raw,version); edited=safe_svg(raw,version)
    order={e:i for i,e in enumerate(original.iter())}; modified=list(edited.iter())
    rows=[]; expectations={}
    try:
        anchors=list(annotation_pairs(version,original,raw,model))
    except (ValueError,IndexError,KeyError,TypeError):
        raise JobError("invalid_input","MEASUREMENT_SOURCE_MISMATCH") from None
    for node,context,template,vals in anchors:
        callouts=[]
        for label,value in vals:
            want(len(rows)<MAX_LABELS,"MEASUREMENT_LIMIT")
            ident=f"D{len(rows)+1:04d}"
            path=RECORD_PREFIX+"/"+context+"/"+label
            orig=mm(value)+" mm"
            texts=ledger.add(path,"length",Fraction(value),source=str(value))
            rows.append((ident,path,orig,*texts));callouts.append(ident)
        i=order[node]
        expectations[i]=template.format(*callouts)
        modified[i].text=expectations[i]
    verify_derived(original,edited,expectations)
    # Keep standard root namespace lexical style without process-wide XML registry changes.
    data=ET.tostring(edited,encoding="utf-8",default_namespace=None)
    # Serialization can rename namespaces, not the attributed geometry.
    verified=ET.fromstring(data)
    verify_derived(original,verified,expectations)
    header=["callout_id","source_pointer","canonical",*("length"+v["suffix"] for v in views(ledger.profile,"length"))]
    return {"drawing-shop.svg":data+b"\n","drawing-dimensions.csv":csv_bytes([header,*rows]),
            "drawing-legend.svg":legend(rows,version==1)}
