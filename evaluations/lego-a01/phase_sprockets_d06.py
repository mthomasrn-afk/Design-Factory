#!/usr/bin/env python3
"""D06 angular phase candidate: rotate both 57519 sprockets and keyed 3707
axles together +18 degrees about model Z. Bearing brick bore axes unchanged.
Still NOT real contact or cross-section qualification.
"""
import argparse,math
from pathlib import Path
A=math.radians(18)
C,S=math.cos(A),math.sin(A)
R=((C,-S,0),(S,C,0),(0,0,1))
def product(a,b):return [[sum(a[i][k]*b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
def fmt(v):return "0" if abs(v)<1e-9 else ("%.9f"%v).rstrip("0").rstrip(".")
def run(source):
    lines=[];wheel=shaft=0
    for line in source.splitlines():
        f=line.split()
        if len(f)==15 and f[0]=='1' and f[-1].lower() in ("57519.dat","3707.dat"):
            numbers=list(map(float,f[5:14]))
            original=[numbers[0:3],numbers[3:6],numbers[6:9]]
            transformed=product(R,original)
            f[5:14]=[fmt(v) for row in transformed for v in row]
            line=' '.join(f)
            if f[-1].lower()=="57519.dat":wheel+=1
            else:shaft+=1
        lines.append(line)
    if wheel!=4 or shaft!=4:raise ValueError(f"expected 4 wheels + 4 shafts; found {wheel}, {shaft}")
    return '\n'.join(lines)+'\n'
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('source',type=Path);ap.add_argument('dest',type=Path)
    a=ap.parse_args();a.dest.write_text(run(a.source.read_text()),encoding='utf8')
    print("D06: phase shifted 4 sprockets and 4 axle frames +18 degrees; contact and motion UNVERIFIED.")
