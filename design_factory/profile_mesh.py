"""Certify a bounded quantized profile cap and its two-level extrusion.

Triangulation comes from the pinned native boundary and is not dimensional
authority. Positive oriented cap triangles plus a coherent single oriented
boundary inventory certify planar coverage by degree; no acceptance by volume
alone. Only the independently checked vertical curtain may connect levels.
"""
from collections import Counter,defaultdict
from fractions import Fraction as F
from .profile_intervals import PI
from .profile_topology import cross,dot,sq,sub,need,sqrt_interval
VMAX=32768
TMAX=65536
CAP=100_000
DEVIATION=50
QUANTIZATION=1

def triples(f):
    for i in range(3): yield f[i],f[(i+1)%3]

def low_start(seq):
    i=seq.index(min(seq));return tuple(seq[i:]+seq[:i])

def positive(a,b,c):return cross(sub(b,a),sub(c,a))
def boundary_edges(points,triangles):
    d=Counter()
    for f in triangles:
        need(len(set(f))==3 and positive(*[points[i] for i in f])>0,'PROFILE_MESH_CAP_ORIENTATION')
        d.update(triples(f))
    for (i,j),n in d.items():
        need(n==1 and d[j,i]<=1,'PROFILE_MESH_NONMANIFOLD_CAP')
    return {(i,j) for (i,j) in d if not d[j,i]}

def curtain(points,triangles):
    b=boundary_edges(points,triangles); N=len(points);top=lambda i:i+N
    result=[low_start(tuple(reversed(f))) for f in triangles]
    result.extend(low_start(tuple(top(i) for i in f)) for f in triangles)
    for i,j in sorted(b):
        result.extend((low_start((i,j,top(j))),low_start((i,top(j),top(i)))))
    return tuple(sorted(result)),b

def certify_planar_boundary(xy,edges):
    # Exact integer sweep over bounding boxes. This catches even the near-join
    # chord crossings that nominal analytic nonincident clearance cannot exclude.
    indegree=Counter(j for _,j in edges);outdegree=Counter(i for i,_ in edges)
    need(indegree==outdegree and all(k==1 for k in indegree.values()),'PROFILE_MESH_BOUNDARY_INCIDENCE')
    spans=[]
    for i,j in edges:
        a,b=xy[i],xy[j];spans.append((min(a[0],b[0]),max(a[0],b[0]),min(a[1],b[1]),max(a[1],b[1]),i,j))
    active=[];pred=0
    for span in sorted(spans):
        left,right,low,high,i,j=span
        active=[z for z in active if z[1]>=left]
        a,b=xy[i],xy[j]
        for _,_,l,h,k,m in active:
            if h<low or l>high:continue
            pred+=1;need(pred<=CAP,'PROFILE_MESH_BOUNDARY_PREDICATE_CAP')
            c,d=xy[k],xy[m];shared={i,j}&{k,m}
            p,q=positive(a,b,c),positive(a,b,d);u,v=positive(c,d,a),positive(c,d,b)
            if shared:
                if p==q==0:
                    common=next(iter(shared));e=xy[common]
                    rb=xy[j if i==common else i];rd=xy[m if k==common else k]
                    need(dot(sub(rb,e),sub(rd,e))<0,'PROFILE_MESH_BOUNDARY_BACKTRACK')
            else:
                need(not (p*q<=0 and u*v<=0),'PROFILE_MESH_BOUNDARY_CROSSING')
        active.append(span)

def build_piece(vectors,faces,part):
    # Native face triangulation is untrusted; snap only the visual data.
    xy=[(round(v.x*1000),round(v.y*1000)) for v in vectors]
    points=sorted(set(xy));lookup={p:i for i,p in enumerate(points)}
    triangles=[]
    for f in faces:
        need(len(f)==3,'PROFILE_MESH_FACE')
        ids=tuple(lookup[xy[i]] for i in f)
        p=[points[i] for i in ids]; signed=positive(*p)
        need(signed!=0,'PROFILE_MESH_DEGENERATE')
        triangles.append(low_start(ids if signed>0 else tuple(reversed(ids))))
    t,_=curtain(points,triangles)
    x,y,z=part['position_um'];dz=part['stock_thickness_um']
    return {'part_id':part['part_id'],'vertices_um':[[a+x,b+y,h] for h in (z,z+dz) for a,b in points],
            'triangles':[list(row) for row in t]}

def on_edge(p,e):
    if e.center is None:
        u=e.axis; w=sub(p,e.start)
        if cross(w,u)**2>sq(u):return False
        return dot(w,u)>=0 and dot(sub(p,e.end),u)<=0
    w=sub(p,e.center)
    lo,hi=sqrt_interval(e.radius2)
    return max(0,hi-1)**2<=sq(w)<=(lo+1)**2 and e.inside_radial_direction(w)

def tangent_order(a,b,e):
    if e.center is None:return dot(sub(b,a),e.axis)>0
    w,v=sub(a,e.center),sub(b,e.center)
    return e.turn*cross(w,v)>0 or (a==e.start and b==e.end and dot(w,v)<0)

