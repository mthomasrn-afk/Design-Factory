#!/usr/bin/env python3
"""Bounded geometric checks for Phase3; this is NOT hinge/meshing certification."""
import sys, math, json
from collections import Counter
def parse(path):
    models={}; name=''
    for s in open(path,encoding='utf-8-sig'):
        f=s.split()
        if len(f)>2 and f[:2]==['0','FILE']:
            name=f[2].lower(); models[name]=[]
        elif f and f[0]=='1':
            if len(f)!=15: raise ValueError('Invalid LDraw reference')
            models.setdefault(name,[]).append((f[-1].lower(),*[tuple(map(float,f[a:b])) for a,b in [(2,5),(5,14)]]))
    return models
def d(a,b):return math.dist(a,b)
def run(path):
    tracks={k:v for k,v in parse(path).items() if k.startswith('track_') and k.endswith('.ldr')}
    tests=[]; tracks_summary={}
    def test(label,passed,detail):
        tests.append({'test':label,'result':'PASS' if passed else 'FAIL','detail':detail})
    test('TWO_TRACKS',len(tracks)==2,list(tracks))
    for name,parts in tracks.items():
        links=[(p,m) for ref,p,m in parts if ref=='57518.dat']
        sprockets=[p for ref,p,m in parts if ref=='57519.dat']
        test(name+':INVENTORY',len(links)==34 and len(sprockets)==2,{'links':len(links),'sprockets':len(sprockets)})
        if not links or not sprockets:continue
        pts=[p for p,m in links]
        gaps=[d(pts[i],pts[(i+1)%len(pts)]) for i in range(len(pts))]
        test(name+':CENTERLINE_PITCH',max(gaps)-min(gaps)<.01,{'min':min(gaps),'max':max(gaps)})
        test(name+':AXIAL_ALIGNMENT',max(abs(p[2]-pts[0][2]) for p in sprockets)<.01,{'track_z':pts[0][2],'sprocket_z':[p[2] for p in sprockets]})
        test(name+':SPROCKET_PAIR_SYMMETRY',len(sprockets)==2 and abs(sum(p[0] for p in sprockets))<.01,[p[0] for p in sprockets])
        center_y=sum(p[1] for p in sprockets)/len(sprockets)
        test(name+':VERTICAL_SYMMETRY',abs((min(p[1] for p in pts)+max(p[1] for p in pts))/2-center_y)<.01,center_y)
        test(name+':TREAD_TRANSVERSE_POSE',all(abs(abs(m[6])-1)<.001 for _,m in links),links[0][1][6])
        tracks_summary[name]={'links':len(links),'nominal_center_pitch_ldu':sum(gaps)/len(gaps),'track_plane_z':pts[0][2],
             'nominal_centerline_radius_ldu':(max(p[1] for p in pts)-min(p[1] for p in pts))/2}
    if len(tracks_summary)==2:
        a,b=list(tracks_summary.values())
        test('TRACKS_MIRRORED',abs(a['track_plane_z']+b['track_plane_z'])<.01 and abs(a['nominal_center_pitch_ldu']-b['nominal_center_pitch_ldu'])<.01,True)
    # The Phase 3 chassis is made solely of ordinary bricks and plates.
    # No axle, axle connector or bearing elements are referenced in the candidate.
    model=parse(path)
    refs=Counter(ref for parts in model.values() for ref,_,_ in parts)
    hard_blocks=[]
    if refs.get('57519.dat',0)>0 and not any(r not in {'57518.dat','57519.dat','3001.dat','3034.dat',
           'chassis_base_unverified.ldr','track_left_candidate.ldr','track_right_candidate.ldr','blade_phase2_placeholder.ldr'}
           for r in refs):
        hard_blocks.append('MISSING_SPROCKET_AXLE_SUPPORT: no axle/axle-bearing references; wheels are unmounted')
    if 'blade_phase2_placeholder.ldr' in refs:
        hard_blocks.append('BLADE_IS_PLACEHOLDER: no position-retaining lift mechanism')
    result={'status':'FAIL' if any(t['result']=='FAIL' for t in tests) else 'CANDIDATE_GEOMETRY_ONLY',
     'tests':tests,'summary':tracks_summary,'mechanical_qualification':False,'purchase_authorized':False,'construction_blocks':hard_blocks,
     'unresolved':['hinge axis geometry','hinge endpoint coincidence','sprocket tooth mesh','volume collision','blade lift','physical load','actual seller-cart cost']}
    print(json.dumps(result,indent=2))
    return 1 if result['status']=='FAIL' else 0
if __name__=='__main__':sys.exit(run(sys.argv[1]))
