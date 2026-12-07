"""Run scoped B-03-A qualification against real pinned CAD and Blender workers."""
from argparse import ArgumentParser
from copy import deepcopy
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from math import isfinite
import os
import signal
from pathlib import Path
import statistics
import subprocess
import sys
from time import perf_counter, sleep
import traceback
from xml.etree import ElementTree
from zipfile import ZipFile

from qualify_stock_scene import png_inventory

ROOT=Path(__file__).resolve().parents[1]
CAD="freecad.build-angled-woodworking-assembly"
VIEW="blender.render-angled-woodworking-assembly"
CAD_ASSETS={"native-cad":("assembly.FCStd","application/x-freecad","mm"),
            "step":("assembly.step","model/step","mm"),
            "drawing":("drawing.svg","image/svg+xml","mm"),
            **{k:(k+".json","application/json","um") for k in ("angled-parts","angled-mesh","angled-fit")},
            **{k:(k+".csv","text/csv","um") for k in ("bom","cutlist","machining")}}
VIEW_ASSETS={"scene-settings":("scene.json","application/json","m"),
             **{k+"-scene":(k+".blend","application/x-blender","m") for k in ("assembled","exploded")},
             **{k+"-render":(k+".png","image/png",None) for k in ("assembled","exploded")}}
EXCHANGE=("angled-parts","angled-mesh","angled-fit")
PROFILES=("metric","inch-fraction","inch-decimal","dual-fraction","dual-decimal")
DIMENSIONS=set("""outer_side_um member_width_um thickness_um origin_um vertices_um stock_length_um stock_width_um
stock_thickness_um position_um at_zero_um at_max_um width_um tail_thickness_um pin_thickness_um tail_body_length_um
pin_body_length_um root_width_um end_margin_um clearance_um""".split())
CASES=tuple(f"a{i:02d}" for i in range(1,11))


def enc(value):
    return (json.dumps(value,sort_keys=True,ensure_ascii=True,indent=2,allow_nan=False)+"\n").encode()


def digest(b):
    return sha256(b).hexdigest()


def identity(p):
    assert p.is_file() and not p.is_symlink() and p.stat().st_nlink==1,p.name
    b=p.read_bytes()
    return digest(b),len(b)


def load(p):
    return json.loads(p.read_bytes())


def write(p, value):
    p.write_bytes(enc(value))


def snapshot(folder):
    return {p.name:identity(p) for p in sorted(folder.iterdir())}


def asset_bytes(folder, result):
    assets={}
    for row in result["artifacts"]:
        role,path,hash0,n=(row[k] for k in ("role","path","sha256","size"))
        p=folder/path
        assert Path(path).name==path and role not in assets and identity(p)==(hash0,n),row
        assets[role]=(path,p.read_bytes())
    assert len({x[0] for x in assets.values()})==len(assets)
    return assets


def route_task(name, rows, version, *, seconds=90):
    return dict(schema_version=version,operation=CAD if version==7 else VIEW,task_id=name,
                parameters={"unit":"um"},concept_sha256=digest(rows["concept"][1]),
                inputs=[dict(role=r,path=n,sha256=digest(b)) for r,(n,b) in rows.items()],
                outputs=list(CAD_ASSETS if version==7 else VIEW_ASSETS),
                limits=dict(seconds=seconds,memory_mib=6144,artifact_mib=64))


def normalize_request(name, concept, *, mode="exact", budget=0):
    return dict(schema_version=2,target_task_schema_version=7,target_operation=CAD,request_id=name,
                rounding=dict(mode=mode,max_error_um=budget),concept=concept)


def present_request(name, rows, profile, profile_variant=0):
    precisions=((16,3,0,"mm"),(32,4,2,"cm"),(64,6,6,"mm"))
    frac,inch,metric,unit=precisions[profile_variant%3]
    return dict(schema_version=2,target_task_schema_version=7,target_operation=CAD,request_id=name,
                profile=dict(mode=profile,fraction_denominator=frac,inch_decimal_places=inch,
                             metric_decimal_places=metric,metric_unit=unit),
                inputs=[dict(role=r,path=n,sha256=digest(b)) for r,(n,b) in rows.items()])


