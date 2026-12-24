#!/usr/bin/env python3
"""Add a *provisional* low-part-count axle support study to existing Phase 3 MPD.
Output remains UNQUALIFIED for physical construction. Genuine LEGO references only.
"""
from pathlib import Path
import sys, collections, json
original=Path(sys.argv[1]).read_text(encoding="utf-8-sig")
if "0 FILE KILLDOZER_PHASE3_ASSEMBLY_v0.3.ldr" not in original:
    raise SystemExit("Unexpected baseline model")
if original.count("57519.dat") != 4:
    raise SystemExit("Expected four candidate sprockets")
# 4 axles + 8 Technic hole bricks is a deliberately minimal support study.
# Positions are provisional and are not certified collision-free or snap-valid.
extra="""0 FILE SPROCKET_SUPPORT_STUDY.ldr
0 PROVISIONAL axle and bearing placement, NOT qualified for build
0 STEP
1 0 -192 -5 -105 1 0 0 0 0 -1 0 1 0 3707.dat
1 0 192 -5 -105 1 0 0 0 0 -1 0 1 0 3707.dat
1 0 -192 -5 105 1 0 0 0 0 -1 0 1 0 3707.dat
1 0 192 -5 105 1 0 0 0 0 -1 0 1 0 3707.dat
0 STEP
1 14 -192 -5 -95 1 0 0 0 1 0 0 0 1 3700.dat
1 14 -192 -5 -75 1 0 0 0 1 0 0 0 1 3700.dat
1 14 192 -5 -95 1 0 0 0 1 0 0 0 1 3700.dat
1 14 192 -5 -75 1 0 0 0 1 0 0 0 1 3700.dat
1 14 -192 -5 95 1 0 0 0 1 0 0 0 1 3700.dat
1 14 -192 -5 75 1 0 0 0 1 0 0 0 1 3700.dat
1 14 192 -5 95 1 0 0 0 1 0 0 0 1 3700.dat
1 14 192 -5 75 1 0 0 0 1 0 0 0 1 3700.dat
"""
header=original.split("0 FILE CHASSIS_BASE_UNVERIFIED.ldr",1)
if len(header)!=2: raise SystemExit("Baseline MPD submodel not found")
lead=header[0].replace("0 FILE KILLDOZER_PHASE3_ASSEMBLY_v0.3.ldr",
                           "0 FILE KILLDOZER_PHASE3_ASSEMBLY_v0.4.ldr").replace(
    "1 16 0 0 0 1 0 0 0 1 0 0 0 1 BLADE_PHASE2_PLACEHOLDER.ldr",
    "1 16 0 0 0 1 0 0 0 1 0 0 0 1 BLADE_PHASE2_PLACEHOLDER.ldr\n0 STEP\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 SPROCKET_SUPPORT_STUDY.ldr")
out=lead+"0 FILE CHASSIS_BASE_UNVERIFIED.ldr"+header[1]+extra
Path(sys.argv[2]).write_text(out,encoding="utf-8")
refs=collections.Counter(line.split()[-1].lower() for line in out.splitlines() if line.startswith("1 "))
assert refs['3707.dat']==4 and refs['3700.dat']==8
assert refs['57518.dat']==68 and refs['57519.dat']==4
print(json.dumps({"status":"PROVISIONAL_ONLY","added_axles":4,"added_bearing_bricks":8,
"real_fit_qualified":False,"purchase_allowed":False,"parts":refs},indent=2))
