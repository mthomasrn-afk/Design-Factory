"""Qualify v5/v6 through the real process, never through a mocked renderer."""
from argparse import ArgumentParser
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
import csv
import io
import json
from math import isfinite
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic
from xml.etree import ElementTree

from practical_cases import CASES, ROOT, board, encode, hole, pattern
from qualify_stock_scene import png_inventory

CAD="freecad.build-practical-joinery-assembly"
VIS="blender.render-practical-joinery-assembly"
INPUT={"concept":"concept.json","cad-manifest":"cad-result.json","practical-parts":"practical-parts.json",
       "practical-mesh":"practical-mesh.json","practical-fit":"practical-fit.json"}
CAD_OUT={"native-cad":("assembly.FCStd","application/x-freecad","mm"),"step":("assembly.step","model/step","mm"),
         **{r:(r+".json","application/json","um") for r in ("practical-parts","practical-mesh","practical-fit")},
         **{r:(r+".csv","text/csv","mm") for r in ("bom","cutlist","machining")},
         "drawing":("drawing.svg","image/svg+xml","mm")}
VIS_OUT={**{s+"-scene":(s+".blend","application/x-blender","m") for s in ("assembled","exploded")},
         **{s+"-render":(s+".png","image/png",None) for s in ("assembled","exploded")},
         "scene-settings":("scene.json","application/json","m")}
CAD_CHECKS=tuple("practical-"+x for x in (
    "concept-geometry","fit-preflight","native-reopened","native-feature-history","native-intermediate-solids",
    "native-solid-equivalence","step-reopened","step-solid-equivalence","native-step-fit","mesh-certified",
    "schedules-drawing-verified","inputs-artifacts-immutable"))
VIS_CHECKS=tuple("practical-scene-"+x for x in (
    "lineage-verified","exchange-geometry-certified","upstream-native-step-assertions","render-headers",
    "two-native-scenes-reopened","identities-materials-features-and-lineage","translation-units-topology-mesh-volume",
    "exploded-grid-separation","camera-center-and-six-percent-frame","studio-and-fixed-renderer",
    "two-rgb-pngs-independent-rerender","scratch-camera-edit-and-explosion-inverse","inputs-and-artifacts-immutable"))
VOL_ANCHORS={
    "n1-drilling":{"panel":("1080000",-738),"endgrain":("43200",-32)},
    "n2-recesses":{"panel":("518400",Fraction(-836,3)),"companion":("43200",0)},
    "n3-tenon":{"host":("172800",0),"guest":("64685.888",0)},
    "n4-lap":{"first":("112000",0),"second":("112000",0)},
    "n5-dowels":{"first":("108000",Fraction("-403.44")),"second":("108000",Fraction("-403.44")),
                 "dowel-1":("0",Fraction("377.6")),"dowel-2":("0",Fraction("377.6"))},
}
GEOMETRY="PRACTICAL_GEOMETRY_MISMATCH"
LINEAGE="PRACTICAL_LINEAGE_MISMATCH"

def digest(contents):
    return sha256(contents).hexdigest()

def read(path):
    return json.loads(path.read_bytes())

def identity(path):
    assert path.is_file() and not path.is_symlink() and path.stat().st_nlink==1,path
    data=path.read_bytes()
    return digest(data),len(data)

def dump(path,v):
    path.write_bytes(encode(v))

def unchanged(root):
    return {p.name:identity(p) for p in root.iterdir()}

def source(name):
    return {"concept":(ROOT/"examples"/f"practical-{name}.json").read_bytes()}

def task(name,rows,version):
    return dict(schema_version=version,task_id=name,operation=CAD if version==5 else VIS,
                concept_sha256=digest(rows["concept"]),parameters={"unit":"um"},
                inputs=[dict(role=r,path=INPUT[r],sha256=digest(contents)) for r,contents in rows.items()],
                outputs=list(CAD_OUT if version==5 else VIS_OUT),
                limits=dict(seconds=80 if version==5 else 90,memory_mib=4096,artifact_mib=48 if version==5 else 64))

