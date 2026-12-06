"""Bounded woodworking-only v4 task, accepted v3 lineage, and integer scene plan."""
import json
from math import isqrt, isfinite
from .contracts import JobError, NAME, SHA, bounded, json_load, require, sha, shape
from .joinery_adapter import assess
from .joinery_contract import (CHECKS as CAD_CHECKS, DIMS, LIMITS, OP as CAD_OP,
                               ROLES as CAD_ROLES, SMALL, VERSION as CAD_VERSION)
from .joinery_oracle import evaluate, exchange
from .joinery_contract import validate as validate_concept

OP = "blender.render-joinery-assembly"
NATIVE_VERSION = "4.5.17 LTS"
INPUT_LIMITS = {"concept":65536,"cad-manifest":2<<20,"joinery-parts":1<<20,
                "joinery-mesh":4<<20,"joint-fit":1<<20}
OUTPUTS = {"assembled-scene":"assembled.blend","assembled-render":"assembled.png",
           "exploded-scene":"exploded.blend","exploded-render":"exploded.png","scene-settings":"scene.json"}
CHECKS = tuple("joinery-scene-"+x for x in (
    "lineage-verified","exchange-geometry-verified","upstream-native-step-assertions","render-headers",
    "two-native-scenes-reopened","identities-materials-features-and-lineage",
    "translation-units-topology-volume","exploded-grid-separation","camera-center-and-six-percent-frame",
    "studio-and-fixed-renderer","two-rgb-pngs-independent-rerender","scratch-camera-edit-and-explosion-inverse",
    "inputs-and-artifacts-immutable"))
TRACE = ("concept_sha256","cad_manifest_sha256","cad_task_sha256","joinery_parts_sha256",
         "joinery_mesh_sha256","joint_fit_sha256","native_cad_sha256","step_sha256")
ENVELOPE = ("schema_version","task_id","operation","task_sha256","status","code","inputs","artifacts",
            "processes","concept_sha256","tool_version","checks","measurements")

def digest(v):
    return type(v) is str and SHA.fullmatch(v) is not None

def basename(v):
    return type(v) is str and NAME.fullmatch(v) is not None and not v.endswith(".")

def numeric(v, low, high):
    # Range check first avoids overflow converting untrusted giant integers.
    return type(v) in (int,float) and low <= v <= high and isfinite(v)

def validate_task(raw, task_name):
    shape(raw,("schema_version","task_id","operation","concept_sha256","parameters","inputs","outputs","limits"))
    require(type(raw["schema_version"]) is int and raw["schema_version"]==4 and raw["operation"]==OP)
    require(basename(raw["task_id"]),"INVALID_TASK_ID")
    require(digest(raw["concept_sha256"]))
    require(raw["parameters"]=={"unit":"um"},"INVALID_UNITS")
    records=raw["inputs"]
    require(type(records) is list and len(records)==len(INPUT_LIMITS))
    for row in records:
        shape(row,("role","path","sha256"))
        require(type(row["role"]) is str and row["role"] in INPUT_LIMITS and
                basename(row["path"]) and row["path"]!=task_name and digest(row["sha256"]))
    require({r["role"] for r in records}==set(INPUT_LIMITS) and
            len({r["path"] for r in records})==len(INPUT_LIMITS))
    require(type(raw["outputs"]) is list and all(type(o) is str for o in raw["outputs"]) and
            sorted(raw["outputs"])==sorted(OUTPUTS),"INVALID_OUTPUT_ROLES")
    shape(raw["limits"],LIMITS)
    for key,(lo,hi) in LIMITS.items():
        v=raw["limits"][key]
        require(type(v) is int and lo<=v<=hi,"INVALID_LIMIT")
    return raw

def successful_process(p):
    return (type(p) is dict and set(p)=={"exit","timed_out","seconds","peak_rss_kib","log","log_at_limit"}
            and type(p["exit"]) is int and p["exit"]==0 and p["timed_out"] is False
            and numeric(p["seconds"],0,91) and type(p["peak_rss_kib"]) is int and
            0<p["peak_rss_kib"]<=6144*1024 and type(p["log"]) is str and len(p["log"])<=32768
            and type(p["log_at_limit"]) is bool)

