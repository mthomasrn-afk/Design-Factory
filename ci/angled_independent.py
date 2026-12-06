"""Independent B-03-A synthetic qualification, not a producer dependency.

Primitives are derived directly from the approved specification, without
consuming the exchange documents or importing production geometry routines.
"""
from copy import deepcopy
from decimal import Decimal, localcontext
from fractions import Fraction as Q
from hashlib import sha256
from itertools import combinations
from math import factorial, isqrt
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
D = Decimal


def dec(x):
    if isinstance(x, Q):
        return D(x.numerator) / D(x.denominator)
    return D(x)


def shoelace(points):
    return sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(points, points[1:]+points[:1])) / 2


def analytic_closure(n):
    """Independent roots of unity in the quadratic field, scaled by two.

    Verify exact norm, order, complete zero sum and no early closure. Each
    coordinate is a pair (rational, radical coefficient); the radical is
    sqrt(2) for the octagon and sqrt(3) for triangle and hexagon.
    """
    k = 2 if n == 8 else 3
    axial = (((2,0),(0,0)), ((0,0),(2,0)), ((-2,0),(0,0)), ((0,0),(-2,0)))
    diag = (((0,1),(0,1)), ((0,-1),(0,1)), ((0,-1),(0,-1)), ((0,1),(0,-1)))
    sixth = (axial[0], ((1,0),(0,1)), ((-1,0),(0,1)), axial[2], ((-1,0),(0,-1)), ((1,0),(0,-1)))
    roots = {3:sixth[::2],4:axial,6:sixth,8:tuple(x for p in zip(axial,diag) for x in p)}[n]
    def mul(a,b):
        return a[0]*b[0]+k*a[1]*b[1], a[0]*b[1]+a[1]*b[0]
    def add(a,b):
        return a[0]+b[0],a[1]+b[1]
    step = roots[1]
    point = ((0,0),(0,0))
    for i, (x,y) in enumerate(roots):
        u,v = roots[(i+1)%n]
        ux,vy = mul(x,step[0]),mul(y,step[1])
        assert tuple(a-b for a,b in zip(ux,vy))==tuple(a*2 for a in u)
        assert add(mul(x,step[1]),mul(y,step[0]))==tuple(a*2 for a in v)
        assert add(mul(x,x),mul(y,y))==(4,0)
        point=add(point[0],x),add(point[1],y)
        if i<n-1:
            assert point != ((0,0),(0,0))
    assert point == ((0,0),(0,0))
    return k,roots


