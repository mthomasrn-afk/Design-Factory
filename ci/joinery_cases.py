"""Synthetic fixtures and hand-calculated anchors, independent of implementation."""
from pathlib import Path
import json
FRAME = "right-handed z-up"

def board(pid, dimensions, origin, rotation="xyz", features=(), material="plywood"):
    return dict(part_id=pid, material_id=material, stock_length_um=dimensions[0],
                stock_width_um=dimensions[1], stock_thickness_um=dimensions[2],
                grain_axis=rotation[0], position_um=list(origin),
                axis_permutation=list(rotation), features=list(features))

def cut(fid, kind, face, run, start, width, depth):
    return dict(feature_id=fid, kind=kind, face=face, run_axis=run,
                cross_start_um=start, width_um=width, depth_um=depth, tool_id="bit")

def joint(jid, h, f, g, low=0, high=0, bottom=0):
    return dict(joint_id=jid, host_id=h, feature_id=f, guest_id=g,
                side_clearance_low_um=low, side_clearance_high_um=high, bottom_clearance_um=bottom)

def concept(label, parts, joints, width, depth):
    return dict(schema_version=1, unit="um", coordinate_frame=FRAME, label=label,
                parts=parts, joints=joints, tools=[dict(tool_id="bit",kind="straight_router_bit",
                                                      cut_width_um=width,max_depth_um=depth)])

def cabinet():
    parts, joints = [], []
    for side,x,face in (("left",0,"t_max"),("right",582000,"t_min")):
        cuts = [cut(g,k,face,"l",s,w,6000) for g,k,s,w in (
            ("bottom","rabbet",0,18000),("shelf","dado",279900,16200),("top","rabbet",582000,18000))]
        parts.append(board(side,(300000,600000,18000),(x,0,0),"yzx",cuts))
        for f in cuts:
            g = f["feature_id"]
            joints.append(joint(side+"-"+g,side,g,g,*((100,100,200) if g=="shelf" else (0,0,0))))
    parts += [board("bottom",(576000,300000,18000),(12000,0,0)),
              board("top",(576000,300000,18000),(12000,0,582000)),
              board("shelf",(575600,300000,16000),(12200,0,280000))]
    return concept("Synthetic cabinet",parts,joints,6000,6000)

def alternate():
    f=[cut("low","rabbet","t_min","w",0,3000,2000),
       cut("high","rabbet","t_max","w",26300,4000,2000),
       cut("groove","dado","t_max","w",12000,2000,1800)]
    return concept("Alternate axes",[
        board("host",(30300,20000,18250),(100000,100000,100000),"zxy",f,"maple"),
        board("guest",(5000,2990,10000),(100000,96990,100000),"yzx",material="ash")],
        [joint("flush","host","low","guest",0,10,10)],1000,3000)

def distributed():
    p=[]
    for i in range(15):
        count = 8 if i == 0 else (2 if i < 11 else 1)
        cuts=[cut(f"cut-{j}", "rabbet" if j==0 else "dado",
                  "t_min" if j%2==0 else "t_max","l",j*3000,1000,2000)
              for j in range(count)]
        p.append(board(f"host-{i:02}",(10000,25000,3000),(3900000+i*13000,4000000,4000000),
                       features=cuts))
    p.append(board("guest",(1000,1000,4000),(3900000,4000000,3997990)))
    return concept("Distributed remote limits",p,[joint("near","host-00","cut-0","guest",0,0,10)],1000,2000)

def maximal():
    host=board("host",(4096000,4096000,4096000),(4096000,4096000,4096000),features=[
        cut("wide","rabbet","t_min","l",0,4095000,4095000)])
    guest=board("guest",(1000,4095000,4095990),(4096000,4096000,4095000))
    return concept("Maximal remote dimensions",[host,guest],[joint("near","host","wide","guest",0,0,10)],
                   1000,4096000)

CASES = {"cabinet":cabinet,"alternate":alternate,"distributed":distributed,"maximal":maximal}
ANCHORS = {
    "cabinet": {"side_stock_mm3":3240000,"side_removed_mm3":93960,"side_final_mm3":3146040,
                "shelf_engagement_um":5800,"shelf_raw_overlap_mm3":27840,
                "rabbet_raw_overlap_mm3":32400,"rabbet_bottom_mm2":5400,
                "rabbet_flank_mm2":1800,"extra_width_removed_mm3":360},
    "alternate":{"engagement_um":1990,"raw_overlap_um3":59_501_000_000,
                 "host_web_um":16250},
    "distributed":{"parts":16,"features":32,"max_features_per_part":8,"minimum_residual_um":1000},
    "maximal":{"world_endpoint_um":8192000,"minimum_residual_um":1000},
}
if __name__ == "__main__":
    root=Path(__file__).resolve().parents[1]/"examples"
    for name,make in CASES.items():
        (root/f"joinery-{name}.json").write_text(json.dumps(make(),sort_keys=True,indent=2)+"\n")
