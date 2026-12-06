"""Closed practical woodworking concept, independent from legacy route schemas."""
from .contracts import require, shape
from .joinery_contract import DIMS, FEATURE, JOINT, PART, WEB, MAX, integer, rows, token
from .stock_contract import FRAME, LABEL, ROTATIONS

CON = "INVALID_PRACTICAL_CONCEPT"
FEAT = "INVALID_PRACTICAL_FEATURE"
TOOL = "INVALID_PRACTICAL_TOOL"
JOINT_ERR = "INVALID_PRACTICAL_JOINT"
CAP = "PRACTICAL_COMPLEXITY_LIMIT"
OVERLAP = "PRACTICAL_FEATURE_OVERLAP"
FIT = "PRACTICAL_FIT_MISMATCH"
COLLISION = "FINISHED_COLLISION"
FACES = tuple(f"{axis}_{end}" for axis in "lwt" for end in ("min","max"))
PINS = ("pin_id","material_id","diameter_um","length_um","axis","start_center_um")
ROOT = ("schema_version","unit","coordinate_frame","label","parts","tools","joints","pins")
ORIENTATIONS = (*ROTATIONS, ["y","-x","z"])
DIMENSIONS = {
    "straight_router_bit":("cut_width_um","max_depth_um"),
    "dado_stack":("cut_width_um","max_depth_um"),
    "mortise_chisel":("cut_width_um","max_depth_um"),
    "shoulder_saw":("cut_width_um","max_depth_um"),
    "drill_bit":("diameter_um","max_depth_um"),
    "counterbore_bit":("diameter_um","max_depth_um"),
    "countersink_bit":("max_diameter_um","max_depth_um","included_angle_deg"),
}
FEATURE_FIELDS = {
    **{k:FEATURE[2:] for k in ("dado","rabbet")},
    "blind_hole":("face","center_um","diameter_um","depth_um","tool_id"),
    "through_hole":("face","center_um","diameter_um","tool_id"),
    "hole_pattern":("face","origin_um","diameter_um","termination","rows","columns","row_pitch_um","column_pitch_um","tool_id"),
    "counterbore":("face","center_um","pilot_diameter_um","mouth_diameter_um","recess_depth_um","termination","tool_id","recess_tool_id"),
    "countersink":("face","center_um","pilot_diameter_um","mouth_diameter_um","included_angle_deg","termination","tool_id","recess_tool_id"),
    "mortise":("face","lower_um","size_um","depth_um","tool_id"),
    "half_lap":("face","lower_um","size_um","depth_um","tool_id"),
    "tenon":("face","lower_um","size_um","length_um","tool_id"),
}
JOINT_FIELDS = {
    "dado_fit":JOINT[1:],
    "rabbet_fit":JOINT[1:],
    "mortise_tenon":("host_id","mortise_feature_id","guest_id","tenon_feature_id","side_clearance_um","tip_clearance_um"),
    "half_lap_fit":("first_id","first_feature_id","second_id","second_feature_id","gap_um"),
    "dowel_fit":("first_id","first_feature_id","second_id","second_feature_id","pin_id","radial_clearance_um","tip_clearance_um"),
}

def vector(v,n,lo=0,hi=MAX,d=10):
    return type(v) is list and len(v)==n and all(integer(x,lo,hi,d) for x in v)

def face(f):
    return "lwt".index(f[0]),1 if f.endswith("min") else -1

