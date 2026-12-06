"""B-03 v3 envelope and strict finite domain parser; no geometry derivation."""
from .contracts import JobError, NAME, SHA, require, shape
from .stock_contract import FRAME, ID, LABEL, ROTATIONS
OP = "freecad.build-joinery-assembly"
VERSION = "26.3.0"
GRID = 10
WEB = 1000
MAX = 4096000
DIMS = ("stock_length_um", "stock_width_um", "stock_thickness_um")
PART = ("part_id", "material_id", *DIMS, "grain_axis", "position_um", "axis_permutation", "features")
FEATURE = ("feature_id", "kind", "face", "run_axis", "cross_start_um", "width_um", "depth_um", "tool_id")
TOOL = ("tool_id", "kind", "cut_width_um", "max_depth_um")
JOINT = ("joint_id", "host_id", "feature_id", "guest_id",
         "side_clearance_low_um", "side_clearance_high_um", "bottom_clearance_um")
ROLES = {
    "native-cad": ("assembly.FCStd", "application/x-freecad", "mm"),
    "step": ("assembly.step", "model/step", "mm"),
    "joinery-parts": ("joinery-parts.json", "application/json", "um"),
    "joinery-mesh": ("joinery-mesh.json", "application/json", "um"),
    "joint-fit": ("joint-fit.json", "application/json", "um"),
    "bom": ("bom.csv", "text/csv", "mm"),
    "cutlist": ("cutlist.csv", "text/csv", "mm"),
    "machining": ("machining.csv", "text/csv", "mm"),
    "drawing": ("drawing.svg", "image/svg+xml", "mm"),
}
CAPS = {"cells_part":4096,"cells":16384,"cuboids_part":256,"cuboids":1024,
        "triangles":65536,"vertices":32768}
LIMITS = {"seconds":(1,90),"memory_mib":(256,6144),"artifact_mib":(1,64)}
SMALL = {"joinery-parts":1<<20,"joinery-mesh":4<<20,"joint-fit":1<<20,
         "bom":1<<20,"cutlist":1<<20,"machining":1<<20,"drawing":1<<20}
CHECKS = tuple("joinery-"+x for x in (
    "concept-geometry","exchange-geometry","fit-verified","native-reopened",
    "native-feature-history","native-intermediate-solids","native-solid-equivalence",
    "step-reopened","step-solid-equivalence","native-and-step-contact",
    "inputs-and-artifacts-immutable"))
BOM = ("material_id", "stock_length_mm", "stock_width_mm", "stock_thickness_mm","quantity")
CUTLIST = ("part_id", *BOM[:-1], "grain_axis","axis_permutation")
MACHINING = ("part_id","feature_id","kind","face","run_axis","cross_start_mm","width_mm",
             "depth_mm","tool_id","tool_kind","tool_cut_width_mm","tool_max_depth_mm")
SVG_TITLE = "Nominal machining details — not fabrication release"

def token(value, pattern=ID):
    return type(value) is str and pattern.fullmatch(value) is not None

def integer(value, lo=0, hi=MAX, increment=GRID):
    return type(value) is int and lo <= value <= hi and value % increment == 0

def rows(value, lo, hi, code):
    require(type(value) is list and lo <= len(value) <= hi, code)
    return value

def validate_task(t):
    shape(t,("schema_version","task_id","operation","concept_sha256","parameters","inputs","outputs","limits"))
    if t["operation"]!=OP:
        raise JobError("unsupported","UNKNOWN_OPERATION")
    require(type(t["schema_version"]) is int and t["schema_version"]==3)
    require(token(t["task_id"],NAME) and not t["task_id"].endswith("."),"INVALID_TASK_ID")
    require(t["parameters"]=={"unit":"um"},"INVALID_UNITS")
    require(token(t["concept_sha256"],SHA))
    row=rows(t["inputs"],1,1,"INVALID_SCHEMA")[0]
    shape(row,("role","path","sha256"))
    require(row["role"]=="concept" and token(row["sha256"],SHA))
    require(token(row["path"],NAME) and not row["path"].endswith("."),"UNSAFE_ARTIFACT_NAME")
    out=rows(t["outputs"],len(ROLES),len(ROLES),"INVALID_OUTPUT_ROLES")
    require(all(type(r) is str for r in out) and set(out)==set(ROLES),"INVALID_OUTPUT_ROLES")
    shape(t["limits"],LIMITS)
    for key,(lo,hi) in LIMITS.items():
        require(integer(t["limits"][key],lo,hi,1),"INVALID_LIMIT")
    return t

def validate(data):
    con, feat, tool, joint = ("INVALID_JOINERY_CONCEPT","INVALID_JOINERY_FEATURE",
                              "INVALID_JOINERY_TOOL","INVALID_JOINT")
    shape(data,("schema_version","unit","coordinate_frame","label","parts","tools","joints"),con)
    require(type(data["schema_version"]) is int and data["schema_version"]==1
            and data["coordinate_frame"]==FRAME and token(data["label"],LABEL),con)
    require(data["unit"]=="um","INVALID_UNITS")
    tools={}
    for t in rows(data["tools"],1,8,tool):
        shape(t,TOOL,tool)
        key=t["tool_id"]
        require(token(key) and key not in tools and t["kind"] in ("straight_router_bit","dado_stack")
                and all(integer(t[k],WEB) for k in TOOL[-2:]),tool)
        tools[key]=t
    parts, used, total = {}, set(), 0
    for p in rows(data["parts"],2,16,con):
        shape(p,PART,con)
        key=p["part_id"]
        require(token(key) and key not in parts and token(p["material_id"]),con)
        require(all(integer(p[k],WEB) for k in DIMS),con)
        require(type(p["position_um"]) is list and len(p["position_um"])==3
                and all(integer(x) for x in p["position_um"]),con)
        rotation=p["axis_permutation"]
        require(type(rotation) is list and rotation in ROTATIONS and p["grain_axis"]==rotation[0],con)
        fs={}
        for f in rows(p["features"],0,8,feat):
            shape(f,FEATURE,feat)
            fid=f["feature_id"]
            require(token(fid) and fid not in fs and f["kind"] in ("dado","rabbet")
                    and f["face"] in ("t_min","t_max") and f["run_axis"] in ("l","w")
                    and integer(f["cross_start_um"]) and integer(f["width_um"],WEB)
                    and integer(f["depth_um"],WEB),feat)
            tid=f["tool_id"]
            require(token(tid) and tid in tools and tools[tid]["cut_width_um"]<=f["width_um"]
                    and tools[tid]["max_depth_um"]>=f["depth_um"],tool)
            used.add(tid)
            fs[fid]=f
        total+=len(fs)
        parts[key]=fs
    require(1<=total<=32,feat)
    require(used==set(tools),tool)
    seen, pairs, features = set(),set(),set()
    for j in rows(data["joints"],1,32,joint):
        shape(j,JOINT,joint)
        jid,h,f,g = (j[k] for k in JOINT[:4])
        require(all(token(x) for x in (jid,h,f,g)) and jid not in seen
                and h in parts and g in parts and h!=g and f in parts[h]
                and all(integer(j[k],0,2000) for k in JOINT[4:]),joint)
        pair=tuple(sorted((h,g)))
        require(pair not in pairs and (h,f) not in features,joint)
        seen.add(jid); pairs.add(pair); features.add((h,f))
    return data
