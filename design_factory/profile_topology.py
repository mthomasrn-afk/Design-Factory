"""Exact bounded planar line/circular-arc incidence for draft v9 preflight.

Coordinates and circle definitions are rational; intersections are points in a
single quadratic extension. No sampled chords or floating comparisons here.
"""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import combinations
from math import isqrt

def sub(a,b): return a[0]-b[0],a[1]-b[1]
def add(a,b): return a[0]+b[0],a[1]+b[1]
def mul(a,t): return a[0]*t,a[1]*t
def cross(a,b): return a[0]*b[1]-a[1]*b[0]
def dot(a,b): return a[0]*b[0]+a[1]*b[1]
def sq(a): return dot(a,a)
def rot(a): return -a[1],a[0]
def sign(a): return (a>0)-(a<0)
def need(flag,code):
    if not flag: raise ValueError(code)

@dataclass(frozen=True, slots=True)
class PointRoot:
    base: tuple
    radical: tuple=(0,0)
    radicand: F=F(0)
    def linear(self, origin, vec):
        return quadratic_sign(dot(sub(self.base,origin),vec),dot(self.radical,vec),self.radicand)
    def equal_point(self,p):
        return self.linear(p,(1,0))==self.linear(p,(0,1))==0

def quadratic_sign(a,b,d):
    if b==0 or d==0: return sign(a)
    if a==0: return sign(b)
    if sign(a)==sign(b): return sign(a)
    return sign(a*a-b*b*d)*sign(a)

@dataclass(frozen=True, slots=True)
class Edge:
    start:tuple
    end:tuple
    via:tuple|None=None
    center:tuple|None=None
    radius2:F|None=None
    turn:int=0

    @property
    def axis(self): return sub(self.end,self.start)

    def contains_root(self,p):
        if self.center is None:
            return p.linear(self.start,self.axis)>=0 and p.linear(self.end,self.axis)<=0
        u,v=sub(self.start,self.center),sub(self.end,self.center)
        return self.turn*p.linear(self.center,rot(u))>=0 and self.turn*p.linear(self.center,rot(v))<=0

    def contains_on_support(self,p):
        if self.center is None and cross(sub(p,self.start),self.axis): return False
        if self.center is not None and sq(sub(p,self.center))!=self.radius2: return False
        return self.contains_root(PointRoot(p))

    def inside_radial_direction(self,direction):
        if self.center is None: return False
        u,v=sub(self.start,self.center),sub(self.end,self.center)
        return self.turn*cross(u,direction)>=0 and -self.turn*cross(v,direction)>=0

    def tangent(self,p):
        return self.axis if self.center is None else mul(rot(sub(p,self.center)),self.turn)

def make_edge(row):
    a,b=tuple(row['start_um']),tuple(row['end_um'])
    need(a!=b,'PROFILE_ZERO_EDGE')
    if row['kind']=='line': return Edge(a,b)
    need(row['kind']=='arc','PROFILE_INVALID_EDGE_KIND')
    m=tuple(row['via_um']); u,v=sub(m,a),sub(b,a)
    w=2*cross(u,v)
    need(w!=0,'PROFILE_COLLINEAR_ARC')
    p,q=sq(u),sq(v)
    c=add(a,(F(p*v[1]-q*u[1],w),F(u[0]*q-v[0]*p,w)))
    r2=sq(sub(a,c)); turn=sign(w)
    need(1_000_000<=r2<=4_000_000_000_000,'PROFILE_RADIUS_BOUND')
    # Directed minor or semicircular angle iff the signed endpoint cross product
    # is nonnegative and the provided via vector lies in both angular half-planes.
    candidate=Edge(a,b,m,c,r2,turn)
    need(turn*cross(sub(a,c),sub(b,c))>=0 and candidate.inside_radial_direction(sub(m,c)),'PROFILE_OVERSWEEP')
    return candidate

def roots_line_circle(origin,d,c,r2):
    v=sub(origin,c); a=sq(d); b=dot(v,d); k=b*b-a*(sq(v)-r2)
    if k<0: return ()
    base=add(origin,mul(d,-F(b,a)))
    if k==0: return (PointRoot(base),)
    step=mul(d,F(1,a))
    return PointRoot(base,step,k), PointRoot(base,mul(step,-1),k)