def rewrite_alias(value, mode, field=None, path=(), expected=None):
    if type(value) is dict:
        return {k:rewrite_alias(v,mode,k,(*path,k),expected) for k,v in value.items()}
    if type(value) is list:
        return [rewrite_alias(v,mode,field,(*path,str(i)),expected) for i,v in enumerate(value)]
    if field in DIMENSIONS and type(value) is int:
        if expected is not None:
            expected["/"+"/".join(path)]=value
        if mode=="metric":
            return (f"{value//1000}.{value%1000:03d}" if value>=0 else f"-{(-value)//1000}.{(-value)%1000:03d}")+" mm"
        if mode=="inch":
            return str(Fraction(value,25400))+" in"
    return value


def observe_ok(status):
    return status.get("status")=="PASS"


class Lane:
    def __init__(self,args):
        self.a=args
        self.root=args.output.resolve()
        self.inputs=self.root/"inputs"
        self.outputs=self.root/"outputs"
        self.raw=self.root/"raw"
        for root in (self.inputs,self.outputs,self.raw):
            root.mkdir(parents=True,exist_ok=False)
        self.receipts={}

    def command(self, name, args, timeout=210, env=None):
        prefix=self.raw/name
        out_path=prefix.with_suffix(".stdout")
        err_path=prefix.with_suffix(".stderr")
        start=perf_counter()
        with out_path.open("wb") as stdout, err_path.open("wb") as stderr:
            proc=subprocess.Popen(list(map(str,args)),cwd=ROOT,stdout=stdout,stderr=stderr,
                                  stdin=subprocess.DEVNULL,start_new_session=True,env=env)
            while True:
                child,status,usage=os.wait4(proc.pid,os.WNOHANG)
                if child:
                    code=proc.returncode=os.waitstatus_to_exitcode(status)
                    break
                if perf_counter()-start>=timeout:
                    try:
                        os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    _,status,usage=os.wait4(proc.pid,0)
                    proc.returncode=os.waitstatus_to_exitcode(status)
                    code=124
                    break
                sleep(.005)
        wall=perf_counter()-start
        out=out_path.read_bytes()
        rss=usage.ru_maxrss
        meta={"exit":code,"wall_seconds":round(wall,6),"peak_rss_kib":rss}
        write(prefix.with_suffix(".perf.json"),meta)
        return out,meta

    def call(self, name, prefix, req, rows, cli_args, expected, marker, *,
             workers=None, mutation=None, distinct_output=None, raw_payload=None):
        src=self.inputs/name
        dst=(distinct_output or self.outputs)/name
        dst_root=dst.parent
        src.mkdir()
        rows={**rows,("task" if marker=="result.json" else "request"):
              ("task.json" if marker=="result.json" else "request.json",raw_payload or enc(req))}
        for p,b in rows.values():
            assert p==Path(p).name
            (src/p).write_bytes(b)
        if mutation is not None:
            mutation(src,dst)
        before=snapshot(src)
        occupied=snapshot(dst) if dst.exists() else None
        argv=[sys.executable,"-B","-m",*prefix,
              "--input-root",src,"--output-root",dst_root,*cli_args]
        stdout,perf=self.command(name,argv)
        after=snapshot(src)
        output={k:v for k,v in snapshot(dst).items()} if dst.exists() else {}
        r=None
        observation={"expected":expected,"observed":None,"status":"FAIL","native_workers":None,
                     "committed_count":len(output) if (dst/marker).is_file() else 0,
                     "source_before":before,"source_after":after,"output":output,"runtime":perf}
        try:
            r=json.loads(stdout)
            actual=(perf["exit"],r["status"],r["code"])
            observation.update(observed=actual,native_workers=len(r["processes"]),
                               worker_metrics=[{k:p.get(k) for k in ("seconds","peak_rss_kib","exit","timed_out")} for p in r["processes"]])
            assert actual==expected,(name,expected,actual,r)
            if workers is not None:
                assert len(r["processes"])==workers,(name,"worker count")
            assert after==before,(name,"source mutation")
            if r["status"]=="success":
                path=dst/marker
                assert path.is_file() and load(path)==r,(name,"marker")
                assets=asset_bytes(dst,r)
                assert set(output)=={marker,*(n for n,b in assets.values())},(name,"output inventory")
                observation["artifact_bytes"]=sum(len(b) for n,b in assets.values())
                assert perf["peak_rss_kib"] is not None
                if workers:
                    assert all(isfinite(p["seconds"]) and 0<=p["seconds"]<=91 and
                               p["exit"]==0 and p["timed_out"] is False and 0<p["peak_rss_kib"]<=6144*1024
                               for p in r["processes"])
                else:
                    assert perf["wall_seconds"]<=5 and perf["peak_rss_kib"]<=256*1024,(name,"pure resource budget")
            else:
                assert not (dst/marker).is_file() and not r["artifacts"],(name,"unexpected commit")
                assert (occupied is None and not dst.exists()) or output==occupied,(name,"unexpected output mutation")
            observation["status"]="PASS"
        finally:
            self.receipts[name]=observation
            write(self.raw/(name+".expectation.json"),observation)
        return r,dst

    def run(self,name,rows,version=7,*,expected=(0,"success","OK"),workers=None,mut_task=None,
            approval=None,manifest_approval=None,mutation=None,tools=True,seconds=90,raw_payload=None):
        req=route_task(name,rows,version,seconds=seconds)
        if mut_task:
            mut_task(req)
        options=["--task","task.json","--approved-concept",approval or digest(rows["concept"][1])]
        if version==8 and manifest_approval is not False:
            options+=["--approved-cad-manifest",manifest_approval or digest(rows["cad-manifest"][1])]
        if tools:
            if self.a.freecad_python:
                options+=["--freecad-python",self.a.freecad_python,"--freecad-lib",self.a.freecad_lib]
            if self.a.blender:
                options+=["--blender",self.a.blender]
        if workers is None:
            workers=2 if expected[0]==0 else 0
        r,dst=self.call(name,("design_factory","run"),req,rows,options,expected,"result.json",
                        workers=workers,mutation=mutation,raw_payload=raw_payload)
        if expected[0]==0:
            assert (r["operation"],r["task_id"],r["schema_version"],r["concept_sha256"])==(
                CAD if version==7 else VIEW,name,version,digest(rows["concept"][1]))
            assert r["task_sha256"]==digest(enc(req))
            assert r["inputs"]==[dict(x,size=len(rows[x["role"]][1])) for x in req["inputs"]]
            assert r["tool_version"]==("26.3.0" if version==7 else "4.5.17 LTS")
            assert set(r["checks"]) and type(r["measurements"]) is dict
            expected_roles=CAD_ASSETS if version==7 else VIEW_ASSETS
            seen={x["role"] for x in r["artifacts"]}
            assert seen==set(expected_roles)
            assert all(x["path"]==expected_roles[x["role"]][0] for x in r["artifacts"])
        return r,dst

    def unit(self,command,req,rows=None,*,expected=(0,"success","OK"),concept_approval=None,
             manifest_approval=None,request_approval=None):
        rows=rows or {}
        name=req["request_id"]
        options=["--request","request.json","--approved-request",request_approval or digest(enc(req))]
        if command=="present":
            options+=["--approved-concept",concept_approval or digest(rows["concept"][1]),
                      "--approved-cad-manifest",manifest_approval or digest(rows["cad-manifest"][1])]
        r,dst=self.call(name,("design_factory.units",command),req,rows,options,expected,
                        "normalization.json" if command=="normalize" else "presentation.json",workers=0)
        if expected[0]==0:
            assert r["schema_version"]==req["schema_version"] and r["target_task_schema_version"]==req["target_task_schema_version"]
            assert r["request_sha256"]==digest(enc(req))
        return r,dst


