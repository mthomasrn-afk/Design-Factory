"""Independently qualify the v3 joinery CLI with frozen synthetic fixtures."""
from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

from joinery_cases import ANCHORS, CASES
from joinery_negative import negative_cases
from qualify_stock import dump

ROOT=Path(__file__).resolve().parents[1]
OP="freecad.build-joinery-assembly"
TOOL_VERSION="26.3.0"
ROLES={
    "native-cad":("assembly.FCStd","application/x-freecad","mm"),
    "step":("assembly.step","model/step","mm"),
    "joinery-parts":("joinery-parts.json","application/json","um"),
    "joinery-mesh":("joinery-mesh.json","application/json","um"),
    "joint-fit":("joint-fit.json","application/json","um"),
    "bom":("bom.csv","text/csv","mm"),"cutlist":("cutlist.csv","text/csv","mm"),
    "machining":("machining.csv","text/csv","mm"),"drawing":("drawing.svg","image/svg+xml","mm"),
}
CHECKS={"joinery-"+code for code in (
    "concept-geometry","exchange-geometry","fit-verified","native-reopened",
    "native-feature-history","native-intermediate-solids","native-solid-equivalence",
    "step-reopened","step-solid-equivalence","native-and-step-contact","inputs-and-artifacts-immutable",
)}

def encode(data):
    return (json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def read(path):
    return json.loads(path.read_bytes())

def identity(path):
    b=path.read_bytes()
    return digest(b),len(b)

def file_ids(folder):
    return {f.name:identity(f) for f in folder.iterdir() if f.is_file()}

class Lane:
    def __init__(self, base, args):
        self.base=base.resolve()
        self.args=args
        self.out=self.base/"outputs"
        self.inbox=self.base/"inputs"
        self.logs=self.base/"raw"
        for directory in (self.out,self.inbox,self.logs):
            directory.mkdir(parents=True)

    def run(self,name,*,concept=None, raw=None,task=None,task_raw=None,approval=None,
            prepare=None,sentinel=False,root_mode=None,omit_tool=False, worker=None,
            expected=None, expected_processes=0):
        data=raw if raw is not None else encode(CASES["alternate"]() if concept is None else concept)
        inp=self.inbox/name
        inp.mkdir()
        (inp/"concept.json").write_bytes(data)
        req={"schema_version":3,"task_id":name,"operation":OP,"concept_sha256":digest(data),
             "parameters":{"unit":"um"},"limits":{"seconds":80,"memory_mib":4096,"artifact_mib":48},
             "inputs":[{"path":"concept.json","role":"concept","sha256":digest(data)}],"outputs":list(ROLES)}
        if task:
            task(req)
        reqbytes=encode(req) if task_raw is None else task_raw
        (inp/"task.json").write_bytes(reqbytes)
        if prepare:
            prepare(inp)
        out=self.out if root_mode is None else inp/"nested"
        actual=out/name
        saved=None
        if sentinel:
            actual.mkdir()
            (actual/"operator-sentinel.txt").write_bytes(b"do not overwrite\n")
            saved=file_ids(actual)
        args=[sys.executable,"-B","-m","design_factory","run","--task","task.json",
              "--input-root",str(inp),"--output-root",str(out),"--approved-concept",approval or digest(data)]
        if not omit_tool and (worker or self.args.freecad_python):
            args.extend(["--freecad-python",str(worker or self.args.freecad_python),
                         "--freecad-lib",str(self.args.freecad_lib)])
        start=time.monotonic()
        try:
            proc=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=195)
        finally:
            # Preserve the exact supplied bytes, not a link into the qualification tree.
            f=inp/"concept.json"
            if f.is_symlink() or (prepare and f.stat().st_nlink!=1):
                f.unlink()
                f.write_bytes(data)
        wall=round(time.monotonic()-start,4)
        (self.logs/(name+".stdout.json")).write_bytes(proc.stdout)
        (self.logs/(name+".stderr.txt")).write_bytes(proc.stderr)
        (self.logs/(name+".exit.txt")).write_text(str(proc.returncode)+"\n")
        observed=json.loads(proc.stdout)
        result=(proc.returncode,observed["status"],observed["code"])
        if expected is not None:
            assert result==expected,(name,expected,result)
            assert len(observed["processes"])==expected_processes,(name, observed)
            assert observed.get("artifacts",[])==[] and not (actual/"result.json").exists(),(name,observed)
            if sentinel:
                assert file_ids(actual)==saved
            else:
                assert not actual.exists()
            return {"status":"PASS","expected":expected,"observed":result,"processes":observed["processes"],
                    "success_marker":False,"wall_seconds":wall}
        assert result==(0,"success","OK"),(name,result)
        assert actual.is_dir() and not actual.is_symlink()
        assert {p.name for p in actual.iterdir()}=={r[0] for r in ROLES.values()}|{"result.json"}
        assert read(actual/"result.json")==observed
        assert observed["schema_version"]==3 and observed["task_id"]==name and observed["operation"]==OP
        assert observed["concept_sha256"]==digest(data) and observed["task_sha256"]==digest(reqbytes)
        assert observed["inputs"]==[dict(req["inputs"][0],size=len(data))]
        assert observed["tool_version"]==TOOL_VERSION
        assert set(observed["checks"])==CHECKS and len(observed["checks"])==len(CHECKS)
        workers=observed["processes"]
        assert len(workers)==2 and all(r["exit"]==0 and not r["timed_out"] for r in workers)
        assert all(0<=r["seconds"]<=req["limits"]["seconds"]+1 and r["peak_rss_kib"]>0 for r in workers)
        assert len(observed["artifacts"])==len(ROLES)
        for r in observed["artifacts"]:
            f,m,u=ROLES[r["role"]]
            assert (r["path"],r["media_type"],r["unit"])==(f,m,u)
            artifact=actual/f
            assert artifact.is_file() and not artifact.is_symlink() and artifact.stat().st_nlink==1
            assert identity(artifact)==(r["sha256"],r["size"])
        assert sum(r["size"] for r in observed["artifacts"])<=req["limits"]["artifact_mib"]<<20
        assert (inp/"concept.json").read_bytes()==data and (inp/"task.json").read_bytes()==reqbytes
        return observed,wall