def approved_lineage(staged, identities, approved_concept, approved_manifest):
    def link(ok):
        require(ok,"JOINERY_LINEAGE_MISMATCH")
    manifested=identities["cad-manifest"][0]
    require(approved_manifest==manifested,"UNAPPROVED_CAD_MANIFEST")
    try:
        d=json_load(staged["cad-manifest"],INPUT_LIMITS["cad-manifest"])
    except JobError:
        raise JobError("invalid_input","JOINERY_LINEAGE_MISMATCH") from None
    shape(d,ENVELOPE,"JOINERY_LINEAGE_MISMATCH")
    link(type(d["schema_version"]) is int and d["schema_version"]==3 and d["operation"]==CAD_OP
         and basename(d["task_id"]) and digest(d["task_sha256"]) and d["status"]=="success"
         and d["code"]=="OK" and d["tool_version"]==CAD_VERSION and d["concept_sha256"]==approved_concept
         and d["checks"]==list(CAD_CHECKS))
    ps=d["processes"]
    link(type(ps) is list and len(ps)==2 and all(successful_process(p) for p in ps))
    rows=d["inputs"]
    link(type(rows) is list and len(rows)==1)
    row=rows[0]
    shape(row,("role","path","sha256","size"),"JOINERY_LINEAGE_MISMATCH")
    link(row["role"]=="concept" and basename(row["path"]) and type(row["size"]) is int and
         (row["sha256"],row["size"])==identities["concept"] and row["sha256"]==approved_concept)
    rows=d["artifacts"]
    link(type(rows) is list and len(rows)==len(CAD_ROLES))
    index={}
    for row in rows:
        shape(row,("role","path","sha256","size","media_type","unit"),"JOINERY_LINEAGE_MISMATCH")
        role=row["role"]
        link(type(role) is str and role in CAD_ROLES and role not in index)
        link((row["path"],row["media_type"],row["unit"])==CAD_ROLES[role] and digest(row["sha256"])
             and type(row["size"]) is int and 0<row["size"]<=SMALL.get(role,64<<20))
        index[role]=row
    link(sum(r["size"] for r in rows)<=64<<20)
    for role in ("joinery-parts","joinery-mesh","joint-fit"):
        link(identities[role]==(index[role]["sha256"],index[role]["size"]))
    return d, dict(zip(TRACE,(approved_concept,manifested,d["task_sha256"],
                              *(index[r]["sha256"] for r in ("joinery-parts","joinery-mesh",
                                                           "joint-fit","native-cad","step")))))

def preflight(staged, identities, approved_concept, approved_manifest):
    d, trace=approved_lineage(staged,identities,approved_concept,approved_manifest)
    try:
        oracle=evaluate(validate_concept(json_load(staged["concept"],INPUT_LIMITS["concept"])))
        canonical=exchange(oracle,approved_concept)
        require(all(bounded(staged[r],INPUT_LIMITS[r])==raw for r,raw in canonical.items()),
                "JOINERY_GEOMETRY_MISMATCH")
    except (JobError, ValueError, ArithmeticError, TypeError, KeyError):
        raise JobError("invalid_input","JOINERY_GEOMETRY_MISMATCH") from None
    try:
        m=d["measurements"]
        shape(m,("tool_version","checks","native","step","native_contacts","step_contacts","complexity"))
        c=m["complexity"]
        require(type(c) is dict and set(c)==set(oracle["counts"]) and
                all(type(c[k]) is int and c[k]==v for k,v in oracle["counts"].items()))
        assess({k:v for k,v in m.items() if k!="complexity"},oracle)
    except (JobError, ValueError, ArithmeticError, TypeError, KeyError):
        raise JobError("invalid_input","JOINERY_LINEAGE_MISMATCH") from None
    return trace, oracle["counts"], plan(json.loads(canonical["joinery-parts"]),
                                        json.loads(canonical["joinery-mesh"]),oracle["joints"],trace)

def grid(bounds):
    order=sorted(bounds)
    n=len(order)
    columns=isqrt(n-1)+1
    rows=(n+columns-1)//columns
    width=[max(b[i+3]-b[i] for b in bounds.values()) for i in range(3)]
    gap=max(1000,10*((max(width)+199)//200))
    pitch=[width[i]+gap for i in range(2)]
    center2=[min(b[i] for b in bounds.values())+max(b[i+3] for b in bounds.values()) for i in range(2)]
    z=min(b[2] for b in bounds.values())
    layout={"kind":"separated-grid-v1","columns":columns,"rows":rows,"gap_um":gap,
            "pitch_um":pitch,"order":order,"claim":"presentation-only"}
    move={}
    for i,pid in enumerate(order):
        b=bounds[pid]
        move[pid]=[(center2[0]+(2*(i%columns)-(columns-1))*pitch[0]-b[0]-b[3])//2,
                   (center2[1]+(2*(i//columns)-(rows-1))*pitch[1]-b[1]-b[4])//2,
                   z-b[2]]
    return layout,move

def plan(metadata,mesh,joints,trace):
    rows=metadata["parts"]
    layout,move=grid({r["part_id"]:r["stock_bounds_um"] for r in rows})
    static=[]
    states={"assembled":[],"exploded":[]}
    keys=("part_id","material_id","grain_axis","axis_permutation","stock_bounds_um","finished_bounds_um",
          "stock_volume_um3","finished_volume_um3","removed_volume_um3","features")
    for r in rows:
        pid=r["part_id"]
        b=r["stock_bounds_um"]
        static.append(dict({k:r[k] for k in keys},stock_dimensions_um=[r[k] for k in DIMS],
                           original_position_um=r["position_um"],
                           joint_ids=sorted(j["joint_id"] for j in joints if pid in (j["host_id"],j["guest_id"])),
                           pivot_um=[(b[i]+b[i+3])//2 for i in range(3)]))
        for state,delta in (("assembled",[0,0,0]),("exploded",move[pid])):
            states[state].append({"part_id":pid,"position_um":[x+y for x,y in zip(r["position_um"],delta)],
                                  "displacement_um":delta,"inverse_displacement_um":[-x for x in delta],
                                  "finished_bounds_um":[x+delta[i%3] for i,x in enumerate(r["finished_bounds_um"])]})
    return {"trace":trace,"layout":layout,"parts":static,"states":states,"mesh":mesh}