def fixture_inventory():
    found={}
    for p in sorted((ROOT/"examples"/"angled").glob("*.json")):
        token=p.stem.lower().replace("_","-").split("-",1)[0]
        if token in CASES:
            assert token not in found,p.name
            found[token]=p
    assert set(found)==set(CASES),found
    return found


def bound_sources(concept,path,result,*,presentation=False):
    role_files=asset_bytes(path,result)
    roles=EXCHANGE+(("bom","cutlist","machining","drawing") if presentation else ())
    return {"concept":("concept.json",concept),"cad-manifest":("cad-result.json",(path/"result.json").read_bytes()),
            **{r:role_files[r] for r in roles}}


def rational(x):
    y=Fraction(int(x["numerator"]),int(x["denominator"]))
    assert (str(y.numerator),str(y.denominator))==(str(x["numerator"]),str(x["denominator"]))
    return y


def csv_inventory(content):
    records=list(csv.reader(io.StringIO(content.decode())))
    assert records and records[0] and all(len(x)==len(records[0]) for x in records)
    assert len(records[0])==len(set(records[0]))
    return records


def surface_signature(path,kind):
    root=ElementTree.fromstring(path.read_bytes())
    assert root.tag=="{http://www.w3.org/2000/svg}svg"
    safe={"svg","title","desc","g","rect","line","polyline","polygon","text","circle","path","tspan"}
    records=[]
    for n in root.iter():
        assert n.tag.startswith("{http://www.w3.org/2000/svg}"),n.tag
        tag=n.tag.partition("}")[2]
        assert tag in safe and not any("href" in k.lower() or k.lower().startswith("on") for k in n.attrib),n.attrib
        assert not any("url(" in v.lower() or "javascript:" in v.lower() for v in n.attrib.values()),n.attrib
        if tag not in ("svg","g","title","desc","text","tspan"):
            records.append((tag,sorted(n.attrib.items())))
    assert records,(path.name,kind)
    return {"viewBox":root.get("viewBox"),"geometry":records}


