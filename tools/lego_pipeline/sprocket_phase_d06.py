#!/usr/bin/env python3
"""D06 sprocket-to-track angular phase PROXY using LDraw wheel subpart 57519s01.
Compares modeled tooth-feature spoke (local +Y from s/57519s01.dat)
against midpoints of tread hinge chords on each wheel half.
Not a 3D mesh / clearance / solid-contact certification.
"""
import argparse,json,math
from pathlib import Path
from axis_validator import parse,rotate

STEP_DEGREES=36.0
PITCH=30.0
RADIUS=PITCH/(2*math.sin(math.pi/10))
MID_RADIUS=RADIUS*math.cos(math.pi/10)
def angle(p):return math.degrees(math.atan2(p[1],p[0]))%360
def difference(a,b):
    return abs((a-b+180)%360-180)
def phase_error(needle,base):
    return min(difference(needle,base+k*STEP_DEGREES) for k in range(10))
def audit(path):
    models=parse(path)
    result={};all_pass=True
    for name,items in models.items():
        if not (name.startswith('track_') and name.endswith('.ldr')):continue
        links=[(pos,rot) for ref,pos,rot,ln in items if ref=='57518.dat']
        wheels=[(pos,rot) for ref,pos,rot,ln in items if ref=='57519.dat']
        checks=[]
        for wheel_index,(center,wrot) in enumerate(wheels):
            tooth=rotate(wrot,(0,51,0))
            toothangle=angle(tooth)
            candidates=[]
            for i,(p,m) in enumerate(links):
                nxt=links[(i+1)%len(links)][0]
                mid=tuple((p[k]+nxt[k])/2 for k in range(3))
                delta=(mid[0]-center[0],mid[1]-center[1])
                r=math.hypot(*delta)
                # Identifies only half-arc link chords, not adjacent top/bottom straight links.
                if abs(r-MID_RADIUS)<0.15 and abs(mid[2]-center[2])<0.15:
                    theta=angle(delta)
                    candidates.append({"link_index":i,"midpoint_angle_deg":round(theta,5),
                       "radial_ldu":round(r,5),
                       "nearest_tooth_phase_error_deg":round(phase_error(theta,toothangle),5)})
            worst=max((x["nearest_tooth_phase_error_deg"] for x in candidates),default=180.0)
            success=len(candidates)==5 and worst<0.05
            checks.append({"wheel_index":wheel_index,"wheel_center_ldu":center,
                "tooth_anchor_angle_deg":round(toothangle,5),"engagement_chords":len(candidates),
                "max_phase_error_deg":worst,"status":"PASS_PHASE_PROXY" if success else "FAIL",
                "sampled":candidates})
            all_pass &= success
        if len(links)!=34 or len(wheels)!=2:all_pass=False
        result[name]={"wheels":checks,"links":len(links)}
    if len(result)!=2:all_pass=False
    return {"schema":"lego-d06-phase-proxy-v1","status":"PASS" if all_pass else "FAIL",
      "feature_reference":"LDraw s/57519s01.dat, repeated radial tooth subpart at local +Y; 36-degree modeled tooth cadence",
      "assumptions":["D05's 30 LDU hinge feature interval","nominal tooth-tip reference radius 51 LDU",
         "arc chord midpoint near R*cos(18 degrees)"],
      "tracks":result,"construction_ready":False,
      "unverified":["actual 3D tooth-to-tread engagement","clearance at all motion phases",
         "polygon vs rigid track collision","shaft keyed cross-section","body interference"]}
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("model",type=Path);p.add_argument("--report",type=Path)
    a=p.parse_args();d=audit(a.model)
    print(json.dumps(d,indent=2))
    if a.report:a.report.write_text(json.dumps(d,indent=2)+"\n")
    raise SystemExit(0 if d["status"]=="PASS" else 3)