def endpoint_contacts(a,b):
    return tuple(PointRoot(p) for p in dict.fromkeys((a.start,a.end,b.start,b.end))
                 if a.contains_on_support(p) and b.contains_on_support(p))

def meetings(a,b):
    """Return finite contacts and whether the two edges share a positive path."""
    if a.center is None and b.center is None:
        d,e=a.axis,b.axis; z=cross(d,e)
        if z:
            p=PointRoot(add(a.start,mul(d,F(cross(sub(b.start,a.start),e),z))))
            return ((p,) if a.contains_root(p) and b.contains_root(p) else ()),False
        hits=endpoint_contacts(a,b)
        return hits,len(hits)>1
    if a.center is None or b.center is None:
        line,arc=(a,b) if a.center is None else (b,a)
        return tuple(p for p in roots_line_circle(line.start,line.axis,arc.center,arc.radius2)
                     if a.contains_root(p) and b.contains_root(p)),False
    if a.center==b.center:
        if a.radius2!=b.radius2:return (),False
        ends_a=(a.start,a.end); ends_b=(b.start,b.end)
        overlap=(any(p not in ends_b and b.contains_on_support(p) for p in ends_a) or
                 any(p not in ends_a and a.contains_on_support(p) for p in ends_b) or
                 (set(ends_a)==set(ends_b) and b.contains_on_support(a.via)))
        return endpoint_contacts(a,b),overlap
    d=sub(b.center,a.center)
    origin=add(a.center,mul(d,F(a.radius2-b.radius2+sq(d),2*sq(d))))
    return tuple(p for p in roots_line_circle(origin,rot(d),a.center,a.radius2)
                 if a.contains_root(p) and b.contains_root(p)),False

def in_stock(e,dx,dy):
    need(all(0<=p[0]<=dx and 0<=p[1]<=dy for p in (e.start,e.end)),'PROFILE_STOCK_BOUNDS')
    if e.center is None:return
    for coord,limit in enumerate((dx,dy)):
        for s in (-1,1):
            direction=tuple(s if j==coord else 0 for j in range(2))
            if e.inside_radial_direction(direction):
                line=e.center[coord]-(limit if s==1 else 0)
                need(quadratic_sign(line,s,e.radius2)*s<=0,'PROFILE_ARC_EXTREMA')

def inside(point,loop):
    """Exact ray parity; choose a ray avoiding all vertices and support tangencies."""
    need(not any(e.contains_on_support(point) for e in loop),'PROFILE_BOUNDARY_POINT')
    # Each distinct vertex excludes at most one slope, each circle at most two.
    for slope in range(3*len(loop)+1):
        d=(1,slope); n=rot(d)
        if any(cross(d,sub(e.start,point))==0 for e in loop):continue
        count=0
        for e in loop:
            if e.center is None:
                aa,bb=dot(sub(e.start,point),n),dot(sub(e.end,point),n)
                if sign(aa)==sign(bb):continue
                x=add(e.start,mul(e.axis,F(aa,aa-bb)))
                count+=dot(sub(x,point),d)>0
            else:
                rr=roots_line_circle(point,d,e.center,e.radius2)
                if len(rr)==1:break
                count+=sum(e.contains_root(p) and p.linear(point,d)>0 for p in rr)
        else:return bool(count%2)
    raise ValueError('PROFILE_INDETERMINATE_RAY')

def validate_incidence(outer,holes,stock):
    loops=(outer,*holes)
    for loop in loops:
        need(all(a.end==b.start for a,b in zip(loop,loop[1:]+loop[:1])),'PROFILE_OPEN_LOOP')
        need(len({a.start for a in loop})==len(loop),'PROFILE_REPEATED_VERTEX')
        for e in loop:in_stock(e,*stock)
        for i,j in combinations(range(len(loop)),2):
            a,b=loop[i],loop[j];allowed=set()
            if j==i+1: allowed.add(a.end)
            if i==0 and j==len(loop)-1: allowed.add(a.start)
            hits,shared=meetings(a,b)
            need(not shared and len(hits)==len(allowed) and all(any(p.equal_point(x) for x in allowed) for p in hits),'PROFILE_SELF_INTERSECTION')
            for p in allowed:
                u,v=a.tangent(p),b.tangent(p)
                need(cross(u,v)!=0 or dot(u,v)>0,'PROFILE_ADJACENT_BACKTRACK')
    for a,b in combinations(loops,2):
        for aa in a:
            for bb in b:
                hits,shared=meetings(aa,bb)
                need(not hits and not shared,'PROFILE_LOOP_INTERSECTION')
    for hole in holes:need(inside(hole[0].start,outer),'PROFILE_HOLE_OUTSIDE')
    for a,b in combinations(holes,2):need(not inside(a[0].start,b) and not inside(b[0].start,a),'PROFILE_NESTED_HOLE')