def cad_inventory(folder):
    mesh=load(folder/"angled-mesh.json")
    parts=mesh["parts"]
    vertices=sum(len(p["vertices_um"]) for p in parts)
    triangles=sum(len(p["triangles"]) for p in parts)
    assert 0<triangles<=16384 and 0<vertices<=4096
    native=folder/"assembly.FCStd"
    with ZipFile(native) as z:
        assert z.testzip() is None and "Document.xml" in z.namelist()
        name_set=set(z.namelist())
        assert len(name_set)==len(z.namelist())
        assert all(not Path(n).is_absolute() and ".." not in Path(n).parts for n in name_set)
    with (folder/"assembly.step").open("rb") as f:
        assert f.read(15).startswith(b"ISO-10303-21;")
    surface_signature(folder/"drawing.svg","native")
    for role in ("bom","cutlist","machining"):
        csv_inventory((folder/(role+".csv")).read_bytes())
    return dict(vertices=vertices,triangles=triangles,part_count=len(parts),fcstd_members=len(name_set))


def scene_inventory(folder,original):
    scene=load(folder/"scene.json")
    seen={}
    for state in ("assembled","exploded"):
        blend=folder/(state+".blend")
        with blend.open("rb") as f:
            magic=f.read(8)
        assert magic.startswith(b"BLENDER") or magic.startswith((b"\x28\xb5\x2f\xfd",b"\x1f\x8b"))
        seen[state]=png_inventory(folder/(state+".png"))
    if len(scene["parts"])==1:
        # No second part can be separated. The pinned native verifier still
        # reopens/rerenders both files and exercises the editable camera.
        assert all(not any(part["displacement_um"]) and not any(part["inverse_displacement_um"])
                   for state in scene["states"].values() for part in state["parts"])
        seen["singleton_grid_identity"]=True
    else:
        assert seen["assembled"]["pixel_stream_sha256"]!=seen["exploded"]["pixel_stream_sha256"]
    trace=scene["trace"]
    for role,(n,b) in original.items():
        assert trace[role.replace("-","_")+"_sha256"]==digest(b),(role,trace)
    return seen


def comparison_data(folder):
    result={}
    for r in EXCHANGE:
        d=load(folder/(r+".json"))
        d.pop("concept_sha256",None)
        result[r]=d
    return result


def preserve_issue(results,name,action):
    try:
        results[name]={"status":"PASS","details":action()}
    except (AssertionError,ValueError,OSError,TypeError,KeyError,ArithmeticError,IndexError,subprocess.SubprocessError):
        results[name]={"status":"FAIL","traceback":traceback.format_exc()[-7000:]}
    print(f"{name}: {results[name]['status']}",flush=True)
    return results[name]["status"]=="PASS"


def summarize(values):
    statuses=[v["status"] for v in values.values()]
    return {s:statuses.count(s) for s in ("PASS","FAIL","NOT_RUN","BLOCKED")}


def native_anchors(raw, result):
    from angled_independent import verify_native
    return verify_native(json.loads(raw),result)


def stage(case,raw,lane,known):
    j,path=lane.run(case,{"concept":("concept.json",raw)})
    known[case]=raw,j,path
    return j,path


def check_views(case,raw,result,path,lane):
    incoming=bound_sources(raw,path,result)
    _,out=lane.run(case+"-view",incoming,version=8)
    return scene_inventory(out,incoming)


