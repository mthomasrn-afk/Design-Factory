#!/usr/bin/env python3
"""D05: replace provisional straight-origin tread placements with an exact
30-LDU hinge polygon around two symmetric 10-tooth sprocket candidate centers.
NOT a physical gear-mesh certification. No original fixture is overwritten.
"""
import argparse, json, math
from pathlib import Path

PITCH=30.0
TEETH=10
ARC_INTERVALS=TEETH//2
STRAIGHT_INTERVALS=12
CENTER_SPACING=STRAIGHT_INTERVALS*PITCH
RADIUS=PITCH/(2*math.sin(math.pi/TEETH))
NEW_HALF_SPACING=CENTER_SPACING/2

def loop(cx,cy,cz):
    points=[]
    # Clockwise path across upper straight (12 intervals), right arc (5),
    # lower straight (12), left arc (5): 34 links, exactly 34 joints.
    for i in range(STRAIGHT_INTERVALS):
        points.append((-cx+i*PITCH,cy-RADIUS,cz))
    for i in range(ARC_INTERVALS):
        angle=-math.pi/2+i*math.pi/ARC_INTERVALS
        points.append((cx+RADIUS*math.cos(angle),cy+RADIUS*math.sin(angle),cz))
    for i in range(STRAIGHT_INTERVALS):
        points.append((cx-i*PITCH,cy+RADIUS,cz))
    for i in range(ARC_INTERVALS):
        angle=math.pi/2+i*math.pi/ARC_INTERVALS
        points.append((-cx+RADIUS*math.cos(angle),cy+RADIUS*math.sin(angle),cz))
    assert len(points)==2*STRAIGHT_INTERVALS+2*ARC_INTERVALS==34
    for i,p in enumerate(points):
        if abs(math.dist(p,points[(i+1)%len(points)])-PITCH)>1e-7:
            raise AssertionError(f"bad geometric pitch at {i}")
    return points

def tread_line(color,p,n):
    # Local 57518 bar is at (0,0,0), and clip at (0,0,-30).
    # The local negative-Z vector must point from bar to next bar.
    dx=-(n[0]-p[0])/PITCH
    dy=-(n[1]-p[1])/PITCH
    # Local +X is transverse (world +Z); local +Y = local +Z x local +X.
    m=(0,dy,dx, 0,-dx,dy, 1,0,0)
    def fmt(v):return f"{v:.9f}".rstrip('0').rstrip('.') if abs(v)>=1e-10 else '0'
    return "1 "+color+" "+" ".join(fmt(v) for v in (*p,*m))+" 57518.dat"

def rewrite(model):
    lines=model.splitlines()
    section=None; track_count=0; output=[]; per={}
    buffered=[];track_name=None
    def flush_track():
        nonlocal track_count,buffered,track_name
        if not buffered:return []
        oldlinks=[s for s in buffered if len(s.split())==15 and s.split()[-1].lower()=="57518.dat"]
        sprockets=[s for s in buffered if len(s.split())==15 and s.split()[-1].lower()=="57519.dat"]
        if len(oldlinks)!=34 or len(sprockets)!=2:
            raise ValueError(f"unexpected {track_name} inventory: {len(oldlinks)} links {len(sprockets)} sprockets")
        sf=[s.split() for s in sprockets]
        xs=[float(f[2]) for f in sf];ys=[float(f[3]) for f in sf];zs=[float(f[4]) for f in sf]
        if abs(xs[0]+xs[1])>.01 or abs(ys[0]-ys[1])>.01 or abs(zs[0]-zs[1])>.01:
            raise ValueError('baseline sprockets not symmetric/parallel')
        x=NEW_HALF_SPACING;cy=ys[0];cz=zs[0]
        places=loop(x,cy,cz)
        colors=[s.split()[1] for s in oldlinks]
        replacements=iter(tread_line(c,places[i],places[(i+1)%34]) for i,c in enumerate(colors))
        q=[]
        for s in buffered:
            f=s.split()
            if len(f)==15 and f[-1].lower()=="57518.dat":
                q.append(next(replacements))
            elif len(f)==15 and f[-1].lower()=="57519.dat":
                f[2]=str(-NEW_HALF_SPACING if float(f[2])<0 else NEW_HALF_SPACING)
                q.append(" ".join(f))
            else:q.append(s)
        per[track_name]={"links":34,"sprockets":2,"radius_ldu":RADIUS,
           "center_spacing_ldu":CENTER_SPACING,"pitch_ldu":PITCH}
        track_count+=1
        return q
    for line in lines:
        if line.startswith("0 FILE "):
            if track_name:
                output.extend(flush_track());buffered=[];track_name=None
            name=line[7:].strip().lower()
            section=name
            if name.startswith("track_") and name.endswith(".ldr"):track_name=name
        if track_name:
            buffered.append(line)
        else:
            f=line.split()
            if section=="sprocket_support_study.ldr" and len(f)==15 and f[-1].lower() in ("3707.dat","3700.dat"):
                x=float(f[2])
                if abs(abs(x)-192)>.001:raise ValueError("unexpected support x")
                f[2]=str(-NEW_HALF_SPACING if x<0 else NEW_HALF_SPACING)
                line=" ".join(f)
            output.append(line)
    if track_name:output.extend(flush_track())
    if track_count!=2:raise ValueError(f"expected two track submodels, found {track_count}")
    return "\n".join(output)+"\n",per
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("input",type=Path);a.add_argument("output",type=Path)
    x=a.parse_args()
    text,stats=rewrite(x.input.read_text(encoding="utf-8-sig"))
    x.output.write_text(text,encoding="utf8")
    print(json.dumps({"candidate":"D05_30LDU_10tooth_hypothesis","track_geometry":stats,
       "construction_ready":False,
       "not_qualified":["sprocket actual tooth mesh","clip-bar contact solid clearance",
           "bearing-body collision","wheel/tread swept path","axial retention","track tension"]},indent=2))