class Lane:
    def __init__(self,root,a):
        self.root=root.resolve()
        self.a=a
        self.inputs,self.outputs,self.raw=(self.root/k for k in ("inputs","outputs","raw"))
        for p in (self.inputs,self.outputs,self.raw):
            p.mkdir(parents=True,exist_ok=True)

    def run(self,name,rows,version=5,*,expected=None,mut_task=None,mut_raw=None,setup=None,
            approval=None,manifest_approval=None,omit_manifest=False,occupied=False,overlap=False):
        t=task(name,rows,version)
        if mut_task: mut_task(t)
        inp=self.inputs/name
        inp.mkdir()
        for r,b in rows.items():
            (inp/INPUT[r]).write_bytes(b)
        raw=encode(t)
        if mut_raw: raw=mut_raw(raw)
        (inp/"task.json").write_bytes(raw)
        out_root=self.outputs if not overlap else inp
        out=out_root/name
        if occupied:
            out.mkdir()
            (out/"sentinel.txt").write_bytes(b"existing output\n")
        cmd=[sys.executable,"-B","-m","design_factory","run","--task","task.json","--input-root",str(inp),
             "--output-root",str(out_root),"--approved-concept",approval if approval is not None else t["concept_sha256"]]
        if self.a.freecad_python:
            cmd+=["--freecad-python",str(self.a.freecad_python.resolve()),"--freecad-lib",str(self.a.freecad_lib.resolve())]
        if self.a.blender:
            cmd+=["--blender",str(self.a.blender.resolve())]
        if version==6 and not omit_manifest:
            cmd+=["--approved-cad-manifest",manifest_approval or digest(rows["cad-manifest"])]
        before=unchanged(inp)
        if setup: setup(inp)
        started=monotonic()
        proc=None
        try:
            proc=subprocess.run(cmd,cwd=ROOT,capture_output=True,timeout=205)
        finally:
            if setup:
                # Preserve exact input bytes, not live pipe/link test fixtures.
                for r,contents in rows.items():
                    f=inp/INPUT[r]
                    if f.is_symlink() or not f.is_file() or f.stat().st_nlink!=1:
                        f.unlink()
                        f.write_bytes(contents)
        wall=round(monotonic()-started,6)
        (self.raw/f"{name}.stdout.json").write_bytes(proc.stdout)
        (self.raw/f"{name}.stderr.txt").write_bytes(proc.stderr)
        (self.raw/f"{name}.exit.txt").write_text(str(proc.returncode)+"\n",encoding="utf-8")
        j=json.loads(proc.stdout)
        triple=(proc.returncode,j["status"],j["code"])
        assert unchanged(inp)==before,(name,"mutation")
        if expected is not None:
            observed=dict(expected=expected,observed=triple,workers=len(j["processes"]),committed=(out/"result.json").exists(),
                          wall_seconds=wall,status="FAIL")
            observed["status"]="PASS" if (triple==expected and not observed["workers"] and
                                          not observed["committed"] and j["artifacts"]==[]) else "FAIL"
            dump(self.raw/f"{name}.expectation.json",observed)
            assert observed["status"]=="PASS",(name,expected,triple,j["processes"])
            assert unchanged(out)=={"sentinel.txt":(digest(b"existing output\n"),16)} if occupied else not out.exists()
            return observed
        assert triple==(0,"success","OK"),(name,triple,[(p.get("exit"),p.get("log","")[-2200:]) for p in j["processes"]])
        want=CAD_OUT if version==5 else VIS_OUT
        assert (j["schema_version"],j["operation"],j["task_id"],j["tool_version"])==(
            version,CAD if version==5 else VIS,name,"26.3.0" if version==5 else "4.5.17 LTS")
        assert j["concept_sha256"]==digest(rows["concept"]) and j["task_sha256"]==digest(raw)
        assert j["inputs"]==[dict(row,size=len(rows[row["role"]])) for row in t["inputs"]]
        assert tuple(j["checks"])==(CAD_CHECKS if version==5 else VIS_CHECKS)
        assert len(j["processes"])==2 and all(p["exit"]==0 and not p["timed_out"] and isfinite(p["seconds"])
               and 0<=p["seconds"]<=t["limits"]["seconds"]+1 and 0<p["peak_rss_kib"]<=4096*1024
               for p in j["processes"])
        assert set(p.name for p in out.iterdir())=={"result.json",*(x[0] for x in want.values())}
        assert read(out/"result.json")==j and len(j["artifacts"])==len(want)
        assert set(want)=={r["role"] for r in j["artifacts"]}
        for row in j["artifacts"]:
            f,m,u=want[row["role"]]
            assert (row["path"],row["media_type"],row["unit"])==(f,m,u)
            assert identity(out/f)==(row["sha256"],row["size"])
        artifact_bytes=sum(x["size"] for x in j["artifacts"])
        assert artifact_bytes<=t["limits"]["artifact_mib"]<<20
        return dict(status="PASS",result_sha256=identity(out/"result.json")[0],wall_seconds=wall,workers=[
            {k:p[k] for k in ("seconds","peak_rss_kib")} for p in j["processes"]],artifact_bytes=artifact_bytes)

    def vis_source(self,name,rows):
        return {**rows,**{r:(self.outputs/name/f).read_bytes() for r,f in INPUT.items() if r not in ("concept","cad-manifest")},
                "cad-manifest":(self.outputs/name/"result.json").read_bytes()}