def exact_alias(lane,label,raw):
    canon=json.loads(raw)
    state={}
    for tag in ("integer","metric","inch"):
        fields={}
        aliases=rewrite_alias(canon,tag,expected=fields)
        result,path=lane.unit("normalize",normalize_request(label+"-"+tag,aliases))
        canonical=path/"concept.json"
        expected=enc(canon)
        assert canonical.read_bytes()==expected,(label,tag)
        m=result["measurements"]
        values={one["path"]:one for one in m["records"]}
        assert set(values)==set(fields) and len(values)==len(m["records"]) and not m["rounded_count"]
        for key,original in fields.items():
            row=values[key]
            assert row["normalized"]==original and not row["rounded"] and rational(row["exact"])==original
            assert rational(row["error"])==0
        state[tag]=dict(sha256=digest(expected),measurements=len(values))
    return expected,state


def preflight(lane,tag,raw):
    times=[]
    for i in range(3):
        name=f"preflight-{tag}-{i}"
        r,p=lane.run(name,{"concept":("concept.json",raw)},tools=False,expected=(6,"blocked","MISSING_TOOL"))
        perf=lane.receipts[name]["runtime"]
        assert perf["wall_seconds"]<=5 and perf["peak_rss_kib"]<=256*1024,perf
        times.append(perf)
    return {"same_host_repeats":times,"median_wall_seconds":statistics.median(x["wall_seconds"] for x in times),
            "max_rss_kib":max(x["peak_rss_kib"] for x in times)}


def rounded(lane,raw,known):
    concept=json.loads(raw)
    assert concept["kind"]=="straight_stock"
    part=concept["specification"]["parts"][0]
    root="/specification/parts/0/ends/min/at_zero_um"
    # One local intercept changes; no other stock/fit dimension is coupled.
    # 1/16 in = 1587.5 µm, nearest 10 µm = 1590 µm.
    part["ends"]["min"]["at_zero_um"]="1/16 in"
    lane.unit("normalize",normalize_request("off-grid-denied",concept),expected=(2,"invalid_input","NONREPRESENTABLE_DIMENSION"))
    r,p=lane.unit("normalize",normalize_request("explicit-grid-round",concept,mode="nearest-grid",budget=3))
    observed=load(p/"concept.json")
    part["ends"]["min"]["at_zero_um"]=1590
    assert observed==concept
    rr=[x for x in r["measurements"]["records"] if x["rounded"]]
    assert len(rr)==1 and rr[0]["path"]==root and rr[0]["normalized"]==1590
    assert rational(rr[0]["exact"])==Fraction(3175,2) and rational(rr[0]["error"])==Fraction(5,2)
    b=(p/"concept.json").read_bytes()
    j,new=stage("rounded-native",b,lane,known)
    return {"canonical_sha256":digest(b),"rounding":rr[0],"native":native_anchors(b,j),
            "scene":check_views("rounded-native",b,j,new,lane)}


def absolute_edit(case,data):
    changed=deepcopy(data)
    spec=changed["specification"]
    if case=="a03":
        spec["outer_side_um"]+=10000
    elif case in ("a06","a07"):
        p=spec["parts"][0]
        previous=p["ends"]["min"]["at_zero_um"]
        p["ends"]["min"]["at_zero_um"]=previous+2000 if previous>0 else 2000
        assert p["ends"]["min"]["at_zero_um"]!=p["ends"]["min"]["at_max_um"]
    else:
        assert case=="a09"
        spec["clearance_um"]+=50
    assert changed!=data
    return changed


