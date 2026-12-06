"""Qualify five B-03-V synthetic cases against independently bound B-03 evidence."""
from argparse import ArgumentParser
from hashlib import sha256
from itertools import combinations
import json
from math import isfinite
from pathlib import Path
import subprocess
import sys
import time

from qualify_joinery import cabinet_anchors, other_anchors
from qualify_stock_scene import png_inventory

ROOT = Path(__file__).resolve().parents[1]
OP = "blender.render-joinery-assembly"
CAD = "freecad.build-joinery-assembly"
CASES = ("cabinet", "alternate", "distributed", "maximal", "repeat")
INPUTS = {"concept":"concept.json", "cad-manifest":"cad-result.json",
          "joinery-parts":"joinery-parts.json", "joinery-mesh":"joinery-mesh.json",
          "joint-fit":"joint-fit.json"}
OUTPUTS = {"assembled-scene":("assembled.blend","application/x-blender","m"),
           "assembled-render":("assembled.png","image/png",None),
           "exploded-scene":("exploded.blend","application/x-blender","m"),
           "exploded-render":("exploded.png","image/png",None),
           "scene-settings":("scene.json","application/json","m")}
CHECKS = tuple("joinery-scene-" + s for s in (
    "lineage-verified","exchange-geometry-verified","upstream-native-step-assertions",
    "render-headers","two-native-scenes-reopened","identities-materials-features-and-lineage",
    "translation-units-topology-volume","exploded-grid-separation","camera-center-and-six-percent-frame",
    "studio-and-fixed-renderer","two-rgb-pngs-independent-rerender",
    "scratch-camera-edit-and-explosion-inverse","inputs-and-artifacts-immutable"))
PACK = {"width":480,"height":360,"engine":"CYCLES","device":"CPU","samples":12,
        "seed":7,"threads":2,"format":"PNG","color_mode":"RGB"}
CASE_INVENTORY = {
    "cabinet":(5,6,6,3,2,30000,30000), "alternate":(2,3,1,2,1,1520,6520),
    "distributed":(16,32,1,4,4,1250,1250), "maximal":(2,1,1,2,1,204800,2252300),
    "repeat":(5,6,6,3,2,30000,30000),
}

def encode(data):
    return (json.dumps(data, sort_keys=True, separators=(",",":"), allow_nan=False) + "\n").encode()

def dump(path, data):
    path.write_bytes(encode(data))

def digest(data):
    return sha256(data).hexdigest()

def identity(path):
    assert path.is_file() and not path.is_symlink() and path.stat().st_nlink == 1, path
    raw = path.read_bytes()
    return digest(raw), len(raw)

def read(path):
    return json.loads(path.read_bytes())

def load_source(folder, name):
    inp = folder / "inputs" / name
    out = folder / "outputs" / name
    source = {"concept":(inp/"concept.json").read_bytes(),
              "cad-manifest":(out/"result.json").read_bytes()}
    source.update({role:(out/path).read_bytes() for role,path in INPUTS.items()
                   if role not in source})
    m = json.loads(source["cad-manifest"])
    assert (m["schema_version"], m["operation"], m["status"], m["code"],
            m["task_id"], m["tool_version"]) == (3, CAD, "success", "OK", name, "26.3.0")
    assert identity(inp/"task.json")[0] == m["task_sha256"]
    assert m["concept_sha256"] == digest(source["concept"])
    assert m["inputs"] == [{"path":"concept.json","role":"concept",
                              "sha256":digest(source["concept"]),"size":len(source["concept"])}]
    assert len(m["artifacts"]) == 9
    for item in m["artifacts"]:
        assert identity(out/item["path"]) == (item["sha256"], item["size"]), (name,item)
    if name == "cabinet":
        cabinet_anchors(out)
    elif name != "repeat":
        other_anchors(name,out)
    return source

def task_for(name, rows):
    return {
        "schema_version":4, "task_id":name, "operation":OP,
        "concept_sha256":digest(rows["concept"]), "parameters":{"unit":"um"},
        "inputs":[{"role":role,"path":path,"sha256":digest(rows[role])}
                  for role,path in INPUTS.items()],
        "outputs":list(OUTPUTS), "limits":{"seconds":90,"memory_mib":6144,"artifact_mib":64},
    }