def assert_anchors(name,folder):
    parts={p["component_id"]:p for p in read(folder/"practical-parts.json")["components"]}
    fit=read(folder/"practical-fit.json")
    msh=read(folder/"practical-mesh.json")
    assert set(parts)=={r["part_id"] for r in msh["parts"]},name
    expect=VOL_ANCHORS.get(name,{})
    if expect:
        assert set(parts)==set(expect),name
        for pid,(a,b) in expect.items():
            x,y,z=parts[pid]["volume"]
            assert (Fraction(x)/10**9,Fraction(int(y),int(z))/10**9)==(Fraction(a),Fraction(b)),(name,pid,parts[pid]["volume"])
    for name_row in ("bom","cutlist","machining"):
        rows=list(csv.reader(io.StringIO((folder/(name_row+".csv")).read_text())))
        assert rows and len(rows)>1 and all(len(row)==len(rows[0]) for row in rows),(name,name_row)
    svg=ElementTree.parse(folder/"drawing.svg").getroot()
    assert svg.tag=="{http://www.w3.org/2000/svg}svg"
    assert not any(el.tag.endswith(("script","image","foreignObject")) or
                   any(k.endswith("href") or k.lower().startswith("on") for k in el.attrib) for el in svg.iter())
    feature_count=sum(len(row["cuts"]) for row in parts.values())
    assert feature_count==dict(zip(CASES,(10,6,5,2,4,64)))[name],(name,feature_count)
    if name=="n1-drilling":
        panel=parts["panel"]["cuts"]
        row={tuple(c["center_um"]) for c in panel if c["pattern_id"]=="row"}
        grid={tuple(c["center_um"]) for c in panel if c["pattern_id"]=="grid"}
        assert row=={(x,30000,18000) for x in (30000,60000,90000,120000)}
        assert grid=={(x,y,18000) for x in (30000,55000) for y in (100000,125000)}
        through=next(c for c in panel if c["feature_id"]=="through")
        assert through["length_um"]==18000 and through["center_um"]==[200000,100000,0]
    if name=="n2-recesses":
        cone=[x for x in parts["panel"]["cuts"] if x["kind"]=="cone"]
        assert len(cone)==1 and (cone[0]["radius_um"],cone[0]["end_radius_um"],cone[0]["length_um"])==(4000,2000,2000)
    if name=="n4-lap":
        assert parts["second"]["stock_bounds_um"]==[60000,0,0,100000,160000,20000]
        assert all(p["cuts"][0]["bounds_um"][:2]==[60000,60000] for p in parts.values())
    if name=="n5-dowels":
        assert [parts[f"dowel-{i}"]["kind"] for i in (1,2)]==["pin","pin"]
        assert len(fit["joints"])==2
    if name=="n6-mixed":
        assert len(parts)==16 and max(p["stock_bounds_um"][3] for p in parts.values())==4096000
        assert {"dado_fit","rabbet_fit"}=={j["kind"] for j in fit["joints"]}
    assert len(fit["pairs"])==len(parts)*(len(parts)-1)//2
    return {"components":sorted(parts),"primitives":feature_count,"joints":len(fit["joints"]),
            "mesh_vertices":sum(len(m["vertices_um"]) for m in msh["parts"]),
            "mesh_triangles":sum(len(m["triangles"]) for m in msh["parts"])}

