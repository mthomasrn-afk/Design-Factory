"""Bounded nominal geometry for straight-edge woodworking (concept v1).

Coordinates are µm. Exact rational inputs and derived rational quantities are
never rounded. Radical/transcendental results use directed 24-place rational
enclosures. Mesh quantization and native double conversion are separate steps.
"""
from dataclasses import dataclass
from fractions import Fraction as Q
from itertools import combinations
from math import gcd, isqrt

from .contracts import require, shape
from .stock_contract import FRAME, ID, LABEL, ROTATIONS

MAX = 4_096_000
N = 10**24
ROOT = ("schema_version", "unit", "coordinate_frame", "label", "kind", "specification")
FRAME_COMMON = ("form", "member_width_um", "thickness_um", "material_id", "origin_um")
STOCK_FIELDS = ("part_id", "material_id", "stock_length_um", "stock_width_um",
                "stock_thickness_um", "position_um", "axis_permutation", "grain_axis",
                "cut_family", "ends")
DOVETAIL_FIELDS = ("tail_part_id", "pin_part_id", "tail_material_id", "pin_material_id",
                   "width_um", "tail_thickness_um", "pin_thickness_um", "tail_body_length_um",
                   "pin_body_length_um", "tail_count", "root_width_um", "end_margin_um",
                   "slope_numerator", "slope_denominator", "clearance_um", "origin_um")
DIMS = STOCK_FIELDS[2:5]
ORIENTATIONS = (*ROTATIONS, ["y", "-x", "z"])
CON = "INVALID_ANGLED_CONCEPT"
FRAME_ERR = "INVALID_FRAME_GEOMETRY"
CUT_ERR = "INVALID_END_CUT"
DOVE_ERR = "INVALID_DOVETAIL"
IDENTITY = ((1, 0, 0), (0, 1, 0), (0, 0, 1))


@dataclass(frozen=True)
class Interval:
    """A closed rational interval; nonexact operations round out, not in."""
    lo: Q
    hi: Q

    def __float__(self):
        return float((self.lo + self.hi) / 2)

    def __neg__(self):
        return Interval(-self.hi, -self.lo)

    def __add__(self, b):
        l, h = bounds(b)
        return enclosure(self.lo+l, self.hi+h)

    __radd__ = __add__

    def __sub__(self, b):
        return self + (-b)

    def __rsub__(self, b):
        return -self + b

    def __mul__(self, b):
        l, h = bounds(b)
        v = (self.lo*l, self.lo*h, self.hi*l, self.hi*h)
        return enclosure(min(v), max(v))

    __rmul__ = __mul__

    def __truediv__(self, b):
        l, h = bounds(b)
        require(l*h > 0, "ANGLED_UNCERTAIN_DIVISOR")
        # Enclose the quotient once. Rounding an intermediate reciprocal
        # magnifies its absolute error when multiplied by long stock edges.
        # The denominator has one sign, so extrema occur at endpoint ratios.
        v = (self.lo/l, self.lo/h, self.hi/l, self.hi/h)
        return enclosure(min(v), max(v))

    def __rtruediv__(self, b):
        return Interval(Q(b), Q(b)) / self


def bounds(q):
    return (q.lo, q.hi) if isinstance(q, Interval) else (Q(q), Q(q))


def enclosure(lo, hi):
    require(lo <= hi, "ANGLED_INTERVAL_ORDER")
    if lo == hi:
        return Q(lo)
    return Interval(Q((lo*N).__floor__(), N), Q((hi*N).__ceil__(), N))


