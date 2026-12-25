"""Design Factory CLI; run from an unpacked checkout with Python 3.10+."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import struct

from .contracts import (CAD,SCENE,REGISTRY,JobError,bounded,json_load,local_artifact,read_root,require,sha,
                        validate_concept,validate_task,write_json)
from .oracle import mesh_checks,supporting_files
from .stock_contract import DESCRIPTOR as STOCK, OP as STOCK_OP, validate_task_v2
from .stock_oracle import verify_exchange
from .stock_scene import (DESCRIPTOR as STOCK_SCENE, OP as STOCK_SCENE_OP, INPUT_LIMITS as STOCK_SCENE_INPUTS,
                          validate_task as validate_stock_scene_task, lineage as stock_lineage)

from .joinery_contract import OP as JOINERY_OP, ROLES as JOINERY_ROLES, validate as validate_joinery, validate_task as validate_joinery_task
from .joinery_oracle import evaluate as joinery_evaluate, preflight as joinery_preflight
from .joinery_adapter import adapt as joinery_adapt

from .joinery_scene import (OP as JOINERY_SCENE_OP, OUTPUTS as JOINERY_SCENE_OUTPUTS,
                            INPUT_LIMITS as JOINERY_SCENE_INPUTS, validate_task as validate_joinery_scene_task)
from .joinery_scene_adapter import adapt as joinery_scene_adapt

from . import practical_wire as practical
from . import angled_wire as angled
from . import profile_wire as profile

HERE=Path(__file__).resolve().parent
MEDIA={"assembled-scene":"application/x-blender","exploded-scene":"application/x-blender",
       "assembled-render":"image/png","exploded-render":"image/png","native-cad":"application/x-freecad","step":"model/step","mesh":"application/json",
       "drawing":"image/svg+xml","bom":"text/csv","preview":"image/svg+xml",
       "parts-mesh":"application/json","parts":"application/json","cutlist":"text/csv",
       "native-scene":"application/x-blender","render":"image/png","scene-settings":"application/json"}
UNITS={"assembled-scene":"m","exploded-scene":"m","native-cad":"mm","step":"mm","mesh":"mm","drawing":"mm","bom":"mm","native-scene":"m","scene-settings":"m",
       "parts-mesh":"mm","parts":"mm","cutlist":"mm"}

for role,(_,media,unit) in JOINERY_ROLES.items():
    MEDIA.setdefault(role,media)
    UNITS.setdefault(role,unit)

for role,(_,media,unit) in (practical.V5_ROLES | angled.V7_ROLES).items():
    MEDIA.setdefault(role,media)
    UNITS.setdefault(role,unit)

def execute(argv,work,limits,records,*,scratch_mib=0):
    from .execution import run
    info=run(argv,work,limits,scratch_mib=scratch_mib)
    records.append(info)
    if info["timed_out"]:
        raise JobError("timeout","WORKER_TIMEOUT")
    if info["exit"]==-signal.SIGXFSZ:
        raise JobError("failed","WORKER_SCRATCH_FILE_LIMIT")
    if info["exit"]:
        raise JobError("failed","WORKER_FAILED")

def identity(paths,limit,roles=None):
    rows={}
    try:
        for role,p in paths.items():
            dig,n=sha(p,limit)
            media, unit = roles[role][1:] if roles is not None else (MEDIA[role],UNITS.get(role))
            rows[role]={"role":role,"path":p.name,"sha256":dig,"size":n,
                        "media_type":media,"unit":unit}
    except (OSError,JobError):
        raise JobError("failed","INVALID_ARTIFACT") from None
    if sum(row["size"] for row in rows.values())>limit:
        raise JobError("failed","ARTIFACT_TOTAL_LIMIT")
    return rows

def configured_path(raw,directory=False):
    if not raw:
        raise JobError("blocked","MISSING_TOOL")
    p=Path(raw)
    if not p.is_absolute() or not (p.is_dir() if directory else p.is_file() and os.access(p,os.X_OK)):
        raise JobError("blocked","MISSING_TOOL")
    return p.resolve()

def cad(a,work,staged,gen,spec,limits,records):
    exe=configured_path(a.freecad_python)
    lib=configured_path(a.freecad_lib,True)
    if not (lib/"FreeCAD.so").is_file():
        raise JobError("blocked","MISSING_FREECAD_LIBRARY")
    native=[exe,"-B"]
    execute([*native,HERE/"freecad_build.py",lib,gen,staged["concept"]],work,limits,records)
    assets={r:gen/n for r,n in CAD.items()}
    before=identity(assets,limits["artifact_mib"]<<20)
    try:
        mesh=json_load(assets["mesh"])
        names=mesh_checks(mesh,spec)
        checks=supporting_files(gen,spec)+["mesh-bounds-topology-volume"]
    except (JobError,OSError,ValueError):
        raise JobError("failed","EXCHANGE_VALIDATION") from None
    verify_dir=work/"verify"
    verify_dir.mkdir()
    try:
        execute([*native,HERE/"freecad_verify.py",lib,gen,staged["concept"],verify_dir],work,limits,records)
        metrics=json_load(verify_dir/"validation.json")
        if set(metrics["before"]["native"])!=set(names) or set(metrics["after"]["step"])!=set(names):
            raise ValueError()
    except (OSError,ValueError,TypeError,KeyError):
        raise JobError("failed","NATIVE_VALIDATION") from None
    if identity(assets,limits["artifact_mib"]<<20)!=before:
        raise JobError("failed","VALIDATOR_MUTATED_ARTIFACT")
    return assets, metrics["tool_version"], checks+metrics["checks"],metrics

def stock_cad(a,work,staged,gen,spec,limits,records):
    exe=configured_path(a.freecad_python)
    lib=configured_path(a.freecad_lib,True)
    if not (lib/"FreeCAD.so").is_file():
        raise JobError("blocked","MISSING_FREECAD_LIBRARY")
    execute([exe,"-B",HERE/STOCK.producer,lib,gen,staged["concept"]],work,limits,records)
    assets={role:gen/name for role,name in STOCK.output_roles}
    if {p.name for p in gen.iterdir()}!={p.name for p in assets.values()}:
        raise JobError("failed","UNEXPECTED_ARTIFACT")
    before=identity(assets,limits["artifact_mib"]<<20)
    try:
        checks=verify_exchange(gen,spec)
    except (JobError,ValueError,TypeError,KeyError,OSError,ArithmeticError,SyntaxError):
        raise JobError("failed","EXCHANGE_VALIDATION") from None
    verify_dir=work/"verify"
    verify_dir.mkdir()
    execute([exe,"-B",HERE/STOCK.verifier,lib,gen,staged["concept"],verify_dir],work,limits,records)
    metrics=json_load(verify_dir/"validation.json",1<<20)
    if metrics.get("tool_version")!=STOCK.native_version:
        raise JobError("blocked","UNSUPPORTED_NATIVE_VERSION")
    if type(metrics.get("checks")) is not list or not metrics["checks"]:
        raise JobError("failed","NATIVE_VALIDATION")
    if identity(assets,limits["artifact_mib"]<<20)!=before:
        raise JobError("failed","VALIDATOR_MUTATED_ARTIFACT")
    return assets,metrics["tool_version"],checks+metrics["checks"],metrics

def scene(a,work,staged,gen,spec,limits,records):
    # Require the completed CAD manifest hash through independent caller context.
    stage_manifest=staged["cad-manifest"]
    manifested,manifest_size=sha(stage_manifest)
    if not a.approved_cad_manifest or manifested!=a.approved_cad_manifest:
        raise JobError("invalid_input","UNAPPROVED_CAD_MANIFEST")
    old=json_load(stage_manifest)
    try:
        if (old["schema_version"]!=1 or old["status"]!="success" or old["operation"]!="freecad.build-table"
                or old["concept_sha256"]!=a.approved_concept or "step-reopened" not in old["checks"]):
            raise ValueError()
        rows=old["artifacts"]
        if len(rows)!=len(CAD) or {r["role"]:r["path"] for r in rows}!=CAD:
            raise ValueError()
        indexed={r["role"]:r for r in rows}
        mesh=staged["mesh"]
        mesh_dig,mesh_size=sha(mesh)
        if mesh_dig!=indexed["mesh"]["sha256"] or mesh_size!=indexed["mesh"]["size"]:
            raise ValueError()
        trace={"concept_sha256":a.approved_concept,"cad_manifest_sha256":manifested,
               "mesh_sha256":mesh_dig,"native_cad_sha256":indexed["native-cad"]["sha256"],
               "step_sha256":indexed["step"]["sha256"]}
        if any(not isinstance(d,str) or len(d)!=64 or any(x not in "0123456789abcdef" for x in d) for d in trace.values()):
            raise ValueError()
    except (ValueError,TypeError,KeyError,JobError):
        raise JobError("invalid_input","CAD_LINEAGE_MISMATCH") from None
    try:
        input_mesh=json_load(mesh)
        mesh_checks(input_mesh,spec)
    except (ValueError,JobError):
        raise JobError("invalid_input","MESH_GEOMETRY_MISMATCH") from None
    trace_path=work/"trace.json"
    write_json(trace_path,trace)
    exact_blender=configured_path(a.blender)
    args=[exact_blender,"--background","--factory-startup","--disable-autoexec","--threads","2","--python-exit-code","7","--python"]
    execute([*args,HERE/"blender_build.py","--",gen,mesh,trace_path],work,limits,records,scratch_mib=256)
    assets={r:gen/n for r,n in SCENE.items()}
    before=identity(assets,limits["artifact_mib"]<<20)
    verify_dir=work/"verify"
    verify_dir.mkdir()
    try:
        execute([*args,HERE/"blender_verify.py","--",gen,staged["concept"],trace_path,verify_dir],work,limits,records,scratch_mib=256)
        metrics=json_load(verify_dir/"validation.json")
        if set(metrics["world_bounds_mm"])!={"Top","Leg1","Leg2","Leg3","Leg4"} or metrics["trace"]!=trace:
            raise ValueError()
    except (OSError,ValueError,TypeError,KeyError):
        raise JobError("failed","SCENE_VALIDATION") from None
    if identity(assets,limits["artifact_mib"]<<20)!=before:
        raise JobError("failed","VALIDATOR_MUTATED_ARTIFACT")
    return assets,metrics["version"],metrics["checks"],metrics

def stock_scene(a,work,staged,gen,spec,limits,records):
    trace=stock_lineage(staged,spec,a.approved_concept,a.approved_cad_manifest)
    exe=configured_path(a.blender)
    trace_path=work/"stock-trace.json"
    write_json(trace_path,trace)
    original={role:sha(path,STOCK_SCENE_INPUTS[role]) for role,path in staged.items()}
    args=[exe,"--background","--factory-startup","--disable-autoexec","--threads","2",
          "--python-exit-code","7","--python"]
    execute([*args,HERE/STOCK_SCENE.producer,"--",gen,staged["parts-mesh"],trace_path],
            work,limits,records,scratch_mib=256)
    assets={role:gen/name for role,name in STOCK_SCENE.output_roles}
    if {p.name for p in gen.iterdir()}!={p.name for p in assets.values()}:
        raise JobError("failed","UNEXPECTED_ARTIFACT")
    before=identity(assets,limits["artifact_mib"]<<20)
    for role in ("assembled-render","exploded-render"):
        with assets[role].open("rb") as f:
            header=f.read(29)
        if (len(header)!=29 or header[:16]!=b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
            or struct.unpack(">IIBBBBB",header[16:29])!=(480,360,8,2,0,0,0)):
            raise JobError("failed","SCENE_VALIDATION")
    verify=work/"verify"
    verify.mkdir()
    execute([*args,HERE/STOCK_SCENE.verifier,"--",gen,staged["concept"],staged["parts-mesh"],
             trace_path,verify],work,limits,records,scratch_mib=256)
    try:
        metrics=json_load(verify/"validation.json",1<<20)
        settings=json_load(assets["scene-settings"],1<<20)
        if (type(metrics) is not dict or type(settings) is not dict or settings.get("trace")!=trace
                or type(metrics.get("checks")) is not list or not metrics["checks"] or
                not all(type(x) is str for x in metrics["checks"])):
            raise ValueError("scene assurance")
    except (JobError,OSError,ValueError):
        raise JobError("failed","SCENE_VALIDATION") from None
    if metrics.get("version")!=STOCK_SCENE.native_version:
        raise JobError("blocked","UNSUPPORTED_NATIVE_VERSION")
    if identity(assets,limits["artifact_mib"]<<20)!=before:
        raise JobError("failed","VALIDATOR_MUTATED_ARTIFACT")
    if ({role:sha(path,STOCK_SCENE_INPUTS[role]) for role,path in staged.items()}!=original
            or json_load(trace_path,65536)!=trace):
        raise JobError("failed","WORKER_MUTATED_INPUT")
    return assets,metrics["version"],["stock-lineage-verified","stock-exchange-geometry-verified",
        "native-step-identities-upstream-assertions","stock-render-headers"]+metrics["checks"],{**metrics,"trace":trace}

STOCK_OPTIMIZATION_OP = "woodworking.optimize-stock"

def build(a,result):
    if sys.platform!="linux":
        raise JobError("blocked","LINUX_ONLY")
    input_root, output_root=read_root(a.input_root),read_root(a.output_root)
    require(input_root!=output_root and input_root not in output_root.parents and output_root not in input_root.parents,
            "OVERLAPPING_ROOTS")
    require(Path(a.task).name==a.task,"INVALID_TASK_PATH")
    task_path=local_artifact(input_root,a.task)
    raw=json_load(task_path,65536)
    declared_version=raw.get("schema_version") if type(raw) is dict else None
    operation=raw.get("operation") if type(raw) is dict else None
    if type(declared_version) is int and declared_version==11:
        if operation!=STOCK_OPTIMIZATION_OP:
            if operation in (*REGISTRY,STOCK_OP,STOCK_SCENE_OP,JOINERY_OP,JOINERY_SCENE_OP,
                             *practical.OPS.values(),*angled.OPS.values(),*profile.OPS.values()):
                raise JobError("invalid_input","INVALID_SCHEMA")
            raise JobError("unsupported","UNKNOWN_OPERATION")
        from .optimization.wire import run as stock_run
        return stock_run(a,raw,task_path,input_root,output_root,result)
    if operation==STOCK_OPTIMIZATION_OP:
        raise JobError("invalid_input","INVALID_SCHEMA")
    new_route=next((w for w in (profile,angled) if type(declared_version) is int and declared_version in w.OPS),practical)
    new_practical=type(declared_version) is int and declared_version in new_route.OPS
    if new_practical:
        if operation!=new_route.OPS[declared_version]:
            if operation in (*REGISTRY,STOCK_OP,STOCK_SCENE_OP,JOINERY_OP,JOINERY_SCENE_OP,*practical.OPS.values(),*angled.OPS.values(),*profile.OPS.values()):
                raise JobError("invalid_input","INVALID_SCHEMA")
            raise JobError("unsupported","UNKNOWN_OPERATION")
        bind_task=sha(task_path,65536)
        require(json_load(task_path,65536)==raw and sha(task_path,65536)==bind_task,"TASK_MUTATED")
        result.update(schema_version=declared_version,operation=operation,task_sha256=bind_task[0])
    elif operation in (*practical.OPS.values(),*angled.OPS.values(),*profile.OPS.values()):
        raise JobError("invalid_input","INVALID_SCHEMA")
    joinery=type(declared_version) is int and declared_version==3
    joinery_visual=type(declared_version) is int and declared_version==4
    if joinery_visual:
        if operation!=JOINERY_SCENE_OP:
            if operation in (*REGISTRY,STOCK_OP,STOCK_SCENE_OP,JOINERY_OP):
                raise JobError("invalid_input","INVALID_SCHEMA")
            raise JobError("unsupported","UNKNOWN_OPERATION")
        bind_task=sha(task_path,65536)
        require(json_load(task_path,65536)==raw and sha(task_path,65536)==bind_task,"TASK_MUTATED")
        result.update(schema_version=4,operation=JOINERY_SCENE_OP,task_sha256=bind_task[0])
    elif operation==JOINERY_SCENE_OP:
        raise JobError("invalid_input","INVALID_SCHEMA")
    if joinery:
        if operation in (*REGISTRY,STOCK_OP,STOCK_SCENE_OP):
            raise JobError("invalid_input","INVALID_SCHEMA")
        if operation==JOINERY_OP:
            bind_task=sha(task_path,65536)
            require(json_load(task_path,65536)==raw and sha(task_path,65536)==bind_task,"TASK_MUTATED")
            result.update(schema_version=3,operation=JOINERY_OP,task_sha256=bind_task[0])
    elif operation==JOINERY_OP:
        raise JobError("invalid_input","INVALID_SCHEMA")
    is_stock=type(raw) is dict and type(raw.get("schema_version")) is int and raw["schema_version"]==2
    is_visual=is_stock and raw.get("operation")==STOCK_SCENE_OP
    task=(new_route.task(raw,declared_version,a.task) if new_practical else
          validate_joinery_scene_task(raw,a.task) if joinery_visual else
          (validate_joinery_task if joinery else validate_stock_scene_task if is_visual else
           (validate_task_v2 if is_stock else validate_task))(raw))
    if is_stock:
        result["schema_version"]=2
    result["task_id"]=task["task_id"]
    result["operation"]=task["operation"]
    require(a.approved_concept==task["concept_sha256"],"UNAPPROVED_CONCEPT")
    final=local_artifact(output_root,task["task_id"])
    if final.exists() or final.is_symlink():
        raise JobError("blocked","OUTPUT_EXISTS")
    with tempfile.TemporaryDirectory(prefix=".design-",dir=output_root) as name:
        work=Path(name)
        generated=work/"artifacts"
        generated.mkdir()
        staged={}
        originals={}
        source_ids={}
        for row in task["inputs"]:
            original=local_artifact(input_root,row["path"])
            role=row["role"]
            limit=(new_route.INPUTS[declared_version][role] if new_practical else
                   JOINERY_SCENE_INPUTS[role] if joinery_visual else
                   65536 if joinery else STOCK_SCENE_INPUTS[role] if is_visual else 4<<20)
            b=bounded(original,limit)
            if joinery_visual or new_practical:
                require(bool(b),"ARTIFACT_SIZE")
            d=hashlib.sha256(b).hexdigest()
            require(d==row["sha256"],"INPUT_HASH_MISMATCH")
            p=work/("input-"+row["role"]+".json")
            with p.open("xb") as f:
                f.write(b)
            staged[row["role"]]=p
            result["inputs"].append(dict(row,size=len(b)))
            if joinery_visual or new_practical:
                originals[role]=original
                source_ids[role]=(d,len(b))
        concept=None if joinery_visual or new_practical else json_load(staged["concept"],65536)
        require(hashlib.sha256(staged["concept"].read_bytes()).hexdigest()==a.approved_concept,
                "UNAPPROVED_CONCEPT")
        route_identity = (lambda paths, limit: identity(paths, limit, new_route.ROLES[declared_version])) if new_route in (angled,profile) else identity
        if new_practical:
            def check_practical_sources():
                if sha(task_path,65536)!=bind_task or any(
                        sha(path,new_route.INPUTS[declared_version][r])!=source_ids[r] for r,path in originals.items()):
                    raise JobError("failed","WORKER_MUTATED_INPUT")
            assets,version,checks,metrics=new_route.adapt(a,work,staged,generated,task["limits"],result["processes"],
                version=declared_version,here=HERE,configure=configured_path,execute=execute,identity=route_identity,
                source_check=check_practical_sources,source_ids=source_ids)
            check_practical_sources()
        elif joinery_visual:
            def check_source():
                if sha(task_path,65536)!=bind_task or any(
                        sha(path,JOINERY_SCENE_INPUTS[role])!=source_ids[role] for role,path in originals.items()):
                    raise JobError("failed","WORKER_MUTATED_INPUT")
            assets,version,checks,metrics=joinery_scene_adapt(
                a,work,staged,generated,task["limits"],result["processes"],
                here=HERE,configure=configured_path,execute=execute,identity=identity,
                source_check=check_source,source_ids=source_ids)
            check_source()
        elif joinery:
            spec=validate_joinery(concept)
            oracle=joinery_evaluate(spec)
            expected=joinery_preflight(oracle,a.approved_concept)
            assets,version,checks,metrics=joinery_adapt(a,work,staged,generated,oracle,expected,task["limits"],
                result["processes"],here=HERE,configure=configured_path,execute=execute,identity=identity)
            if sha(task_path,65536)!=bind_task or sha(original,65536)!=(row["sha256"],len(b)):
                raise JobError("failed","WORKER_MUTATED_INPUT")
        else:
            spec=(STOCK.concept_validator if is_stock else validate_concept)(concept)
            adapt=stock_scene if is_visual else (stock_cad if is_stock else (cad if task["operation"]=="freecad.build-table" else scene))
            assets,version,checks,metrics=adapt(a,work,staged,generated,spec,task["limits"],result["processes"])
        if {p.name for p in generated.iterdir()}!={p.name for p in assets.values()}:
            raise JobError("failed","UNEXPECTED_ARTIFACT")
        manifest=route_identity(assets,task["limits"]["artifact_mib"]<<20)
        # mkdir is the no-clobber transaction reservation. A hard kill can leave an incomplete
        # directory, never a partly written completion marker. Inspect; do not overwrite it.
        try:
            final.mkdir(mode=0o700)
        except FileExistsError:
            raise JobError("blocked","OUTPUT_EXISTS") from None
        try:
            for p in assets.values():
                p.replace(final/p.name)
            completed={**result,"status":"success","code":"OK","artifacts":list(manifest.values()),
                       "concept_sha256":a.approved_concept,"tool_version":version,"checks":checks,"measurements":metrics}
            marker=work/"completed.json"
            write_json(marker,completed)
            marker.replace(final/"result.json")
        except BaseException:
            shutil.rmtree(final)
            raise
        result.update(completed)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version",action="version",version="design-factory 0.10.0")
    p=parser.add_subparsers(dest="cmd",required=True)
    p.add_parser("capabilities")
    mesh=p.add_parser("mesh",help="bounded static mesh pairwise clearance assessment (optional pinned backend)")
    mesh.add_argument("--input",required=True)
    mesh.add_argument("--output",required=True)
    r=p.add_parser("run")
    for name in ("task","input-root","output-root","approved-concept"):
        r.add_argument("--"+name,required=True)
    for name in ("freecad-python","freecad-lib","blender","approved-cad-manifest"):
        r.add_argument("--"+name)
    r.add_argument("--approved-stock-source",action="append",default=[])
    a=parser.parse_args()
    if a.cmd=="mesh":
        try:
            from .mesh_engineering import main as mesh_main
        except ImportError:
            print(json.dumps({"status":"blocked","code":"MISSING_MESH_DEPENDENCIES"}),file=sys.stderr)
            return 6
        return mesh_main(a.input,a.output)
    if a.cmd=="capabilities":
        from .optimization.report import ROLES as STOCK_OPTIMIZATION_ROLES
        print(json.dumps({**REGISTRY,STOCK_OP:STOCK.assets,STOCK_SCENE_OP:STOCK_SCENE.assets,JOINERY_OP:{r:x[0] for r,x in JOINERY_ROLES.items()},JOINERY_SCENE_OP:JOINERY_SCENE_OUTPUTS,
            "mesh.assess":{"mesh-report":"report.json"}, STOCK_OPTIMIZATION_OP:{r:z[0] for r,z in STOCK_OPTIMIZATION_ROLES.items()},**{
            op:{r:row[0] for r,row in wire.ROLES[v].items()} for wire in (practical,angled,profile) for v,op in wire.OPS.items()}},sort_keys=True))
        return 0
    result={"schema_version":1,"task_id":None,"operation":None,"status":"failed","code":"UNPROVEN",
            "inputs":[],"artifacts":[],"processes":[]}
    try:
        build(a,result)
    except JobError as e:
        result.update(status=e.status,code=e.code)
    except (OSError,ValueError,RuntimeError):
        result.update(status="failed",code="IO_OR_VALIDATION")
    except KeyboardInterrupt:
        result.update(status="failed",code="INTERRUPTED")
    print(json.dumps(result,sort_keys=True,allow_nan=False))
    return {"success":0,"invalid_input":2,"unsupported":3,"failed":4,"timeout":5,"blocked":6}[result["status"]]

if __name__=="__main__":
    raise SystemExit(main())