def bind_feature(f, tools, dims):
    require(type(f) is dict and type(f.get("kind")) is str and f["kind"] in FEATURE_FIELDS,FEAT)
    k=f["kind"]
    term=f.get("termination")
    extra=("depth_um",) if k in ("hole_pattern","counterbore","countersink") and term=="blind" else ()
    shape(f,("feature_id","kind",*FEATURE_FIELDS[k],*extra),FEAT)
    require(token(f["feature_id"]) and f["face"] in FACES,FEAT)
    if k=="hole_pattern":
        require(len(f["feature_id"])<=24 and integer(f["rows"],1,8,1) and integer(f["columns"],1,8,1),FEAT)
        n=f["rows"]*f["columns"]
        require(2<=n,FEAT)
        require(n<=16,CAP)
        require(all(integer(f[p+"_pitch_um"],WEB if f[q]>1 else 0,MAX if f[q]>1 else 0)
                    for q,p in (("rows","row"),("columns","column"))),FEAT)
    if k in ("hole_pattern","counterbore","countersink"):
        require(term in ("blind","through"),FEAT)
    for key in ("center_um","origin_um","lower_um","size_um"):
        if key in f:
            require(vector(f[key],2,WEB if key=="size_um" else 0),FEAT)
    for key in ("diameter_um","pilot_diameter_um","mouth_diameter_um","depth_um","length_um","recess_depth_um","width_um","cross_start_um"):
        if key in f:
            require(integer(f[key],0 if key=="cross_start_um" else WEB,MAX,20 if "diameter" in key else 10),FEAT)
    if k in ("dado","rabbet"):
        require(f["face"] in ("t_min","t_max") and f["run_axis"] in ("l","w"),FEAT)
    if k=="half_lap":
        require(f["face"] in ("t_min","t_max"),FEAT)
    if k=="tenon":
        require(f["face"] in ("l_min","l_max"),FEAT)
    if k=="countersink":
        require(type(f["included_angle_deg"]) is int and f["included_angle_deg"]==90,FEAT)
    tid=f["tool_id"]
    require(token(tid) and tid in tools,TOOL)
    t=tools[tid]
    normal=face(f["face"])[0]
    depth=f.get("depth_um",dims[normal])
    tool_ids={tid}
    if k in ("counterbore","countersink","blind_hole","through_hole","hole_pattern"):
        require(t["kind"]=="drill_bit" and t["diameter_um"]==(f.get("pilot_diameter_um") or f.get("diameter_um"))
                and t["max_depth_um"]>=depth,TOOL)
        if k in ("counterbore","countersink"):
            mouth=f["mouth_diameter_um"]
            pilot=f["pilot_diameter_um"]
            recess=f.get("recess_depth_um",(mouth-pilot)//2)
            require(mouth>pilot and 500<=recess<depth,FEAT)
            rid=f["recess_tool_id"]
            require(token(rid) and rid in tools,TOOL)
            rt=tools[rid]
            require(rt["kind"]==k+"_bit" and rt["max_depth_um"]>=recess,TOOL)
            require(rt["diameter_um"]==mouth if k=="counterbore" else rt["max_diameter_um"]>=mouth,TOOL)
            tool_ids.add(rid)
    else:
        kinds={"dado":("straight_router_bit","dado_stack"),"rabbet":("straight_router_bit","dado_stack"),
               "mortise":("mortise_chisel","straight_router_bit"),"half_lap":("shoulder_saw","straight_router_bit","dado_stack"),
               "tenon":("shoulder_saw",)}
        if k=="tenon":
            w=f["size_um"]
            low=f["lower_um"]
            accessible=min(*low,*(dims[i+1]-low[i]-w[i] for i in range(2)))
        else:
            accessible=f["width_um"] if k in ("dado","rabbet") else min(f["size_um"])
        require(t["kind"] in kinds[k] and t["cut_width_um"]<=accessible and
                t["max_depth_um"]>=f.get("length_um",depth),TOOL)
    return tool_ids

def validate(data):
    shape(data,ROOT,CON)
    require(type(data["schema_version"]) is int and data["schema_version"]==1 and
            data["coordinate_frame"]==FRAME and token(data["label"],LABEL),CON)
    require(data["unit"]=="um","INVALID_UNITS")
    tools={}
    for row in rows(data["tools"],1,12,TOOL):
        require(type(row) is dict and type(row.get("kind")) is str and row["kind"] in DIMENSIONS,TOOL)
        k=row["kind"]
        shape(row,("tool_id","kind",*DIMENSIONS[k]),TOOL)
        require(token(row["tool_id"]) and row["tool_id"] not in tools,TOOL)
        for name in DIMENSIONS[k]:
            v=row[name]
            require(type(v) is int and v==90 if name=="included_angle_deg" else
                    integer(v,WEB,MAX,20 if "diameter" in name else 10),TOOL)
        tools[row["tool_id"]]=row
    parts={}
    used=set()
    total=0
    for p in rows(data["parts"],2,16,CON):
        shape(p,PART,CON)
        pid=p["part_id"]
        require(token(pid) and pid not in parts and token(p["material_id"]),CON)
        dims=[p[k] for k in DIMS]
        require(all(integer(x,WEB) for x in dims) and vector(p["position_um"],3),CON)
        axes=p["axis_permutation"]
        require(type(axes) is list and axes in ORIENTATIONS and p["grain_axis"]==axes[0],CON)
        expanded=set()
        ids=set()
        cost=0
        for f in rows(p["features"],0,8,FEAT):
            used.update(bind_feature(f,tools,dims))
            fid=f["feature_id"]
            require(fid not in ids,FEAT)
            ids.add(fid)
            if f["kind"]=="hole_pattern":
                n=f["rows"]*f["columns"]
                cost+=n
                for i in range(f["rows"]):
                    for j in range(f["columns"]):
                        member=f"{fid}-r{i+1:02}-c{j+1:02}"
                        require(member not in expanded,FEAT)
                        expanded.add(member)
            elif f["kind"] in ("counterbore","countersink","tenon"):
                cost+=4 if f["kind"]=="tenon" else 2
                for i in range(4 if f["kind"]=="tenon" else 2):
                    member=f"{fid}-p{i+1:02}"
                    require(member not in expanded,FEAT)
                    expanded.add(member)
            else:
                cost+=1
        require(cost<=16,CAP)
        require(not (ids&expanded),FEAT)
        total+=cost
        require(total<=64,CAP)
        parts[pid]=p
    require(total>0,FEAT)
    require(used==set(tools),TOOL)
    pins={}
    for p in rows(data["pins"],0,8,CON):
        shape(p,PINS,CON)
        pid=p["pin_id"]
        require(token(pid) and pid not in parts and pid not in pins and token(p["material_id"])
                and integer(p["diameter_um"],WEB,MAX,20) and integer(p["length_um"],WEB)
                and p["axis"] in ("x","y","z") and vector(p["start_center_um"],3,0,2*MAX),CON)
        pins[pid]=p
    require(len(parts)+len(pins)<=16,CAP)
    joins=set()
    bindings=set()
    for j in rows(data["joints"],0,32,JOINT_ERR):
        require(type(j) is dict and type(j.get("kind")) is str and j["kind"] in JOINT_FIELDS,JOINT_ERR)
        shape(j,("joint_id","kind",*JOINT_FIELDS[j["kind"]]),JOINT_ERR)
        require(token(j["joint_id"]) and j["joint_id"] not in joins,JOINT_ERR)
        joins.add(j["joint_id"])
        for name in JOINT_FIELDS[j["kind"]]:
            v=j[name]
            if name.endswith("_id"):
                require(token(v),JOINT_ERR)
                if name in ("host_id","guest_id","first_id","second_id"):
                    require(v in parts,JOINT_ERR)
                if name=="pin_id":
                    require(v in pins and v not in bindings,JOINT_ERR)
                    bindings.add(v)
            elif name=="side_clearance_um":
                require(vector(v,4,0,2000),JOINT_ERR)
            elif name=="radial_clearance_um" or name=="tip_clearance_um" and j["kind"]=="dowel_fit":
                require(vector(v,2,0,2000),JOINT_ERR)
            else:
                require(integer(v,0,2000),JOINT_ERR)
    require(set(pins)==bindings,JOINT_ERR)
    return data