def visibility(folder,cad_source):
    art=read(folder/"result.json")
    m=read(folder/"scene.json")
    assert m["operation"]==VIS and m["source_unit"]=="um" and m["unit"]=="m"
    assert art["measurements"]["trace"]==m["trace"]
    assert all(m["trace"][k]==digest(cad_source[r]) for k,r in (
                ("concept_sha256","concept"),("cad_manifest_sha256","cad-manifest"),("practical_parts_sha256","practical-parts"),
                ("practical_mesh_sha256","practical-mesh"),("practical_fit_sha256","practical-fit")))
    assert set(m["states"])=={"assembled","exploded"}
    measured=art["measurements"]["states"]
    assert set(measured)==set(m["states"])
    assert all(measured[s]["scratch_edit"]["camera_shift_m"]==[.05,0,0] for s in m["states"])
    assert measured["assembled"]["scratch_edit"]["inverted_part_id"] is None
    assert measured["exploded"]["scratch_edit"]["inverted_part_id"]
    pngs={s:png_inventory(folder/(s+".png")) for s in m["states"]}
    assert pngs["assembled"]!=pngs["exploded"]
    return pngs

def semantic_repeat(lane,original,positive):
    name="semantic-repeat"
    initial=source(original)
    d=json.loads(initial["concept"])
    for k in "parts tools joints pins".split(): d[k].reverse()
    for row in d["parts"]: row["features"].reverse()
    rows={"concept":encode(d)}
    assert digest(rows["concept"])!=digest(initial["concept"])
    evidence=lane.run(name,rows)
    for role in ("practical-parts","practical-fit","practical-mesh"):
        def normalized(case):
            v=read(lane.outputs/case/(role+".json"))
            v.pop("concept_sha256")
            for item in v.get("components",[]):
                if "features" in item.get("row",{}):
                    item["row"]["features"].sort(key=lambda f:f["feature_id"])
            return v
        assert normalized(original)==normalized(name),(role,"nondeterministic semantics")
    if positive:
        vrows=lane.vis_source(name,rows)
        evidence["visualization"]=lane.run(name+"-view",vrows,6)
        for field in ("parts","states","layout","render"):
            assert (read(lane.outputs/(original+"-view")/"scene.json")[field] ==
                    read(lane.outputs/(name+"-view")/"scene.json")[field]),field
    return evidence

