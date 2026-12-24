#!/usr/bin/env python3
"""D07: pin/check *actual* official LDraw sprocket/tread source geometry.
A prerequisite to 3D interference checks; does NOT claim contact/clearance.
"""
import argparse, hashlib, json, math
from pathlib import Path

SOURCES=("57518.dat","s/57518s01.dat","s/57518s02.dat","57519.dat","s/57519s01.dat")
def det(m):
    return (m[0]*(m[4]*m[8]-m[5]*m[7])
           -m[1]*(m[3]*m[8]-m[5]*m[6])
           +m[2]*(m[3]*m[7]-m[4]*m[6]))
def circular_error(a,b): return abs((a-b+180)%360-180)
def evaluate(root):
    files={}
    for rel in SOURCES:
        p=root/rel
        if not p.is_file():raise ValueError("official source missing: "+rel)
        data=p.read_bytes()
        content=data.decode("utf-8-sig")
        if "Licensed under CC BY 4.0" not in content or "!LDRAW_ORG" not in content:
            raise ValueError("expected official LDraw metadata absent: "+rel)
        files[rel]={"sha256":hashlib.sha256(data).hexdigest(),
            "bytes":len(data),"description":content.splitlines()[0]}
    lines=(root/"57519.dat").read_text().splitlines()
    features=[]
    for s in lines:
        f=s.split()
        if len(f)==15 and f[0]=="1" and f[-1].replace("\\","/").lower()=="s/57519s01.dat":
            m=list(map(float,f[5:14]))
            handedness=1 if det(m)>0 else -1
            theta=math.degrees(math.atan2(m[4],m[1]))%360 # transformed local +Y
            features.append({"handedness":handedness,"angle_deg":theta})
    if len(features)!=20:raise ValueError(f"wheel needs 20 source tooth pieces, found {len(features)}")
    rows={}
    for sign in (1,-1):
        angles=sorted(x["angle_deg"] for x in features if x["handedness"]==sign)
        if len(angles)!=10:raise ValueError(f"expected ten tooth pieces per mirrored row, got {len(angles)}")
        steps=[(angles[(i+1)%10]-angles[i])%360 for i in range(10)]
        if any(abs(x-36)>0.1 for x in steps):raise ValueError("non-uniform wheel 36deg row spacing")
        rows[str(sign)]={"count":10,"angles_deg":[round(x,3) for x in angles]}
    a=rows["1"]["angles_deg"];b=rows["-1"]["angles_deg"]
    phase=[min(circular_error(x,y) for y in b) for x in a]
    if any(x>0.2 for x in phase):raise ValueError("mirrored half-sectors must share angular stations")
    # Direct 57519s01 triangles/quads are 3D surfaces, not a complete closed solid
    pts=[]
    for s in (root/"s/57519s01.dat").read_text().splitlines():
        f=s.split()
        if f and f[0] in ("3","4") and len(f)==2+3*int(f[0]):
            v=list(map(float,f[2:]))
            pts += [tuple(v[i:i+3]) for i in range(0,len(v),3)]
    if not pts:raise ValueError("no surface geometry in tooth subpart")
    bounds={"min_ldu":[round(min(p[i] for p in pts),4) for i in range(3)],
            "max_ldu":[round(max(p[i] for p in pts),4) for i in range(3)]}
    return {"schema":"lego-d07-official-source-gate-v1",
        "source_files":files,
        "wheel":"57519.dat","tooth_subpart":"s/57519s01.dat",
        "total_tooth_subpart_instances":len(features),
        "mirrored_ten_position_sets":rows,
        "interset_angular_offset_deg":0,\n        "unique_angular_tooth_stations":10,\n        "interpretation":"20 reflected subpart halves at ten tooth stations, NOT 20 teeth",
        "raw_tooth_subpart_explicit_surface_bounds":bounds,
        "source_integrity":"PASS",
        "d06_single_row_phase_proxy":"INSUFFICIENT",
        "three_dimensional_solid_contact":"UNVERIFIED",
        "swept_collision_clearance":"UNVERIFIED",
        "mechanical_qualification":False}
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--source-dir",required=True,type=Path);a.add_argument("--report",type=Path)
    ns=a.parse_args()
    try:r=evaluate(ns.source_dir)
    except (OSError,ValueError) as ex:
        print("D07_SOURCE_FAIL: "+str(ex));raise SystemExit(3)
    print(json.dumps(r,indent=2))
    if ns.report:ns.report.write_text(json.dumps(r,indent=2)+"\n")
