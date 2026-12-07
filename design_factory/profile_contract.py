"""Draft v9 pure preflight; not registered in the runner until qualified."""
import re
from itertools import combinations
from .contracts import JobError, shape
from .profile_topology import make_edge, validate_incidence, clearance, cross, dot
from .profile_intervals import metrics

FIELDS=('part_id','material','stock_length_um','stock_width_um','stock_thickness_um',
        'position_um','grain_axis','min_feature_um','outer','holes','blade_screen')
ID=re.compile(r'[a-z][a-z0-9_-]{0,31}')
LABEL=re.compile(r'[a-zA-Z0-9][a-zA-Z0-9 ._-]{0,47}')
BLABE='min_turn_radius_um'

def need(flag,code='PROFILE_INVALID_SCHEMA'):
    if not flag:raise JobError('invalid_input',code)

def length(v,lo,hi):
    need(type(v) is int and lo<=v<=hi and v%10==0)
    return v

def arr(v,lo,hi):
    need(type(v) is list and lo<=len(v)<=hi)
    return v

def text(v,fmt):
    need(type(v) is str and fmt.fullmatch(v))
    return v

def edge(x):
    need(type(x) is dict and x.get('kind') in ('line','arc'))
    keys={'kind','start_um','end_um'}|({'via_um'} if x['kind']=='arc' else set())
    shape(x,keys,'PROFILE_INVALID_SCHEMA')
    for field in keys-{'kind'}:
        for v in arr(x[field],2,2):length(v,0,2_000_000)
    return make_edge(x)

def screen(part,loops):
    p=part['blade_screen']
    closed=bool(part['holes'])
    result={'scope':'nominal-geometric-comparison-only','closed_opening':('REQUIRE_ALTERNATE_PROCESS_OR_ACCESS_CUT' if closed else 'NONE'),
            'outer_entry_access':'UNVERIFIED'}
    if p is None:return {**result,'status':'NOT_ASSESSED','checks':[]}
    shape(p,{'kerf_um',BLABE,'provenance'},'PROFILE_INVALID_BLADE_DATA')
    try:
        text(p['provenance'],LABEL); k=length(p['kerf_um'],100,10_000); r=length(p[BLABE],1000,200_000)
    except JobError:raise JobError('invalid_input','PROFILE_INVALID_BLADE_DATA') from None
    checks=[{'kind':'declared-min-feature-vs-kerf','pass':part['min_feature_um']>=k}]
    for i,loop in enumerate(loops):
        for j,e in enumerate(loop):
            if e.center is not None and e.turn<0:
                checks.append({'kind':'concave-arc-radius','loop':i,'edge':j,'pass':e.radius2>=r*r})
            nxt=loop[(j+1)%len(loop)];a,b=e.tangent(e.end),nxt.tangent(nxt.start)
            if cross(a,b)<0:
                checks.append({'kind':'concave-sharp-corner','loop':i,'edge':j,'pass':False})
    return {**result,'status':'GEOMETRIC_SCREEN_PASS' if all(x['pass'] for x in checks) else 'GEOMETRIC_SCREEN_FAIL','checks':checks}

def evaluate(concept):
    shape(concept,{'schema_version','label','unit','parts'},'PROFILE_INVALID_SCHEMA')
    need(type(concept['schema_version']) is int and concept['schema_version']==1 and concept['unit']=='um')
    text(concept['label'],LABEL)
    parts=arr(concept['parts'],1,8)
    all_edges=count=0;ids=set();bounds=[];out=[]
    for part in parts:
        shape(part,set(FIELDS),'PROFILE_INVALID_SCHEMA')
        ident=text(part['part_id'],ID);text(part['material'],ID)
        need(ident not in ids,'PROFILE_DUPLICATE_PART');ids.add(ident)
        need(part['grain_axis'] in ('length','width'))
        dx,dy,dz=[length(part[n],lo,hi) for n,lo,hi in (
            ('stock_length_um',10_000,2_000_000),('stock_width_um',10_000,2_000_000),('stock_thickness_um',2000,100_000))]
        limit=length(part['min_feature_um'],1000,min(100_000,dx,dy))
        pos=tuple(length(v,-5_000_000,5_000_000) for v in arr(part['position_um'],3,3))
        bounds.append((pos,tuple(pos[i]+x for i,x in enumerate((dx,dy,dz)))))
        raw=(arr(part['outer'],2,32),*(arr(loop,2,32) for loop in arr(part['holes'],0,2)))
        all_edges+=sum(map(len,raw));need(all_edges<=128,'PROFILE_EDGE_CAP')
        out.append((part,raw,(dx,dy,dz),limit))
    for (l1,h1),(l2,h2) in combinations(bounds,2):
        need(not all(max(a,b)<min(c,d) for a,b,c,d in zip(l1,l2,h1,h2)),'PROFILE_BLANK_OVERLAP')
    report=[]
    for part,raw,dims,limit in out:
        try:
            outer,*holes=tuple(tuple(map(edge,loop)) for loop in raw)
            validate_incidence(outer,holes,dims[:2])
            props=metrics(outer,holes,dims[2]); gap,k=clearance(outer,holes,limit)
        except ValueError as e:
            raise JobError('invalid_input',str(e)) from None
        count+=k;need(count<=100_000,'PROFILE_CLEARANCE_CANDIDATE_CAP')
        report.append({'part_id':part['part_id'],'metrics':props,'min_separation_um':gap,
                       'blade_screen':screen(part,(outer,*holes)),'loops':(outer,*holes)})
    return {'parts':report,'segment_count':all_edges,'clearance_candidate_count':count}