def note_error(exc):
    return {"status":"FAIL","exception":type(exc).__name__,"detail":str(exc)[:1400]}

def cabinet_anchors(folder):
    p=read(folder/"joinery-parts.json")
    j=read(folder/"joint-fit.json")
    parts={r["part_id"]:r for r in p["parts"]}
    assert set(parts)=={"left","right","bottom","top","shelf"}
    assert sum(len(r["features"]) for r in parts.values())==6 and len(j["joints"])==6
    values=ANCHORS["cabinet"]
    for side in ("left","right"):
        item=parts[side]
        for key,anchor in (("stock_volume_um3","side_stock_mm3"),("removed_volume_um3","side_removed_mm3"),
                           ("finished_volume_um3","side_final_mm3")):
            assert item[key]==str(values[anchor]*10**9)
    for pid,volume in (("bottom",3110400),("top",3110400),("shelf",2762880)):
        assert parts[pid]["finished_volume_um3"]==str(volume*10**9)
    for a in j["joints"]:
        guest=a["guest_id"]
        assert a["finished_intersection_volume_um3"]=="0"
        if guest=="shelf":
            assert a["raw_overlap_volume_um3"]==str(values["shelf_raw_overlap_mm3"]*10**9)
            assert a["penetration_um"]==values["shelf_engagement_um"] and a["engaged_run_um"]==300000
            assert [a["walls"][k]["gap_um"] for k in ("low","high","bottom")]==[100,100,200]
            assert all(w["present"] and w["contact_area_um2"]==0 for w in a["walls"].values())
        else:
            assert a["raw_overlap_volume_um3"]==str(values["rabbet_raw_overlap_mm3"]*10**9)
            assert a["penetration_um"]==6000 and a["engaged_run_um"]==300000
            assert a["walls"]["bottom"]=={"present":True,"gap_um":0,
                                           "contact_area_um2":values["rabbet_bottom_mm2"]*10**6}
            opening,closing=("low","high") if guest=="bottom" else ("high","low")
            assert a["walls"][opening]=={"present":False,"gap_um":0,"contact_area_um2":0}
            assert a["walls"][closing]=={"present":True,"gap_um":0,
                                           "contact_area_um2":values["rabbet_flank_mm2"]*10**6}
    assert all(r["finished_intersection_volume_um3"]=="0" for r in j["pairs"])
    return values

def other_anchors(name, folder):
    p=read(folder/"joinery-parts.json")
    parts=p["parts"]
    joints=read(folder/"joint-fit.json")["joints"]
    want=ANCHORS[name]
    if name=="alternate":
        host=next(a for a in parts if a["part_id"]=="host")
        assert len(parts)==2 and len(host["features"])==3 and len(joints)==1
        assert host["stock_thickness_um"]-2000==want["host_web_um"]
        row=joints[0]
        assert row["penetration_um"]==want["engagement_um"]
        assert row["raw_overlap_volume_um3"]==str(want["raw_overlap_um3"])
        assert row["walls"]["low"]=={"present":False,"gap_um":0,"contact_area_um2":0}
        assert row["walls"]["high"]=={"present":True,"gap_um":10,"contact_area_um2":0}
        assert row["walls"]["bottom"]=={"present":True,"gap_um":10,"contact_area_um2":0}
    elif name=="distributed":
        assert len(parts)==want["parts"]
        assert sum(len(r["features"]) for r in parts)==want["features"]
        assert max(len(r["features"]) for r in parts)==want["max_features_per_part"]
        assert min(r["stock_thickness_um"]-f["depth_um"] for r in parts for f in r["features"])==want["minimum_residual_um"]
        assert len(joints)==1 and joints[0]["bottom_clearance_um"]==10
    elif name=="maximal":
        host=next(a for a in parts if a["part_id"]=="host")
        assert host["stock_bounds_um"][3:]==[want["world_endpoint_um"]]*3
        assert host["stock_thickness_um"]-host["features"][0]["depth_um"]==want["minimum_residual_um"]
        assert joints[0]["bottom_clearance_um"]==10
    return want