class Lane:
    def __init__(self, root, blender):
        self.root = root.resolve()
        self.blender = str(blender.resolve())
        self.inp, self.out, self.raw = (self.root/x for x in ("inputs","outputs","raw"))
        for directory in (self.inp,self.out,self.raw):
            directory.mkdir(parents=True,exist_ok=True)

    def run(self, name, rows, *, task_edit=None, raw_edit=None, setup=None,
            concept_approval=None, cad_approval=None, omit_manifest=False,
            overlap=False, sentinel=False, expected=None, worker=None):
        task = task_for(name, rows)
        if task_edit:
            task_edit(task)
        inp = self.inp/name
        inp.mkdir()
        for role,path in INPUTS.items():
            (inp/path).write_bytes(rows[role])
        task_raw = encode(task)
        if raw_edit:
            task_raw = raw_edit(task_raw)
        (inp/"task.json").write_bytes(task_raw)
        root = inp if overlap else self.out
        final = root/name
        if sentinel:
            final.mkdir()
            (final/"sentinel.txt").write_bytes(b"unchanged\n")
        cmd = [sys.executable,"-B","-m","design_factory","run","--task","task.json",
               "--input-root",str(inp),"--output-root",str(root),"--blender",worker or self.blender,
               "--approved-concept",concept_approval or digest(rows["concept"])]
        if not omit_manifest:
            cmd.extend(("--approved-cad-manifest",cad_approval or digest(rows["cad-manifest"])))
        if setup:
            setup(inp)
        start = time.monotonic()
        proc = None
        try:
            proc = subprocess.run(cmd,cwd=ROOT,capture_output=True,timeout=205)
        finally:
            for role,path in INPUTS.items():
                f=inp/path
                if f.is_symlink() or (f.exists() and (not f.is_file() or f.stat().st_nlink!=1)):
                    f.unlink()
                    f.write_bytes(rows[role])
        prefix = self.raw/name
        with prefix.with_suffix(".stdout.json").open("xb") as f:
            f.write(proc.stdout)
        prefix.with_suffix(".stderr.txt").write_bytes(proc.stderr)
        prefix.with_suffix(".exit.txt").write_text(str(proc.returncode)+"\n")
        j = json.loads(proc.stdout)
        disp = (proc.returncode,j["status"],j["code"])
        wall = round(time.monotonic()-start,4)
        if expected is not None:
            rc, status, code, workers = expected
            error = {"status":"PASS","expected":expected,"observed":disp,"expected_workers":workers,
                     "processes":j["processes"],"wall_seconds":wall,"result_marker":(final/"result.json").exists()}
            assert disp==(rc,status,code) and len(j["processes"])==workers,(name,expected,disp,j["processes"])
            assert j["artifacts"]==[] and not error["result_marker"],name
            if sentinel:
                assert set(p.name for p in final.iterdir())=={"sentinel.txt"}
                assert (final/"sentinel.txt").read_bytes()==b"unchanged\n"
            else:
                assert not final.exists(),name
            dump(prefix.with_suffix(".denial.json"), error)
            return j,error
        assert disp==(0,"success","OK"),(name,disp,j.get("processes",[]))
        assert (j["schema_version"],j["operation"],j["task_id"],j["tool_version"])==(4,OP,name,"4.5.17 LTS")
        assert j["concept_sha256"]==digest(rows["concept"]) and j["task_sha256"]==digest(task_raw)
        assert j["inputs"]==[dict(row,size=len(rows[row["role"]])) for row in task["inputs"]]
        assert tuple(j["checks"])==CHECKS
        assert len(j["processes"])==2
        for p in j["processes"]:
            assert p["exit"]==0 and p["timed_out"] is False and (0<=p["seconds"]<=91)
            assert isfinite(p["seconds"]) and 0<p["peak_rss_kib"]<=6144*1024
        assert not final.is_symlink() and set(p.name for p in final.iterdir())=={
            "result.json",*(x[0] for x in OUTPUTS.values())}
        assert read(final/"result.json")==j and len(j["artifacts"])==len(OUTPUTS)
        actual = {r["role"]:(r["path"],r["media_type"],r["unit"]) for r in j["artifacts"]}
        assert actual==OUTPUTS
        for r in j["artifacts"]:
            assert identity(final/r["path"])==(r["sha256"],r["size"])
        assert sum(r["size"] for r in j["artifacts"])<=64<<20
        assert identity(inp/"task.json")== (digest(task_raw),len(task_raw))
        assert all(identity(inp/path)==(digest(rows[role]),len(rows[role])) for role,path in INPUTS.items())
        return j, wall

def half_sum(low,high):
    assert (low+high)%2==0
    return (low+high)//2

def span_bounds(points):
    return [min(v[i] for v in points) for i in range(3)]+[max(v[i] for v in points) for i in range(3)]