def sqrt_interval(x,digits=24):
    """Conservative rational bounds; collapse exactly for rational squares."""
    x=F(x); nr,dr=isqrt(x.numerator),isqrt(x.denominator)
    if nr*nr==x.numerator and dr*dr==x.denominator:return F(nr,dr),F(nr,dr)
    m=10**digits
    k=isqrt(x.numerator*m*m//x.denominator)
    return F(k,m),F(k+1,m)

def point_line_distance(p,e):
    u=e.axis;t=F(dot(sub(p,e.start),u),sq(u))
    return sqrt_interval(sq(sub(p,add(e.start,mul(u,min(1,max(0,t)))))))

def linear_form_range(terms):
    grouped={}
    for coeff,x in terms:
        if not coeff or not x:continue
        lo,hi=sqrt_interval(x)
        if lo==hi:
            grouped[1]=grouped.get(1,0)+coeff*lo
            continue
        for d in grouped:
            lo,hi=sqrt_interval(F(x,d))
            if lo==hi:
                grouped[d]+=coeff*lo
                break
        else: grouped[x]=coeff
    lo=hi=F(0)
    for x,coeff in grouped.items():
        a,b=sqrt_interval(x)
        if coeff<0:a,b=b,a
        lo+=coeff*a;hi+=coeff*b
    if hi<=0:return -hi,-lo
    if lo<0:return F(0),max(-lo,hi)
    return lo,hi

def distance_candidates(a,b):
    """Stationary interior cases plus endpoint cases for disjoint edges."""
    def point_edge(p,e):
        if e.center is None:yield point_line_distance(p,e);return
        for q in (e.start,e.end):yield sqrt_interval(sq(sub(p,q)))
        v=sub(p,e.center)
        if not sq(v) or e.inside_radial_direction(v):
            yield linear_form_range(((1,sq(v)),(-1,e.radius2)))
    for p in (a.start,a.end):yield from point_edge(p,b)
    for p in (b.start,b.end):yield from point_edge(p,a)
    if a.center is None and b.center is None:return
    if a.center is None or b.center is None:
        line,arc=(a,b) if a.center is None else (b,a)
        d=line.axis;n=rot(d);w=sub(arc.center,line.start); t=dot(w,d)
        if 0<=t<=sq(d):
            c=cross(d,w)
            for side in (-1,1):
                if arc.inside_radial_direction(mul(n,side)):
                    yield linear_form_range(((sign(c),F(c*c,sq(d))),(side,arc.radius2)))
        return
    v=sub(b.center,a.center); dd=sq(v)
    if dd==0:
        if (any(b.inside_radial_direction(sub(p,a.center)) for p in (a.start,a.end)) or
            any(a.inside_radial_direction(sub(p,b.center)) for p in (b.start,b.end))):
            yield linear_form_range(((1,a.radius2),(-1,b.radius2)))
        return
    for sign_a in (-1,1):
        for sign_b in (-1,1):
            if a.inside_radial_direction(mul(v,sign_a)) and b.inside_radial_direction(mul(v,sign_b)):
                yield linear_form_range(((1,dd),(-sign_a,a.radius2),(sign_b,b.radius2)))

def clearance(outer,holes,threshold):
    loops=(outer,*holes);result=None;candidate_count=0
    for ii,loop in enumerate(loops):
        for jj,other in enumerate(loops[ii:],ii):
            for i,a in enumerate(loop):
                for j in range(i+2 if ii==jj else 0,len(other)):
                    if ii==jj and i==0 and j==len(loop)-1:continue
                    for lo,hi in distance_candidates(a,other[j]):
                        candidate_count+=1
                        need(candidate_count<=100_000,'PROFILE_CLEARANCE_CANDIDATE_CAP')
                        need(hi>=threshold,'PROFILE_MIN_FEATURE')
                        need(lo>=threshold,'PROFILE_CLEARANCE_INDETERMINATE')
                        result=(lo,hi) if result is None else (min(lo,result[0]),min(hi,result[1]))
    return result,candidate_count
