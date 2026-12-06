"""Synthetic B-03-U U01-U10 front-door qualification on pinned native tools."""
from argparse import ArgumentParser
from collections import Counter
from copy import deepcopy
import csv
from fractions import Fraction
import hashlib
import io
import json
import math
from pathlib import Path
import re
import resource
import subprocess
import sys
from time import perf_counter
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
OPS={1:"freecad.build-table",2:"freecad.build-stock-assembly",
     3:"freecad.build-joinery-assembly",5:"freecad.build-practical-joinery-assembly"}
VIS={1:("blender.render-table",1,("mesh",)),2:("blender.render-stock-assembly",2,("parts","parts-mesh")),
     3:("blender.render-joinery-assembly",4,("joinery-parts","joinery-mesh","joint-fit")),
     5:("blender.render-practical-joinery-assembly",6,("practical-parts","practical-mesh","practical-fit"))}
SUPPORT={1:("bom","drawing","preview"),2:("parts","parts-mesh","bom","cutlist","drawing","preview"),
    3:("joinery-parts","joinery-mesh","joint-fit","bom","cutlist","machining","drawing"),
    5:("practical-parts","practical-mesh","practical-fit","bom","cutlist","machining","drawing")}
FIXTURES={1:("v1/intake/cad","v1/observed/cad-smoke"),
          2:("stock-scene/fresh-stock-cad/intake/upstream-cabinet","stock-scene/fresh-stock-cad/observed/upstream-cabinet"),
          3:("joinery/inputs/cabinet","joinery/outputs/cabinet")}
PRACTICAL=("n1-drilling","n2-recesses","n3-tenon","n4-lap","n5-dowels","n6-mixed")
MODES=("metric","inch-fraction","inch-decimal","dual-fraction","dual-decimal")
LEGACY_FIELDS=frozenset("top_width top_depth top_thickness leg_width leg_height inset".split())
LENGTH_FIELDS=frozenset("""stock_length_mm stock_width_mm stock_thickness_mm position_mm stock_length_um
stock_width_um stock_thickness_um position_um cross_start_um width_um depth_um cut_width_um max_depth_um
side_clearance_low_um side_clearance_high_um bottom_clearance_um length_um recess_depth_um center_um origin_um
lower_um size_um row_pitch_um column_pitch_um diameter_um pilot_diameter_um mouth_diameter_um max_diameter_um
start_center_um side_clearance_um tip_clearance_um radial_clearance_um gap_um""".split())
REOPEN={1:("native-reopened","step-reopened"),2:("stock-native-reopened","stock-step-reopened"),
        3:("joinery-native-reopened","joinery-step-reopened"),
        5:("practical-native-reopened","practical-step-reopened")}
SCENE_TWO=("assembled-scene","exploded-scene","assembled-render","exploded-render","scene-settings")