def sqroot(q):
    l, h = bounds(q)
    require(l >= 0, "ANGLED_UNCERTAIN_RADICAL")
    if l == h:
        a, b = isqrt(l.numerator), isqrt(l.denominator)
        if a*a == l.numerator and b*b == l.denominator:
            return Q(a, b)
    a, b = (isqrt((v.numerator*N*N)//v.denominator) for v in (l,h))
    return Interval(Q(a,N),Q(b+1,N))


def exact(n):
    n = Q(n)
    return {"numerator": n.numerator, "denominator": n.denominator}


def quantity(q):
    if isinstance(q, Interval):
        return {"lo": exact(q.lo), "hi": exact(q.hi), "method":"outward-rational-24"}
    return exact(q)


def _angle_small(x):
    """Alternating atan series on [0,1/2], 48 terms, next-term enclosure."""
    assert 0 <= x <= Q(1,2)
    z = enclosure(x, x)
    y = z*z
    t = z
    lo, hi = Q(0), Q(0)
    for k in range(48):
        a, b = bounds(t / (2*k+1))
        lo, hi = (lo+a, hi+b) if not k%2 else (lo-b, hi-a)
        # Round recurring powers out to bound rational denominator growth.
        a, b = bounds(t*y)
        t = Interval(Q((a*N).__floor__(),N), Q((b*N).__ceil__(),N))
    return enclosure(lo, hi + bounds(t)[1]/97)


PI = 16*_angle_small(Q(1,5))-4*_angle_small(Q(1,239))


def _atan_point(x):
    if x < 0:
        return -_atan_point(-x)
    if x > 1:
        return PI/2-_atan_point(1/x)
    if x > Q(1,2):
        return PI/4+_atan_point((x-1)/(x+1))
    return _angle_small(x)


def degrees(y,x):
    ylo,yhi = bounds(y)
    xlo,xhi = bounds(x)
    if xlo == xhi == 0:
        require(ylo > 0 or yhi < 0, "ANGLED_UNCERTAIN_ANGLE")
        return Q(90 if ylo>0 else -90)
    require(xlo*xhi>0, "ANGLED_UNCERTAIN_ANGLE")
    if ylo == yhi == 0 and xlo > 0:
        return Q(0)
    if xhi < 0:
        require(ylo>0, "ANGLED_UNCERTAIN_ANGLE")
        return 180-degrees(y,-x)
    l,h=bounds(y/x)
    val=enclosure(bounds(_atan_point(l))[0],bounds(_atan_point(h))[1])*180/PI
    require(bounds(val)[1]-bounds(val)[0]<=Q(1,100000),"ANGLED_UNCERTAIN_ANGLE")
    return val


def check_grid(x, lo=0, hi=MAX, reason=CON):
    require(type(x) is int and lo <= x <= hi and x%10 == 0, reason)
    return Q(x)


def vector(v,n,lo=0):
    require(type(v) is list and len(v)==n,CON)
    return tuple(check_grid(x,lo=lo) for x in v)


def token(x):
    require(type(x) is str and ID.fullmatch(x),"INVALID_ANGLED_ID")
    return x


def sub(a,b):
    return tuple(x-y for x,y in zip(a,b))


def cross(a,b):
    return a[0]*b[1]-a[1]*b[0]


def dot(a,b):
    return sum(x*y for x,y in zip(a,b))


def area(vertices):
    o=vertices[0]
    return Q(1,2)*sum(cross(sub(a,o),sub(b,o)) for a,b in zip(vertices[1:],vertices[2:]))


def norm(v):
    return sqroot(dot(v,v))


def _positive(q):
    return bounds(q)[0]>0


def _nonnegative(q):
    return bounds(q)[0]>=0


def _select(rows, maximum):
    results=[bounds(r) for r in rows]
    key=max if maximum else min
    return enclosure(key(v[0] for v in results),key(v[1] for v in results))


def _raw_bounds(p):
    return tuple(tuple(p["origin"][j]+sum(_select((0,p["axes"][i][j]*p["size"][i]), high)
                                          for i in range(3)) for high in (False,True))
                 for j in range(3))


def _polygon(profile):
    # Shared endpoints in the construction are identical, including square ends.
    compact=[]
    for point in profile:
        if not compact or point!=compact[-1]:
            compact.append(point)
    if len(compact)>1 and compact[-1]==compact[0]:
        compact.pop()
    return tuple(compact)


def _prism(profile,axis,start,depth,id=None):
    p=_polygon(profile)
    require(len(p)>=3 and _positive(area(p)) and _positive(depth),"ANGLED_EMPTY_PRISM")
    out={"profile":p,"axis":axis,"start":start,"depth":depth}
    if id is not None:
        out["id"]=id
    return out


def _raw(size):
    l,w,t=size
    return _prism(((0,0),(l,0),(l,w),(0,w)),2,0,t)


def _part(id,material,grain,origin,axes,size,cuts,stages,volume,features,dimensions):
    p=dict(id=id,material=material,grain=grain,origin=origin,axes=axes,size=size,cuts=cuts,
           stages=stages,volume=volume,features=features,dimensions=dimensions)
    p["raw_bounds"]=_raw_bounds(p)
    require(all(_nonnegative(l) and _nonnegative(MAX-h) for l,h in p["raw_bounds"]),
            "ANGLED_WORLD_ENVELOPE")
    require(all(_nonnegative(s-5000) and _nonnegative(MAX-s)
                and bounds(s)[1]-bounds(s)[0]<=Q(1,10000) for s in size),
            "ANGLED_STOCK_ENVELOPE")
    require(_positive(volume),"ANGLED_EMPTY_SOLID")
    return p


def _stock_stage(size,axis,lower,upper):
    w=size[1 if axis==2 else 2]
    return _prism(((lower[0],0),(upper[0],0),(upper[1],w),(lower[1],w)),
                  axis,0,size[axis])


def _end_cuts(size,axis,lower,upper):
    l=size[0]
    w=size[1 if axis==2 else 2]
    clip=(((0,0),(lower[0],0),(lower[1],w),(0,w)),
          ((upper[0],0),(l,0),(l,w),(upper[1],w)))
    stages=[[_raw(size)]]
    cuts=[]
    a=(0,0); b=(l,l)
    for j,(profile,intercepts,id) in enumerate(zip(clip,(lower,upper),("min-end","max-end"))):
        if all(v==((0,l)[j]) for v in intercepts):
            continue
        cuts.append(_prism(profile,axis,0,size[axis],id))
        if j==0:
            a=lower
        else:
            b=upper
        stages.append([_stock_stage(size,axis,a,b)])
    return cuts,stages


def _end_feature(id,family,a,b,extent):
    lo=_select((a,b),False)
    hi=_select((a,b),True)
    return dict(id=id,kind=family,reference_face="w_min" if family=="miter" else "t_min",
                retained_side="positive-x" if id=="min-end" else "negative-x",
                at_zero_um=a,at_max_um=b,
                short_point_um=hi if id=="min-end" else lo,
                long_point_um=lo if id=="min-end" else hi,
                angle_deg=degrees(b-a,extent),tool_access="not_assessed")


def _aligned_axes(rotation):
    return tuple(tuple((-1 if field.startswith("-") else 1) if field[-1]==a else 0
                       for a in "xyz") for field in rotation)


def _pair(a,b,kind="independent",**data):
    return dict(first=a,second=b,kind=kind,nominal_intersection_um3=Q(0),**data)


def _straight(s):
    shape(s,("parts",),CON)
    rows=s["parts"]
    require(type(rows) is list and 1<=len(rows)<=16,"ANGLED_PART_LIMIT")
    parts=[]
    ids=set()
    for r in rows:
        shape(r,STOCK_FIELDS,CON)
        pid=token(r["part_id"]); material=token(r["material_id"])
        require(pid not in ids,"DUPLICATE_PART_ID")
        ids.add(pid)
        size=tuple(check_grid(r[k],5000) for k in DIMS)
        origin=vector(r["position_um"],3)
        perm=r["axis_permutation"]
        require(type(perm) is list and perm in ORIENTATIONS,"INVALID_ORIENTATION")
        require(r["grain_axis"]==perm[0].lstrip("-"),"INVALID_GRAIN")
        family=r["cut_family"]
        require(family in ("miter","bevel"),CUT_ERR)
        axis=2 if family=="miter" else 1
        extent=size[3-axis]
        shape(r["ends"],("min","max"),CUT_ERR)
        ends=[]
        features=[]
        for e in ("min","max"):
            end=r["ends"][e]
            shape(end,("at_zero_um","at_max_um"),CUT_ERR)
            a,b=(check_grid(end[k],0,size[0],CUT_ERR) for k in ("at_zero_um","at_max_um"))
            require(_nonnegative(extent*(2+sqroot(3))-abs(b-a)),CUT_ERR)
            ends.append((a,b))
            features.append(_end_feature(e+"-end",family,a,b,extent))
        low,high=ends
        lengths=tuple(b-a for a,b in zip(low,high))
        require(min(lengths)>=5000,CUT_ERR)
        cuts,stages=_end_cuts(size,axis,low,high)
        retained=sum(lengths)/2*size[1]*size[2]
        parts.append(_part(pid,material,r["grain_axis"],origin,_aligned_axes(perm),size,
                           cuts,stages,retained,features,{"end_edge_0_um":lengths[0],
                                                        "end_edge_1_um":lengths[1]}))
    parts.sort(key=lambda p:p["id"])
    pairs=[]
    for a,b in combinations(parts,2):
        require(any(_nonnegative(c-h) or _nonnegative(l-d) for (l,h),(c,d)
                    in zip(a["raw_bounds"],b["raw_bounds"])), "ANGLED_RAW_INTERSECTION")
        pairs.append(_pair(a["id"],b["id"]))
    return parts,{"pairs":pairs}


def _regular(s,l):
    # The tables close by exact symbolic cancellation (including radical
    # coefficients), not by testing whether a numerical sum could be zero.
    tables={
      3:((2,0,0,0),(-1,0,0,1),(-1,0,0,-1)),
      4:((2,0,0,0),(0,0,2,0),(-2,0,0,0),(0,0,-2,0)),
      6:((2,0,0,0),(1,0,0,1),(-1,0,0,1),(-2,0,0,0),(-1,0,0,-1),(1,0,0,-1)),
      8:((2,0,0,0),(0,1,0,1),(0,0,2,0),(0,-1,0,1),(-2,0,0,0),
         (0,-1,0,-1),(0,0,-2,0),(0,1,0,-1)),
    }
    table=tables[s]
    assert all(sum(row[j] for row in table)==0 for j in range(4))
    radical=sqroot(2 if s==8 else 3)
    assert all(a*a+c*c+(b*b+d*d)*(2 if s==8 else 3)==4 and a*b+c*d==0 for a,b,c,d in table)
    def ev(a,b):
        return (a if not b else a+b*radical)*Q(1,2)
    u=[(ev(a,b),ev(c,d)) for a,b,c,d in table]
    vertices=[]
    acc=[0]*4
    for row in table:
        vertices.append((l*ev(*acc[:2]),l*ev(*acc[2:])))
        acc=[a+b for a,b in zip(acc,row)]
    tangent={3:sqroot(3),4:Q(1),6:1/sqroot(3),8:sqroot(2)-1}[s]
    return vertices,u,Q(360,s),tangent


def _rectangle_xy(p):
    return [tuple(p["origin"][k]+i*p["size"][0]*p["axes"][0][k]+
                  j*p["size"][1]*p["axes"][1][k] for k in range(2))
            for i,j in ((0,0),(0,1),(1,0),(1,1))]


def _raw_disjoint_xy(a,b):
    # Project differences from each rectangle's own origin. Exact zeros
    # for local axis orthogonality need not emerge from interval arithmetic.
    def separating(p,q):
        for i,axis in enumerate(p["axes"][:2]):
            v=[dot(sub(c,p["origin"][:2]),axis[:2]) for c in _rectangle_xy(q)]
            if _nonnegative(_select(v,False)-p["size"][i]) or _nonnegative(-_select(v,True)):
                return True
        return False
    return separating(a,b) or separating(b,a)


def _frame(s):
    require(type(s) is dict,CON)
    form=s.get("form")
    require(form in ("regular","explicit_convex"),FRAME_ERR)
    shape(s,(*FRAME_COMMON,*(
        ("sides","outer_side_um","first_edge_direction") if form=="regular" else ("vertices_um",))),CON)
    w=check_grid(s["member_width_um"],5000,200000,FRAME_ERR)
    t=check_grid(s["thickness_um"],5000,100000,FRAME_ERR)
    material=token(s["material_id"])
    placement=vector(s["origin_um"],3)
    if form=="regular":
        n=s["sides"]
        require(type(n) is int and n in (3,4,6,8) and s["first_edge_direction"]=="+X",FRAME_ERR)
        l=check_grid(s["outer_side_um"],20000,MAX,FRAME_ERR)
        vertices,axes,angle,tangent=_regular(n,l)
        lengths=[l]*n
        turn=[angle]*n
        offsets=[w*tangent]*n
        proof="regular-symbolic-direction-closure"
    else:
        rows=s["vertices_um"]
        require(type(rows) is list and 3<=len(rows)<=12,FRAME_ERR)
        vertices=[vector(v,2,-MAX) for v in rows]
        n=len(vertices)
        require(len(set(vertices))==n and vertices[0]==min(vertices),FRAME_ERR)
        edges=[sub(b,a) for a,b in zip(vertices,vertices[1:]+vertices[:1])]
        # A strict supporting half-plane for every edge proves simple convex
        # CCW order without trusting local turns (which admit star traversals).
        for i,(a,e) in enumerate(zip(vertices,edges)):
            require(all(cross(e,sub(c,a))>0 for j,c in enumerate(vertices)
                        if j not in (i,(i+1)%n)),FRAME_ERR)
        lengths=[norm(e) for e in edges]
        axes=[tuple(v/l for v in e) for e,l in zip(edges,lengths)]
        turn=[]; offsets=[]
        for i,b in enumerate(edges):
            a=edges[i-1]
            d,c=dot(a,b),cross(a,b)
            turn.append(degrees(c,d))
            require(_positive(turn[-1]-15) and _positive(150-turn[-1]),FRAME_ERR)
            offsets.append(w*c/(lengths[i-1]*lengths[i]+d))
        proof="explicit-strict-supporting-halfplanes"
    ox=_select([p[0] for p in vertices],False)
    oy=_select([p[1] for p in vertices],False)
    # Translation is definitionally shared by all endpoints of all parts.
    vertices=[(x-ox,y-oy) for x,y in vertices]
    require(all(_nonnegative(MAX-z) for v in vertices for z in v),FRAME_ERR)
    normals=[(-y,x) for x,y in axes]
    interior=[tuple(v[k]+off*u[k]+w*nv[k] for k in range(2))
              for v,off,u,nv in zip(vertices,offsets,axes,normals)]
    # I_i is intersection of the previous/current offset lines
    # algebraically: t=w*tan(theta/2)=w*sin(theta)/(1+cos(theta)).
    # Check strictly off other supporting lines. With noncollapsed edges,
    # this proves the inset is convex, nested, and each radial seam partitions
    # the ring. Adjacent sides use identical seam endpoints by construction.
    for i,p in enumerate(interior):
        require(all(_positive(dot(sub(p,v),nv)-w) for j,(v,nv) in
                    enumerate(zip(vertices,normals)) if j not in (i,(i-1)%n)),FRAME_ERR)
    parts=[]; inner_lengths=[]; seams=[]
    for i,(o,u,nv,l) in enumerate(zip(vertices,axes,normals,lengths)):
        j=(i+1)%n
        a,b=offsets[i],offsets[j]
        inside=l-a-b
        require(_nonnegative(l-20000) and _nonnegative(inside-5000),FRAME_ERR)
        inner_lengths.append(inside)
        size=(l,w,t)
        wp=(o[0]+placement[0],o[1]+placement[1],placement[2])
        rot=((*u,0),(*nv,0),(0,0,1))
        cuts,stages=_end_cuts(size,2,(0,a),(l,l-b))
        features=[dict(id="min-end",kind="miter",at_zero_um=Q(0),at_max_um=a,
                       short_point_um=a,long_point_um=Q(0),angle_deg=turn[i]/2,
                       reference_face="w_min",retained_side="positive-x",tool_access="not_assessed"),
                  dict(id="max-end",kind="miter",at_zero_um=l,at_max_um=l-b,
                       short_point_um=l-b,long_point_um=l,angle_deg=-turn[j]/2,
                       reference_face="w_min",retained_side="negative-x",tool_access="not_assessed")]
        # Inside/outside edge trapezoid area, independent shoelace below.
        v=(inside+l)*w*t/2
        pid=f"member-{i+1:02d}"
        parts.append(_part(pid,material,"l",wp,rot,size,cuts,stages,v,features,
                           {"outer_edge_um":l,"inner_edge_um":inside}))
        seams.append(dict(part=pid,neighbor=f"member-{(i-1)%n+1:02d}",outer=o,inner=interior[i],
                          area_um2=norm(sub(interior[i],o))*t,exterior_deg=turn[i],
                          interior_deg=180-turn[i]))
    pairs=[]
    for (i,a),(j,b) in combinations(enumerate(parts),2):
        adj=j==i+1 or (i==0 and j==n-1)
        if not adj:
            require(_raw_disjoint_xy(a,b),"ANGLED_RAW_INTERSECTION")
        pairs.append(_pair(a["id"],b["id"],"miter-seam" if adj else "independent"))
    ring=area(vertices)-area(interior)
    sum_area=sum(p["volume"] for p in parts)/t
    # Exact equality for rational designs; interval compatibility accompanies
    # the supporting-halfplane / shared-seam partition proof above.
    low,high=bounds(ring-sum_area)
    require(low<=0<=high and high-low<=Q(1,1000),"ANGLED_RING_PARTITION")
    return parts,dict(pairs=pairs,seams=seams,outer_vertices_um=vertices,inner_vertices_um=interior,
                      inner_lengths_um=inner_lengths,ring_area_um2=ring,ring_volume_um3=ring*t,
                      closure=proof,partition="offset-halfplanes-with-shared-seams")


def _bands_cells(l,d,w,z,start,filled,common):
    """Independent disjoint prism decomposition at the current cut stage."""
    rows=[]
    if common is not None:
        rows.append(common)
    for r0,r1,t0,t1 in filled:
        if r1==r0 and t1==t0:
            continue
        rows.append(_prism(((l,r0),(l+d,t0),(l+d,t1),(l,r1)),2,start,z))
    return rows


def _complement(bands,w):
    r=t=Q(0)
    out=[]
    for r0,r1,t0,t1 in bands:
        out.append((r,r0,t,t0))
        r,t=r1,t1
    return out+[(r,w,t,w)]


def _dovetail(s):
    shape(s,DOVETAIL_FIELDS,DOVE_ERR)
    tid,pid,tm,pm=(token(s[k]) for k in DOVETAIL_FIELDS[:4])
    require(tid!=pid,"DUPLICATE_PART_ID")
    w,t,d,l,p=(check_grid(s[k],lo,MAX,DOVE_ERR)
               for k,lo in zip(DOVETAIL_FIELDS[4:9],(5000,5000,5000,20000,20000)))
    n=s["tail_count"]
    require(type(n) is int and 1<=n<=8,DOVE_ERR)
    r=check_grid(s["root_width_um"],5000,w,DOVE_ERR)
    m=check_grid(s["end_margin_um"],3000,w,DOVE_ERR)
    pn,qd=s["slope_numerator"],s["slope_denominator"]
    require(type(pn) is int and type(qd) is int and 1<=pn<=qd<=MAX and gcd(pn,qd)==1,
            DOVE_ERR)
    slope=Q(pn,qd)
    require(Q(1,12)<=slope<=Q(1,4),DOVE_ERR)
    c=check_grid(s["clearance_um"],0,500,DOVE_ERR)
    origin=vector(s["origin_um"],3)
    require(n!=1 or 2*m+r==w,DOVE_ERR)
    pitch=(w-2*m-r)/(n-1) if n>1 else Q(0)
    bands=[(m+i*pitch,m+i*pitch+r,m+i*pitch-d*slope,m+i*pitch+r+d*slope) for i in range(n)]
    slots=[(a-c,b+c,e-c,f+c) for a,b,e,f in bands]
    gaps=_complement(slots,w)
    require(all(b-a>=3000 and f-e>=3000 for a,b,e,f in gaps),DOVE_ERR)
    tail_gaps=_complement(bands,w)
    tail_size=(l+d,w,t); pin_size=(d,w,t+p)
    tail_base=_prism(((0,0),(l,0),(l,w),(0,w)),2,0,t)
    pin_base=_prism(((0,0),(d,0),(d,w),(0,w)),2,t,p)
    normal_gap=c/sqroot(1+slope*slope)
    flank_area=d*sqroot(1+slope*slope)*t
    def branch(cut_bands,offset,base,size,tag):
        cuts=[]
        stages=[[_raw(size)]]
        for i,(a,b,e,f) in enumerate(cut_bands,1):
            cuts.append(_prism(((offset,a),(offset+d,e),(offset+d,f),(offset,b)),2,0,t,
                               f"{tag}-{i:02d}"))
            stages.append(_bands_cells(offset,d,w,t,0,_complement(cut_bands[:i],w),base))
        return cuts,stages
    tc,ts=branch(tail_gaps,l,tail_base,tail_size,"tail-slot")
    pc,ps=branch(slots,0,pin_base,pin_size,"pin-slot")
    ta=l*w+n*d*(r+d*slope)
    pa=p*w*d + d*t*(w-n*(r+d*slope+2*c))
    tf=[dict(id=x["id"],kind="tail-slot",slope=slope,geometric_angle_deg=degrees(slope,Q(1)),
             root_width_um=b-a,tip_width_um=f-e,pitch_um=pitch,clearance_um=Q(0),
             reference_face="t_min",tool_access="not_assessed")
        for x,(a,b,e,f) in zip(tc,tail_gaps)]
    pf=[dict(id=x["id"],kind="pin-slot",slope=slope,geometric_angle_deg=degrees(slope,Q(1)),
             root_width_um=r+2*c,tip_width_um=r+2*d*slope+2*c,pitch_um=pitch,clearance_um=c,
             reference_face="t_min",tool_access="not_assessed") for x in pc]
    parts=[_part(tid,tm,"x",origin,IDENTITY,tail_size,tc,ts,ta*t,tf,{}),
           _part(pid,pm,"z",(origin[0]+l,*origin[1:]),IDENTITY,pin_size,pc,ps,pa,pf,{})]
    return parts,{"pairs":[_pair(tid,pid,"through-dovetail",clearance_um=c,normal_gap_um=normal_gap,
                                flank_contact_um2=2*n*flank_area if c==0 else Q(0),
                                shoulder_contact_um2=sum(b-a for a,b,_,_ in gaps)*t,
                                end_contact_um2=n*d*(r+d*slope),
                                engagement_um=d)],"tail_bands_um":bands,"pin_slots_um":slots,
                  "pin_webs_um":gaps,"slope":slope,"pitch_um":pitch,
                  "root_width_um":r,"tip_width_um":r+2*d*slope,
                  "normal_gap_um":normal_gap,"clearance_um":c}


def _length_width(q):
    lo,hi=bounds(q)
    require(hi-lo<=Q(1,10000),"ANGLED_LENGTH_PRECISION")


def derive(concept):
    """Validate and derive bounded canonical geometry and proof quantities."""
    shape(concept,ROOT,CON)
    require(type(concept["schema_version"]) is int and concept["schema_version"]==1
            and concept["unit"]=="um" and concept["coordinate_frame"]==FRAME,CON)
    label=concept["label"]
    require(type(label) is str and LABEL.fullmatch(label),CON)
    kind=concept["kind"]
    require(type(kind) is str and kind in ("polygon_frame","straight_stock","through_dovetail"),CON)
    parts,fit={"polygon_frame":_frame,"straight_stock":_straight,
               "through_dovetail":_dovetail}[kind](concept["specification"])
    require(sum(1+len(p["cuts"]) for p in parts)<=64,"ANGLED_PRIMITIVE_LIMIT")
    require(sum(len(c["profile"]) for p in parts for s in p["stages"] for c in s)<=4096,
            "ANGLED_VERTEX_LIMIT")
    for p in parts:
        faces=finished_faces(p,world=True)
        vertices={v for f in faces for v in f}
        for v in vertices:
            for q in v:
                _length_width(q)
        for group in p["stages"]:
            for cell in group:
                _length_width(cell["start"])
                _length_width(cell["depth"])
                for point in cell["profile"]:
                    for q in point:
                        _length_width(q)
        for q in p["dimensions"].values():
            _length_width(q)
        p["finished_bounds"]=tuple((_select([v[j] for v in vertices],False),
                                    _select([v[j] for v in vertices],True)) for j in range(3))
        require(all(_nonnegative(l) and _nonnegative(MAX-h) for l,h in p["finished_bounds"]),
                "ANGLED_WORLD_ENVELOPE")
    return {"parts":parts,"fit":fit,"kind":kind}


def _xyz(v,axis,depth):
    x=list(v)
    x.insert(axis,depth)
    return tuple(x)


def _prism_faces(c):
    a=c["axis"]; z=c["start"]; h=c["depth"]
    bottom=tuple(_xyz(v,a,z) for v in c["profile"])
    top=tuple(_xyz(v,a,z+h) for v in c["profile"])
    if a==1:
        bottom=bottom[::-1]; top=top[::-1]
    return [bottom[::-1],top]+[(bottom[i-1],bottom[i],top[i],top[i-1])
                               for i in range(len(top))]


def finished_faces(p,stage=-1,*,world=False):
    """Oriented boundary polygons for a native stage, in local µm by default.

    Pin side planes may have adjacent patches. No coincident internal faces
    are returned; combine coplanar patches in surface area checks, rather than
    assuming a kernel-specific count of coplanar subdivisions.
    """
    cells=p["stages"][stage]
    stage=stage if stage>=0 else len(p["stages"])+stage
    if len(cells)==1:
        final=_prism_faces(cells[0])
    elif p["cuts"][0]["id"].startswith("tail-slot"):
        z=p["size"][2]
        l=cells[0]["profile"][1][0]
        # Boundary of the body and each retained advancing trapezoid. Seams
        # along x=L between these and the body are internal and omitted.
        w=p["size"][1]
        plan=[(0,0),(l,0)]
        for c in cells[1:]:
            plan.extend(c["profile"])
        plan.extend(((l,w),(0,w)))
        final=_prism_faces(_prism(plan,2,0,z))
    else:
        body,*webs=cells
        # Body bottom entirely replaced by pin socket ceilings; web tops
        # touch the body and are removed from the outer boundary.
        final=_prism_faces(body)[1:]
        for web in webs:
            f=_prism_faces(web)
            final.extend(f[:1]+f[2:])
        for c in p["cuts"][:stage]:
            final.append(tuple(_xyz(v,2,body["start"]) for v in c["profile"][::-1]))
    if not world:
        return final
    return [tuple(tuple(p["origin"][j]+sum(pt[i]*p["axes"][i][j] for i in range(3))
                       for j in range(3)) for pt in face) for face in final]
