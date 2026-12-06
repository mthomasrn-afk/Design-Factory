"""Replay the public CLI on frozen fixtures and retain actual result documents."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from design_factory.contracts import CAD,REGISTRY

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def task(inp,out,concept,task_id,options,operation="freecad.build-table",files=None,wanted="success",error=None):
    inp.mkdir()
    supplied={"concept":concept,**(files or {})}
    inputs=[]
    for key,p in supplied.items():
        target=inp/(key+".json")
        shutil.copyfile(p,target)
        inputs.append({"role":key,"path":target.name,"sha256":digest(target)})
    sem=digest(inp/"concept.json")
    req={"schema_version":1,"task_id":task_id,"operation":operation,"concept_sha256":sem,
         "parameters":{"unit":"mm"},"inputs":inputs,"outputs":list(REGISTRY[operation]),
         "limits":{"seconds":60,"memory_mib":4096,"artifact_mib":48}}
    (inp/"task.json").write_text(json.dumps(req,sort_keys=True))
    argv=[sys.executable,"-B","-m","design_factory","run","--task","task.json","--input-root",str(inp),
          "--output-root",str(out),"--approved-concept",sem,*options]
    if operation=="blender.render-table":
        argv.extend(["--approved-cad-manifest",digest(inp/"cad-manifest.json")])
    c=subprocess.run(argv,cwd=ROOT,capture_output=True,timeout=160)
    stdout=(out/(task_id+"-stdout.json"))
    stdout.write_bytes(c.stdout)
    (out/(task_id+"-stderr.txt")).write_bytes(c.stderr)
    result=json.loads(c.stdout)
    if result["status"]!=wanted or (error and result["code"]!=error) or (c.returncode==0)!=(wanted=="success"):
        raise RuntimeError(f"{task_id}: unexpected result {result['status']}/{result['code']}")
    if wanted!="success":
        assert not (out/task_id/"result.json").exists()
        return result
    p=out/task_id
    data=json.loads((p/"result.json").read_bytes())
    assert result==data and set(r["role"] for r in data["artifacts"])==set(REGISTRY[operation])
    for row in data["artifacts"]:
        f=p/row["path"]
        assert f.stat().st_size==row["size"] and digest(f)==row["sha256"]
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    p.add_argument("--freecad-python",required=True)
    p.add_argument("--freecad-lib",required=True)
    p.add_argument("--blender")
    a=p.parse_args()
    loc=a.output.resolve()
    loc.mkdir()
    inputs,outputs=loc/"intake",loc/"observed"
    inputs.mkdir()
    outputs.mkdir()
    options=["--freecad-python",a.freecad_python,"--freecad-lib",a.freecad_lib]
    a_fixture=ROOT/"examples"/"concept.json"
    b_fixture=ROOT/"examples"/"concept-alt.json"
    baseline=task(inputs/"a",outputs,a_fixture,"cad-a",options)
    repeat=task(inputs/"repeat",outputs,a_fixture,"cad-repeat",options)
    second=task(inputs/"b",outputs,b_fixture,"cad-b",options)
    assert baseline["measurements"]==repeat["measurements"]
    assert baseline["measurements"]!=second["measurements"]
    stable_roles={"mesh","bom","drawing","preview"}
    def extract(result):
        return {r["role"]:r["sha256"] for r in result["artifacts"] if r["role"] in stable_roles}
    assert extract(baseline)==extract(repeat) and extract(baseline)!=extract(second)
    checks=["independent-oracle-a","independent-oracle-b","semantic-repeat","content-exact-mesh-bom-svg"]
    results={"a":baseline,"repeat":repeat,"b":second}
    if a.blender:
        blender=["--blender",a.blender]
        render=lambda label,base,fixture:task(inputs/(label+"-mesh"),outputs,fixture,label,blender,
            "blender.render-table",{"mesh":outputs/base/"mesh.json","cad-manifest":outputs/base/"result.json"})
        before={p:digest(p) for p in outputs.glob("cad-*/*") if p.is_file()}
        front=render("scene-a","cad-a",a_fixture)
        duplicate=render("scene-repeat","cad-repeat",a_fixture)
        change=render("scene-b","cad-b",b_fixture)
        assert front["measurements"]["world_bounds_mm"]==duplicate["measurements"]["world_bounds_mm"]
        assert front["measurements"]["world_bounds_mm"]!=change["measurements"]["world_bounds_mm"]
        assert all(digest(p)==d for p,d in before.items())
        assert front["measurements"]["trace"]["mesh_sha256"]==digest(outputs/"cad-a"/"mesh.json")
        checks+=["three-real-blender-runs","scene-semantic-repeat","second-parameter-scene","cad-unchanged"]
        for kind in ("unapproved-bytes","bad-dimension-self-consistent-hash"):
            raw=json.loads((outputs/"cad-a"/"mesh.json").read_bytes())
            raw["parts"][0]["vertices"][0][0]+=11
            mesh=loc/(kind+"-mesh.json")
            mesh.write_text(json.dumps(raw))
            manifest=loc/(kind+"-manifest.json")
            stale=json.loads((outputs/"cad-a"/"result.json").read_bytes())
            if kind=="bad-dimension-self-consistent-hash":
                mark=next(x for x in stale["artifacts"] if x["role"]=="mesh")
                mark.update(sha256=digest(mesh),size=mesh.stat().st_size)
            manifest.write_text(json.dumps(stale))
            rejected=task(inputs/kind,outputs,a_fixture,kind,blender,"blender.render-table",
                {"mesh":mesh,"cad-manifest":manifest},wanted="invalid_input",
                error="MESH_GEOMETRY_MISMATCH" if kind.startswith("bad-dimension") else "CAD_LINEAGE_MISMATCH")
            assert rejected["processes"]==[]
        checks+=["corrupted-intermediate-rejected","wrong-dimensions-rejected-before-blender"]
        results.update(scene_a=front,scene_repeat=duplicate,scene_b=change)
    # Native boundary cases are deliberately bounded; pure tests cover a wider sample.
    for label, overrides in (
        ("tall-narrow", {"top_width":200,"top_depth":150,"leg_height":900,"top_thickness":64,"leg_width":15,"inset":0}),
        ("wide-low", {"top_width":1200,"top_depth":150,"leg_height":100,"top_thickness":10,"leg_width":15,"inset":0}),
        ("maximum", {"top_width":1200,"top_depth":900,"leg_height":900,"top_thickness":64,"leg_width":100,"inset":100}),
        ("deep-narrow", {"top_width":200,"top_depth":900,"leg_height":100,"top_thickness":10,"leg_width":15,"inset":0}),
    ):
        fixture=loc/(label+".json")
        fixture.write_text(json.dumps({**json.loads(a_fixture.read_bytes()),**overrides},sort_keys=True))
        name="cad-"+label
        results[name]=task(inputs/name,outputs,fixture,name,options)
        if a.blender:
            results["scene-"+label]=render("scene-"+label,name,fixture)
    checks.append("four-native-cad-boundary-configurations")
    if a.blender:
        checks.append("four-native-scene-boundary-configurations")
    (loc/"summary.json").write_text(json.dumps({"objective_disposition":"PASS_REAL_SYNTHETIC_CHAIN",
        "checks":checks,"freecad":baseline["tool_version"],"blender":results.get("scene_a",{}).get("tool_version"),
        "times_seconds":{k:[r["seconds"] for r in row["processes"]] for k,row in results.items()},
        "peak_worker_rss_kib":{k:max(r["peak_rss_kib"] for r in row["processes"]) for k,row in results.items()},
        "artifact_bytes":{k:sum(r["size"] for r in row["artifacts"]) for k,row in results.items()}},indent=2)+"\n")
if __name__=="__main__":
    main()
