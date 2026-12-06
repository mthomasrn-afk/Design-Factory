"""B-02 fixed Blender operation contract and pre-native lineage validation."""
from __future__ import annotations
from dataclasses import dataclass
from math import isfinite
from .contracts import JobError, NAME, SHA, json_load, require, sha, shape
from .stock_contract import DESCRIPTOR as CAD, OP as STOCK_CAD, FRAME, validate
from .stock_oracle import expected, wire, same_metadata, check_mesh

OP = "blender.render-stock-assembly"
INPUT_LIMITS = {"concept":65536,"cad-manifest":262144,"parts-mesh":1<<20,"parts":65536}
OUTPUTS = (("assembled-scene","assembled.blend"),("assembled-render","assembled.png"),
           ("exploded-scene","exploded.blend"),("exploded-render","exploded.png"),
           ("scene-settings","scene.json"))
CACHED_CHECKS=frozenset(("stock-metadata","stock-mesh-closed-volume","stock-native-reopened",
                         "stock-step-reopened","stock-step-one-to-one-geometric-match"))
CAD_MEDIA={"native-cad":"application/x-freecad","step":"model/step","parts-mesh":"application/json",
           "parts":"application/json","bom":"text/csv","cutlist":"text/csv",
           "drawing":"image/svg+xml","preview":"image/svg+xml"}

@dataclass(frozen=True)
class SceneOperation:
    concept_validator: object = validate
    output_roles: tuple = OUTPUTS
    producer: str = "blender_stock_build.py"
    verifier: str = "blender_stock_verify.py"
    native_version: str = "4.5.17 LTS"
    limits: tuple = CAD.limits
    @property
    def assets(self):
        return dict(self.output_roles)

# A callable supplied as a dataclass default belongs to the instance after init.
DESCRIPTOR=SceneOperation()

def digest(x):
    return type(x) is str and SHA.fullmatch(x) is not None

def basename(x):
    return type(x) is str and NAME.fullmatch(x) is not None and not x.endswith(".")

def validate_task(t):
    shape(t,("schema_version","task_id","operation","concept_sha256","parameters","inputs","outputs","limits"))
    require(type(t["schema_version"]) is int and t["schema_version"]==2)
    require(basename(t["task_id"]),"INVALID_TASK_ID")
    require(t["operation"]==OP)
    require(digest(t["concept_sha256"]))
    require(t["parameters"]=={"unit":"mm"},"INVALID_UNITS")
    rows=t["inputs"]
    require(type(rows) is list and len(rows)==len(INPUT_LIMITS))
    for row in rows:
        shape(row,("role","path","sha256"))
        require(type(row["role"]) is str and row["role"] in INPUT_LIMITS and basename(row["path"]) and digest(row["sha256"]))
    require({row["role"] for row in rows}==set(INPUT_LIMITS) and len({row["path"] for row in rows})==len(INPUT_LIMITS))
    want=sorted(DESCRIPTOR.assets)
    require(type(t["outputs"]) is list and all(type(v) is str for v in t["outputs"]) and
            sorted(t["outputs"])==want,"INVALID_OUTPUT_ROLES")
    shape(t["limits"],[k for k,_,_ in DESCRIPTOR.limits])
    for k,lo,hi in DESCRIPTOR.limits:
        require(type(t["limits"][k]) is int and lo<=t["limits"][k]<=hi,"INVALID_LIMIT")
    return t

def lineage(staged,spec,approved_concept,approved_manifest):
    approved=sha(staged["cad-manifest"],INPUT_LIMITS["cad-manifest"])[0]
    require(approved_manifest==approved,"UNAPPROVED_CAD_MANIFEST")
    d=json_load(staged["cad-manifest"],INPUT_LIMITS["cad-manifest"])
    def link(ok):
        require(ok,"STOCK_LINEAGE_MISMATCH")
    link(type(d) is dict and set(d)=={"schema_version","task_id","operation","status","code","inputs",
         "artifacts","processes","concept_sha256","tool_version","checks","measurements"})
    link(type(d["schema_version"]) is int and d["schema_version"]==2 and basename(d["task_id"])
         and d["operation"]==STOCK_CAD and d["status"]=="success" and d["code"]=="OK"
         and d["concept_sha256"]==approved_concept and d["tool_version"]==CAD.native_version)
    checks=d["checks"]
    link(type(checks) is list and 1<=len(checks)<=48 and all(type(s) is str and len(s)<=90 for s in checks)
         and len(set(checks))==len(checks) and CACHED_CHECKS.issubset(checks))
    link(type(d["measurements"]) is dict and d["measurements"].get("tool_version")==CAD.native_version)
    link(type(d["processes"]) is list and len(d["processes"])==2 and
         all(type(p) is dict and type(p.get("exit")) is int and p["exit"]==0 and p.get("timed_out") is False for p in d["processes"]))
    inp=d["inputs"]
    link(type(inp) is list and len(inp)==1 and type(inp[0]) is dict and set(inp[0])=={"role","path","sha256","size"})
    conhash,consz=sha(staged["concept"],INPUT_LIMITS["concept"])
    link(inp[0]["role"]=="concept" and basename(inp[0]["path"]) and inp[0]["sha256"]==conhash==approved_concept
         and type(inp[0]["size"]) is int and inp[0]["size"]==consz)
    assets=CAD.assets
    rows=d["artifacts"]
    link(type(rows) is list and len(rows)==len(assets))
    index={}
    for row in rows:
        link(type(row) is dict and set(row)=={"role","path","sha256","size","unit","media_type"})
        role=row["role"]
        link(type(role) is str and role in assets and role not in index
             and row["path"]==assets[role] and row["media_type"]==CAD_MEDIA[role]
             and row["unit"]==(None if role=="preview" else "mm") and digest(row["sha256"])
             and type(row["size"]) is int and 0<row["size"]<=64<<20)
        index[role]=row
    link(sum(r["size"] for r in rows)<=64<<20)
    for role in ("parts-mesh","parts"):
        link(sha(staged[role],INPUT_LIMITS[role])==(index[role]["sha256"],index[role]["size"]))
    want=expected(spec)
    try:
        parts=wire(json_load(staged["parts"],INPUT_LIMITS["parts"]),want)
        mesh=wire(json_load(staged["parts-mesh"],INPUT_LIMITS["parts-mesh"]),want)
        for p,m,known in zip(parts,mesh,want):
            same_metadata(p,known)
            check_mesh(m,known)
    except (ValueError,JobError,TypeError,KeyError,ArithmeticError):
        raise JobError("invalid_input","STOCK_GEOMETRY_MISMATCH") from None
    return {"concept_sha256":conhash,"cad_manifest_sha256":approved,
            "parts_mesh_sha256":index["parts-mesh"]["sha256"],"parts_sha256":index["parts"]["sha256"],
            "native_cad_sha256":index["native-cad"]["sha256"],"step_sha256":index["step"]["sha256"]}
