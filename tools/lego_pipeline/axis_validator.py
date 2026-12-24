#!/usr/bin/env python3
"""Validate axle centerlines against sprocket axle holes in assembled LDraw MPD.
Uses axes as defined by official LDraw 3707.dat (local X) and 57519.dat (local Z).
Reports real frame errors. Does NOT certify contact, mesh, fit, or bearing strength.
"""
import argparse, collections, json, math
from pathlib import Path

IDENTITY=((1.,0.,0.),(0.,1.,0.),(0.,0.,1.))
def vec(a,b): return tuple(x-y for x,y in zip(a,b))
def dot(a,b):return sum(x*y for x,y in zip(a,b))
def norm(v):return math.sqrt(dot(v,v))
def mul(A,B):
    return tuple(tuple(sum(A[i][k]*B[k][j] for k in range(3)) for j in range(3)) for i in range(3))
def rotate(A,p):return tuple(dot(row,p) for row in A)
def add(a,b):return tuple(x+y for x,y in zip(a,b))
def parse(path):
    models={};current=None
    for lineno,line in enumerate(path.read_text(encoding='utf-8-sig').splitlines(),1):
        f=line.split()
        if f[:2]==['0','FILE']:
            current=' '.join(f[2:]).lower()
            if current in models:raise ValueError('duplicate submodel '+current)
            models[current]=[]
        elif f and f[0]=='1':
            if len(f)!=15 or current is None:raise ValueError('bad part at '+str(lineno))
            t=tuple(float(x) for x in f[2:5])
            x=list(map(float,f[5:14]))
            M=tuple(tuple(x[k:k+3]) for k in (0,3,6))
            models[current].append((f[-1].lower(),t,M,lineno))
    if not models:raise ValueError('empty MPD')
    return models
def expand(models):
    entries=[];active=set()
    def walk(name,origin,matrix):
        if name in active:raise ValueError('cyclic MPD submodel')
        if name not in models:raise ValueError('missing MPD submodel '+name)
        active.add(name)
        for ref,t,m,line in models[name]:
            world_t=add(origin,rotate(matrix,t));world_m=mul(matrix,m)
            if ref in models:walk(ref,world_t,world_m)
            elif ref.endswith(('.ldr','.mpd')):raise ValueError('missing referenced model '+ref)
            else:entries.append((ref,world_t,world_m,name,line))
        active.remove(name)
    walk(next(iter(models)),(0.,0.,0.),IDENTITY)
    return entries

def run(path):
    entries=expand(parse(path))
    sprockets=[e for e in entries if e[0]=='57519.dat']
    axles=[e for e in entries if e[0]=='3707.dat']
    tests=[]
    for k,s in enumerate(sprockets):
        _,c,sm,sub,lineno=s
        sd=rotate(sm,(0,0,1)) # 57519 hole local Z
        candidates=[]
        for ai,a in enumerate(axles):
            _,p,am,_,_=a
            ad=rotate(am,(1,0,0)) # 3707 shaft local X
            angle_alignment=abs(dot(sd,ad))/(norm(sd)*norm(ad))
            delta=vec(c,p)
            radial=norm(vec(delta,tuple(dot(delta,ad)/dot(ad,ad)*q for q in ad)))
            # 3707 8L spans -80 .. +80 LDU along its local X
            axial=abs(dot(delta,ad))/norm(ad)
            candidates.append({'axle_index':ai,'parallel_cosine':round(angle_alignment,6),
             'centerline_separation_ldu':round(radial,5),'axial_offset_ldu':round(axial,5),
             'axis_parallel':angle_alignment>=0.999,'axle_reaches_sprocket':axial<=80.1})
        candidates.sort(key=lambda x:(not x['axis_parallel'],x['centerline_separation_ldu'],x['axial_offset_ldu']))
        best=candidates[0] if candidates else None
        passed=bool(best and best['axis_parallel'] and best['centerline_separation_ldu']<=0.5 and best['axle_reaches_sprocket'])
        tests.append({'sprocket_index':k,'source_model':sub,'source_line':lineno,
           'sprocket_center_ldu':c,'best_axle_candidate':best,'status':'PASS' if passed else 'FAIL'})
    result={'validator':'lego-axis-alignment-v1','input':path.name,'sprockets':len(sprockets),
        'axles':len(axles),'tests':tests,'axle_alignment':'PASS' if tests and all(x['status']=='PASS' for x in tests) else 'FAIL',
        'overall_design_status':'UNQUALIFIED',
        'not_checked':['sprocket-to-shaft cross-section fit','bearing bore placement','track engagement','all collisions','shaft retention']}
    print(json.dumps(result,indent=2))
    return result
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('model',type=Path);parser.add_argument('--report',type=Path)
    a=parser.parse_args();result=run(a.model)
    if a.report:a.report.write_text(json.dumps(result,indent=2)+'\n')
    # Fail if any purported axle connection fails, for use in future strict qualification.
    raise SystemExit(0 if result['axle_alignment']=='PASS' else 3)
