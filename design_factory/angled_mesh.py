"""Independent v7/v8 planar mesh certificate.

The reference is the analytic partition of the finished solid into prism
cells. Oriented internal faces and their edge intervals cancel, independently
of the native face roster or tessellation. For each surviving plane match
the oriented projected boundary, including all holes and disconnected areas.
Orientation of *every* triangle and the matched boundary give unit coverage
by the planar winding identity; equivalent total volume alone cannot pass.
"""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations
from math import ceil, fsum, sqrt

from .angled_oracle import bounds, quantity
from .practical_mesh import cross, fan, intersections, sub, triple

# Numerical coincidence only for reference expressions evaluated in double.
# World coordinates <= 4.096e6 µm, reference input interval <= 1e-4 µm,
# and short physical edges are independently rejected by the solid contract.
REF = 0.0002
# 1 µm is the actual quantization bound independently checked by FreeCAD.
FIT = 1 + REF
WORLDMAX = 4096000
MAX_V = 4096
MAX_T = 16384


def need(ok, why):
    if not ok:
        raise ValueError(why)


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def scale(a,k):
    return tuple(x*k for x in a)


def norm(a):
    return sqrt(dot(a,a))


def distance_from_line(d,u):
    return norm(cross(d,u))


def edges(poly):
    return zip(poly,poly[1:]+poly[:1])


def native_number(q):
    lo,hi = bounds(q)
    need(hi-lo<=Fraction(1,10000),"analytic mesh reference interval too wide")
    return float((lo+hi)/2)


def world(part,point):
    return tuple(native_number(part["origin"][i]+sum(
        part["axes"][k][i]*point[k] for k in range(3))) for i in range(3))


def cell_faces(part,cell):
    """Analytic, outward geometric prism faces in the frozen world frame."""
    axis = cell["axis"]
    others = [i for i in range(3) if i!=axis]
    def point(uv,height):
        p = [None]*3
        p[axis] = height
        p[others[0]],p[others[1]] = uv
        return world(part,p)
    a,b = [[point(uv,z) for uv in cell["profile"]]
           for z in (cell["start"],cell["start"]+cell["depth"])]
    mid = tuple(fsum(v[i] for v in a+b)/len(a+b) for i in range(3))
    for poly in [a,b]+[[a[j],a[k],b[k],b[j]]
                     for j in range(len(a)) for k in [(j+1)%len(a)]]:
        # The longest normal from a common vertex avoids a sliver fan triangle.
        anchor = poly[0]
        candidates = [cross(sub(x,anchor),sub(y,anchor)) for x,y in combinations(poly[1:],2)]
        n = max(candidates,key=lambda r:dot(r,r))
        length = norm(n)
        need(length>1,"analytic mesh cell face degenerate")
        n = scale(n,1/length)
        if dot(sub(mid,anchor),n)>0:
            poly,n = poly[::-1],scale(n,-1)
        need(all(abs(dot(sub(p,anchor),n))<=REF for p in poly),"nonplanar analytic cell")
        yield poly,n


def line_direction(a,b):
    d = sub(b,a)
    length = norm(d)
    need(length>REF,"zero analytic boundary segment")
    d = scale(d,1/length)
    return d if next(x for x in d if abs(x)>.001)>0 else scale(d,-1)


def add_edges(lines, poly):
    for a,b in edges(poly):
        d = line_direction(a,b)
        matches = [(p,u,ee) for p,u,ee in lines
                   if norm(cross(d,u))*8_192_000<=REF
                   and distance_from_line(sub(a,p),u)<=REF and distance_from_line(sub(b,p),u)<=REF]
        need(len(matches)<=1,"ambiguous analytic boundary line")
        if matches:
            origin,unit,events = matches[0]
        else:
            origin,unit,events = a,d,[]
            lines.append((origin,unit,events))
        events.extend(((dot(sub(a,origin),unit),1),(dot(sub(b,origin),unit),-1)))


def intervals(events,tol):
    """Signed interval coverage with coalesced numerical coincidences."""
    buckets=[]
    for x,n in sorted(events):
        if buckets and x-buckets[-1][0]<=tol:
            p,k=buckets[-1]
            buckets[-1]=p,k+n
        else:
            buckets.append((x,n))
    current=0
    start=None
    out=[]
    for x,n in buckets:
        if not n:
            continue
        if current:
            out.append((start,x,current))
        current+=n
        need(abs(current)<=1,"multiply covered oriented boundary line")
        start=x
    need(not current,"unclosed projected mesh boundary")
    return out


