#!/usr/bin/env python3
"""Shift provisional bearing bricks 10 LDU up in model coordinates so their
local peghole center (0,+10,0) aligns with axle centerline y=-5.
Input must be B02 shaft-aligned MPD. Geometry remains provisional.
"""
import sys
from pathlib import Path
data=Path(sys.argv[1]).read_text()
lines=[];n=0;in_bearing_section=False
for line in data.splitlines():
    if line.startswith("0 FILE "):
        in_bearing_section=line.lower().startswith("0 file sprocket_support_study.ldr")
    fields=line.split()
    if in_bearing_section and len(fields)==15 and fields[0]=="1" and fields[-1].lower()=="3700.dat":
        if abs(float(fields[3])-(-5))>0.001:raise SystemExit("Unexpected B02 bearing Y coordinate")
        fields[3]="-15"
        line=" ".join(fields)
        n+=1
    lines.append(line)
if n!=8:raise SystemExit(f"Expected eight bearings, got {n}")
Path(sys.argv[2]).write_text("\n".join(lines)+"\n")
print("B03 moved 8 bearing brick origins by -10 LDU Y. Geometric alignment only; fit UNVERIFIED.")