class Span:
    """Qualification-only fixed 160-bit binary enclosure, separate from v7."""
    __slots__=("lower","upper")
    SCALE=1<<160

    def __init__(self,a,b=None):
        a,b=Q(a),Q(a if b is None else b)
        assert a<=b
        s=self.SCALE
        self.lower=Q(a.numerator*s//a.denominator,s)
        self.upper=Q(-((-b.numerator*s)//b.denominator),s)

    @staticmethod
    def lift(x):
        return x if isinstance(x,Span) else Span(x)

    def __add__(self,b):
        b=self.lift(b)
        return Span(self.lower+b.lower,self.upper+b.upper)

    __radd__=__add__

    def __neg__(self):
        return Span(-self.upper,-self.lower)

    def __sub__(self,b):
        return self+-self.lift(b)

    def __rsub__(self,b):
        return self.lift(b)+-self

    def __mul__(self,b):
        b=self.lift(b)
        p=[a*c for a in (self.lower,self.upper) for c in (b.lower,b.upper)]
        return Span(min(p),max(p))

    __rmul__=__mul__

    def __truediv__(self,b):
        b=self.lift(b)
        assert b.lower*b.upper>0
        return self*Span(1/b.upper,1/b.lower)

    def sqrt(self):
        assert self.lower>=0
        s=self.SCALE
        a,b=(isqrt(x.numerator*s*s//x.denominator) for x in (self.lower,self.upper))
        if Q(b*b,s*s)!=self.upper:
            b+=1
        return Span(Q(a,s),Q(b,s))


def span_hull_min(seq):
    return Span(min(x.lower for x in seq),min(x.upper for x in seq))


def rigorous_frame(spec):
    """Directed rational pass for all frame lengths, points and ring volume.

    Calculate by independently solving the adjacent offset support equations
    (production uses tangent half-angle); certify statements against this
    higher-precision, binary-scaled witness enclosure. The symbolic root
    cycle is checked separately.
    """
    reg=spec["form"]=="regular"
    if reg:
        factor,roots=analytic_closure(spec["sides"])
        x=y=Span(0)
        outer=[]
        radical=Span(factor).sqrt()
        k=Q(spec["outer_side_um"],2)
        for (a,b),(c,d) in roots:
            outer.append((x,y))
            x+=k*(a+b*radical)
            y+=k*(c+d*radical)
    else:
        outer=[tuple(map(Span,p)) for p in spec["vertices_um"]]
    ox,oy=map(span_hull_min,zip(*outer))
    outer=[(x-ox,y-oy) for x,y in outer]
    w=spec["member_width_um"]
    t=spec["thickness_um"]
    supports=[]
    lengths=[]
    def length(a,b):
        dx,dy=b[0]-a[0],b[1]-a[1]
        # A zero-straddling enclosure can make general interval x*x overlap
        # negatives; use exact monotonic square over the absolute-value hull.
        def sq(z):
            x,y=z.lower,z.upper
            return Span(0 if x*y<=0 else min(x*x,y*y),max(x*x,y*y))
        return (sq(dx)+sq(dy)).sqrt()
    for a,b in zip(outer,outer[1:]+outer[:1]):
        dx,dy=b[0]-a[0],b[1]-a[1]
        m=length(a,b)
        lengths.append(m)
        u,v=-dy/m,dx/m
        supports.append((u,v,a[0]*u+a[1]*v+w))
    inner=[]
    for i,(a,b,c) in enumerate(supports):
        p,q,r=supports[i-1]
        det=p*b-q*a
        assert det.lower>0
        inner.append(((r*b-q*c)/det,(p*c-r*a)/det))
    ring=(shoelace(outer)-shoelace(inner))*t
    inner_lengths=[length(a,b) for a,b in zip(inner,inner[1:]+inner[:1])]
    return outer,inner,lengths,inner_lengths,ring


def covers(q,s,width=None):
    """Prove v7 enclosure covers a tighter independent rational enclosure."""
    if hasattr(q,"lo"):
        lo,hi=q.lo,q.hi
    else:
        lo=hi=Q(q)
    if width is not None:
        assert hi-lo<=width
    # Exact dyadic cases are included outright. A producer may give an exact
    # rational that the independent fixed-binary arithmetic slightly widens;
    # for known exact fields the symbolic check occurs at the caller.
    assert lo<=s.lower<=s.upper<=hi,(lo,s.lower,s.upper,hi)

def _frame(spec):
    """Independent offset using normalized support equations and Cramer's rule."""
    width, thick = D(spec["member_width_um"]), D(spec["thickness_um"])
    regular=spec["form"]=="regular"
    if regular:
        n = spec["sides"]
        k,roots = analytic_closure(n)
        radical=D(k).sqrt()
        side=D(spec["outer_side_um"])
        outer=[]
        x=y=D(0)
        for ((a,b),(c,d)) in roots:
            outer.append((x,y))
            x+=(a+b*radical)*side/2
            y+=(c+d*radical)*side/2
    else:
        outer = [tuple(map(D,p)) for p in spec["vertices_um"]]
        n=len(outer)
    x0,y0 = map(min,zip(*outer))
    ox,oy,oz=map(D,spec["origin_um"])
    outer=[(x-x0+ox,y-y0+oy) for x,y in outer]
    supports=[]
    for (a,b),(c,d) in zip(outer,outer[1:]+outer[:1]):
        dx,dy=c-a,d-b
        mag=(dx*dx+dy*dy).sqrt()
        nx,ny=-dy/mag,dx/mag
        supports.append((nx,ny,a*nx+b*ny+width))
    inner=[]
    for i,(a,b,c) in enumerate(supports):
        p,q,r=supports[i-1]
        det=p*b-q*a
        assert det>0
        x,y=(r*b-q*c)/det,(p*c-r*a)/det
        for j,(u,v,h) in enumerate(supports):
            error=u*x+v*y-h
            assert abs(error)<D("1e-65") if j in (i,(i-1)%n) else error>0
        inner.append((x,y))
    polygons=[]
    parts={}
    for i,o in enumerate(outer):
        j=(i+1)%n
        p=(o,outer[j],inner[j],inner[i])
        polygons.append(p)
        area=shoelace(p)
        assert area>0
        dx,dy=outer[j][0]-o[0],outer[j][1]-o[1]
        side=(dx*dx+dy*dy).sqrt()
        inset=((inner[i][0]-o[0])*dx+(inner[i][1]-o[1])*dy)/side
        raw=side*width*thick
        parts[f"member-{i+1:02d}"]={"volume":area*thick,"vertices":[(x,y,z) for x,y in p for z in (oz,oz+thick)],
            "faces":6,"face_edges":24,"outer":side,
            "stages":[{"name":"stock","volume":raw},{"name":"min-end","volume":raw-inset*width*thick/2},
                      {"name":"max-end","volume":area*thick}],
            "inner":((inner[i][0]-inner[j][0])**2+(inner[i][1]-inner[j][1])**2).sqrt()}
    # Distinct nonneighbors must have strictly separating supporting lines.
    # Known neighboring equalities are justified by identity of shared
    # analytic end-plane endpoints, not numerical interval cancellation.
    for i,j in combinations(range(n),2):
        a,b=polygons[i],polygons[j]
        if j==i+1:
            assert (a[1],a[2])==(b[0],b[3])
            left,right=a,b
        elif (i,j)==(0,n-1):
            assert (b[1],b[2])==(a[0],a[3])
            left,right=b,a
        else:
            def signs(p,q,r):
                return (q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])
            assert any(
                max(signs(p,q,r) for r in obstacle)<0
                for poly,obstacle in ((a,b),(b,a))
                for p,q in zip(poly,poly[1:]+poly[:1]))
            continue
        p,q=left[1],left[2]
        score=lambda r:(q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0])
        assert min(map(score,(left[0],left[3])))>0
        assert max(map(score,(right[1],right[2])))<0
    ring=(shoelace(outer)-shoelace(inner))*thick
    assert abs(sum(r["volume"] for r in parts.values())-ring)<D("1e-56")
    if regular:
        tan={3:D(3).sqrt(),4:D(1),6:1/D(3).sqrt(),8:D(2).sqrt()-1}[n]
        inner_side=side-2*width*tan
        closed_ring=n*width*(side-width*tan)*thick
        assert abs(ring-closed_ring)<D("1e-56")
        assert all(abs(v["inner"]-inner_side)<D("1e-65") for v in parts.values())
    return parts, {"ring_volume":ring,"seams":[[o,i] for o,i in zip(outer,inner)],
                   "seam_areas":[((a-c)**2+(b-d)**2).sqrt()*thick for (a,b),(c,d) in zip(outer,inner)]}


def _stock(spec):
    """Integrate retained plane widths exactly with trapezoid quadrature."""
    parts={}
    for row in spec["parts"]:
        across, depth = (row["stock_width_um"],row["stock_thickness_um"])
        if row["cut_family"]=="bevel":
            across,depth=depth,across
        ends=row["ends"]
        low=[ends["min"][key] for key in ("at_zero_um","at_max_um")]
        high=[ends["max"][key] for key in ("at_zero_um","at_max_um")]
        v=Q((high[0]-low[0]+high[1]-low[1])*across*depth,2)
        stock_l=row["stock_length_um"]
        vecs=[]
        for a in row["axis_permutation"]:
            vecs.append([(-1 if a.startswith("-") else 1)*int(a[-1]==axis) for axis in "xyz"])
        def retained(lo,hi):
            vertices=[]
            for x,y in ((lo[0],0),(hi[0],0),(hi[1],across),(lo[1],across)):
                for z in (0,depth):
                    p=(x,y,z) if row["cut_family"]=="miter" else (x,z,y)
                    vertices.append(tuple(o+sum(p[k]*vecs[k][j] for k in range(3))
                        for j,o in enumerate(row["position_um"])))
            return vertices
        stages=[{"name":"stock","volume":stock_l*across*depth,"vertices":retained((0,0),(stock_l,stock_l))}]
        if any(low):
            stages.append({"name":"min-end","volume":Q((stock_l*2-sum(low))*across*depth,2),
                           "vertices":retained(low,(stock_l,stock_l))})
        if any(x!=stock_l for x in high):
            stages.append({"name":"max-end","volume":v,"vertices":retained(low,high)})
        parts[row["part_id"]]={"volume":v,"vertices":stages[-1]["vertices"],"stages":stages,
           "faces":6,"face_edges":24,"slope_ratios":[Q(hi-lo,across) for lo,hi in (low,high)]}
    return parts,{}


def _dovetail(s):
    """Derive exact complementary band, gap and board volumes by integration."""
    t,d,w,l,p,n,r,m,c = (s[k] for k in ("tail_thickness_um","pin_thickness_um","width_um","tail_body_length_um",
        "pin_body_length_um","tail_count","root_width_um","end_margin_um","clearance_um"))
    rate=Q(s["slope_numerator"],s["slope_denominator"])
    pitch=Q(w-2*m-r,n-1) if n>1 else None
    tip=r+2*d*rate
    webs={"outer-root":m-c,"outer-tip":m-d*rate-c}
    if pitch is not None:
        webs.update({"inner-root":pitch-r-2*c,"inner-tip":pitch-tip-2*c})
    assert min(webs.values())>=3000
    centers=[Q(w,2)] if pitch is None else [m+Q(r,2)+i*pitch for i in range(n)]
    root_bands=[(k-Q(r,2),k+Q(r,2)) for k in centers]
    tip_bands=[(k-tip/2,k+tip/2) for k in centers]
    normal=(dec(Q(1)+rate**2).sqrt())
    mean_area=Q(d)*(r+tip)/2
    total_tail=l*w*t + n*mean_area*t
    total_pin=d*w*(t+p)-n*(mean_area+2*d*c)*t
    assert total_tail+total_pin == l*w*t+d*w*(t+p)-n*2*d*c*t
    def stages(initial,cut_widths,tag):
        seq=[{"name":"stock","volume":initial}]
        for i,(at_root,at_tip) in enumerate(cut_widths,1):
            v=seq[-1]["volume"]-(at_root+at_tip)*Q(d*t,2)
            seq.append({"name":f"{tag}-{i:02d}","volume":v})
        return seq
    def opposite(bl):
        return [(d-c) for c,d in zip([0,*(b for a,b in bl)],[*(a for a,b in bl),w])]
    tail_stages=stages((l+d)*w*t,zip(opposite(root_bands),opposite(tip_bands)),"tail-slot")
    pin_stages=stages(d*w*(t+p),((r+2*c,tip+2*c) for _ in range(n)),"pin-slot")
    assert tail_stages[-1]["volume"]==total_tail and pin_stages[-1]["volume"]==total_pin
    origin=tuple(s["origin_um"])
    pin_origin=(origin[0]+l,*origin[1:])
    def vertices(o,dimensions):
        return [tuple(x+i*b for x,i,b in zip(o,bits,dimensions)) for bits in (
            (a,b,c) for a in (0,1) for b in (0,1) for c in (0,1))]
    return {
        s["tail_part_id"]:{"volume":total_tail,"faces":6+4*n,"face_edges":24+24*n,
                          "box_corners":vertices(origin,(l+d,w,t)),"stages":tail_stages},
        s["pin_part_id"]:{"volume":total_pin,"faces":6+4*n,"face_edges":24+24*n,
                         "box_corners":vertices(pin_origin,(d,w,t+p)),"stages":pin_stages}}, {
        "pitch":pitch,"root":r,"tip":tip,"webs":webs,"root_bands":root_bands,"tip_bands":tip_bands,
        "normal_gap":D(c)/normal,"normal_gap_squared":Q(c*c)/(Q(1)+rate*rate),"flank_area":D(d*t)*normal,
        "y_gap":c,"overlap_volume":Q(0),"gap_volume":Q(n*2*d*c*t)}


def reference(concept):
    with localcontext() as ctx:
        ctx.prec=90
        return {"polygon_frame":_frame,"straight_stock":_stock,"through_dovetail":_dovetail}[concept["kind"]](concept["specification"])


def enclosure(q,witness,limit=None):
    """Check narrow independent numerical witness or exact rational equality."""
    if hasattr(q,"lo"):
        lower,upper=Q(q.lo),Q(q.hi)
    else:
        lower=upper=Q(q)
    if limit is not None:
        assert upper-lower<=limit,(lower,upper,limit)
    if isinstance(witness,Q):
        assert lower<=witness<=upper,(lower,witness,upper)
    else:
        # Decimal gives a high-precision cross-check; symbolic closure and exact
        # rational assertions are separate. Account only for witness evaluation.
        with localcontext() as ctx:
            ctx.prec=90
            epsilon=D("1e-56")
            assert dec(lower)-epsilon<=witness<=dec(upper)+epsilon,(lower,witness,upper)


# Certified bound on pi, independently verified by the Machin identity below.
PI_LO=Q("3.14159265358979323846264338327950288419716939937510")
PI_HI=PI_LO+Q(1,10**50)


def alternating_bounds(terms,next_term):
    total=sum(terms)
    return min(total,total+next_term),max(total,total+next_term)


def atan_certificate(x,n):
    term=lambda i:(-1)**i*x**(2*i+1)/(2*i+1)
    return alternating_bounds((term(i) for i in range(n)),term(n))


def prove_pi():
    alo,ahi=atan_certificate(Q(1,5),50)
    blo,bhi=atan_certificate(Q(1,239),20)
    assert PI_LO<16*alo-4*bhi<=16*ahi-4*blo<PI_HI


def _tangent_degrees(deg):
    if deg<0:
        a,b=_tangent_degrees(-deg)
        return -b,-a
    assert 0<=deg<90
    def terms(x,odd):
        t=lambda i: (-1)**i*x**(2*i+odd)/factorial(2*i+odd)
        return alternating_bounds((t(i) for i in range(22)),t(22))
    a,b=deg*PI_LO/180,deg*PI_HI/180
    sa,_=terms(a,1); _,sb=terms(b,1)
    cb,_=terms(b,0); _,ca=terms(a,0)
    assert cb>0
    return sa/ca,sb/cb


def _angle_interval_certificate(lo,hi,ratio):
    assert hi-lo<=Q(1,100000)
    _,low_tangent_upper=_tangent_degrees(lo)
    high_tangent_lower,_=_tangent_degrees(hi)
    assert low_tangent_upper<=ratio<=high_tangent_lower,(lo,hi,ratio)


def angle_certificate(value, ratio):
    """Outward tangent bounds at both wire endpoints, no production atan code."""
    if not hasattr(value,"lo"):
        assert value==0 and ratio==0
        return
    _angle_interval_certificate(value.lo,value.hi,ratio)


def corner_certificate(angle,a,b):
    dot=sum(x*y for x,y in zip(a,b))
    cross=a[0]*b[1]-a[1]*b[0]
    assert cross>0
    if dot==0:
        assert angle==90
    elif dot>0:
        angle_certificate(angle,Q(cross,dot))
    else:
        _angle_interval_certificate(180-angle.hi,180-angle.lo,Q(cross,-dot))


def _world_stage_points(row):
    with localcontext() as ctx:
        ctx.prec=90
        def mid(x):
            if hasattr(x,"lo"):
                return dec((x.lo+x.hi)/2)
            return dec(x)
        result=[]
        for c in row["stages"][-1]:
            for xy in c["profile"]:
                for v in (c["start"],c["start"]+c["depth"]):
                    local=list(map(mid,xy))
                    local.insert(c["axis"],mid(v))
                    result.append(tuple(mid(row["origin"][j])+sum(local[k]*mid(row["axes"][k][j])
                        for k in range(3)) for j in range(3)))
        return result


def _vertex_sets(actual,want,tol=D("1e-8")):
    assert len(actual)==len(want)
    unseen=list(actual)
    for q in want:
        matches=[i for i,p in enumerate(unseen) if all(abs(a-b)<=tol for a,b in zip(p,q))]
        assert len(matches)==1,(q,matches)
        unseen.pop(matches[0])


def verify(concept, plan):
    want,fit=reference(concept)
    rows={r["id"]:r for r in plan["parts"]}
    actual_fit=plan["fit"]
    assert len(rows)==len(plan["parts"]) and rows.keys()==want.keys()
    for part,expected in want.items():
        observed=rows[part]
        enclosure(observed["volume"],expected["volume"])
        if "vertices" in expected:
            _vertex_sets(_world_stage_points(observed),expected["vertices"])
            if concept["kind"]=="polygon_frame":
                for dimension in ("outer","inner"):
                    enclosure(observed["dimensions"][dimension+"_edge_um"],expected[dimension],Q(1,10000))
        if "slope_ratios" in expected:
            ends=next(r["ends"] for r in concept["specification"]["parts"] if r["part_id"]==part)
            for f,ratio in zip(observed["features"],expected["slope_ratios"]):
                side=f["id"].split("-")[0]
                a,b=ends[side]["at_zero_um"],ends[side]["at_max_um"]
                assert (a,b)==(f["at_zero_um"],f["at_max_um"])
                assert (sorted((a,b),reverse=(side=="min"))==[f["short_point_um"],f["long_point_um"]])
                angle_certificate(f["angle_deg"],ratio)
    pairs=actual_fit["pairs"]
    expect_pairs={frozenset(x) for x in combinations(rows,2)}
    assert len(pairs)==len(expect_pairs)
    assert {frozenset((r["first"],r["second"])) for r in pairs}==expect_pairs
    assert all(r["nominal_intersection_um3"]==0 for r in pairs)
    kind=concept["kind"]
    if kind=="polygon_frame":
        enclosure(actual_fit["ring_volume_um3"],fit["ring_volume"])
        assert len(fit["seams"])==len(actual_fit["seams"])
        by_part={f"member-{i+1:02d}":(u,v) for i,(u,v) in enumerate(fit["seams"])}
        ox,oy,_=map(D,concept["specification"]["origin_um"])
        spec=concept["specification"]
        if spec["form"]!="regular" or spec["sides"]!=4:
            outer,inner,outlen,inlen,ring=rigorous_frame(spec)
            covers(actual_fit["ring_volume_um3"],ring)
            for i,(o,j) in enumerate(zip(outer,inner)):
                seam=actual_fit["seams"][i]
                for actual,row in ((seam["outer"],o),(seam["inner"],j)):
                    for q,x in zip(actual,row):
                        if hasattr(q,"lo"):
                            covers(q,x,Q(1,10000))
                for key,width in (("outer_edge_um",outlen[i]),("inner_edge_um",inlen[i])):
                    q=rows[seam["part"]]["dimensions"][key]
                    if hasattr(q,"lo"):
                        covers(q,width,Q(1,10000))
        ex=spec.get("vertices_um")
        with localcontext() as ctx:
            ctx.prec=90
            for i,seam in enumerate(actual_fit["seams"]):
                u,v=by_part.pop(seam["part"])
                for name,point in (("outer",u),("inner",v)):
                    for q,x,o in zip(seam[name],point,(ox,oy)):
                        enclosure(q,x-o,Q(1,10000))
                if ex is None:
                    assert seam["exterior_deg"]==Q(360,spec["sides"])
                    assert seam["interior_deg"]==180-Q(360,spec["sides"])
                else:
                    prev,curr,nxt=ex[i-1],ex[i],ex[(i+1)%len(ex)]
                    a=tuple(y-x for x,y in zip(prev,curr))
                    b=tuple(y-x for x,y in zip(curr,nxt))
                    corner_certificate(seam["exterior_deg"],a,b)
                    interior,exterior=seam["interior_deg"],seam["exterior_deg"]
                    if hasattr(exterior,"lo"):
                        assert interior.lo<=180-exterior.hi<=180-exterior.lo<=interior.hi
                    else:
                        assert interior==180-exterior
        assert not by_part
    if kind=="through_dovetail":
        for actual, (root,tip) in zip(actual_fit["tail_bands_um"],zip(fit["root_bands"],fit["tip_bands"])):
            assert tuple(actual)==root+tip
        assert len(actual_fit["tail_bands_um"])==len(fit["root_bands"])
        clearance=fit["y_gap"]
        assert len(actual_fit["pin_slots_um"])==len(fit["root_bands"])
        for actual, band in zip(actual_fit["pin_slots_um"],actual_fit["tail_bands_um"]):
            assert tuple(actual)==tuple(q+sgn*clearance for q,sgn in zip(band,(-1,1,-1,1)))
        webs=actual_fit["pin_webs_um"]
        assert len(webs)==len(fit["root_bands"])+1
        for i,(r0,r1,t0,t1) in enumerate(webs):
            which="outer" if i in (0,len(webs)-1) else "inner"
            assert (r1-r0,t1-t0)==(fit["webs"][which+"-root"],fit["webs"][which+"-tip"])
        q=actual_fit["normal_gap_um"]
        enclosure(q,fit["normal_gap"],Q(1,10000))
        lo,hi=(q.lo,q.hi) if hasattr(q,"lo") else (Q(q),Q(q))
        assert 0<=lo<=hi and lo**2<=fit["normal_gap_squared"]<=hi**2
        spec=concept["specification"]
        rate=Q(spec["slope_numerator"],spec["slope_denominator"])
        assert actual_fit["slope"]==rate
        def complement_widths(bands):
            return [b-a for a,b in zip([0,*(hi for _,hi in bands)],
                                        [*(lo for lo,_ in bands),spec["width_um"]])]
        tail_widths=list(zip(complement_widths(fit["root_bands"]),
                             complement_widths(fit["tip_bands"])))
        pin_widths=[(hi-lo+2*clearance,thi-tlo+2*clearance)
                    for (lo,hi),(tlo,thi) in zip(fit["root_bands"],fit["tip_bands"])]
        for pid,tag,widths,gap in ((spec["tail_part_id"],"tail-slot",tail_widths,0),
                                   (spec["pin_part_id"],"pin-slot",pin_widths,clearance)):
            features=rows[pid]["features"]
            assert len(features)==len(widths)
            for i,(f,(root,tip)) in enumerate(zip(features,widths),1):
                assert f["id"]==f"{tag}-{i:02d}" and f["kind"]==tag
                assert (f["root_width_um"],f["tip_width_um"])==(root,tip)
                assert f["clearance_um"]==gap and f["slope"]==rate
                assert f["pitch_um"]==(fit["pitch"] or 0)
                angle_certificate(f["geometric_angle_deg"],rate)
    return {"parts":want,"fit":fit}


def verify_native(concept, result):
    """Compare both reopened solids against independent bounds and inventory."""
    from math import isfinite
    want,fit=reference(concept)
    metrics=result.get("measurements",result)
    summary={}
    for role in ("native","step"):
        got=metrics[role]
        assert set(got)==set(want)
        summary[role]={}
        for pid,expected in want.items():
            r=got[pid]
            v=float(expected["volume"])/10**9
            ceiling=min(.1,max(.001,1e-10*v))
            assert isfinite(r["volume_mm3"]) and abs(r["volume_mm3"]-v)<=ceiling,(pid,role,"volume")
            assert (r["faces"],r["face_vertices"],r["face_edges"])==(
                expected["faces"],expected["face_edges"],expected["face_edges"]),(pid,role,"planar inventory")
            vertices=expected.get("vertices",expected.get("box_corners"))
            lines=list(zip(*vertices))
            bounds=[float(fn(x))/1000 for fn in (min,max) for x in lines]
            assert len(r["bounds_mm"])==6 and all(abs(a-b)<=.001 for a,b in zip(bounds,r["bounds_mm"])),(
                pid,role,"world bounds",bounds,r["bounds_mm"])
            if role=="native" and "stages" in expected:
                assert [x["stage"] for x in r["stages"]]==[x["name"] for x in expected["stages"]]
                for recorded,model in zip(r["stages"],expected["stages"]):
                    want_volume=float(model["volume"])/10**9
                    limit=min(.1,max(.001,1e-10*want_volume))
                    assert abs(recorded["volume_mm3"]-want_volume)<=limit,(pid,"stage volume",model["name"])
            summary[role][pid]={"expected_volume_mm3":v,"observed_volume_mm3":r["volume_mm3"],
                "ceiling_mm3":ceiling,"expected_bounds_mm":bounds,"observed_bounds_mm":r["bounds_mm"],
                "expected_planar_face_count":expected["faces"],"observed_planar_face_count":r["faces"]}
    expected_pairs={tuple(sorted(x)) for x in combinations(want,2)}
    for lane in ("native_contacts","step_contacts"):
        got=metrics[lane]
        assert len(got)==len(expected_pairs)
        assert {tuple(x["part_ids"]) for x in got}==expected_pairs
        assert all(0<=p["intersection_mm3"]<=.001 for p in got)
    if "native_fit" in metrics or "step_fit" in metrics:
        kind=concept["kind"]
        for lane in ("native_fit","step_fit"):
            got=metrics[lane]
            if kind=="polygon_frame":
                assert len(got)==len(fit["seam_areas"])
                for i,(row,a) in enumerate(zip(got,fit["seam_areas"])):
                    assert row["part_ids"]==[f"member-{i+1:02d}",f"member-{(i-1)%len(got)+1:02d}"]
                    assert row["kind"]=="miter-seam" and len(row["face_areas_mm2"])==2
                    assert all(abs(x-float(a)/1e6)<=.001 for x in row["face_areas_mm2"])
            elif kind=="through_dovetail":
                spec=concept["specification"]
                assert len(got)==2*spec["tail_count"]
                for i,row in enumerate(got):
                    assert row["part_ids"]==[spec["tail_part_id"],spec["pin_part_id"]]
                    assert row["kind"]=="through-dovetail-flank"
                    assert row["tail"]==1+i//2 and row["side"]==i%2
                    for field,count,witness,unit in (
                            ("face_areas_mm2",2,fit["flank_area"],1e6),
                            ("clearance_y_mm",4,fit["y_gap"],1000),
                            ("clearance_normal_mm",4,fit["normal_gap"],1000)):
                        a=row[field]
                        assert len(a)==count
                        assert all(abs(x-float(witness)/unit)<=.001 for x in a)
            else:
                assert not got
    return summary


def _json_value(x):
    if isinstance(x,Q):
        return {"numerator":str(x.numerator),"denominator":str(x.denominator)}
    if isinstance(x,D):
        return str(x)
    raise TypeError(type(x).__name__)


def fixture_receipts(directory):
    """Check each returned oracle plan; emit complete independent anchors."""
    from design_factory.angled_oracle import derive
    prove_pi()
    receipts={}
    examples = sorted(directory.glob("*.json"))
    assert len(examples)==10,([p.name for p in examples],"Expected A1–A10")
    for p in examples:
        data=p.read_bytes()
        concept=json.loads(data)
        receipts[p.stem]=dict(concept_sha256=sha256(data).hexdigest(),**verify(concept,derive(concept)))
    return receipts



def _put(c,path,v):
    q=c
    for key in path[:-1]:
        q=q[key]
    q[path[-1]]=v


def _unset(c,path):
    q=c
    for key in path[:-1]:
        q=q[key]
    del q[path[-1]]


def concept_faults(by_kind):
    """Return distinct direct invalid concept bytes and required denial class.

    Each invalid payload's SHA is separately approved for the *test*, ensuring
    semantic validation (not just lineage) is exercised. Test wiring must also
    prove zero launches, no committed artifacts, and unchanged attacked bytes.
    """
    frame=by_kind["regular"]
    irr=by_kind["explicit_convex"]
    stock=by_kind["straight_stock"]
    dovetail=by_kind["through_dovetail"]
    rows={}
    def encode(c):
        return json.dumps(c,sort_keys=True,separators=(",",":")).encode()+b"\n"
    def put(name,c,path,val):
        q=deepcopy(c);_put(q,path,val);rows[name]=encode(q)
    def delete(name,c,path):
        q=deepcopy(c);_unset(q,path);rows[name]=encode(q)
    sp=("specification",)
    board=sp+("parts",0)
    end=board+("ends",)
    bad=[
        ("wrong-version",frame,("schema_version",),7),
        ("wrong-frame",frame,("coordinate_frame",),"left-handed"),
        ("unsupported-unit",frame,("unit",),"mm"),
        ("unsupported-kind",frame,("kind",),"mixed"),
        ("token-traversal",frame,sp+("material_id",),"../saw"),
        ("unexpected-field",frame,("toolpath",),"not-allowed"),
        ("nominal-inference",stock,board+("nominal_lumber",),"2x4"),
        ("unknown-branch",frame,sp+("form",),"curve"),
        ("boolean-thickness",frame,sp+("thickness_um",),False),
        ("float-thickness",frame,sp+("thickness_um",),19050.0),
        ("string-thickness",frame,sp+("thickness_um",),"3/4 in"),
        ("off-grid-thickness",frame,sp+("thickness_um",),19055),
        ("unsupported-regular-side-count",frame,sp+("sides",),5),
        ("wrong-first-edge",frame,sp+("first_edge_direction",),"-X"),
        ("overflow-length",frame,sp+("outer_side_um",),10**90),
        ("outside-world-raw-placement",frame,sp+("origin_um",),[4096000,0,0]),
        ("outside-world-negative",frame,sp+("origin_um",),[-10,0,0]),
        ("outer-edge-too-short",frame,sp+("outer_side_um",),19990),
        ("width-too-wide",frame,sp+("member_width_um",),200010),
        ("inner-offset-collapse",frame,sp+("member_width_um",),200000),
        ("frame-too-many-vertices",irr,sp+("vertices_um",),[[i*20000,i*20000] for i in range(13)]),
        ("frame-duplicate-vertex",irr,sp+("vertices_um",),[[0,0],[40000,0],[40000,0],[0,40000]]),
        ("frame-noncanonical-start",irr,sp+("vertices_um",),[[40000,0],[40000,40000],[0,40000],[0,0]]),
        ("frame-clockwise",irr,sp+("vertices_um",),[[0,0],[0,40000],[40000,40000],[40000,0]]),
        ("frame-concave",irr,sp+("vertices_um",),[[0,0],[120000,0],[40000,40000],[120000,120000],[0,120000]]),
        ("frame-self-crossing",irr,sp+("vertices_um",),[[0,0],[120000,120000],[0,120000],[120000,0]]),
        ("frame-collinear",irr,sp+("vertices_um",),[[0,0],[40000,0],[80000,0],[80000,80000],[0,80000]]),
        ("frame-near-degenerate",irr,sp+("vertices_um",),[[0,0],[80000,0],[160000,100],[160000,80000],[0,80000]]),
        ("compound-cut",stock,board+("cut_family",),"compound"),
        ("direct-angle-not-admitted",stock,end+("min","angle_deg"),10),
        ("intercept-outside-stock",stock,end+("min","at_zero_um"),4096000),
        ("crossing-end-planes",stock,end+("max","at_zero_um"),0),
        ("negative-intercept",stock,end+("min","at_max_um"),-10),
        ("duplicate-stock-id",stock,sp+("parts",),[stock["specification"]["parts"][0]]*2),
        ("too-many-boards",stock,sp+("parts",),[dict(stock["specification"]["parts"][0],part_id=f"board-{i}") for i in range(17)]),
        ("improper-permutation",stock,board+("axis_permutation",),["x","z","y"]),
        ("arbitrary-rotation",stock,board+("rotation_deg",),11),
        ("invalid-ratio-zero-denominator",dovetail,sp+("slope_denominator",),0),
        ("invalid-ratio-too-steep",dovetail,sp+("slope_numerator",),20),
        ("invalid-ratio-not-reduced",dovetail,sp+("slope_denominator",),2),
        ("dovetail-tail-count",dovetail,sp+("tail_count",),9),
        ("dovetail-overwide-tail",dovetail,sp+("root_width_um",),200000),
        ("dovetail-pin-web-collapse",dovetail,sp+("end_margin_um",),10),
        ("dovetail-overlap-sockets",dovetail,sp+("width_um",),30000),
        ("dovetail-negative-clearance",dovetail,sp+("clearance_um",),-10),
        ("dovetail-excess-clearance",dovetail,sp+("clearance_um",),510),
        ("dovetail-non-grid-clearance",dovetail,sp+("clearance_um",),5),
        ("dovetail-duplicate-id",dovetail,sp+("tail_part_id",),dovetail["specification"]["pin_part_id"]),
    ]
    for name,c,path,v in bad:
        put(name,c,path,v)
    q=deepcopy(stock)
    q["specification"]["parts"]=[q["specification"]["parts"][0]]
    row=q["specification"]["parts"][0]
    l=row["stock_length_um"]
    row["ends"]={"min":{"at_zero_um":0,"at_max_um":0},"max":{"at_zero_um":4990,"at_max_um":l}}
    rows["stock-min-web"]=encode(q)
    overlapping=deepcopy(row)
    row["ends"]["max"]["at_zero_um"]=l
    overlapping["part_id"]="probe-overlap"
    overlapping["ends"]=deepcopy(row["ends"])
    q["specification"]["parts"].append(overlapping)
    rows["unplanned-stock-overlap"]=encode(q)
    q=deepcopy(dovetail)
    q["specification"]["slope_numerator"]=2
    q["specification"]["slope_denominator"]=12
    rows["invalid-ratio-not-reduced"]=encode(q)
    delete("missing-required-intercept",stock,end+("min","at_zero_um"))
    rows["duplicate-root-key"]=b'{"schema_version":1,'+encode(frame)[1:]
    rows["duplicate-nested-key"]=encode(frame).replace(b'"form":"regular"',b'"form":"regular","form":"regular"')
    rows["invalid-json"]=b'{"specification":'
    rows["nonfinite-json"]=encode(frame).replace(str(frame["specification"]["thickness_um"]).encode(),b"NaN",1)
    rows["concept-input-size-cap"]=encode(frame)+b" "*65536
    return rows



CONCEPT_EXPECT = {
    **dict.fromkeys(("wrong-version","wrong-frame","unsupported-unit","unsupported-kind","unexpected-field",
        "nominal-inference","outside-world-negative","arbitrary-rotation"),"INVALID_ANGLED_CONCEPT"),
    **dict.fromkeys(("unknown-branch","boolean-thickness","float-thickness","string-thickness","off-grid-thickness",
        "unsupported-regular-side-count","wrong-first-edge","overflow-length","outer-edge-too-short","width-too-wide",
        "inner-offset-collapse","frame-too-many-vertices","frame-duplicate-vertex","frame-noncanonical-start",
        "frame-clockwise","frame-concave","frame-self-crossing","frame-collinear","frame-near-degenerate"),
        "INVALID_FRAME_GEOMETRY"),
    **dict.fromkeys(("compound-cut","direct-angle-not-admitted","intercept-outside-stock","crossing-end-planes",
        "negative-intercept","stock-min-web","missing-required-intercept"),"INVALID_END_CUT"),
    **dict.fromkeys(("invalid-ratio-zero-denominator","invalid-ratio-too-steep","invalid-ratio-not-reduced",
        "dovetail-tail-count","dovetail-overwide-tail","dovetail-pin-web-collapse","dovetail-overlap-sockets",
        "dovetail-negative-clearance","dovetail-excess-clearance","dovetail-non-grid-clearance"),
        "INVALID_DOVETAIL"),
    **dict.fromkeys(("duplicate-stock-id","dovetail-duplicate-id"),"DUPLICATE_PART_ID"),
    **dict.fromkeys(("duplicate-root-key","duplicate-nested-key"),"DUPLICATE_FIELD"),
    "token-traversal":"INVALID_ANGLED_ID","outside-world-raw-placement":"ANGLED_WORLD_ENVELOPE",
    "too-many-boards":"ANGLED_PART_LIMIT","improper-permutation":"INVALID_ORIENTATION",
    "unplanned-stock-overlap":"ANGLED_RAW_INTERSECTION","invalid-json":"INVALID_JSON",
    "nonfinite-json":"INVALID_NUMBER","concept-input-size-cap":"ARTIFACT_SIZE",
}


def preworker(lane, examples):
    """Public entry point, mutate each concept, retain all denial evidence."""
    import traceback
    data={name:json.loads(path.read_bytes()) for name,path in examples.items()}
    by_kind={"regular":_case(data,3),"explicit_convex":_case(data,5),
        "straight_stock":_case(data,6),"through_dovetail":_case(data,9)}
    results={}
    faults=concept_faults(by_kind)
    assert faults.keys()==CONCEPT_EXPECT.keys()
    for name,payload in faults.items():
        def execute():
            return lane.run("bad-concept-"+name,{"concept":("concept.json",payload)},tools=False,
                expected=(2,"invalid_input",CONCEPT_EXPECT[name]),workers=0)[0]
        try:
            results[name]={"status":"PASS","details":execute()}
        except Exception:
            results[name]={"status":"FAIL","traceback":traceback.format_exc()[-7000:]}
        print(f"preworker {name}: {results[name]['status']}",flush=True)
    return results


def _case(rows,n):
    return rows[f"a{n:02d}"] if f"a{n:02d}" in rows else rows[f"a{n}"]


def substitutions(lane, raw_concept, source):
    """Direct coherent v7 provenance/geometry forgeries at public v8 ingress.

    Each altered upstream source is rebound consistently in its enclosing
    manifest and v8 task, with the forged manifest independently approved by
    the synthetic harness. Hash-only validation cannot catch these probes.
    """
    import traceback
    kind=json.loads(raw_concept)["kind"]
    objects={p.name:p.read_bytes() for p in source.iterdir()}
    original={k:sha256(v).hexdigest() for k,v in objects.items()}
    manifest=json.loads(objects["result.json"])
    assert manifest["concept_sha256"]==sha256(raw_concept).hexdigest()
    for row in manifest["artifacts"]:
        b=objects[row["path"]]
        assert row["sha256"]==sha256(b).hexdigest() and row["size"]==len(b)
    clean={"concept":("concept.json",raw_concept),"cad-manifest":("cad-result.json",objects["result.json"])}
    clean.update({r:(r+".json",objects[r+".json"]) for r in ("angled-parts","angled-mesh","angled-fit")})
    lane.run("coherent-control-"+kind.replace("_","-"),clean,version=8,tools=False,workers=0,
             expected=(6,"blocked","MISSING_TOOL"))
    pid=next(iter(manifest["measurements"]["native"]))
    def wire(x):
        return json.dumps(x,sort_keys=True,separators=(",",":")).encode()+b"\n"
    def mutate(d,case):
        m=d["measurements"]
        step=m["step"][pid]
        proof=m["native"][pid]
        if case=="step-face-inventory":
            step["faces"]+=1
            step["face_vertices"]+=4
            step["face_edges"]+=4
        elif case=="cad-face-inventory":
            for q in (proof,proof["stages"][-1]):
                q["faces"]-=1
                q["face_vertices"]-=4
                q["face_edges"]-=4
        elif case=="intermediate-stage-bounds":
            proof["stages"][0]["bounds_mm"][0]+=.05
        elif case=="volume-and-interval":
            step["volume_mm3"]+=2
            step["volume_interval_mm3"]=[a+2 for a in step["volume_interval_mm3"]]
        elif case=="volume-interval-only":
            step["volume_interval_mm3"][1]+=2
        elif case=="independent-overlap":
            m["native_contacts"][0]["intersection_mm3"]=.025
        elif case=="independent-contact-omission":
            m["step_contacts"].pop()
        elif case=="native-fit-area":
            m["native_fit"][0]["face_areas_mm2"][0]+=.25
        elif case=="step-fit-omission":
            m["step_fit"].pop()
        elif case=="native-flank-gap":
            m["native_fit"][0]["clearance_normal_mm"]=[x+.025 for x in m["native_fit"][0]["clearance_normal_mm"]]
        elif case=="forged-mesh-metrics":
            m["mesh"]["triangles"]+=1
        else:
            raise ValueError(case)
    def alter(obj,role,probe):
        if probe=="pair-delete":
            obj["fit"]["pairs"].pop()
        elif probe=="interval-pointer":
            def first_interval(q):
                if isinstance(q,list):
                    for x in q:
                        hit=first_interval(x)
                        if hit is not None:
                            return hit
                elif isinstance(q,dict):
                    if {"lo","hi","method","source"} <= q.keys():
                        return q
                    for x in q.values():
                        hit=first_interval(x)
                        if hit is not None:
                            return hit
                return None
            q=first_interval(obj)
            assert q is not None
            q["source"]="/forged"
        elif probe=="zero-gap-substitution":
            obj["fit"]["normal_gap_um"]={"numerator":0,"denominator":1}
        elif probe=="extra-part":
            obj["parts"].append(deepcopy(obj["parts"][-1]))
        else:
            raise ValueError(probe)
    matrix=[(name,"cad-manifest") for name in ("step-face-inventory","cad-face-inventory","intermediate-stage-bounds",
        "volume-and-interval","volume-interval-only","independent-overlap","independent-contact-omission",
        "native-fit-area","step-fit-omission","forged-mesh-metrics")]
    matrix.extend((("pair-delete","angled-fit"),("extra-part","angled-parts"),("interval-pointer","angled-parts")))
    if kind=="through_dovetail":
        matrix=[("native-flank-gap","cad-manifest"),("zero-gap-substitution","angled-fit")]
    results={}
    for probe,changed_role in matrix:
        name="coherent-"+kind.replace("_","-")+"-"+probe
        rows={"concept":("concept.json",raw_concept)}
        d=deepcopy(manifest)
        try:
            for role in ("angled-parts","angled-mesh","angled-fit"):
                filename=role+".json"
                original_bytes=objects[filename]
                b=original_bytes
                if changed_role==role:
                    obj=json.loads(b)
                    alter(obj,role,probe)
                    b=wire(obj)
                    assert json.loads(b)!=json.loads(original_bytes)
                    row=next(x for x in d["artifacts"] if x["role"]==role)
                    row.update(sha256=sha256(b).hexdigest(),size=len(b))
                rows[role]=(filename,b)
            if changed_role=="cad-manifest":
                mutate(d,probe)
            assert d!=manifest
            rows["cad-manifest"]=("cad-result.json",wire(d))
            expected=(2,"invalid_input","ANGLED_LINEAGE_MISMATCH" if changed_role=="cad-manifest"
                      else "ANGLED_EXCHANGE_MISMATCH")
            lane.run(name,rows,version=8,tools=False,workers=0,expected=expected)
            results[name]={"status":"PASS","expected":expected,"role":changed_role,"name":name}
        except Exception:
            results[name]={"status":"FAIL","role":changed_role,"traceback":traceback.format_exc()[-7000:]}
        print(f"substitution {name}: {results[name]['status']}",flush=True)
    current={p.name:sha256(p.read_bytes()).hexdigest() for p in source.iterdir()}
    assert current==original
    return results


NATIVE_FAULTS={
    "flattened-history":("a6","native"),
    "lost-cutter-link":("a6","native"),
    "extra-cutter":("a6","native"),
    "shifted-board":("a6","native"),
    "rotated-board":("a6","native"),
    "intercept-volume-preserved":("a6","native"),
    "slope-volume-preserved":("a8","native"),
    "wrong-grain":("a6","native"),
    "wrong-feature-id":("a6","native"),
    "step-extra-solid":("a6","step"),
    "step-missing-solid":("a6","step"),
    "step-displaced-solid":("a6","step"),
}
NATIVE_DENIAL={
    "flattened-history":"mismatched native object type/name/label: Cut001_002",
    "lost-cutter-link":"mismatched native object type/name/label: Cutter001_001",
    "extra-cutter":"Board001 unexpected native dependencies",
    "shifted-board":"Board001 origin","rotated-board":"Board001 rotation",
    "intercept-volume-preserved":"native editable profile vertices differ from independent model",
    "slope-volume-preserved":"native editable profile vertices differ from independent model",
    "wrong-grain":"native metadata mismatch: GrainAxis","wrong-feature-id":"native metadata mismatch: FeatureId",
    "step-extra-solid":"STEP solid inventory mismatch","step-missing-solid":"STEP solid inventory mismatch",
    "step-displaced-solid":"STEP independently matched geometry missing or ambiguous:",
}


def native_mutate(mode,folder):
    """Create a real native corruption on a disposable evidence copy."""
    import FreeCAD as App
    import Part
    import Sketcher  # noqa: F401
    if mode.startswith("step-"):
        f=folder/"assembly.step"
        s=Part.Shape()
        s.read(str(f))
        solids=list(s.Solids)
        if mode=="step-extra-solid":
            clone=solids[-1].copy()
            clone.translate(App.Vector(0,0,60))
            solids.append(clone)
        elif mode=="step-missing-solid":
            assert len(solids)>1
            solids.pop()
        else:
            solids[0].translate(App.Vector(0.2,0.3,0.4))
        Part.Compound(solids).exportStep(str(f))
        return
    f=folder/"assembly.FCStd"
    doc=App.openDocument(str(f))
    try:
        board=doc.getObject("Board001")
        cut=doc.getObject("Cut001_001")
        cutter=doc.getObject("Cutter001_001")
        if mode=="flattened-history":
            final=next(o for o in board.Group if o.TypeId=="Part::Cut" and o.Visibility)
            static=doc.addObject("Part::Feature","BakedBoard")
            board.addObject(static)
            static.Label=final.Label
            static.Shape=final.Shape.copy()
            final.Visibility=False
            static.Visibility=True
            doc.removeObject(final.Name)
        elif mode=="lost-cutter-link":
            cut.Tool=None
            doc.removeObject(cutter.Name)
        elif mode=="extra-cutter":
            ob=doc.addObject("Part::Extrusion","UnapprovedCutter")
            board.addObject(ob)
            ob.Base=cutter.Base
            ob.DirMode="Custom"
            ob.Dir=cutter.Dir
            ob.LengthFwd=cutter.LengthFwd
            ob.Solid=True
            ob.Visibility=False
        elif mode=="shifted-board":
            pl=board.Placement
            pl.Base=pl.Base+App.Vector(.2,.3,.4)
            board.Placement=pl
        elif mode=="rotated-board":
            pl=board.Placement
            pl.Rotation=pl.Rotation.multiply(App.Rotation(App.Vector(0,0,1),.9))
            board.Placement=pl
        elif mode=="wrong-grain":
            board.GrainAxis="not-the-approved-grain"
        elif mode=="wrong-feature-id":
            cut.FeatureId="wrong-feature-id"
        elif mode in ("intercept-volume-preserved","slope-volume-preserved"):
            if mode=="intercept-volume-preserved":
                # The first part has a triangular cut; select the other
                # part's genuine four-vertex asymmetric cutter.
                cutter=doc.getObject("Cutter002_001")
                cut=doc.getObject("Cut002_001")
            profile=cutter.Base
            old=cut.Shape.Volume
            assert profile.GeometryCount==4
            pts=[profile.Geometry[j].StartPoint for j in range(profile.GeometryCount)]
            if mode=="intercept-volume-preserved":
                xmax=max(q.x for q in pts)
                xmin=min(q.x for q in pts)
                # For a rectangular dart cut from column x=xmin, tilt the
                # retained end while preserving mean intercept and volume.
                if sum(q.x==xmin for q in pts)!=2 or sum(q.x==xmax for q in pts)!=2:
                    # Typical miter trapezoid: reference side has two vertices,
                    # and the two far side intercepts have different x.
                    from collections import Counter
                    ref=next(x for x,n in Counter(q.x for q in pts).items() if n==2)
                    selected=[q for q in pts if q.x!=ref]
                else:
                    selected=[q for q in pts if q.x!=xmin]
                assert len(selected)==2
                selected[0].x+=.15
                selected[1].x-=.15
            else:
                # Change symmetric widening with opposite +/- shifts from
                # root to tip; the slot's integrated area is unchanged.
                by_x={}
                for q in pts:
                    by_x.setdefault(q.x,[]).append(q)
                assert len(by_x)==2 and all(len(v)==2 for v in by_x.values())
                for side,(x,qs) in enumerate(sorted(by_x.items())):
                    lo,hi=sorted(qs,key=lambda q:q.y)
                    sign=-1 if side else 1
                    lo.y-=sign*.12
                    hi.y+=sign*.12
            for j in reversed(range(profile.GeometryCount)):
                profile.delGeometry(j)
            profile.addGeometry([Part.LineSegment(a,b) for a,b in zip(pts,pts[1:]+pts[:1])],False)
            for j in range(len(pts)):
                profile.addConstraint(Sketcher.Constraint("Coincident",j,2,(j+1)%len(pts),1))
            doc.recompute()
            assert cut.Shape.isValid()
            assert abs(cut.Shape.Volume-old)<.001,(old,cut.Shape.Volume)
        else:
            raise ValueError(mode)
        doc.recompute()
        doc.saveAs(str(f))
        backup=folder/"assembly.FCStd1"
        if backup.exists():
            backup.unlink()
    finally:
        App.closeDocument(doc.Name)


def native_faults(output, fixtures, positive, native_python, native_lib):
    """Run all direct native injections separately using the exact native verifier."""
    import os
    import shutil
    import subprocess
    from time import perf_counter

    def identity(p):
        return sha256(p.read_bytes()).hexdigest()
    summary={}
    native_python,native_lib=str(native_python.resolve()),str(native_lib.resolve())
    verifier=ROOT/"design_factory"/"angled_verify.py"
    for name,(case,stage) in NATIVE_FAULTS.items():
        folder=(output/name).resolve()
        folder.mkdir(parents=True)
        source=_case(positive,int(case[1:]))
        fixture=_case(fixtures,int(case[1:]))
        marker=source/"result.json"
        if marker.exists():
            assert json.loads(marker.read_bytes())["concept_sha256"]==identity(fixture),case
        original=sorted(source.iterdir())
        required=[p for p in original if p.is_file()]
        before={p.name:identity(p) for p in [*required,fixture]}
        for p in required:
            shutil.copyfile(p,folder/p.name)
        target=folder/("assembly.step" if stage=="step" else "assembly.FCStd")
        cmd=[native_python,"-B",str(Path(__file__).resolve()),"--mutate",native_lib,name,str(folder)]
        cache=folder/"cache"
        cache.mkdir()
        env={**os.environ,"QT_QPA_PLATFORM":"offscreen","XDG_CACHE_HOME":str(cache)}
        started=perf_counter()
        mut=subprocess.run(cmd,cwd=folder,env=env,capture_output=True,timeout=60)
        (folder/"mutator.log").write_bytes(mut.stdout+mut.stderr)
        trial=folder/"must-not-exist.json"
        result={"matrix_id":name,"fixture":case,"expected":NATIVE_DENIAL[name],"expected_verifier_workers":1,
                "status":"FAIL","before":before,"workers":0,"verified_receipts":0}
        if mut.returncode==0 and identity(target)!=before[target.name]:
            result["attacked_sha256"]=identity(target)
            proc=subprocess.run([native_python,"-B",str(verifier),native_lib,str(folder),str(fixture.resolve()),str(trial)],
                cwd=folder,env=env,capture_output=True,timeout=90)
            (folder/"verifier.log").write_bytes(proc.stdout+proc.stderr)
            result.update(workers=1,verifier_exit=proc.returncode,verified_receipts=int(trial.exists()),
                observed=proc.stderr.decode(errors="replace").splitlines()[-4:])
            # Require a semantic denial; setup/import failures are not evidence.
            if (proc.returncode==1 and not trial.exists() and result["observed"]
                    and result["observed"][-1].startswith("ValueError:")
                    and NATIVE_DENIAL[name] in result["observed"][-1]):
                result["status"]="PASS"
        result["after"]={p.name:identity(p) for p in [*required,fixture]}
        if result["after"]!=before:
            result["status"]="FAIL"
        result["wall_seconds"]=round(perf_counter()-started,6)
        summary[name]=result
        shutil.rmtree(cache)
    return summary


if __name__=="__main__":
    if len(sys.argv)>1 and sys.argv[1]=="--mutate":
        sys.path[:0]=[sys.argv[2],str(ROOT)]
        native_mutate(sys.argv[3],Path(sys.argv[4]))
    else:
        sys.path.insert(0,str(ROOT))
        folder=Path(sys.argv[1]) if len(sys.argv)>1 else ROOT/"examples"/"angled"
        print(json.dumps(fixture_receipts(folder),default=_json_value,indent=2,sort_keys=True))