def denials(lane,visual_sources):
    results={}
    def execute(name,rows,version=5,code="INVALID_SCHEMA",status="invalid_input",rc=2,**kw):
        try:
            results[name]=lane.run("deny-"+name,rows,version,expected=(rc,status,code),**kw)
        except (ValueError,AssertionError,KeyError,OSError,subprocess.SubprocessError) as e:
            results[name]={"status":"FAIL","expected":[rc,status,code],"reason":str(e)[:1200]}
    base=source(CASES[0])
    for version in (1,2,3,4,6):
        execute(f"v5-at-v{version}",base,mut_task=lambda t:t.update(schema_version=version))
    for op,k in (("freecad.build-joinery-assembly","old-cad"),("blender.render-joinery-assembly","old-view"),
                 ("freecad.build-mechanical-assembly","mechanical")):
        args=dict(code="UNKNOWN_OPERATION",status="unsupported",rc=3) if k=="mechanical" else {}
        execute(k,base,mut_task=lambda t:t.update(operation=op),**args)
    execute("bool-version",base,mut_task=lambda t:t.update(schema_version=True))
    execute("units",base,code="INVALID_UNITS",mut_task=lambda t:t.update(parameters={"unit":"mm"}))
    execute("limit-bool",base,code="INVALID_LIMIT",mut_task=lambda t:t["limits"].update(artifact_mib=True))
    execute("bad-outputs",base,code="INVALID_OUTPUT_ROLES",mut_task=lambda t:t["outputs"].pop())
    execute("duplicate-input",base,mut_task=lambda t:t["inputs"].append(t["inputs"][0]))
    execute("input-role",base,mut_task=lambda t:t["inputs"][0].update(role="stock"))
    execute("traversal",base,mut_task=lambda t:t["inputs"][0].update(path="../concept.json"))
    execute("input-is-task",base,mut_task=lambda t:t["inputs"][0].update(path="task.json"))
    execute("stale-concept-task-hash",base,code="INPUT_HASH_MISMATCH",
            mut_task=lambda t:t["inputs"][0].update(sha256="a"*64))
    execute("approval",base,code="UNAPPROVED_CONCEPT",approval="e"*64)
    execute("root-overlap",base,code="OVERLAPPING_ROOTS",overlap=True)
    execute("output-exists",base,code="OUTPUT_EXISTS",status="blocked",rc=6,occupied=True)
    execute("oversize",{"concept":b" "*65537},code="ARTIFACT_SIZE")
    execute("duplicate-key",base,code="DUPLICATE_FIELD",mut_raw=lambda data:b'{"schema_version":5,'+data[1:])
    execute("nonfinite",base,code="INVALID_NUMBER",mut_raw=lambda data:data.replace(b'"schema_version":5',b'"schema_version":NaN'))
    def link(inp,sym):
        src=inp/"saved.json"
        f=inp/"concept.json"
        f.rename(src)
        if sym: f.symlink_to(src)
        else: os.link(src,f)
        # saved file is deliberately cleaned by restoring in a subprocess-independent finally.
    def unsafe(inp,sym):
        p=inp/"concept.json"
        if sym:
            p.unlink(); p.symlink_to(inp/"task.json")
        else:
            p.unlink(); os.link(inp/"task.json",p)
    execute("symlink",base,code="PATH_NOT_CANONICAL",setup=lambda p:unsafe(p,True))
    execute("hardlink",base,code="UNSAFE_INPUT",setup=lambda p:unsafe(p,False))
    def mutate(name,index,code,change):
        payload=json.loads(source(CASES[index])["concept"])
        change(payload)
        execute(name,{"concept":encode(payload)},code=code)
    part=lambda v,i=0:v["parts"][i]
    feat=lambda v,i=0,j=0:part(v,i)["features"][j]
    jt=lambda v,i=0:v["joints"][i]
    pin=lambda v,i=0:v["pins"][i]
    CON,FEAT,TOOL,CAP,OVERLAP,JOINT,FIT,COLL=("INVALID_PRACTICAL_CONCEPT","INVALID_PRACTICAL_FEATURE",
        "INVALID_PRACTICAL_TOOL","PRACTICAL_COMPLEXITY_LIMIT","PRACTICAL_FEATURE_OVERLAP",
        "INVALID_PRACTICAL_JOINT","PRACTICAL_FIT_MISMATCH","FINISHED_COLLISION")
    mutate("unsupported-stage3",0,FEAT,lambda v:feat(v).update(kind="dovetail"))
    mutate("unsupported-stage4",0,FEAT,lambda v:feat(v).update(kind="bandsaw_profile"))
    mutate("mechanical-bores",0,FEAT,lambda v:feat(v).update(kind="threaded_bore"))
    mutate("rotation-angle",0,CON,lambda v:part(v).update(axis_permutation=[1,2,3]))
    mutate("mirrored",3,CON,lambda v:part(v,1).update(axis_permutation=["y","x","z"]))
    mutate("grain",3,CON,lambda v:part(v,1).update(grain_axis="x"))
    mutate("material",0,CON,lambda v:part(v).update(material_id="steel / untrusted"))
    mutate("negative-endpoint",3,CON,lambda v:part(v,1).update(position_um=[1000,0,0]))
    mutate("bool-dim",0,CON,lambda v:part(v).update(stock_length_um=True))
    mutate("fractional-dim",0,CON,lambda v:part(v).update(stock_length_um=1000.5))
    mutate("unknown-face",0,FEAT,lambda v:feat(v).update(face="normal"))
    mutate("wrong-diam-grid",0,FEAT,lambda v:feat(v).update(diameter_um=5010))
    mutate("bad-center",0,FEAT,lambda v:feat(v,0,1).update(center_um=[1001,10000]))
    mutate("through-depth-override",0,FEAT,lambda v:feat(v,0,1).update(depth_um=18000))
    mutate("pattern-singleton-pitch",0,FEAT,lambda v:feat(v).update(row_pitch_um=1000))
    mutate("pattern-excess",0,CAP,lambda v:feat(v).update(rows=5,row_pitch_um=10000))
    mutate("pattern-id-alias",0,FEAT,lambda v:feat(v,0,1).update(feature_id="row-r01-c01"))
    mutate("expanded-campaign-cap",5,CAP,lambda v:v["parts"][-1]["features"].append(hole("extra","t_max",2000,3000,1000,1000)))
    mutate("expanded-board-cap",5,CAP,lambda v:v["parts"][5]["features"].append(hole("extra","t_max",14000,14000,1000,1000)))
    mutate("tool-mismatch",0,TOOL,lambda v:feat(v).update(tool_id="drill-8000"))
    mutate("blind-breakthrough",0,FEAT,lambda v:feat(v,1).update(depth_um=60000) or v["tools"][2].update(max_depth_um=60000))
    mutate("edge-web",0,FEAT,lambda v:feat(v,0,1).update(center_um=[3000,100000]))
    mutate("overlap",0,OVERLAP,lambda v:feat(v,0,2).update(origin_um=[30000,30000]))
    mutate("recess-depth",1,FEAT,lambda v:feat(v,0,2).update(recess_depth_um=11000))
    mutate("cone-reversed",1,FEAT,lambda v:feat(v,0,1).update(mouth_diameter_um=2000))
    mutate("cone-angle",1,FEAT,lambda v:feat(v,0,1).update(included_angle_deg=82))
    mutate("joint-dangling",2,JOINT,lambda v:jt(v).update(guest_id="absent"))
    mutate("joint-missing",2,JOINT,lambda v:v["joints"].clear())
    mutate("joint-double",2,JOINT,lambda v:v["joints"].append(dict(jt(v),joint_id="another")))
    mutate("joint-axis",2,FIT,lambda v:part(v,1).update(axis_permutation=["x","y","z"],grain_axis="x"))
    mutate("joint-clearance",2,FIT,lambda v:jt(v).update(side_clearance_um=[100,200,200,200]))
    mutate("shoulder-unseated",2,FIT,lambda v:feat(v,1).update(length_um=11700))
    mutate("lap-cut-shift",3,FIT,lambda v:feat(v,1).update(lower_um=[60100,0]))
    mutate("lap-gap",3,FIT,lambda v:jt(v).update(gap_um=100))
    mutate("dowel-radius",4,FIT,lambda v:pin(v).update(diameter_um=8400))
    mutate("dowel-length",4,FIT,lambda v:pin(v).update(length_um=25600))
    mutate("dowel-offaxis",4,FIT,lambda v:pin(v)["start_center_um"].__setitem__(1,20010))
    mutate("dowel-non-engaged",4,FIT,lambda v:pin(v).update(length_um=10000))
    mutate("foreign-raw-overlap",0,COLL,lambda v:part(v,1).update(position_um=[0,0,0]))
    def triple(v):
        v["parts"].append(board("extra",(1000,1000,1000),(36000,21000,18200)))
    mutate("triple-overlap",2,COLL,triple)
    if visual_sources:
        original=next(iter(visual_sources.values()))
        for version in (1,2,3,4,5):
            execute(f"v6-at-v{version}",original,6,mut_task=lambda t:t.update(schema_version=version))
        execute("v6-missing-cad-approval",original,6,code="UNAPPROVED_CAD_MANIFEST",omit_manifest=True)
        execute("v6-wrong-cad-approval",original,6,code="UNAPPROVED_CAD_MANIFEST",manifest_approval="d"*64)
        def adulterate(tag,role,modify,code=GEOMETRY):
            rows=dict(original)
            doc=json.loads(rows[role]); modify(doc); rows[role]=encode(doc)
            if role!="cad-manifest":
                m=json.loads(rows["cad-manifest"])
                item=next(r for r in m["artifacts"] if r["role"]==role)
                item.update(sha256=digest(rows[role]),size=len(rows[role]))
                rows["cad-manifest"]=encode(m)
            execute(tag,rows,6,code=code)
        adulterate("v6-rehash-duplicate","practical-mesh",lambda m:m["parts"][0]["triangles"].__setitem__(1,m["parts"][0]["triangles"][0]))
        adulterate("v6-rehash-orientation","practical-mesh",lambda m:m["parts"][0]["triangles"][0].reverse())
        adulterate("v6-rehash-patch","practical-mesh",lambda m:m["parts"][0]["patches"][0].update(triangle_count=0))
        adulterate("v6-rehash-shifted-vertex","practical-mesh",lambda m:m["parts"][0]["vertices_um"][0].__setitem__(0,42))
        adulterate("v6-rehash-parts","practical-parts",lambda m:m["components"][0].update(finished_bounds_um=[0]*6))
        adulterate("v6-rehash-fits","practical-fit",lambda m:m["pairs"].clear())
        adulterate("v6-old-cad","cad-manifest",lambda m:m.update(schema_version=3,operation="freecad.build-joinery-assembly"),LINEAGE)
        adulterate("v6-unproven-cad","cad-manifest",lambda m:m["checks"].pop(),LINEAGE)
        adulterate("v6-invalid-worker","cad-manifest",lambda m:m["processes"][0].update(timed_out=True),LINEAGE)
        adulterate("v6-extra-measurement","cad-manifest",lambda m:m["measurements"].update(fabricated=True),LINEAGE)
    return results

