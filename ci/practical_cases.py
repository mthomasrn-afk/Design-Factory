"""Frozen synthetic practical joinery fixtures; dimensions are integer micrometres."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ("n1-drilling", "n2-recesses", "n3-tenon", "n4-lap", "n5-dowels", "n6-mixed")

def board(name, dims, at=(0, 0, 0), features=(), basis=("x", "y", "z")):
    return dict(part_id=name, material_id="birch", stock_length_um=dims[0],
                stock_width_um=dims[1], stock_thickness_um=dims[2], grain_axis=basis[0],
                position_um=list(at), axis_permutation=list(basis), features=list(features))

def design(label, boards, tools, joints=(), pins=()):
    return dict(schema_version=1, unit="um", coordinate_frame="right-handed z-up",
                label=label, parts=list(boards), tools=list(tools),
                joints=list(joints), pins=list(pins))

def drill(diameter, cap=30000):
    return dict(tool_id=f"drill-{diameter}", kind="drill_bit", diameter_um=diameter, max_depth_um=cap)

def rect_tool(name, kind, width=3000, cap=20000):
    return dict(tool_id=name, kind=kind, cut_width_um=width, max_depth_um=cap)

def hole(name, face, u, v, diameter, depth=None):
    return dict(feature_id=name, kind="through_hole" if depth is None else "blind_hole", face=face,
                center_um=[u,v], diameter_um=diameter, tool_id=f"drill-{diameter}",
                **({} if depth is None else {"depth_um":depth}))

def pattern(name, u, v, diameter, depth, rows, columns, v_pitch, u_pitch):
    return dict(feature_id=name, kind="hole_pattern", face="t_max", origin_um=[u,v], diameter_um=diameter,
                termination="blind", depth_um=depth, rows=rows, columns=columns, row_pitch_um=v_pitch,
                column_pitch_um=u_pitch, tool_id=f"drill-{diameter}")

def n1():
    features=[pattern("row",30000,30000,5000,10000,1,4,0,30000),
              hole("through","t_min",200000,100000,8000),
              pattern("grid",30000,100000,5000,8000,2,2,25000,25000)]
    return design("Synthetic drill panel",[
        board("panel",(300000,200000,18000),features=features),
        board("endgrain",(60000,40000,18000),(320000,0,0),
              [hole("end","l_min",20000,9000,4000,8000)])],
        [drill(5000),drill(8000),drill(4000)])

def n2():
    def recess(fid,face,u,kind,depth=None):
        f=dict(feature_id=fid,kind=kind,face=face,center_um=[u,40000],
               pilot_diameter_um=4000,mouth_diameter_um=8000,tool_id="drill-4000",
               termination="through" if depth is None else "blind")
        if kind=="counterbore":
            f.update(recess_depth_um=4000 if depth is None else 3000,recess_tool_id="bore")
        else:
            f.update(included_angle_deg=90,recess_tool_id="sink")
        if depth is not None:
            f["depth_um"]=depth
        return f
    return design("Synthetic stepped recesses",[
        board("panel",(240000,120000,18000),features=[
            recess("bore-through","t_max",40000,"counterbore"),
            recess("sink-through","t_max",100000,"countersink"),
            recess("bore-blind","t_min",160000,"counterbore",10000)]),
        board("companion",(60000,40000,18000),(260000,0,0))],
        [drill(4000),dict(tool_id="bore",kind="counterbore_bit",diameter_um=8000,max_depth_um=8000),
         dict(tool_id="sink",kind="countersink_bit",max_diameter_um=9000,max_depth_um=8000,included_angle_deg=90)])

def n3():
    mortise=dict(feature_id="pocket",kind="mortise",face="t_max",lower_um=[35000,20000],
                 size_um=[30000,20000],depth_um=12000,tool_id="chisel")
    tenon=dict(feature_id="tongue",kind="tenon",face="l_min",lower_um=[5200,5200],
               size_um=[29600,19600],length_um=11800,tool_id="saw")
    joint=dict(joint_id="seat",kind="mortise_tenon",host_id="host",mortise_feature_id="pocket",
               guest_id="guest",tenon_feature_id="tongue",side_clearance_um=[200]*4,tip_clearance_um=200)
    return design("Synthetic mortise and tenon",[
        board("host",(100000,60000,30000),features=[mortise]),
        board("guest",(60000,40000,30000),(30000,15000,18200),[tenon],("z","x","y"))],
        [rect_tool("chisel","mortise_chisel"),rect_tool("saw","shoulder_saw")],[joint])

def n4():
    def lap(face):
        return dict(feature_id="cross",kind="half_lap",face=face,lower_um=[60000,0],
                    size_um=[40000,40000],depth_um=10000,tool_id="bit")
    return design("Synthetic cross grain lap",[
        board("first",(160000,40000,20000),(0,60000,0),[lap("t_max")]),
        board("second",(160000,40000,20000),(100000,0,0),[lap("t_min")],("y","-x","z"))],
        [rect_tool("bit","straight_router_bit")],
        [dict(joint_id="cross",kind="half_lap_fit",first_id="first",first_feature_id="cross",
              second_id="second",second_feature_id="cross",gap_um=0)])

def n5():
    pins=[]; joints=[]; f=[]; s=[]
    for num,y in enumerate((20000,40000),1):
        name=f"dowel-{num}"
        f.append(hole(name,"l_max",y,9000,8200,12000))
        s.append(hole(name,"l_min",y,9000,8200,12000))
        pins.append(dict(pin_id=name,material_id="beech",diameter_um=8000,length_um=23600,axis="x",
                         start_center_um=[88200,y,9000]))
        joints.append(dict(joint_id=name,kind="dowel_fit",first_id="first",first_feature_id=name,
                           second_id="second",second_feature_id=name,pin_id=name,
                           radial_clearance_um=[100,100],tip_clearance_um=[200,200]))
    return design("Synthetic paired wooden dowels",[
        board("first",(100000,60000,18000),features=f),
        board("second",(100000,60000,18000),(100000,0,0),s)],
        [drill(8200)],joints,pins)

def n6():
    raw=json.loads((ROOT/"examples"/"joinery-cabinet.json").read_bytes())
    raw["label"]="Synthetic bounded mixed cabinet"
    raw["pins"]=[]
    host={p["part_id"]:p for p in raw["parts"]}
    for p in raw["parts"]:
        p["position_um"][0]+=3496000
    for j in raw["joints"]:
        feature=next(f for f in host[j["host_id"]]["features"] if f["feature_id"]==j["feature_id"])
        j["kind"]=feature["kind"]+"_fit"
    for i in range(11):
        r,c=((4,4) if i<3 else (2,4) if i==3 else (1,2) if i==4 else (0,0))
        features = [pattern("peg",2000,2000,1000,1000,r,c,3000 if r>1 else 0,3000)] if r else []
        basis=("z","x","y") if i==4 else ("x","y","z")
        raw["parts"].append(board(f"panel-{i:02}",(60000,40000,2000),
                                 (3500000+(i%6)*85000,320000+(i//6)*65000,0),
                                 features,basis))
    raw["tools"].append(drill(1000))
    return raw

def encode(data):
    return (json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()

if __name__=="__main__":
    for name,fixture in zip(CASES,(n1,n2,n3,n4,n5,n6)):
        (ROOT/"examples"/("practical-"+name+".json")).write_text(
            json.dumps(fixture(),indent=2,sort_keys=True,allow_nan=False)+"\n",encoding="utf-8")
