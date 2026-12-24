#!/usr/bin/env python3
"""Bearing-hole/axle alignment only, with nested LDraw transforms.
Official LDraw 3700.dat peghole center local (0,10,0), bore axis local Z.
Official LDraw 3707.dat nominal shaft local X, length 160 LDU.
Does not check physical interference, retention, brick studs or tread meshing.
"""
import argparse, json, math
from pathlib import Path
from axis_validator import parse, expand, rotate, add, vec, dot, norm
def analyze(path):
    parts=expand(parse(path))
    shafts=[p for p in parts if p[0]=='3707.dat']
    bearings=[p for p in parts if p[0]=='3700.dat']
    checks=[]
    for n,(ref,p,m,sub,ln) in enumerate(shafts):
        direction=rotate(m,(1,0,0))
        center=p
        per=[]
        for index,(bref,bp,bm,bsub,bln) in enumerate(bearings):
            hole_center=add(bp,rotate(bm,(0,10,0)))
            hole_direction=rotate(bm,(0,0,1))
            delta=vec(hole_center,center)
            signed_along=dot(delta,direction)/norm(direction)
            along=abs(signed_along)
            off=norm(vec(delta, tuple(dot(delta,direction)/dot(direction,direction)*v for v in direction)))
            cos=abs(dot(direction,hole_direction))/(norm(direction)*norm(hole_direction))
            if along<=80.01:
                per.append({"bearing_index":index,"axis_cosine":round(cos,6),
                   "radial_offset_ldu":round(off,6),"axial_distance_ldu":round(along,6),"signed_axial_ldu":round(signed_along,6),
                   "aligned":bool(cos>=0.999 and off<=0.5)})
        hits=[item for item in per if item["aligned"]]
        # Distinct bearings at separated axial locations are required for each shaft.
        passed=len(hits)>=2 and abs(hits[0]["signed_axial_ldu"]-hits[1]["signed_axial_ldu"])>=1
        checks.append({"shaft_index":n,"shaft_position_ldu":p,"source_model":sub,
            "candidate_bearings":per,"aligned_bearing_count":len(hits),"status":"PASS" if passed else "FAIL"})
    status="PASS" if len(shafts)==4 and len(bearings)==8 and len(checks)==4 and all(c["status"]=="PASS" for c in checks) else "FAIL"
    return {"validator":"lego-3700-bearing-axis-v1","status":status,"axles":len(shafts),
        "bearing_bricks":len(bearings),"checks":checks,
        "full_design_acceptance":"UNVERIFIED",
        "unverified":["shaft to hole physical clearance","bearing attachment to chassis",
        "coincident body/other parts collision","stud graph","shaft retention",
        "track articulation","sprocket teeth engagement","blade motion"]}
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("model",type=Path);a.add_argument("--report",type=Path);ns=a.parse_args()
    result=analyze(ns.model);print(json.dumps(result,indent=2))
    if ns.report:ns.report.write_text(json.dumps(result,indent=2)+"\n")
    raise SystemExit(0 if result["status"]=="PASS" else 3)