def window(e):
    if e.center is None:
        return (min(e.start[0],e.end[0])-1,max(e.start[0],e.end[0])+1,
                min(e.start[1],e.end[1])-1,max(e.start[1],e.end[1])+1)
    # Use the analytic arc limits instead of broad supporting-circle bounds.
    low=[min(e.start[d],e.end[d])-1 for d in (0,1)]
    high=[max(e.start[d],e.end[d])+1 for d in (0,1)]
    _,r=sqrt_interval(e.radius2)
    for d in (0,1):
        if e.inside_radial_direction(tuple(-1 if d==k else 0 for k in (0,1))):low[d]=e.center[d]-r-1
        if e.inside_radial_direction(tuple(1 if d==k else 0 for k in (0,1))):high[d]=e.center[d]+r+1
    return low[0],high[0],low[1],high[1]

def certify(data,concept,plan,approved):
    need(isinstance(data,dict) and set(data)=={'schema_version','concept_sha256','parts'}
         and type(data['schema_version']) is int and data['schema_version']==1 and data['concept_sha256']==approved,
         'PROFILE_MESH_SOURCE')
    need(type(data['parts']) is list and len(data['parts'])==len(concept['parts']),'PROFILE_MESH_PARTS')
    results={}; operations=vcount=tcount=0
    for p,r,item in zip(concept['parts'],plan['parts'],data['parts'],strict=True):
        need(type(item) is dict and set(item)=={'part_id','vertices_um','triangles'} and item['part_id']==p['part_id'],'PROFILE_MESH_PART')
        v,t=item['vertices_um'],item['triangles']
        need(type(v) is list and type(t) is list and 6<=len(v)<=VMAX and 4<=len(t)<=TMAX and len(v)%2==0,'PROFILE_MESH_SIZE')
        vcount+=len(v);tcount+=len(t)
        need(vcount<=VMAX and tcount<=TMAX,'PROFILE_MESH_SIZE')
        need(all(type(a) is list and len(a)==3 and all(type(k) is int and abs(k)<=7_001_000 for k in a) for a in v),'PROFILE_MESH_COORDINATES')
        need(all(type(a) is list and len(a)==3 and all(type(k) is int and 0<=k<len(v) for k in a) for a in t),'PROFILE_MESH_INDEX')
        n=len(v)//2;dz=p['stock_thickness_um'];x,y,z=p['position_um']
        need(all(a[2]==z and b==[a[0],a[1],z+dz] for a,b in zip(v[:n],v[n:])),'PROFILE_MESH_LAYER')
        xy=[(a-x,b-y) for a,b,_ in v[:n]]
        need(xy==sorted(set(xy)),'PROFILE_MESH_DUPLICATE_VERTEX')
        top=tuple(tuple(i-n for i in f) for f in t if all(i>=n for i in f))
        need({i for f in top for i in f}==set(range(n)),'PROFILE_MESH_UNUSED_VERTEX')
        expected,b=curtain(xy,top)
        need(tuple(map(tuple,t))==expected,'PROFILE_MESH_CURTAIN_TOPOLOGY')
        certify_planar_boundary(xy,b)
        # Every directed boundary chord is assigned to one valid contiguous
        # source-arc/line segment, from exact source start to exact source end.
        segments=[e for loop in r['loops'] for e in loop]
        windows=[window(e) for e in segments]; matches=defaultdict(set)
        for i,j in sorted(b):
            a,c=xy[i],xy[j]; cands=[]
            for k,(xmin,xmax,ymin,ymax) in enumerate(windows):
                if not all(xmin<=q[0]<=xmax and ymin<=q[1]<=ymax for q in (a,c)):continue
                operations+=1;need(operations<=CAP,'PROFILE_MESH_PREDICATE_CAP')
                e=segments[k]
                if on_edge(a,e) and on_edge(c,e) and tangent_order(a,c,e):cands.append(k)
            need(len(cands)==1,'PROFILE_MESH_SOURCE_BOUNDARY')
            k=cands[0]; e=segments[k]
            if e.center is not None:
                cl=sqrt_interval(sq(sub(c,a)))[1]+2*QUANTIZATION;rl=sqrt_interval(e.radius2)[0]
                h=DEVIATION-QUANTIZATION
                need(cl*cl<=4*h*(2*rl-h),'PROFILE_MESH_SAGITTA')
            matches[k].add((a,c))
        for k,e in enumerate(segments):
            rows=matches[k];m=dict(rows)
            need(len(m)==len(rows) and len(set(m.values()))==len(rows),'PROFILE_MESH_BRANCH')
            start=e.start;seen=set()
            while start in m:
                need(start not in seen,'PROFILE_MESH_CYCLE')
                seen.add(start);start=m[start]
            need(start==e.end and len(seen)==len(rows),'PROFILE_MESH_MISSING_ARC_OR_LINE')
        area=F(sum(positive(*[xy[i] for i in f]) for f in top),2)
        lo,hi=r['metrics']['area_um2'];pmax=r['metrics']['perimeter_um'][1]
        # Conservative swept-strip enclosure for all certified boundary
        # replacements: two-sided strip of the measured perimeter plus a
        # radius-δ disk cap per source edge. Derived from checked deviations.
        budget=2*DEVIATION*pmax+len(segments)*PI[1]*(DEVIATION**2)
        need(max(abs(area-lo),abs(area-hi))<=budget,'PROFILE_MESH_AREA_BOUND')
        vol=area*dz
        results[p['part_id']]={'mesh_volume_um3':[vol.numerator,vol.denominator],'area_um2':[area.numerator,area.denominator],
                                'area_error_bound_um2':[budget.numerator,budget.denominator],
                                'chords':len(b),'vertices':len(v),'triangles':len(t)}
    return {'components':results,'candidate_predicates':operations,'vertices':vcount,'triangles':tcount}