def scratch_edit(lane,case,base_result):
    from angled_independent import reference
    raw,original,folder=base_result
    concept=json.loads(raw)
    edit=absolute_edit(case,concept)
    before_models,_=reference(concept)
    after_models,_=reference(edit)
    assert set(after_models)==set(before_models)
    before=snapshot(folder)
    packet=lane.root/"scratch"/case
    packet.mkdir(parents=True)
    initial=packet/"original-concept.json"
    initial.write_bytes(raw)
    changed=packet/"edited-concept.json"
    write(changed,edit)
    outputs=packet/"output"
    outputs.mkdir()
    edits=packet/"edit-proof.json"
    metrics=packet/"reopen-proof.json"
    identity_inputs=snapshot(lane.inputs/case)
    argv=[lane.a.freecad_python,"-B"]
    home=packet/"worker-home"
    home.mkdir()
    env={"HOME":str(home),"XDG_CACHE_HOME":str(home/"cache"),"TMPDIR":str(home),"PATH":"/usr/bin:/bin",
         "LC_ALL":"C.UTF-8","QT_QPA_PLATFORM":"offscreen","OMP_NUM_THREADS":"2","PYTHONNOUSERSITE":"1"}
    report,perf=lane.command("edit-"+case,[*argv,ROOT/"design_factory/angled_scratch.py",
            lane.a.freecad_lib,folder,initial,changed,outputs,edits],timeout=92,env=env)
    if perf["exit"]!=0:
        raise AssertionError((case,"edit",report[-3000:]))
    report,perf_reopen=lane.command("edit-verify-"+case,[*argv,ROOT/"design_factory/angled_verify.py",
            lane.a.freecad_lib,outputs,changed,metrics],timeout=92,env=env)
    if perf_reopen["exit"]!=0:
        raise AssertionError((case,"reopen",report[-3000:]))
    output=snapshot(outputs)
    assert before==snapshot(folder) and identity_inputs==snapshot(lane.inputs/case)
    edit_receipt=load(edits)
    assert edit_receipt["source_immutable"] and edit_receipt["edited_parts"]
    if case=="a06":
        assert edit_receipt["nonparticipants_unchanged"]==["east"],edit_receipt
    assert before["assembly.FCStd"]!=output["assembly.FCStd"] and before["assembly.step"]!=output["assembly.step"]
    native=load(metrics)
    return {"before":before,"after":output,"edit":edit_receipt,"reopen":native_anchors(enc(edit),{"measurements":native}),
            "changed_paths":{"original_source_sha256":digest(raw),"edited_source_sha256":digest(enc(edit))},
            "worker_times":[perf,perf_reopen]}


def present_case(lane,case,raw,r,out,source,results):
    assert (out/"result.json").exists()
    input_rows=bound_sources(raw,out,r,presentation=True)
    geometry=surface_signature(out/"drawing.svg","original")
    for i,mode in enumerate(PROFILES):
        def action(mode=mode,i=i):
            name=f"profile-{case}-{mode}"
            req=present_request(name,input_rows,mode,i)
            report,files=lane.unit("present",req,input_rows)
            assert (files/"drawing-shop.svg").read_bytes()==input_rows["drawing"][1]
            moved=surface_signature(files/"drawing-shop.svg","presentation")
            assert moved==geometry,(case,mode,"drawing policy")
            assert set(p.name for p in files.iterdir())=={"presentation.json","display-ledger.json","bom-shop.csv",
                  "cutlist-shop.csv","machining-shop.csv","fit-shop.csv","drawing-shop.svg",
                  "drawing-dimensions.csv","drawing-legend.svg"}
            ledger=load(files/"display-ledger.json")
            assert 0<len(ledger["records"])<4096
            assert report["concept_sha256"]==digest(raw) and report["cad_manifest_sha256"]==digest(input_rows["cad-manifest"][1])
            role_count={}
            for role in ("bom","cutlist","machining"):
                observed=(files/(role+"-shop.csv")).read_bytes()
                role_count[role]=len(csv_inventory(observed))-1
                assert role_count[role]+1==len(csv_inventory(input_rows[role][1]))
            if case=="a10" and mode=="dual-decimal":
                _,again=lane.unit("present",present_request(name+"-repeat",input_rows,mode,i),input_rows)
                assert {k:v for k,v in snapshot(files).items() if k!="presentation.json"}=={
                        k:v for k,v in snapshot(again).items() if k!="presentation.json"}
            return {"profile":report["profile"],"role_counts":role_count,
                    "record_count":len(ledger["records"]),"source_identity":source}
        preserve_issue(results,case+"-"+mode,action)


def scopes(a,p):
    names=a.case or list(CASES)
    if a.mode=="native" and not all((a.freecad_python,a.freecad_lib,a.blender)):
        p.error("pinned FreeCAD and Blender paths required for native mode")
    return names