def reference(part):
    groups=[]
    minima=[float("inf")]*3
    maxima=[-float("inf")]*3
    allowance=0.
    for cell in part["stages"][-1]:
        for poly,n in cell_faces(part,cell):
            p=poly[0]
            matches=[g for g in groups if norm(cross(g["normal"],n))*8_192_000<=REF
                     and abs(dot(sub(p,g["anchor"]),g["normal"]))<=REF]
            need(len(matches)<=1,"ambiguous reference plane")
            if not matches:
                matches=[dict(normal=n,anchor=p,lines=[],area=0.)]
                groups.extend(matches)
            g=matches[0]
            partial=fsum(dot(cross(sub(a,p),sub(b,p)),g["normal"])/2 for a,b in edges(poly))
            g["area"]+=partial
            add_edges(g["lines"],poly)
            perimeter=fsum(norm(sub(a,b)) for a,b in edges(poly))
            # Each reference cell facet is convex. A two-sided 2 µm slab
            # enclosing the boundary plus its 2 µm in-plane neighbourhood
            # has volume at most 4*(A+2P+4*pi); pi<4. Summing over *all*
            # cell facets, including cancelled ones, is conservative.
            allowance += 4*(abs(partial)+2*perimeter+16)
            for v in poly:
                for i in range(3):
                    minima[i]=min(minima[i],v[i]); maxima[i]=max(maxima[i],v[i])
    active=[]
    for g in groups:
        g["lines"]=[(p,u,l) for p,u,ee in g["lines"] if (l:=intervals(ee,REF))]
        if g["lines"]:
            need(abs(g["area"])>1,"unsupported opposing reference faces")
            if g["area"]<0:
                g["normal"]=scale(g["normal"],-1)
                g["area"]=-g["area"]
            active.append(g)
        else:
            need(abs(g["area"])<=.1,"analytic internal face did not cancel")
    # Guard against accumulated floating arithmetic and reference enclosures.
    return active,minima+maxima,ceil(allowance*1.0000001+1)


def verify_plane(points,triangles,plane):
    n=plane["normal"]
    axis=max(range(3),key=lambda i:abs(n[i]))
    actual=Counter()
    area=[]
    for i,j,k in triangles:
        a,b,c=[points[q] for q in (i,j,k)]
        normal=cross(sub(b,a),sub(c,a))
        w=dot(normal,n)
        need(w>0 and normal[axis]*n[axis]>0,"planar mesh triangle reversed or collapsed")
        area.append(w/2)
        actual.update(((i,j),(j,k),(k,i)))
    projected=defaultdict(list)
    for (i,j),m in actual.items():
        rev=actual[j,i]
        need(m==1 and rev in (0,1),"mesh projected edge multiply used")
        if rev:
            continue
        a,b=points[i],points[j]
        candidates=[]
        for k,(p,u,spans) in enumerate(plane["lines"]):
            pa,pb=sub(a,p),sub(b,p)
            xa,xb=dot(pa,u),dot(pb,u)
            # Distance in the analytic plane; normal distance has already
            # been checked for every triangle vertex.
            v1=sub(pa,scale(n,dot(pa,n)))
            v2=sub(pb,scale(n,dot(pb,n)))
            if (distance_from_line(v1,u)<=FIT and distance_from_line(v2,u)<=FIT and
                    any(lo-FIT<=min(xa,xb)<max(xa,xb)<=hi+FIT and (1 if xb>xa else -1)==s
                        for lo,hi,s in spans)):
                candidates.append((k,xa,xb))
        need(len(candidates)==1,"mesh exterior boundary deviates from analytic face")
        line,a,b=candidates[0]
        projected[line].extend(((a,1),(b,-1)))
    perim=0.
    nseg=0
    for k,(_,_,want) in enumerate(plane["lines"]):
        # Segment coalescence only at REF, not at the geometric fit bound:
        # a small hole/short overlap cannot be intentionally hidden.
        got=intervals(projected[k],REF)
        need(len(got)==len(want) and all(s==t and abs(a-x)<=FIT and abs(b-y)<=FIT
                 for (a,b,s),(x,y,t) in zip(got,want)),"analytic face coverage mismatch")
        perim+=sum(y-x for x,y,_ in want)
        nseg+=len(want)
    need(abs(fsum(area)-plane["area"])<=2*perim+10*nseg,
         "mesh projected face area mismatch")
    # Axis-drop integer projection is one-to-one on the analytic plane.
    # Explicitly check non-neighbour intersections in that plane, even
    # when little quantization errors moved vertices off the exact plane.
    projected_pts=[tuple(0 if k==axis else v for k,v in enumerate(p)) for p in points]
    intersections(triangles,projected_pts,[-1]*len(triangles))



