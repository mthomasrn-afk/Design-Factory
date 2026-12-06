"""Independent bounded certificate for the admitted orthogonal curved proxy.

Each patch is an oriented area covering a verified boundary once. Planar
triangles have exact integer degree/edge accounting. Full round surfaces use
a single-turn cylindrical parameter strip with both ring degrees checked.
An exact integer separating-axis test on a bounded spatial tree checks
non-adjacent 3D intersections. This is a finite geometry family;
this is not a certificate for arbitrary intersecting or trimmed BReps.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
from math import atan2, cos, hypot, pi, sqrt, tau
import json

PI_LOW=Fraction(314159265358979323846,10**20)
PI_HIGH=Fraction(314159265358979323847,10**20)
Q=2
CHORD=50

def check(ok, message):
    if not ok:
        raise ValueError(message)

def tag(typ,surface):
    return typ+" "+json.dumps(surface,sort_keys=True,separators=(",",":"),allow_nan=False)

def radius_at(s,z):
    k="xyz".index(s["axis"])
    return s["radius_um"] + (s["end_radius_um"]-s["radius_um"])*(z-s["center_um"][k])/s["length_um"]

def round_surfaces(component):
    pin=component["kind"]=="pin"
    for r in [component["solid"]] if pin else component["cuts"]:
        typ=r["kind"]
        if typ not in ("cylinder","cone"):
            continue
        axis=r["axis"][-1]
        k="xyz".index(axis)
        c=list(r["center_um"])
        h=r["length_um"]
        a,b=r["radius_um"],r["end_radius_um"]
        if r["axis"].startswith("-"):
            c[k]-=h; a,b=b,a
        yield typ,dict(axis=axis,center_um=c,length_um=h,radius_um=a,end_radius_um=b,normal=1 if pin else -1)

def plane(axis,coord,normal):
    return tag("plane",dict(axis="xyz"[axis],coord_um=coord,normal=normal))

def ringkey(c,r):
    return (tuple(c),r)

def cyclic(k):
    return (k+1)%3,(k+2)%3

def line(events,a,b):
    if a[0]==b[0] and a[1]!=b[1]:
        key,index=(1,a[0]),1
    elif a[1]==b[1] and a[0]!=b[0]:
        key,index=(0,a[1]),0
    else:
        raise ValueError("nonaxial planar boundary")
    events[key,a[index]]+=1
    events[key,b[index]]-=1

def planar_reference(component,rounds):
    """Independent slabs/planar edge cancellation plus signed circular faces."""
    areas=Counter()
    outlines=defaultdict(Counter)
    rings=defaultdict(Counter)
    if component["kind"]=="pin":
        for _,s in rounds:
            k="xyz".index(s["axis"]); i,j=cyclic(k)
            c=s["center_um"]
            for z,n in ((c[k],-1),(c[k]+s["length_um"],1)):
                rings[plane(k,z,n)][ringkey((c[i],c[j]),int(radius_at(s,z)))]=1
        return areas,outlines,rings
    stock=component["stock_bounds_um"]
    boxes=[r["bounds_um"] for r in component["cuts"] if r["kind"]=="box"]
    grid=[[min(stock[k],stock[k+3]),max(stock[k],stock[k+3])] for k in range(3)]
    for b in boxes:
        for k in range(3):
            grid[k].extend((b[k],b[k+3]))
    grid=[sorted(set(a)) for a in grid]
    check((len(grid[0])-1)*(len(grid[1])-1)*(len(grid[2])-1)<=4096,"piece partition cap")
    def inside(k,v,uv):
        p=[0,0,0]; i,j=cyclic(k); p[k]=v; p[i],p[j]=uv
        return all(stock[l]<p[l]<stock[l+3] for l in range(3)) and not any(
            all(b[l]<p[l]<b[l+3] for l in range(3)) for b in boxes)
    for k in range(3):
        i,j=cyclic(k)
        for z in grid[k]:
            for x,X in zip(grid[i],grid[i][1:]):
                for y,Y in zip(grid[j],grid[j][1:]):
                    uv=((x+X)/2,(y+Y)/2)
                    a,b=inside(k,z-.5,uv),inside(k,z+.5,uv)
                    if a==b: continue
                    key=plane(k,z,1 if a else -1)
                    areas[key]+=(X-x)*(Y-y)
                    p=((x,y),(X,y),(X,Y),(x,Y))
                    for v,w in zip(p,p[1:]+p[:1]):line(outlines[key],v,w)
        centres=defaultdict(list)
        for _,s in rounds:
            if s["axis"]=="xyz"[k]:
                c=s["center_um"]; centres[(c[i],c[j])].append(s)
        for uv,surfaces in centres.items():
            stations=sorted({s["center_um"][k]+d for s in surfaces for d in (0,s["length_um"])})
            for z in stations:
                low=max((int(radius_at(s,z)) for s in surfaces
                         if s["center_um"][k]<z<=s["center_um"][k]+s["length_um"]),default=0)
                high=max((int(radius_at(s,z)) for s in surfaces
                          if s["center_um"][k]<=z<s["center_um"][k]+s["length_um"]),default=0)
                # Sample an open slab avoiding unrelated internal grid lines.
                # Round AABB is disjoint from rectangles by the admitted preflight.
                a=inside(k,z-.5,(uv[0]+.25,uv[1]+.25))
                b=inside(k,z+.5,(uv[0]+.25,uv[1]+.25))
                if a and b and low!=high:
                    key=plane(k,z,1 if high>low else -1)
                    rings[key][ringkey(uv,max(low,high))]+=1
                    if min(low,high):rings[key][ringkey(uv,min(low,high))]-=1
                elif a!=b:
                    r=low if a else high
                    if r:rings[plane(k,z,1 if a else -1)][ringkey(uv,r)]-=1
    return areas,outlines,rings

def canonical_events(events):
    return {k:v for k,v in events.items() if v}

def planar(tris,pts,surface,key,ar,ref_lines,ref_rings):
    k="xyz".index(surface["axis"]); i,j=cyclic(k)
    n,z=surface["normal"],surface["coord_um"]
    oriented=Counter(); area2=0
    for face in tris:
        pp=[pts[x] for x in face]
        check(all(v[k]==z for v in pp),"plane coordinates not certified")
        a,b,c=[(v[i],v[j]) for v in pp]
        w=((b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]))*n
        check(w>0,"planar triangle orientation or degeneracy")
        area2+=w
        for x,y in zip((a,b,c),(b,c,a)):
            if n<0:x,y=y,x
            oriented[x,y]+=1
    lines=Counter()
    rings=defaultdict(list)
    worst=0.
    for (a,b),cnt in oriented.items():
        if cnt==oriented[b,a]:
            check(cnt==1,"overlapping planar projected triangles")
            continue
        check(cnt==1 and not oriented[b,a],"multiply covered planar edge")
        options=[]
        for c,r in ref_rings:
            radial=[hypot(x[0]-c[0],x[1]-c[1]) for x in (a,b)]
            if all(abs(t-r)<=Q for t in radial):
                options.append((c,r))
        if options:
            check(len(options)==1,"ambiguous planar circular loop")
            c,r=options[0]; sign=ref_rings[c,r]
            aa,bb=[atan2(v[1]-c[1],v[0]-c[0]) for v in (a,b)]
            d=(bb-aa+pi)%tau-pi
            e=r*(1-cos(d/2))+Q
            check(sign*d>0 and e<=CHORD,"bad circular edge winding/chord")
            rings[c,r].append((a,b,d))
            worst=max(worst,e)
        else:
            line(lines,a,b)
    check(canonical_events(lines)==canonical_events(ref_lines),"wrong exact rectangular planar boundary")
    check(set(rings)==set(ref_rings),"missing/spurious plane port or cap")
    expected2=2*ar
    for (c,r),edges in rings.items():
        check(len(edges)>=3 and len({a for a,b,d in edges})==len(edges) and
              {a for a,b,d in edges}=={b for a,b,d in edges},"bad planar ring chain")
        check(abs(sum(d for a,b,d in edges)-ref_rings[c,r]*tau)<1e-6,"wrong planar ring degree")
        area=sum((a[0]-c[0])*(b[1]-c[1])-(a[1]-c[1])*(b[0]-c[0]) for a,b,d in edges)
        # Degree, radial range and chord jointly bound this faceted circle.
        check(pi*max(0,r-CHORD)**2 <= abs(area)/2 <= pi*(r+Q)**2,"planar circular area outside shell")
        expected2+=area
    check(expected2==area2,"planar oriented projected exact area mismatch")
    return worst

def curved(tris,pts,s):
    k="xyz".index(s["axis"]); i,j=cyclic(k)
    c=s["center_um"]; z0=c[k]; z1=z0+s["length_um"]
    n=s["normal"]; slope=(s["end_radius_um"]-s["radius_um"])/s["length_um"]
    angles={}; oriented=Counter()
    worst=0.
    for face in tris:
        for v in face:
            if v in angles:continue
            p=pts[v]; r=radius_at(s,p[k])
            x,y=p[i]-c[i],p[j]-c[j]
            check(z0<=p[k]<=z1 and abs(hypot(x,y)-r)<=Q,"round vertex off independent radial/axial locus")
            angles[v]=atan2(y,x)
        a,b,d=face
        d1=(angles[b]-angles[a]+pi)%tau-pi
        d2=(angles[d]-angles[a]+pi)%tau-pi
        za,zb,zd=[pts[v][k] for v in face]
        check(n*(d1*(zd-za)-d2*(zb-za))>0,"round parameter triangle folded or degenerate")
        span=max(0.,d1,d2)-min(0.,d1,d2)
        e=max(radius_at(s,z) for z in (za,zb,zd))*(1-cos(span/2)) + Q*sqrt(1+slope*slope)
        check(span<pi and e<=CHORD,"curved patch chord exceeds 50 um")
        worst=max(worst,e)
        for x,y in ((a,b),(b,d),(d,a)):oriented[x,y]+=1
    rings=defaultdict(list)
    for (a,b),cnt in oriented.items():
        if cnt==oriented[b,a]:
            check(cnt==1,"multiply covered round patch")
            continue
        za,zb=pts[a][k],pts[b][k]
        check(cnt==1 and not oriented[b,a] and za==zb and za in (z0,z1),"open/bridged curved surface")
        d=(angles[b]-angles[a]+pi)%tau-pi
        sign=n if za==z0 else -n
        check(sign*d>0,"curved boundary orientation")
        rings[za].append((a,b,d))
    check(set(rings)=={z0,z1},"missing curved end ring")
    for z,rows in rings.items():
        check(len(rows)>=3 and len({a for a,b,d in rows})==len(rows) and
              {a for a,b,d in rows}=={b for a,b,d in rows} and
              abs(sum(d for a,b,d in rows)-(n if z==z0 else -n)*tau)<1e-6,
              "curved surface does not cover full station ring once")
    return worst

def triple(a,b,c):
    return (a[0]*(b[1]*c[2]-b[2]*c[1])+a[1]*(b[2]*c[0]-b[0]*c[2])+a[2]*(b[0]*c[1]-b[1]*c[0]))

def fan(faces,n):
    directed=set()
    links=[{} for _ in range(n)]
    for a,b,c in faces:
        for u,v,w in ((a,b,c),(b,c,a),(c,a,b)):
            check((u,v) not in directed and v not in links[u],"triangle duplication or nonmanifold edge")
            directed.add((u,v)); links[u][v]=w
    check(all((v,u) in directed for u,v in directed),"open or misoriented mesh edge")
    for link in links:
        check(len(link)>=3,"vertex unused or nonmanifold")
        start=next(iter(link)); v=start; seen=0
        while True:
            v=link.get(v)
            seen+=1
            if v==start or v is None or seen>len(link):break
        check(v==start and seen==len(link),"split mesh vertex fan")


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])

def sub(a,b):
    return tuple(x-y for x,y in zip(a,b))

def bbox(points):
    axes=tuple(zip(*points))
    return tuple(min(a) for a in axes)+tuple(max(a) for a in axes)

def boxes_overlap(a,b):
    return all(a[i]<=b[i+3] and b[i]<=a[i+3] for i in range(3))

def triangles_disjoint(p,q):
    # Integer separating axis theorem. Coplanar triangles also need the
    # in-plane edge normal axes; inclusive contact is never suppressed.
    ea=[sub(p[(i+1)%3],p[i]) for i in range(3)]
    eb=[sub(q[(i+1)%3],q[i]) for i in range(3)]
    na=cross(ea[0],ea[1]); nb=cross(eb[0],eb[1])
    check(any(na) and any(nb),"zero-area 3D triangle")
    axes=[na,nb] + [cross(x,y) for x in ea for y in eb]
    if not any(cross(na,nb)):
        axes.extend(cross(na,x) for x in (*ea,*eb))
    for x,y,z in axes:
        a=[x*v[0]+y*v[1]+z*v[2] for v in p]
        b=[x*v[0]+y*v[1]+z*v[2] for v in q]
        if max(a)<min(b) or max(b)<min(a):
            return True
    return False

def intersections(faces,pts,patch_indices):
    # Bounded exact sweep via a median split on the largest centroid span.
    # Every overlapping pair is considered once; bad pathological overlap
    # cannot make this checker unbounded.
    vertices=[tuple(pts[v] for v in f) for f in faces]
    bounds=[bbox(p) for p in vertices]
    centers=[tuple(b[i]+b[i+3] for i in range(3)) for b in bounds]
    def node(ids):
        b=tuple(min(bounds[i][k] for i in ids) for k in range(3))+tuple(
            max(bounds[i][k] for i in ids) for k in range(3,6))
        if len(ids)<=12:
            return b,len(ids),None,None,ids
        a=max(range(3),key=lambda k:max(centers[i][k] for i in ids)-min(centers[i][k] for i in ids))
        ix=sorted(ids,key=lambda i:centers[i][a]); mid=len(ix)//2
        return b,len(ids),node(ix[:mid]),node(ix[mid:]),None
    check_count=0
    def leaf(a,b):
        nonlocal check_count
        for i,j in (combinations(a,2) if a is b else ((i,j) for i in a for j in b)):
            check_count+=1
            check(check_count<=2_000_000,"mesh nonadjacent intersection candidate budget")
            if not boxes_overlap(bounds[i],bounds[j]):
                continue
            if patch_indices[i]>=0 and patch_indices[i]==patch_indices[j]:
                # Exact injective planar coverage was established separately.
                continue
            if any(v in faces[j] for v in faces[i]):
                # Legal topological adjacency; dedicated face orientation and
                # fan checks already control the vertex/edge equivalence class.
                continue
            check(triangles_disjoint(vertices[i],vertices[j]),"nonadjacent triangle intersection")
    def sweep(a,b):
        if not boxes_overlap(a[0],b[0]):return
        if a[4] is not None and b[4] is not None:
            leaf(a[4],b[4])
        elif a is b:
            sweep(a[2],a[2]);sweep(a[2],a[3]);sweep(a[3],a[3])
        elif b[4] is not None or (a[4] is None and a[1]>=b[1]):
            sweep(a[2],b); sweep(a[3],b)
        else:
            sweep(a,b[2]); sweep(a,b[3])
    tree=node(list(range(len(faces))))
    sweep(tree,tree)

def area_box(t,pts,k):
    i,j=cyclic(k)
    us={p for f in t for p in f}
    x,y=([pts[p][d] for p in us] for d in (i,j))
    return (max(x)-min(x)+2*Q)*(max(y)-min(y)+2*Q)

def cap_shell(s):
    h=s["length_um"]; a,b=s["radius_um"],s["end_radius_um"]
    e=Fraction(CHORD)+Fraction(abs(b-a)*Q,h)
    # All approved radii >=500 um and slopes <=1 (90-degree included).
    check(min(a,b)>e,"unsupported cone shell")
    return PI_HIGH*(2*e*(a+b)*h+2*Q*(max(a,b)+e)**2)

def wire(v):
    return str(v.numerator)+"/"+str(v.denominator)

def certify(decoded,plan,approved):
    check(type(decoded) is dict and set(decoded)=={"schema_version","unit","coordinate_frame","concept_sha256","parts"}
          and type(decoded["schema_version"]) is int and decoded["schema_version"]==1
          and decoded["unit"]=="um" and decoded["coordinate_frame"]=="right-handed z-up"
          and decoded["concept_sha256"]==approved,"mesh header or concept identity")
    refs=plan["components"]
    check(type(decoded["parts"]) is list and len(decoded["parts"])==len(refs),"mesh component inventory")
    total_v=total_t=0; result={}
    for pid,row in zip(sorted(refs),decoded["parts"]):
        check(type(row) is dict and set(row)=={"part_id","vertices_um","triangles","patches"} and row["part_id"]==pid,
              "mesh component row")
        vertices,triangles,patches=(row[k] for k in ("vertices_um","triangles","patches"))
        check(type(vertices) is list and 4<=len(vertices)<=8192 and type(triangles) is list and
              4<=len(triangles)<=16384 and type(patches) is list and 3<=len(patches)<=512,"mesh component budget")
        total_v+=len(vertices); total_t+=len(triangles)
        check(total_v<=32768 and total_t<=65536,"mesh assembly budget")
        check(all(type(v) is list and len(v)==3 and all(type(x) is int and 0<=x<=8192000 for x in v) for v in vertices),
              "noncanonical mesh coordinates")
        pts=[tuple(v) for v in vertices]
        check(pts==sorted(set(pts)),"mesh vertices not unique/canonical")
        check(all(type(v) is list and len(v)==3 and all(type(x) is int and 0<=x<len(pts) for x in v)
                  and len(set(v))==3 and v[0]==min(v) for v in triangles),"mesh triangle indices/order")
        fan(triangles,len(pts))
        volume6=sum(triple(*(pts[x] for x in f)) for f in triangles)
        check(volume6>0,"nonpositive signed mesh volume")
        c=refs[pid]
        dims=c["finished_bounds_um"]
        obs=[min(p[k] for p in pts) for k in range(3)]+[max(p[k] for p in pts) for k in range(3)]
        check(all(abs(a-b)<= (CHORD if c["kind"]=="pin" else Q) for a,b in zip(dims,obs)),"mesh finished bounds differ")
        roundrefs=list(round_surfaces(c)); roundset=dict((tag(t,s),s) for t,s in roundrefs)
        areas,outlines,rings=planar_reference(c,roundrefs)
        expected=set(areas)|set(rings)|set(roundset)
        cursor=0; prior=""; seen=set(); worst=0.; allowance=Fraction(); labels=[]
        for ix,p in enumerate(patches):
            check(type(p) is dict and set(p)=={"patch_id","type","surface","triangle_start","triangle_count"} and
                  p["patch_id"]==f"p{ix:04d}" and type(p["type"]) is str and type(p["surface"]) is dict and
                  type(p["triangle_start"]) is int and p["triangle_start"]==cursor and type(p["triangle_count"]) is int and
                  1<=p["triangle_count"]<=len(triangles)-cursor,"mesh patch inventory/ranges")
            t,s=p["type"],p["surface"]
            key=tag(t,s)
            check(prior<key and key in expected,"unexpected patch descriptor")
            prior=key;seen.add(key)
            end=cursor+p["triangle_count"]; f=triangles[cursor:end]; cursor=end
            check(f==sorted(f),"mesh triangle canonical order")
            labels.extend([ix if t=="plane" else -1]*len(f))
            if t=="plane":
                worst=max(worst,planar(f,pts,s,key,areas[key],outlines[key],rings[key]))
                allowance+=2*Q*area_box(f,pts,"xyz".index(s["axis"]))
            else:
                descriptor=roundset[key]
                worst=max(worst,curved(f,pts,descriptor))
                allowance+=cap_shell(descriptor)
        check(seen==expected and cursor==len(triangles),"missing expected patch or unbound triangles")
        intersections(triangles,pts,labels)
        a,num,den=map(int,c["volume"])
        b=Fraction(num,den)
        lo,hi=sorted((a+b*PI_LOW,a+b*PI_HIGH))
        actual=Fraction(volume6,6)
        check(lo-allowance<=actual<=hi+allowance,"mesh volume exceeds derived bound")
        result[pid]={"vertices":len(vertices),"triangles":len(triangles),"patches":len(patches),
                     "max_deviation_um":worst,"mesh_volume_um3":[str(actual.numerator),str(actual.denominator)],
                     "cad_volume_um3":[wire(lo),wire(hi)],"allowed_volume_difference_um3":wire(allowance)}
    return {"deflection_um":15,"chord_limit_um":CHORD,"quantization_um":1,"vertices":total_v,
            "triangles":total_t,"components":result}

def assess_reference(serialized,reference):
    # OCC may choose different interior diagonals after native serialization.
    # Both independently certified triangulations must have identical oriented
    # analytic descriptors and independently proven planar boundary loops and
    # full curved rings. No equality of faceting topology/bytes is assumed.
    signature=lambda rows:[(r["part_id"],[tag(p["type"],p["surface"]) for p in r["patches"]])
                            for r in rows]
    check(signature(serialized)==signature(reference),"mesh lacks a matching native surface or boundary loop")
