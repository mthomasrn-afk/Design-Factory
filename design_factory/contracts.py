"""Small strict v1 contract. No implicit coercion, network, or external JSON loader."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re
import stat

MAX_JSON = 4 << 20
SHA = re.compile(r"[0-9a-f]{64}")
NAME = re.compile(r"[a-z0-9][a-z0-9_.-]{0,63}")
WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9 -]{0,39}")
CAD = {"native-cad":"table.FCStd","step":"table.step","mesh":"mesh.json","drawing":"drawing.svg",
       "bom":"bom.csv","preview":"preview.svg"}
SCENE = {"native-scene":"scene.blend","render":"render.png","scene-settings":"scene.json"}
REGISTRY = {"freecad.build-table":CAD,"blender.render-table":SCENE}
class JobError(Exception):
    def __init__(self,status,code):
        super().__init__(code)
        self.status,self.code=status,code

def require(ok,code="INVALID_SCHEMA"):
    if not ok:
        raise JobError("invalid_input",code)

def unique(pairs):
    out={}
    for k,v in pairs:
        require(k not in out,"DUPLICATE_FIELD")
        out[k]=v
    return out

def json_load(path,limit=MAX_JSON):
    try:
        b=bounded(path,limit)
        return json.loads(b,object_pairs_hook=unique,parse_constant=lambda _:require(False,"INVALID_NUMBER"))
    except (UnicodeError,json.JSONDecodeError,RecursionError):
        raise JobError("invalid_input","INVALID_JSON") from None

def regular(path):
    path=Path(path)
    if not path.is_absolute() or path!=path.resolve(strict=False):
        raise JobError("invalid_input","PATH_NOT_CANONICAL")
    for parent in path.parents:
        s=parent.lstat()
        if not stat.S_ISDIR(s.st_mode):
            raise JobError("invalid_input","UNSAFE_INPUT")
    s=path.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1:
        raise JobError("invalid_input","UNSAFE_INPUT")
    return s

def bounded(path,limit):
    s=regular(path)
    require(s.st_size<=limit,"ARTIFACT_SIZE")
    with Path(path).open("rb") as f:
        b=f.read(limit+1)
    require(len(b)<=limit and len(b)==s.st_size,"ARTIFACT_SIZE")
    return b

def sha(path,limit=96<<20):
    s=regular(path)
    require(0<s.st_size<=limit,"ARTIFACT_SIZE")
    dig=hashlib.sha256()
    count=0
    with Path(path).open("rb") as f:
        while data:=f.read(1<<17):
            count+=len(data)
            require(count<=limit,"ARTIFACT_SIZE")
            dig.update(data)
    require(count==s.st_size,"ARTIFACT_SIZE")
    return dig.hexdigest(),count

def read_root(path):
    path=Path(path)
    require(path.is_absolute() and path==path.resolve(strict=True) and path.is_dir(),"UNSAFE_ROOT")
    return path

def local_artifact(root,name):
    require(isinstance(name,str) and NAME.fullmatch(name) and not name.endswith("."),
            "UNSAFE_ARTIFACT_NAME")
    return root/name

def shape(obj,keys,code="INVALID_SCHEMA"):
    require(type(obj) is dict and set(obj)==set(keys),code)

def validate_concept(data):
    dims={"top_width":(200,1200),"top_depth":(150,900),"top_thickness":(10,64),
          "leg_width":(15,100),"leg_height":(100,900),"inset":(0,100)}
    shape(data,["schema_version","label","unit","top_material","leg_material",*dims],"INVALID_CONCEPT")
    require(type(data["schema_version"]) is int and data["schema_version"]==1 and data["unit"]=="mm","INVALID_UNITS")
    for k in ("label","top_material","leg_material"):
        require(isinstance(data[k],str) and WORD.fullmatch(data[k]),"INVALID_CONCEPT")
    for k,(lo,hi) in dims.items():
        require(type(data[k]) is int and lo<=data[k]<=hi,"INVALID_DIMENSION")
    require(min(data["top_width"],data["top_depth"])>=2*(data["inset"]+data["leg_width"])+10,
            "OVERLAPPING_LEGS")
    return data

def validate_task(t):
    shape(t,["schema_version","task_id","operation","concept_sha256","parameters","inputs","outputs","limits"])
    require(type(t["schema_version"]) is int and t["schema_version"]==1 and isinstance(t["task_id"],str)
            and NAME.fullmatch(t["task_id"]) and not t["task_id"].endswith("."),"INVALID_TASK_ID")
    if not isinstance(t["operation"],str) or t["operation"] not in REGISTRY:
        raise JobError("unsupported","UNKNOWN_OPERATION")
    wanted={"concept"} if t["operation"]=="freecad.build-table" else {"concept","mesh","cad-manifest"}
    require(type(t["inputs"]) is list and len(t["inputs"])==len(wanted))
    roles=[]
    for row in t["inputs"]:
        shape(row,["role","path","sha256"])
        require(type(row["role"]) is str and row["role"] in wanted and isinstance(row["path"],str)
                and NAME.fullmatch(row["path"]) and not row["path"].endswith(".")
                and isinstance(row["sha256"],str) and SHA.fullmatch(row["sha256"]))
        roles.append(row["role"])
    require(set(roles)==wanted and len({row["path"] for row in t["inputs"]})==len(wanted))
    require(isinstance(t["concept_sha256"],str) and SHA.fullmatch(t["concept_sha256"]))
    require(t["parameters"]=={"unit":"mm"},"INVALID_UNITS")
    require(type(t["outputs"]) is list and all(type(x) is str for x in t["outputs"])
            and sorted(t["outputs"])==sorted(REGISTRY[t["operation"]]),"INVALID_OUTPUT_ROLES")
    shape(t["limits"],["seconds","memory_mib","artifact_mib"])
    for key,lo,hi in (("seconds",1,90),("memory_mib",256,6144),("artifact_mib",1,64)):
        require(type(t["limits"][key]) is int and lo<=t["limits"][key]<=hi,"INVALID_LIMIT")
    return t

def write_json(path,data):
    with Path(path).open("x",encoding="utf-8",newline="\n") as stream:
        json.dump(data,stream,sort_keys=True,indent=2,allow_nan=False)
        stream.write("\n")