def certify(decoded,plan,approved):
    need(type(decoded) is dict and set(decoded)=={"schema_version","unit","coordinate_frame","concept_sha256","parts"}
         and type(decoded["schema_version"]) is int and decoded["schema_version"]==1
         and decoded["unit"]=="um" and decoded["coordinate_frame"]=="right-handed z-up"
         and decoded["concept_sha256"]==approved,"mesh header or concept identity")
    refs=sorted(plan["parts"],key=lambda p:p["id"])
    need(type(decoded["parts"]) is list and len(decoded["parts"])==len(refs),"mesh component inventory")
    total_v=total_t=0
    results={}
    for part,row in zip(refs,decoded["parts"]):
        need(type(row) is dict and set(row)=={"part_id","vertices_um","triangles"} and
             row["part_id"]==part["id"],"mesh part identity")
        vertices,triangles=row["vertices_um"],row["triangles"]
        need(type(vertices) is list and 4<=len(vertices)<=MAX_V and type(triangles) is list
             and 4<=len(triangles)<=MAX_T,"mesh component budget")
        total_v+=len(vertices); total_t+=len(triangles)
        need(total_v<=MAX_V and total_t<=MAX_T,"mesh assembly budget")
        need(all(type(v) is list and len(v)==3 and all(type(x) is int and 0<=x<=WORLDMAX for x in v)
                 for v in vertices),"mesh vertex wire")
        pts=[tuple(v) for v in vertices]
        need(pts==sorted(set(pts)),"mesh vertex order or repeat")
        need(all(type(t) is list and len(t)==3 and all(type(x) is int and 0<=x<len(pts) for x in t)
                 and len(set(t))==3 and t[0]==min(t) for t in triangles),"mesh triangle wire")
        ix=[tuple(t) for t in triangles]
        need(ix==sorted(set(ix)),"mesh triangle order or repeat")
        fan(ix,len(pts))
        planes,expected_box,allowance=reference(part)
        got_box=[min(p[i] for p in pts) for i in range(3)]+[max(p[i] for p in pts) for i in range(3)]
        need(all(abs(a-b)<=FIT for a,b in zip(got_box,expected_box)),"mesh analytic world envelope mismatch")
        mapped=defaultdict(list)
        labels=[]
        for face in ix:
            p=[pts[k] for k in face]
            area=cross(sub(p[1],p[0]),sub(p[2],p[0]))
            candidates=[k for k,g in enumerate(planes) if dot(area,g["normal"])>0
                        and all(abs(dot(sub(v,g["anchor"]),g["normal"]))<=FIT for v in p)]
            need(len(candidates)==1,"mesh face has no unique oriented analytic plane")
            mapped[candidates[0]].append(face)
            labels.append(candidates[0])
        need(len(mapped)==len(planes),"mesh missing expected face plane")
        for k,g in enumerate(planes):
            verify_plane(pts,mapped[k],g)
        intersections(ix,pts,labels)
        signed=Fraction(sum(triple(*(pts[x] for x in t)) for t in ix),6)
        low,high=bounds(part["volume"])
        need(signed>0 and low-allowance<=signed<=high+allowance,
             "mesh signed volume outside independently bounded face shell")
        results[part["id"]]=dict(vertices=len(pts),triangles=len(ix),planes=len(planes),
            mesh_volume_um3=[str(signed.numerator),str(signed.denominator)],
            cad_volume_um3=quantity(part["volume"]),allowed_volume_difference_um3=allowance)
    return dict(components=results,vertices=total_v,triangles=total_t,
                quantization_um=1,method="analytic-cell-boundary-and-exact-oriented-determinant")