def repeat(lane, original):
    basis=CASES["cabinet"]()
    basis["parts"].reverse()
    basis["tools"].reverse()
    basis["joints"].reverse()
    for part in basis["parts"]:
        part["features"].reverse()
    row,wall=lane.run("repeat",concept=basis)
    old_folder,new_folder=(lane.out/n for n in ("cabinet","repeat"))
    assert row["concept_sha256"]!=original["concept_sha256"] and row["task_sha256"]!=original["task_sha256"]
    for f in ("joinery-parts.json","joinery-mesh.json","joint-fit.json"):
        a,b=read(old_folder/f),read(new_folder/f)
        assert a.pop("concept_sha256")!=b.pop("concept_sha256")
        assert a==b,f
    for f in ("bom.csv","cutlist.csv","machining.csv","drawing.svg"):
        assert (old_folder/f).read_bytes()==(new_folder/f).read_bytes(),f
    # Each native file pair has already been separately reopened, matched against
    # the same exact solid and checked in its own success receipt.
    return measured(row,wall)

def measured(row,wall):
    return dict(status="PASS",wall_seconds=wall,concept_sha256=row["concept_sha256"],
                workers=[{k:r[k] for k in ("seconds","peak_rss_kib")} for r in row["processes"]],
                artifacts={r["path"]:r["size"] for r in row["artifacts"]},
                counts=row["measurements"].get("complexity"),checks=row["checks"])

def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    ap.add_argument("--freecad-python",type=Path)
    ap.add_argument("--freecad-lib",type=Path)
    ap.add_argument("--preworker-only",action="store_true")
    args=ap.parse_args()
    if not __debug__:
        ap.error("qualification must run without Python optimization")
    if not args.preworker_only and not (args.freecad_python and args.freecad_lib):
        ap.error("both pinned native tool paths are required")
    start=time.monotonic()
    lane=Lane(args.output,args)
    phases={"preworker":{},"native":{}}
    for name,expected,kwargs in negative_cases():
        try:
            phases["preworker"][name]=lane.run("deny-"+name,expected=expected,**kwargs)
        except Exception as exc:
            phases["preworker"][name]=note_error(exc)
            print(name, phases["preworker"][name],flush=True)
    for kind in ("joinery-v1","joinery-v2","legacy-v3","stock-v3","scene-v3"):
        operation={"legacy-v3":"freecad.build-table","stock-v3":"freecad.build-stock-assembly",
                   "scene-v3":"blender.render-stock-assembly"}.get(kind,OP)
        version=int(kind[-1])
        try:
            phases["preworker"][kind]=lane.run("deny-"+kind,
                task=lambda t:t.update(operation=operation,schema_version=version),
                expected=(2,"invalid_input","INVALID_SCHEMA"))
        except Exception as exc:
            phases["preworker"][kind]=note_error(exc)
            print(kind, phases["preworker"][kind],flush=True)
    original=None
    if not args.preworker_only:
        for name in CASES:
            try:
                row,wall=lane.run(name,raw=(ROOT/"examples"/f"joinery-{name}.json").read_bytes())
                anchor=cabinet_anchors(lane.out/name) if name=="cabinet" else other_anchors(name,lane.out/name)
                phases["native"][name]=dict(measured(row,wall),independent_anchors=anchor)
                if name=="cabinet":
                    original=row
            except Exception as exc:
                phases["native"][name]=note_error(exc)
                print(name, phases["native"][name],flush=True)
        if original:
            try:
                phases["native"]["repeat"]=repeat(lane,original)
            except Exception as exc:
                phases["native"]["repeat"]=note_error(exc)
                print("repeat", phases["native"]["repeat"],flush=True)
        else:
            phases["native"]["repeat"]={"status":"BLOCKED","detail":"no qualified source cabinet"}
    else:
        phases["native"]={name:{"status":"NOT_RUN"} for name in (*CASES,"repeat")}
    counts={key:{s:sum(x["status"]==s for x in rows.values()) for s in ("PASS","FAIL","BLOCKED","NOT_RUN")}
            for key,rows in phases.items()}
    dump(lane.base/"summary.json",{"wall_seconds":round(time.monotonic()-start,4),"phase_status_counts":counts,
                                  "cases":phases,"review_scope":"synthetic nominal geometry; not physical fabrication"})
    print(json.dumps(counts,sort_keys=True),flush=True)
    return int(any(r["FAIL"] or r["BLOCKED"] for r in counts.values()))

if __name__=="__main__":
    raise SystemExit(main())
