"""B-01 explicit schema-v2 stock operation; the v1 route is not changed."""
from __future__ import annotations
from dataclasses import dataclass
from itertools import combinations
import re
from .contracts import JobError, NAME, SHA, require, shape

OP = "freecad.build-stock-assembly"
FRAME = "right-handed z-up"
ID = re.compile(r"[a-z][a-z0-9_-]{0,31}")
LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9 ._-]{0,47}")
ROTATIONS = [list(word) for word in ("xyz", "yzx", "zxy")]
DIMS = ("stock_length_mm", "stock_width_mm", "stock_thickness_mm")
PART_FIELDS = ("part_id", "material_id", *DIMS, "grain_axis", "position_mm", "axis_permutation")
REQUIRED = {"schema_version","label","unit","coordinate_frame","parts"}

def validate(data):
    require(type(data) is dict and REQUIRED <= set(data) <= REQUIRED|{"assembly_label"},
            "INVALID_STOCK_CONCEPT")
    require(type(data["schema_version"]) is int and data["schema_version"] == 1,
            "INVALID_STOCK_CONCEPT")
    require(data["unit"] == "mm", "INVALID_UNITS")
    require(data["coordinate_frame"] == FRAME, "INVALID_STOCK_CONCEPT")
    for key in ("label","assembly_label"):
        if key in data:
            require(type(data[key]) is str and LABEL.fullmatch(data[key]),
                    "INVALID_STOCK_CONCEPT")
    parts=data["parts"]
    require(type(parts) is list and 3 <= len(parts) <= 16,"INVALID_STOCK_CONCEPT")
    seen=set()
    boxes=[]
    for row in parts:
        shape(row,PART_FIELDS,"INVALID_STOCK_CONCEPT")
        for key in ("part_id","material_id"):
            require(type(row[key]) is str and ID.fullmatch(row[key]),"INVALID_STOCK_ID")
        require(row["part_id"] not in seen,"DUPLICATE_PART_ID")
        seen.add(row["part_id"])
        require(all(type(row[key]) is int and 1 <= row[key] <= 4096 for key in DIMS),"INVALID_DIMENSION")
        pos=row["position_mm"]
        require(type(pos) is list and len(pos)==3 and all(type(v) is int and 0 <= v <= 4096 for v in pos),
                "INVALID_POSITION")
        rotation=row["axis_permutation"]
        require(type(rotation) is list and rotation in ROTATIONS,"INVALID_ORIENTATION")
        require(row["grain_axis"] == rotation[0],"INVALID_GRAIN")
        ends=[pos[i]+row[DIMS[rotation.index(axis)]] for i,axis in enumerate("xyz")]
        boxes.append((pos,ends))
    for (a,b),(c,d) in combinations(boxes,2):
        require(not all(max(lo,other_lo)<min(hi,other_hi)
                        for lo,hi,other_lo,other_hi in zip(a,b,c,d)), "OVERLAPPING_PARTS")
    return data

@dataclass(frozen=True)
class Operation:
    concept_validator: object
    output_roles: tuple[tuple[str,str], ...]
    producer: str
    verifier: str
    native_version: str
    # Time seconds, memory MiB, total artifact MiB; unchanged worker bounds.
    limits: tuple[tuple[str,int,int], ...]
    @property
    def assets(self):
        return dict(self.output_roles)

DESCRIPTOR=Operation(validate, (
    ("native-cad","assembly.FCStd"),("step","assembly.step"),("parts-mesh","parts-mesh.json"),
    ("parts","parts.json"),("bom","bom.csv"),("cutlist","cutlist.csv"),
    ("drawing","drawing.svg"),("preview","preview.svg")),
    "stock_build.py","stock_verify.py","26.3.0",
    (("seconds",1,90),("memory_mib",256,6144),("artifact_mib",1,64)))

def validate_task_v2(t):
    shape(t,("schema_version","task_id","operation","concept_sha256","parameters","inputs","outputs","limits"))
    require(type(t["schema_version"]) is int and t["schema_version"]==2)
    require(type(t["task_id"]) is str and NAME.fullmatch(t["task_id"]) and not t["task_id"].endswith("."),
            "INVALID_TASK_ID")
    if t["operation"]!=OP:
        raise JobError("unsupported","UNKNOWN_OPERATION")
    inputs=t["inputs"]
    require(type(inputs) is list and len(inputs)==1)
    row=inputs[0]
    shape(row,("role","sha256","path"))
    require(row["role"]=="concept" and type(row["path"]) is str and NAME.fullmatch(row["path"]) and not row["path"].endswith("."))
    require(type(row["sha256"]) is str and SHA.fullmatch(row["sha256"]))
    require(type(t["concept_sha256"]) is str and SHA.fullmatch(t["concept_sha256"]))
    require(t["parameters"]=={"unit":"mm"},"INVALID_UNITS")
    wanted=[role for role,_ in DESCRIPTOR.output_roles]
    require(type(t["outputs"]) is list and all(type(v) is str for v in t["outputs"])
            and sorted(t["outputs"])==sorted(wanted),"INVALID_OUTPUT_ROLES")
    shape(t["limits"],[key for key,_,_ in DESCRIPTOR.limits])
    for key,lo,hi in DESCRIPTOR.limits:
        require(type(t["limits"][key]) is int and lo<=t["limits"][key]<=hi,"INVALID_LIMIT")
    return t