def semantic_checks(final, name, source, observed):
    """Assertions from approved exchange and frozen anchors, not producer metadata as oracle."""
    from fractions import Fraction
    scene = read(final/"scene.json")
    cm = json.loads(source["cad-manifest"])
    manifest_artifacts = {r["role"]:r["sha256"] for r in cm["artifacts"]}
    trace = {role.replace("-","_")+"_sha256":digest(raw) for role,raw in source.items()}
    trace.update(cad_task_sha256=cm["task_sha256"],native_cad_sha256=manifest_artifacts["native-cad"],
                 step_sha256=manifest_artifacts["step"])
    assert set(scene)=={"schema_version","operation","unit","source_unit","coordinate_frame",
                         "trace","render","layout","parts","states"}
    assert (scene["schema_version"],scene["operation"],scene["unit"],scene["source_unit"],
            scene["coordinate_frame"])==(1,OP,"m","um","right-handed z-up")
    assert scene["render"]==PACK and scene["trace"]==trace
    assert observed["measurements"]["trace"]==trace
    parts = sorted(json.loads(source["joinery-parts"])["parts"],key=lambda row:row["part_id"])
    fit = json.loads(source["joint-fit"])
    assert all(pair["finished_intersection_volume_um3"]=="0" for pair in fit["pairs"])
    mesh = {p["part_id"]:p for p in json.loads(source["joinery-mesh"])["parts"]}
    size,features,joints,col,row,gap,gap_min = CASE_INVENTORY[name]
    assert (len(parts),sum(len(x["features"]) for x in parts),len(fit["joints"]))==(size,features,joints)
    ids = [part["part_id"] for part in parts]
    assert set(mesh)==set(ids)
    ext = [max(p["stock_bounds_um"][axis+3]-p["stock_bounds_um"][axis] for p in parts) for axis in range(3)]
    pitch = [extent+gap for extent in ext[:2]]
    assert scene["layout"]=={"kind":"separated-grid-v1","columns":col,"rows":row,"gap_um":gap,
                            "pitch_um":pitch,"order":ids,"claim":"presentation-only"}
    center = [half_sum(min(p["stock_bounds_um"][a] for p in parts),max(p["stock_bounds_um"][a+3] for p in parts))
              for a in (0,1)]
    z0 = min(p["stock_bounds_um"][2] for p in parts)
    static = []
    expected = {"assembled":[],"exploded":[]}
    boxes = []
    assert set(scene["states"])==set(expected)
    for k,part in enumerate(parts):
        pid = part["part_id"]
        box = part["stock_bounds_um"]
        pivot = [half_sum(box[a],box[a+3]) for a in range(3)]
        dims = [part[f"stock_{term}_um"] for term in ("length","width","thickness")]
        joint_ids = sorted(j["joint_id"] for j in fit["joints"] if pid in (j["host_id"],j["guest_id"]))
        assert part["finished_bounds_um"]==span_bounds(mesh[pid]["vertices_um"])
        catalog = {key:part[key] for key in ("part_id","material_id","grain_axis","axis_permutation",
                   "stock_bounds_um","finished_bounds_um","stock_volume_um3","finished_volume_um3",
                   "removed_volume_um3","features")}
        catalog.update(stock_dimensions_um=dims,original_position_um=part["position_um"],joint_ids=joint_ids,
                       pivot_um=pivot)
        static.append(catalog)
        dx = center[0]+(Fraction(k%col)-Fraction(col-1,2))*pitch[0]-pivot[0]
        dy = center[1]+(Fraction(k//col)-Fraction(row-1,2))*pitch[1]-pivot[1]
        assert dx.denominator==dy.denominator==1
        d = [int(dx),int(dy),z0-box[2]]
        boxes.append([n+d[i%3] for i,n in enumerate(box)])
        for state,delta in zip(expected,([0,0,0],d)):
            expected[state].append({"part_id":pid,"displacement_um":delta,"inverse_displacement_um":[-v for v in delta],
                                   "position_um":[v+delta[i] for i,v in enumerate(part["position_um"])],
                                   "finished_bounds_um":[v+delta[i%3] for i,v in enumerate(part["finished_bounds_um"])]})
    assert scene["parts"]==static
    minimum = min(max(max(a[i]-b[i+3], b[i]-a[i+3]) for i in range(2)) for a,b in combinations(boxes,2))
    assert minimum==gap_min and minimum>=gap,(name,minimum,gap)
    png_ids = {}
    for state,states in expected.items():
        record = scene["states"][state]
        assert set(record)=={"camera","lights","parts"} and record["parts"]==states
        assert set(record["camera"])=={"location_m","rotation_quaternion","ortho_scale_m"}
        assert sorted(x["name"] for x in record["lights"])==["StudioFill","StudioKey"]
        assert len(record["lights"])==2
        png_ids[state] = png_inventory(final/(state+".png"))
        metrics=observed["measurements"]["states"][state]
        assert set(metrics["parts"])==set(ids)
        for pid, record in metrics["parts"].items():
            expected_mesh = mesh[pid]
            part = next(p for p in static if p["part_id"]==pid)
            assert (record["vertex_count"],record["triangle_count"],record["source_volume_um3"])==(
                len(expected_mesh["vertices_um"]),len(expected_mesh["triangles"]),part["finished_volume_um3"])
        edit = metrics["scratch_edit"]
        assert edit["camera_shift_m"]==[.05,0,0]
        if state=="exploded":
            proof = metrics["separation"]
            assert proof["exact_min_gap_um"]==gap_min and proof["pairs_checked"]==size*(size-1)//2
            assert abs(proof["native_min_gap_mm"]-gap_min/1000)<=.01
            score=max(sum(d*d for d in p["displacement_um"]) for p in states)
            assert score>0
            want = min(p["part_id"] for p in states if sum(d*d for d in p["displacement_um"])==score)
            assert edit["inverted_part_id"]==want
        else:
            assert edit["inverted_part_id"] is None and metrics["separation"] is None
    assert png_ids["assembled"]["png_file_sha256"]!=png_ids["exploded"]["png_file_sha256"]
    return {"source":trace,"ids":ids,"mesh_inventory":{k:(len(v["vertices_um"]),len(v["triangles"])) for k,v in mesh.items()},
            "png_inventory":png_ids,"case_inventory":CASE_INVENTORY[name],"layout":scene["layout"],"catalog":static,"states":expected}

def main():
    ap = ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    ap.add_argument("--joinery-root",type=Path,required=True)
    ap.add_argument("--blender",type=Path,required=True)
    ap.add_argument("--stock-root",type=Path)
    ap.add_argument("--mode",choices=("positive","denial","both"),default="both")
    args = ap.parse_args()
    if not __debug__:
        ap.error("qualification must run without Python optimization")
    lane = Lane(args.output,args.blender)
    rows = {name:load_source(args.joinery_root,name) for name in CASES}
    failures = {}
    if args.mode in ("positive","both"):
        positive = {}
        for name in CASES:
            try:
                j,wall = lane.run(name,rows[name])
                checks = semantic_checks(lane.out/name,name,rows[name],j)
                positive[name] = dict(status="PASS",wall_seconds=wall,measurements=j["measurements"],
                                      process_counts=len(j["processes"]),processes=j["processes"],
                                      artifact_bytes=sum(r["size"] for r in j["artifacts"]), assertions=checks)
            except (ValueError,OSError,AssertionError,KeyError,subprocess.SubprocessError) as exc:
                failures[name] = {"status":"FAIL","type":type(exc).__name__,"detail":str(exc)[:3000]}
                positive[name] = failures[name]
            print(name,positive[name]["status"],flush=True)
        if all(positive[n]["status"]=="PASS" for n in ("cabinet","repeat")):
            try:
                cab,repeat = (positive[n]["assertions"] for n in ("cabinet","repeat"))
                assert (cab["ids"],cab["mesh_inventory"],cab["layout"],cab["catalog"],cab["states"])==(
                        repeat["ids"],repeat["mesh_inventory"],repeat["layout"],repeat["catalog"],repeat["states"])
                assert cab["source"]["concept_sha256"]!=repeat["source"]["concept_sha256"]
                assert cab["source"]["cad_manifest_sha256"]!=repeat["source"]["cad_manifest_sha256"]
            except AssertionError:
                failures["order_repeat"] = {"status":"FAIL","detail":"reorder semantic or source identity mismatch"}
        dump(lane.root/"positives.json",{"status":"FAIL" if failures else "PASS","cases":positive,
                                         "order_repeat":"FAIL" if "order_repeat" in failures else (
                                             "PASS" if all(positive[n]["status"]=="PASS" for n in ("cabinet","repeat")) else "NOT_RUN")})
    if args.mode in ("denial","both"):
        from joinery_scene_negative import exercise
        denied = exercise(lane,rows,args.stock_root)
        failures.update({k:v for k,v in denied.items() if v["status"]=="FAIL"})
    if failures:
        dump(lane.root/"failures.json",failures)
    return int(bool(failures))

if __name__=="__main__":
    raise SystemExit(main())