def main():
    p=ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    for name in ("freecad-python","freecad-lib","blender"):
        p.add_argument("--"+name,type=Path)
    p.add_argument("--mode",choices=("both","cad","denial"),default="both")
    p.add_argument("--case",choices=CASES,action="append")
    args=p.parse_args()
    if not __debug__:
        p.error("qualification requires assertions")
    if args.mode!="denial" and not (args.freecad_python and args.freecad_lib):
        p.error("pinned FreeCAD paths required")
    if args.mode=="both" and not args.blender:
        p.error("pinned Blender path required")
    lane=Lane(args.output,args)
    started=monotonic()
    visual_sources={}
    results={"positive":{},"denials":{},"semantic_repeat":{"status":"NOT_RUN"}}
    if args.mode!="denial":
        for name in args.case or CASES:
            entry=results["positive"][name]={}
            rows=source(name)
            try:
                entry["cad"]=lane.run(name,rows)
                entry["anchors"]=assert_anchors(name,lane.outputs/name)
                vrows=lane.vis_source(name,rows)
                visual_sources[name]=vrows
                if args.mode=="both":
                    entry["visualization"]=lane.run(name+"-view",vrows,6)
                    entry["visualization"]["png"]=visibility(lane.outputs/(name+"-view"),vrows)
                entry["status"]="PASS"
            except (ValueError,AssertionError,KeyError,OSError,subprocess.SubprocessError) as e:
                entry.update(status="FAIL",reason=str(e)[-3600:])
            print(name,entry["status"],flush=True)
        if args.case is None and results["positive"].get("n5-dowels",{}).get("status")=="PASS":
            try:
                results["semantic_repeat"]=semantic_repeat(lane,"n5-dowels",args.mode=="both")
            except (ValueError,AssertionError,KeyError,OSError,subprocess.SubprocessError) as e:
                results["semantic_repeat"]={"status":"FAIL","reason":str(e)[-1800:]}
    if args.case is None:
        results["denials"]=denials(lane,visual_sources)
    statuses=[r["status"] for r in (*results["positive"].values(),*results["denials"].values(),results["semantic_repeat"])]
    results.update(status="FAIL" if "FAIL" in statuses else "PASS",wall_seconds=round(monotonic()-started,6),
                   counts={s:statuses.count(s) for s in ("PASS","FAIL","NOT_RUN","BLOCKED")})
    dump(lane.root/"summary.json",results)
    print(json.dumps(results["counts"]),flush=True)
    return int(results["status"]=="FAIL")

if __name__=="__main__":
    raise SystemExit(main())
