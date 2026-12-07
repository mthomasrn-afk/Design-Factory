"""Outward analytic intervals for nominal profile quantities (um-based)."""
from fractions import Fraction as F
from functools import lru_cache
from .profile_topology import cross,dot,sq,sub,rot,sqrt_interval,need

SCALE=10**32
def down(v):
    return F(v*SCALE//1,SCALE)
def up(v):
    return -down(-v)
def add(a,b):
    return a[0]+b[0],a[1]+b[1]
def scale(a,c):
    return (a[0]*c,a[1]*c) if c>=0 else (a[1]*c,a[0]*c)
def plus(a,b):
    return a[0]+b,a[1]+b
def neg(a):
    return -a[1],-a[0]
def mul(a,b):
    r=[a[i]*b[j] for i in range(2) for j in range(2)]
    return down(min(r)),up(max(r))
def div(a,b):
    need(not (b[0]<=0<=b[1]),'PROFILE_ZERO_INTERVAL_DIVISOR')
    return mul(a,(1/b[1],1/b[0]))
def add_all(values):
    lo=hi=F(0)
    for a,b in values:lo+=a;hi+=b
    return lo,hi

def atan_small(x):
    """Exact finite alternating sum with next-term remainder (|x| ≤ 1/2)."""
    if x<0:return neg(atan_small(-x))
    r=F(0); t=x; square=x*x
    for n in range(64):
        r+=t/(2*n+1)
        t*=-square
    return down(r),up(r+t/129)

PI=add(scale(atan_small(F(1,5)),16),scale(atan_small(F(1,239)),-4))

@lru_cache(maxsize=512)
def atan(x):
    if x<0:return neg(atan(-x))
    if x>1:return add(scale(PI,F(1,2)),neg(atan(1/x)))
    if x>F(1,2):return add(scale(PI,F(1,4)),atan_small((x-1)/(x+1)))
    return atan_small(x)

def sweep(edge):
    v,u=sub(edge.end,edge.center),sub(edge.start,edge.center)
    x,y=dot(u,v),abs(cross(u,v))
    if x<0: a=add(PI,neg(atan(F(y,-x))))
    elif x==0:a=scale(PI,F(1,2))
    else:a=atan(F(y,x))
    return scale(a,edge.turn)

def edge_length(edge):
    if edge.center is None:return sqrt_interval(sq(edge.axis))
    return mul(scale(sweep(edge),edge.turn),sqrt_interval(edge.radius2))

def integrals(loop):
    """Exact Green chord terms plus outward signed circular-segment corrections."""
    area=[];mx=[];my=[]
    for e in loop:
        a,b=e.start,e.end
        k=cross(a,b)
        area.append((F(k,2),F(k,2)))
        x,y=F((a[0]+b[0])*k,6),F((a[1]+b[1])*k,6)
        mx.append((x,x));my.append((y,y))
        if e.center is not None:
            arc=scale(plus(scale(sweep(e),e.radius2),-cross(sub(a,e.center),sub(b,e.center))),F(1,2))
            area.append(arc)
            # Circular segment first moment relative to its center equals
            # chord_length² * right_normal(chord) / 12 (directed signed area).
            for i,mom in enumerate((mx,my)):
                mom.append(plus(scale(arc,e.center[i]),-F(sq(e.axis)*rot(e.axis)[i],12)))
    return tuple(map(add_all,(area,mx,my)))

def bounds(loop):
    p=[[],[]]
    for e in loop:
        for i in (0,1): p[i].append((F(e.start[i]),F(e.start[i])))
        if e.center is None:continue
        r=sqrt_interval(e.radius2)
        for i in (0,1):
            for s in (-1,1):
                d=tuple(s if j==i else 0 for j in (0,1))
                if e.inside_radial_direction(d):p[i].append(plus(scale(r,s),e.center[i]))
    return tuple((tuple(min(x[i] for x in a) for i in (0,1)),tuple(max(x[i] for x in a) for i in (0,1))) for a in p)

def metrics(outer,holes,thickness):
    loops=(outer,*holes); vals=[integrals(loop) for loop in loops]
    need(vals[0][0][0]>0 and all(x[0][1]<0 for x in vals[1:]),'PROFILE_LOOP_WINDING')
    a,mx,my=(add_all(v[i] for v in vals) for i in range(3))
    need(a[0]>0,'PROFILE_NONPOSITIVE_AREA')
    lengths=[edge_length(e) for loop in loops for e in loop]
    need(all(x[0]>=1000 for x in lengths),'PROFILE_MIN_SEGMENT')
    per=add_all(lengths); vol=scale(a,thickness)
    # Convert explicit architecture width caps back to microunits.
    for (lo,hi),budget in ((a,1000),(per,1),(vol,100_000_000)):
        need(hi-lo<=budget,'PROFILE_ANALYTIC_ERROR_BUDGET')
    return {'area_um2':a,'perimeter_um':per,'volume_um3':vol,'centroid_um':(div(mx,a),div(my,a)),'bounds_um':bounds(outer)}