def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--mode",choices=["native","preflight"],default="native")
    p.add_argument("--case",choices=CASES,action="append")
    for arg in ("freecad-python","freecad-lib","blender"):
        p.add_argument("--"+arg,type=lambda value:Path(value).resolve())
    a=p.parse_args()
    if not __debug__:
        p.error("assertions must be enabled")
    names=scopes(a,p)
    lane=Lane(a)
    fixtures=fixture_inventory()
    packets={k:enc(load(v)) for k,v in fixtures.items()}
    results={k:{} for k in ("positive","native_anchors","profiles","visualization","scratch","repeat",
                            "exact_aliases","preflight","rounding","preworker")}
    start=perf_counter()
    known={}
    try:
        for case in names:
            raw=packets[case]
            if case in ("a03","a06","a09","a10"):
                preserve_issue(results["preflight"],case,lambda:preflight(lane,case,raw))
                preserve_issue(results["exact_aliases"],case,lambda:exact_alias(lane,"alias-"+case,raw)[1])
            if a.mode!="native":
                continue
            if not preserve_issue(results["positive"],case,lambda:cad_inventory(stage(case,raw,lane,known)[1])):
                continue
            _,report,files=known[case]
            preserve_issue(results["native_anchors"],case,lambda:native_anchors(raw,report))
            preserve_issue(results["visualization"],case,lambda:check_views(case,raw,report,files,lane))
            if case in ("a03","a06","a09","a10"):
                present_case(lane,case,raw,report,files,digest(raw),results["profiles"])
            if case in ("a03","a06","a07","a09"):
                preserve_issue(results["scratch"],case,lambda:scratch_edit(lane,case,known[case]))
        if not a.case and a.mode=="native":
            if "a06" in known:
                def repeat():
                    old=known["a06"]
                    changed=json.loads(old[0])
                    changed["specification"]["parts"].reverse()
                    alternate=enc(changed)
                    assert alternate!=old[0]
                    r,p=stage("a06-reordered",alternate,lane,known)
                    assert comparison_data(old[2])==comparison_data(p)
                    for role in ("bom","cutlist","machining","drawing"):
                        assert identity(old[2]/CAD_ASSETS[role][0])==identity(p/CAD_ASSETS[role][0]),role
                    return {"raw":digest(old[0]),"reordered":digest(alternate),
                            "native_anchors":native_anchors(alternate,r),
                            "scene":check_views("a06-reordered",alternate,r,p,lane)}
                preserve_issue(results["repeat"],"order-invariant-stock",repeat)
            else:
                results["repeat"]["order-invariant-stock"]={"status":"BLOCKED","reason":"A06 base failed"}
            if "a03" in known:
                def repeat_alias():
                    old=known["a03"]
                    expected=lane.outputs/"alias-a03-inch"/"concept.json"
                    assert expected.read_bytes()==old[0]
                    r,p=stage("a03-inch-native",expected.read_bytes(),lane,known)
                    assert comparison_data(old[2])==comparison_data(p)
                    assert native_anchors(old[0],old[1])==native_anchors(old[0],r)
                    return {"sha256":identity(expected)[0],"source":"independent exact inch conversion including 3/4 in thickness",
                            "scene":check_views("a03-inch-native",old[0],r,p,lane)}
                preserve_issue(results["repeat"],"exact-inch-alias-native-equivalence",repeat_alias)
            else:
                results["repeat"]["exact-inch-alias-native-equivalence"]={"status":"BLOCKED","reason":"A03 base failed"}
            preserve_issue(results["rounding"],"authorized-valid-native-rounding",lambda:rounded(lane,packets["a06"],known))
    finally:
        flats={f"{g}/{k}":v for g,group in results.items() for k,v in group.items()}
        counts=summarize(flats)
        claimed_full=(a.mode=="native" and not a.case)
        observed_full=(all(len(results[k])==n for k,n in (
            ("positive",10),("visualization",10),("native_anchors",10),("scratch",4),("profiles",20),("exact_aliases",4),
            ("repeat",2),("rounding",1))) and counts["PASS"]==65)
        report=dict(status=("PASS" if not (counts["FAIL"] or counts["BLOCKED"]) and (not claimed_full or observed_full) else "FAIL"),
                    groups=results,counts=counts,commands=lane.receipts,full_positive_contract=claimed_full and observed_full,
                    seconds=round(perf_counter()-start,6))
        write(lane.root/"summary.json",report)
        print(json.dumps({"status":report["status"],"counts":counts}),flush=True)
    return int(report["status"]!="PASS")


if __name__=="__main__":
    raise SystemExit(main())
