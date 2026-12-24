#!/usr/bin/env python3
"""Feature-level hinge audit of LDraw 57518 track references.
Validated against official LDraw s/57518s02.dat: bar holder near local z=0;
clip curved interface centered near local z=-30. Hinge axes parallel local X.
Feature equality is a NECESSARY condition, not a complete snap-fit certification.
"""
import argparse, json, math
from pathlib import Path
from axis_validator import parse, rotate, add

# These points reflect centered features in official library part s/57518s02.dat;
# no external library file is distributed. Verify again if library revision changes.
FEATURES={"bar":(0.,0.,0.),"clip":(0.,0.,-30.)}
def distance(a,b):return math.dist(a,b)
def analyze(path):
    models=parse(path); tracks={k:v for k,v in models.items() if k.startswith("track_") and k.endswith(".ldr")}
    report={}
    for name,refs in tracks.items():
        links=[(t,m) for part,t,m,_ in refs if part=="57518.dat"]
        misses=[]
        joints=[]
        for i,(t,m) in enumerate(links):
            nt,nm=links[(i+1)%len(links)]
            # the adjacent connected features must be bar<->clip; direction can reverse
            f={k:add(t,rotate(m,v)) for k,v in FEATURES.items()}
            nf={k:add(nt,rotate(nm,v)) for k,v in FEATURES.items()}
            options=[("bar_to_clip",distance(f["bar"],nf["clip"])),
                     ("clip_to_bar",distance(f["clip"],nf["bar"]))]
            direction,error=min(options,key=lambda x:x[1])
            # A joint also needs parallel longitudinal hinge axes.
            axis=rotate(m,(1,0,0));naxis=rotate(nm,(1,0,0))
            parallel=abs(sum(a*b for a,b in zip(axis,naxis)))/(math.dist(axis,(0,0,0))*math.dist(naxis,(0,0,0)))
            joint={"index":i,"next":(i+1)%len(links),"joint":direction,"hinge_distance_ldu":round(error,6),
                "hinge_axis_cosine":round(parallel,6)}
            joints.append(joint)
            if error>0.5 or parallel<0.999:misses.append(joint)
        report[name]={"link_count":len(links),"joints_checked":len(joints),
            "joint_max_distance_ldu":max((j["hinge_distance_ldu"] for j in joints),default=None),
            "joint_min_distance_ldu":min((j["hinge_distance_ldu"] for j in joints),default=None),
            "joint_fail_count":len(misses),
            "status":"PASS_FEATURE_COINCIDENCE" if len(links)>=3 and not misses else "FAIL",
            "first_failures":misses[:12],"all_joints":joints}
    passed=len(report)==2 and all(x["status"]=="PASS_FEATURE_COINCIDENCE" for x in report.values())
    return {"validator":"57518-hinge-feature-v1","status":"PASS" if passed else "FAIL",
       "feature_provenance":{"official_part":"s/57518s02.dat","bar_local":FEATURES["bar"],
           "clip_local":FEATURES["clip"],"source":"https://library.ldraw.org/parts/19487"},
       "tracks":report,"design_qualified":False,
       "not_checked":["snap interference/tolerances","sprocket tooth mesh","collision swept path","shaft retention"]}
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("model",type=Path);ap.add_argument("--report",type=Path)
    args=ap.parse_args();data=analyze(args.model)
    print(json.dumps(data,indent=2))
    if args.report:args.report.write_text(json.dumps(data,indent=2)+"\n")
    raise SystemExit(0 if data["status"]=="PASS" else 3)
