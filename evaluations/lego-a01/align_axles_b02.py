#!/usr/bin/env python3
"""Correct ONLY sprocket shaft direction and centerline in provisional Phase 4 model.
Output is a candidate; shaft-to-bearing and track mesh remain UNVERIFIED.
"""
from pathlib import Path
import sys
model=Path(sys.argv[1]).read_text()
replacements=0
out=[]
for line in model.splitlines():
    fields=line.split()
    if len(fields)==15 and fields[0]=='1' and fields[-1].lower()=='3707.dat':
        # Keep intended X/Y sprocket positions and the small inboard 40-LDU Z offset.
        fields[5:14]=['0','0','-1','0','1','0','1','0','0']
        out.append(' '.join(fields))
        replacements+=1
    else:out.append(line)
if replacements!=4:raise SystemExit(f"Expected 4 sprocket axles, found {replacements}")
Path(sys.argv[2]).write_text('\n'.join(out)+'\n')
print("Created minimal B02 corrected shaft orientation candidate; four axes rotated from X to Z; NOT build-qualified")