def enc(x):
    return (json.dumps(x,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+"\n").encode()

def read(p): return json.loads(p.read_bytes())

def h(b):return hashlib.sha256(b).hexdigest()

def identity(p):
    b=p.read_bytes()
    return h(b),len(b)

def fixture(base,v,case=None):
    if v==5:
        case=case or "n5-dowels"
        names=("practical/inputs/"+case,"practical/outputs/"+case)
    else:
        names=FIXTURES[v]
    i,o=(base/t for t in names)
    return i/"concept.json",o

def retained_paths(base):
    """Return only byte-exact synthetic role subset needed for presentation tests."""
    for v in OPS:
        for case in (PRACTICAL if v==5 else (None,)):
            concept,output=fixture(base,v,case)
            yield concept
            yield output/"result.json"
            entries={r["role"]:r["path"] for r in read(output/"result.json")["artifacts"]}
            yield from (output/entries[r] for r in SUPPORT[v])

def converted(obj, mode, canonical_unit, path="", current_key=None, measurements=None):
    """Independent construction of exact aliases from existing approved canonical fixtures."""
    measurements={} if measurements is None else measurements
    if type(obj) is dict:
        return {k:converted(v,mode,canonical_unit,path+"/"+k,k,measurements) for k,v in obj.items()}
    if type(obj) is list:
        return [converted(v,mode,canonical_unit,path+"/"+str(i),current_key,measurements) for i,v in enumerate(obj)]
    if type(obj) is int and current_key=="included_angle_deg":
        measurements[path]=(Fraction(obj),Fraction(obj))
        return str(obj)+" deg" if mode!="integer" else obj
    if type(obj) is int and current_key in LENGTH_FIELDS|LEGACY_FIELDS:
        um=Fraction(obj*(1000 if canonical_unit=="mm" else 1))
        measurements[path]=(um,um)
        if mode=="integer":return obj
        if mode=="metric":return str(obj)+" "+canonical_unit
        inches=um/25400
        return (str(inches.numerator) if inches.denominator==1 else str(inches))+" in"
    return obj

def norm(id,v,obj,mode="exact",budget=0):
    return dict(schema_version=1,request_id=id,target_operation=OPS[v],target_task_schema_version=v,
                concept=obj,rounding=dict(mode=mode,max_error_um=budget))

def pres(id,v,rows,mode,index=0):
    configs=((16,2,0,"m"),(32,4,3,"mm"),(64,6,6,"cm"))
    d,ip,mp,mu=configs[index%3]
    # Coarse mm/inch settings exercise clearances rounding to zero.
    if mode.startswith("dual"): mu,mp="mm",0
    return dict(schema_version=1,request_id=id,target_operation=OPS[v],target_task_schema_version=v,
                profile=dict(mode=mode,fraction_denominator=d,inch_decimal_places=ip,
                             metric_decimal_places=mp,metric_unit=mu),
                inputs=[dict(role=r,path=name,sha256=h(b)) for r,(name,b) in rows.items()])

def bindings(base,v,case=None):
    concept,out=fixture(base,v,case)
    cad=(out/"result.json").read_bytes()
    a={r["role"]:r for r in json.loads(cad)["artifacts"]}
    rows={"concept":("concept.json",concept.read_bytes()),"cad-manifest":("cad-result.json",cad)}
    for role in SUPPORT[v]:
        r=a[role]; p=out/r["path"]; payload=p.read_bytes()
        assert (h(payload),len(payload))==(r["sha256"],r["size"]),(v,case,role)
        rows[role]=(p.name.lower(),payload)
    return rows

def shell(command, out, log, timeout=200):
    start=perf_counter()
    time_bin=Path("/usr/bin/time")
    perf=log.with_suffix(".usage")
    argv=[str(time_bin),"-f","%M","-o",str(perf),*command] if time_bin.is_file() else command
    result=subprocess.run(argv,cwd=ROOT,capture_output=True,timeout=timeout)
    log.with_suffix(".stdout").write_bytes(result.stdout)
    log.with_suffix(".stderr").write_bytes(result.stderr)
    r=json.loads(result.stdout)
    elapsed=perf_counter()-start
    peak=int(perf.read_text().splitlines()[-1]) if perf.exists() else None
    return result.returncode,r,{"seconds":round(elapsed,6),"peak_rss_kib":peak}

class Lane:
    def __init__(self,a):
        self.a=a; self.path=a.output.resolve()
        self.inp=self.path/"inputs"; self.out=self.path/"outputs"; self.raw=self.path/"raw"
        for f in (self.inp,self.out,self.raw):f.mkdir(parents=True)
        self.proofs={}
    def call(self,kind,req,rows=None,expect=(0,"success","OK"),raw=None,request_approval=None,
             concept_approval=None,cad_approval=None,mut=None,occupied=False):
        rows={} if rows is None else rows
        n=req["request_id"]; path=self.inp/n; path.mkdir(); out=self.out/n
        contents=raw if raw is not None else enc(req)
        files={key:b for key,b in rows.values()}
        files["request.json"]=contents
        for name,b in files.items(): (path/name).write_bytes(b)
        if mut: mut(path)
        if occupied:out.mkdir(); (out/"sentinel.txt").write_bytes(b"existing")
        options=["--approved-request",request_approval or h(contents)]
        if kind=="present":
            options+=["--approved-concept",concept_approval or h(rows["concept"][1]),
                      "--approved-cad-manifest",cad_approval or h(rows["cad-manifest"][1])]
        code,r,perf=shell([sys.executable,"-B","-m","design_factory.units",kind,
                       "--request","request.json","--input-root",str(path),"--output-root",str(self.out),*options],
                      out,self.raw/n)
        observed=(code,r["status"],r["code"])
        assert observed==expect,(n,expect,observed,r)
        assert r.get("processes")==[],(n,r)
        marker=out/("normalization.json" if kind=="normalize" else "presentation.json")
        if code==0:
            assert marker.is_file() and read(marker)==r
            assert r["request_sha256"]==h(contents)
            fileset={f.name for f in out.iterdir()}
            assert fileset=={marker.name}|{a["path"] for a in r["artifacts"]},(n,fileset)
            for item in r["artifacts"]:
                assert identity(out/item["path"])==(item["sha256"],item["size"])
        else:
            assert not marker.exists() and r["artifacts"]==[],(n,r)
            assert (not out.exists() or occupied and (out/"sentinel.txt").read_bytes()==b"existing"),n
        for name,b in files.items():assert (path/name).read_bytes()==b,(n,name)
        self.proofs[n]={"expected":expect,"observed":observed,"wall_rss":perf,
                    "status":"PASS","native_workers":0,"output_bytes":sum(x["size"] for x in r["artifacts"])}
        return r,out

def receipt_rat(v):
    q=Fraction(int(v["numerator"]),int(v["denominator"]))
    assert v=={"numerator":str(q.numerator),"denominator":str(q.denominator)}
    return q

def eq_normalized(l,v,raw,tag):
    obj=json.loads(raw); proof={}
    for mode in ("integer","metric","inch"):
        dimensions={}
        req=norm(tag+"-"+mode,v,converted(obj,mode,obj["unit"],measurements=dimensions))
        r,o=l.call("normalize",req)
        b=(o/"concept.json").read_bytes()
        assert b==enc(obj),(tag,mode)
        m=r["measurements"]
        got={rec["path"]:rec for rec in m["records"]}
        assert set(got)==set(dimensions) and m["count"]==len(dimensions) and m["rounded_count"]==0
        assert receipt_rat(m["max_error_um"])==0
        for path,rec in got.items():
            assert receipt_rat(rec["exact"])==dimensions[path][0]
            assert receipt_rat(rec["error"])==0 and not rec["rounded"]
            value=rec["normalized"]*(1000 if rec["normalized_unit"]=="mm" else 1)
            assert dimensions[path][0]==value
        proof[mode]=dict(sha256=h(b),fields=len(got))
    return b,proof

def native_dimensions(version,concept,measurements):
    """Check independent algebraic dimensional anchors against both reopen receipts."""
    source=json.loads(concept)
    want={}
    if version==1:
        w,d,t,l,h,i=(source[x] for x in ("top_width","top_depth","top_thickness",
                                           "leg_width","leg_height","inset"))
        want["Top"]=[0,0,h,w,d,h+t]
        for n,(x,y) in enumerate(((i,i),(w-i-l,i),(w-i-l,d-i-l),(i,d-i-l)),1):
            # Leg IDs remain verified by the inherited native oracle; compare
            # geometric locations as a set to avoid duplicating identifier assignment.
            want["Leg"+str(n)]=[x,y,0,x+l,y+l,h]
    else:
        units=1 if version==2 else 1000
        suffix="mm" if version==2 else "um"
        for row in source["parts"]:
            p=row["position_"+suffix]
            d=[row[f"stock_{k}_{suffix}"] for k in ("length","width","thickness")]
            q=dict(zip(row["axis_permutation"],d))
            assert set(q)==set("xyz"),"only positive permutation selected for native fixture"
            want[row["part_id"]]=[x/units for x in p]+[(x+q[y])/units for x,y in zip(p,"xyz")]
    record=measurements["before"] if version in (1,2) else measurements
    def key(b):return tuple(round(x,3) for x in b)
    for backend in ("native","step"):
        rows=record[backend]
        assert set(rows)==set(want)
        if version==1:
            got={p:key(v[0]) for p,v in rows.items()}
            assert got["Top"]==key(want["Top"]) and sorted(got.values())==sorted(map(key,want.values()))
        else:
            for tag,v in rows.items():assert key(v["bounds_mm"])==key(want[tag]),(tag,v["bounds_mm"],want[tag])
    return want

def native(l,v,bytes0,name,caps):
    stems=[(OPS[v],v,{},name),(*VIS[v][:2],None,name+"-view")]
    root=l.path/"native"; sources=root/"inputs"; artifacts=root/"outputs"; raw=root/"raw"
    for q in (sources,artifacts,raw):q.mkdir(parents=True,exist_ok=True)
    results={}
    for op,j,add,n in stems:
        folder=sources/n; folder.mkdir()
        rows={"concept":bytes0}
        if add is None:
            parent=artifacts/name
            rows["cad-manifest"]=(parent/"result.json").read_bytes()
            rows.update({key:(parent/(key+".json")).read_bytes() for key in VIS[v][2]})
        for r,b in rows.items():(folder/(r+".json")).write_bytes(b)
        request=dict(schema_version=j,task_id=n,operation=op,concept_sha256=h(bytes0),
                     parameters={"unit":"mm" if v in (1,2) else "um"},
                     outputs=list(caps[op]),limits={"seconds":90,"memory_mib":4096,"artifact_mib":64},
                     inputs=[dict(role=r,path=r+".json",sha256=h(b)) for r,b in rows.items()])
        (folder/"task.json").write_bytes(enc(request))
        args=["--freecad-python",str(l.a.freecad_python),"--freecad-lib",str(l.a.freecad_lib)] if add is not None else [
            "--blender",str(l.a.blender),"--approved-cad-manifest",h(rows["cad-manifest"])]
        code,result,p=shell([sys.executable,"-B","-m","design_factory","run","--task","task.json","--input-root",
                             str(folder),"--output-root",str(artifacts),"--approved-concept",h(bytes0),*args],
                            artifacts/n,raw/n)
        assert (code,result["status"],result["code"])==(0,"success","OK"),(n,result)
        assert result["concept_sha256"]==h(bytes0) and read(artifacts/n/"result.json")==result
        assert set(a["role"] for a in result["artifacts"])==set(caps[op])
        for a in result["artifacts"]:assert identity(artifacts/n/a["path"])==(a["sha256"],a["size"])
        if add is not None:
            measured_bounds=native_dimensions(v,bytes0,result["measurements"])
            assert all(k in result["checks"] for k in REOPEN[v])
            assert result["tool_version"]=="26.3.0"
        else:assert result["tool_version"]=="4.5.17 LTS"
        results[n]={"status":"PASS","operation":op,"wall_rss":p,"concept_sha256":h(bytes0),
                    "checks":result["checks"],"native_processes":len(result["processes"]),
                    **({"independent_native_and_step_expected_bounds_mm":measured_bounds} if add is not None else {})}
    return results

def halfaway(q):
    # independent reference: splitting floor from positive magnitude avoids an
    # implementation conversion routine and its signed modulo convention.
    mag=abs(q)
    lower=mag.numerator//mag.denominator
    increment=2*(mag.numerator-mag.denominator*lower)>=mag.denominator
    return (lower+int(increment))*(-1 if q<0 else 1)

def grid_expected(q,unit,places=None,den=None):
    step=Fraction(1,den if den is not None else 10**places)
    return halfaway(q/unit/step)*step*unit

def get_views(profile,kind):
    mode=profile["mode"]
    if kind=="angle":return [("deg",Fraction(1),0,None)]
    power={"length":1,"area":2,"volume":3}[kind]
    symbols=lambda n:n+(str(power) if power>1 else "")
    out=[]
    if mode!="metric":
        den=profile["fraction_denominator"] if mode.endswith("fraction") and kind=="length" else None
        out.append((symbols("in"),Fraction(25400)**power,profile["inch_decimal_places"],den))
    if mode in ("metric","dual-fraction","dual-decimal"):
        u=profile["metric_unit"]; f={"mm":1000,"cm":10000,"m":1000000}[u]
        out.append((symbols(u),Fraction(f)**power,profile["metric_decimal_places"],None))
    return out

def csvrows(path):
    return list(csv.reader(io.StringIO(path.read_text(encoding="utf-8"))))

def diagram_tree(node):
    return (node.tag,tuple(sorted(node.attrib.items())),tuple(diagram_tree(c) for c in node))

def presentation_audit(version,out,r,rows,profile):
    value=read(out/"display-ledger.json")
    assert value["profile"]==profile and value["count"]==r["measurements"]["count"]
    entries=value["records"]
    assert entries and len(entries)<=4096 and len(entries)==len({x["path"] for x in entries})
    errors={q:Fraction(0) for q in ("length","angle","area","volume")}
    ns=Counter()
    warns=0
    for item in entries:
        q=item["quantity"]; ns[q]+=1
        val=item["canonical"]; symbolic=set(val)=={"constant","pi"}
        source=(receipt_rat(val["constant"]),receipt_rat(val["pi"])) if symbolic else receipt_rat(val)
        dp=item["displays"]
        specs=get_views(profile,q)
        assert len(dp)==len(specs)
        for view,(unit,f,places,den) in zip(dp,specs,strict=True):
            assert unit==view["unit"] and unit in view["text"],(item,unit)
            if symbolic:
                assert receipt_rat(view["displayed"]["constant"])==source[0]/f
                assert receipt_rat(view["displayed"]["pi"])==source[1]/f
                assert receipt_rat(view["error"])==0
                continue
            expect=grid_expected(source,f,places,den)
            err=expect-source
            assert receipt_rat(view["displayed"])==expect and receipt_rat(view["error"])==err,(item,expect,err)
            assert receipt_rat(view["absolute_error"])==abs(err)
            assert view["approximate"]==(err!=0) and view["text"].startswith("~")==bool(err)
            errors[q]=max(errors[q],abs(err))
            if source and expect==0:
                assert "nonzero-before-rounding" in view["warnings"] and "mm" in view["text"],item
                warns+=1
    for q,expect in errors.items():
        assert receipt_rat(value["max_display_error"][q])==receipt_rat(r["measurements"]["max_display_error"][q])==expect
    for role in ("bom","cutlist","machining"):
        if role not in rows:continue
        data=list(csv.reader(io.StringIO(rows[role][1].decode())))
        reform=csvrows(out/(role+"-shop.csv"))
        assert len(data)==len(reform)
        assert len({len(row) for row in reform})==1
        for i,label in enumerate(data[0]):
            if label in reform[0]:
                j=reform[0].index(label)
                assert [x[i] for x in data[1:]]==[x[j] for x in reform[1:]],(role,label)
            else:
                present=[idx for idx,name in enumerate(reform[0]) if name.startswith(label+"_") or name.startswith(label.removesuffix("_mm")+"_")]
                if label=="edit_parameters":present=[j for j,name in enumerate(reform[0]) if name=="edit_parameters_display_json"]
                assert present,(role,label,reform[0])
                assert all(old[i] or all(not new[j] for j in present) for old,new in zip(data[1:],reform[1:],strict=True))
    orig=ET.fromstring(rows["drawing"][1]); projected=ET.parse(out/"drawing-shop.svg").getroot()
    assert diagram_tree(orig)==diagram_tree(projected),"source and projected SVG geometry, transforms or scales differ"
    callout_ids=set(re.findall(r"\bD[0-9]{4}\b", " ".join(projected.itertext())))
    table_ids=set(re.findall(r"\bD[0-9]{4}\b",(out/"drawing-dimensions.csv").read_text()))
    legend_ids=set(re.findall(r"\bD[0-9]{4}\b",(out/"drawing-legend.svg").read_text()))
    assert callout_ids and callout_ids==table_ids==legend_ids
    return {"counts_by_dimension":dict(ns),"callouts":len(callout_ids),"zero_warnings":warns,"status":"PASS"}

def rounding(l,obj):
    req=norm("u05-round-position",5,deepcopy(obj),"nearest-grid",5)
    n=1
    req["concept"]["parts"][n]["position_um"][0]="13 1/16 in"
    r,o=l.call("normalize",req)
    receipt=next(i for i in r["measurements"]["records"] if i["path"]==f"/parts/{n}/position_um/0")
    assert receipt["normalized"]==331790 and receipt_rat(receipt["exact"])==Fraction(663575,2)
    assert receipt_rat(receipt["error"])==Fraction(5,2) and receipt["rounded"]
    return (o/"concept.json").read_bytes()

def norm_faults(l,obj):
    bad=deepcopy(obj)
    code=lambda x:(2,"invalid_input",x)
    def case(tag,path,value,expected="INVALID_MEASUREMENT",policy=None):
        raw=deepcopy(obj); one=raw
        for k in path[:-1]:one=one[k]
        one[path[-1]]=value
        l.call("normalize",norm(tag,5,raw,*(policy or ("exact",0))),expect=code(expected))
    p=("parts",1,"position_um",0)
    for i,raw in enumerate(("320000","32e4 um","1/0 in"," 320 mm","320 mm ","5' 12\"",
                             "1-2","0.5 mm\n","9,000 mm","١ mm","1234567890 mm","0.1/3 in",
                             "0.75in","1 2/2 in","05 mm","3'4\"")):
        case(f"u09-grammar-{i:02}",p,raw)
    case("u09-physical-overflow",p,"101 m","MEASUREMENT_RANGE")
    case("u09-negative-pos",p,"-1 mm","MEASUREMENT_RANGE")
    case("u09-exact-off-grid",p,"13 1/16 in","NONREPRESENTABLE_DIMENSION")
    case("u09-budget",p,"13 1/16 in","ROUNDING_LIMIT",("nearest-grid",2))
    case("u09-raw-min",("parts",1,"stock_length_um"),"999 um","MEASUREMENT_RANGE",("nearest-grid",5))
    case("u05-coupled-tool",("parts",0,"features",0,"diameter_um"),"0.1975 in",
         "NORMALIZED_CONCEPT_INVALID",("nearest-grid",10))
    request=norm("u10-request-approval",5,bad)
    l.call("normalize",request,request_approval="0"*64,expect=code("UNAPPROVED_REQUEST"))
    request=norm("u10-occupied",5,bad)
    l.call("normalize",request,expect=(6,"blocked","OUTPUT_EXISTS"),occupied=True)
    request=norm("u09-target",5,bad)
    request["target_operation"]="freecad.build-mechanical-assembly"
    l.call("normalize",request,expect=(3,"unsupported","UNSUPPORTED_MEASUREMENT_TARGET"))

def present_faults(l):
    original=bindings(l.a.retained,1)
    denied=lambda c:(2,"invalid_input",c)
    def invalid(n,code,rows=original,edit=None,**kw):
        request=pres("u10-"+n,1,rows,"dual-decimal")
        if edit:edit(request)
        return l.call("present",request,rows,expect=denied(code),**kw)
    def rewritten_rows(role, new, rehash):
        out=dict(original)
        name,data=out[role]
        out[role]=(name,new)
        if rehash:
            mf=json.loads(out["cad-manifest"][1])
            row=next(x for x in mf["artifacts"] if x["role"]==role)
            row.update(sha256=h(new),size=len(new))
            out["cad-manifest"]=(out["cad-manifest"][0],enc(mf))
        return out
    invalid("cad-approval","UNAPPROVED_CAD_MANIFEST",cad_approval="f"*64)
    invalid("concept-approval","UNAPPROVED_CONCEPT",concept_approval="f"*64)
    invalid("missing-role","INVALID_MEASUREMENT_REQUEST",edit=lambda r:r["inputs"].pop())
    invalid("alias-role","INVALID_MEASUREMENT_REQUEST",
            edit=lambda r:r["inputs"][1].update(path=r["inputs"][0]["path"]))
    invalid("unsafe-path","INVALID_MEASUREMENT_REQUEST",edit=lambda r:r["inputs"][0].update(path="../escape"))
    invalid("stale-file-digest","INPUT_HASH_MISMATCH",edit=lambda r:r["inputs"][-1].update(sha256="0"*64))
    invalid("rehash-stale-lineage","MEASUREMENT_LINEAGE_MISMATCH",
            rewritten_rows("bom",original["bom"][1]+b"\n",False))
    corrupted=original["drawing"][1].replace(b"</svg>",b"<script>alert(1)</script></svg>")
    assert corrupted!=original["drawing"][1]
    invalid("rehash-active-svg","MEASUREMENT_SOURCE_MISMATCH",rewritten_rows("drawing",corrupted,True))
    drawing=original["drawing"][1]
    change,n=re.subn(rb'(width=")([0-9]+)',rb'\g<1>999',drawing,count=1)
    assert n==1 and change!=drawing
    invalid("rehash-geometry","MEASUREMENT_SOURCE_MISMATCH",rewritten_rows("drawing",change,True))
    bom=original["bom"][1]
    first,*rest=bom.splitlines(keepends=True)
    change=first+rest[0].replace(b",1,",b",90,",1)+b"".join(rest[1:])
    if change==bom:change=first+rest[0]+rest[0]+b"".join(rest[1:])
    invalid("rehash-bom","MEASUREMENT_SOURCE_MISMATCH",rewritten_rows("bom",change,True))
    request=pres("u10-duplicate-key",1,original,"metric")
    dup=enc(request).replace(b'"request_id":',b'"request_id": "aleady", "request_id":')
    invalid("duplicate-key","DUPLICATE_FIELD",raw=dup)
    def hardlink(path):
        (path/"linked-file").hardlink_to(path/"bom.csv")
    _,_=invalid("hardlink","UNSAFE_INPUT",mut=hardlink)
    def symlink(path):
        p=path/"bom.csv"; target=path/"target"
        p.rename(target);p.symlink_to("target")
    invalid("symlink","PATH_NOT_CANONICAL",mut=symlink)
    invalid("request-cap","ARTIFACT_SIZE",raw=b" "*((256<<10)+1))

def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--retained",type=Path)
    for name in ("freecad-python","freecad-lib","blender"):p.add_argument("--"+name,type=Path)
    p.add_argument("--mode",choices=("all","pure","presentation","native"),default="all")
    a=p.parse_args()
    if not __debug__:p.error("qualification assertions must be enabled")
    if a.mode in ("all","presentation") and not a.retained:p.error("--retained is required")
    if a.mode in ("all","native") and not all((a.freecad_python,a.freecad_lib,a.blender)):
        p.error("pinned native arguments required")
    l=Lane(a); summary={"profiles":{},"canonical_equivalence":{},"native":{}}
    try:
        caps=json.loads(subprocess.check_output([sys.executable,"-B","-m","design_factory","capabilities"],cwd=ROOT))
        if a.mode!="presentation":
            cases=[("u03-table",1,ROOT/"examples/concept.json"),
                   ("u03-stock",2,ROOT/"examples/stock-cabinet.json"),
                   ("u04-joinery",3,ROOT/"examples/joinery-cabinet.json")]
            cases.extend(("u04-"+case,5,ROOT/"examples"/("practical-"+case+".json")) for case in PRACTICAL)
            for tag,v,fixture_path in cases:
                b,detail=eq_normalized(l,v,fixture_path.read_bytes(),tag)
                summary["canonical_equivalence"][tag]=detail
                if a.mode in ("all","native") and (v!=5 or tag=="u04-n1-drilling"):
                    summary["native"].update(native(l,v,b,tag,caps))
            obj=read(ROOT/"examples/practical-n1-drilling.json")
            b=rounding(l,obj)
            if a.mode in ("all","native"):summary["native"].update(native(l,5,b,"u05-rounded-practical",caps))
            norm_faults(l,obj)
        if a.mode in ("all","presentation"):
            d={}
            for v in OPS:
                rows=bindings(a.retained,v)
                for i,mode in enumerate(MODES):
                    n=f"u06-v{v}-{mode}"
                    request=pres(n,v,rows,mode,i)
                    r,o=l.call("present",request,rows)
                    d[n]=presentation_audit(v,o,r,rows,request["profile"])
            for case in PRACTICAL:
                if case=="n5-dowels":continue
                n="u06-"+case
                rows=bindings(a.retained,5,case)
                request=pres(n,5,rows,"dual-fraction",1)
                r,o=l.call("present",request,rows)
                d[n]=presentation_audit(5,o,r,rows,request["profile"])
            rows=bindings(a.retained,5,"n6-mixed")
            request=pres("u07-repeat-profile",5,rows,"dual-fraction",1)
            r,o=l.call("present",request,rows)
            first=l.out/"u06-n6-mixed"
            a0={x.name:identity(x) for x in first.iterdir() if x.name!="presentation.json"}
            a1={x.name:identity(x) for x in o.iterdir() if x.name!="presentation.json"}
            assert a0==a1
            summary["profiles"]=d
            summary["profile_repeat"]="PASS"
            present_faults(l)
        summary["status"]="PASS"
    except Exception as error:
        summary.update(status="FAIL",error=str(error))
        raise
    finally:
        summary["commands"]=l.proofs
        (l.path/"summary.json").write_bytes(enc(summary))
    print(json.dumps({"status":summary["status"],"commands":len(l.proofs),"profiles":len(summary["profiles"]),"native":len(summary["native"])}))

if __name__=="__main__":main()
