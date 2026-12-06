"""Independent, integer practical woodworking geometry and nominal contact oracle."""
from fractions import Fraction
from itertools import combinations
from math import prod
from .contracts import JobError, require
from .joinery_oracle import canonical, cut_bounds, joint_fit
from .practical_contract import (CAP, COLLISION, CON, DIMS, FEAT, FIT, FRAME, JOINT_ERR,
                                 MAX, OVERLAP, WEB, face, validate)

PI_LOW=Fraction(314159265358979323846,10**20)
PI_HIGH=Fraction(314159265358979323847,10**20)

def basis(orientation):
    return [("xyz".index(a[-1]),-1 if a.startswith("-") else 1) for a in orientation]

def point(p,v):
    out=list(p["position_um"])
    for val,(i,s) in zip(v,basis(p["axis_permutation"])):
        out[i]+=val*s
    return out

def box_to_world(p, b):
    a=point(p,b[:3])
    z=point(p,b[3:])
    return [min(x,y) for x,y in zip(a,z)]+[max(x,y) for x,y in zip(a,z)]

def axis_name(p,axis,sign):
    world,direction=basis(p["axis_permutation"])[axis]
    return ("" if sign*direction>0 else "-")+"xyz"[world]

def unpack_axis(axis):
    return "xyz".index(axis[-1]),-1 if axis.startswith("-") else 1

def round_bounds(axis,p,length,radius):
    a,s=unpack_axis(axis)
    b=[x-radius for x in p]+[x+radius for x in p]
    start,end=p[a],p[a]+s*length
    b[a]=min(start,end)
    b[a+3]=max(start,end)
    return b

def sym(a,b=0):
    b=Fraction(b)
    return [str(a),str(b.numerator),str(b.denominator)]

def interval(symbol):
    a,n,d=map(int,symbol)
    b=Fraction(n,d)
    return (a+b*(PI_LOW if b>=0 else PI_HIGH), a+b*(PI_HIGH if b>=0 else PI_LOW))

def same_symbol(symbol):
    a,n,d=map(int,symbol)
    return a,Fraction(n,d)

def round_primitive(ident,kind,axis,xyz,h,r1,r2):
    return dict(id=ident,kind=kind,bounds_um=round_bounds(axis,xyz,h,max(r1,r2)),axis=axis,
                center_um=xyz,length_um=h,radius_um=r1,end_radius_um=r2)

def rectangular_box(ident,b):
    return dict(id=ident,kind="box",bounds_um=list(b))

def physical_volume(p):
    if p["kind"]=="box":
        return volume(p["bounds_um"]),Fraction(0)
    r,t,h=(p[k] for k in ("radius_um","end_radius_um","length_um"))
    return 0,Fraction(h*(r*r+r*t+t*t),3)

def volume(b):
    return prod(b[i+3]-b[i] for i in range(3))

def overlap(a,b):
    lo=[max(a[i],b[i]) for i in range(3)]
    hi=[min(a[i],b[i]) for i in range(3,6)]
    return lo+hi if all(x<y for x,y in zip(lo,hi)) else None

def may_contact(a,b):
    return all(max(a[i],b[i])<=min(a[i+3],b[i+3]) for i in range(3))

def within(b,a):
    return all(a[i]<=b[i]<=b[i+3]<=a[i+3] for i in range(3))

def bounds_valid(b):
    require(all(0<=b[i]<b[i+3]<=2*MAX for i in range(3)),CON)

def expand(features):
    for f in sorted(features,key=lambda row:row["feature_id"]):
        k=f["kind"]
        if k!="hole_pattern":
            yield f,None
            continue
        u,v=f["origin_um"]
        r,c=f["rows"],f["columns"]
        for i in range(r):
            for j in range(c):
                child={"kind":f["termination"]+"_hole","feature_id":f'{f["feature_id"]}-r{i+1:02}-c{j+1:02}',
                       "face":f["face"],"center_um":[u+j*f["column_pitch_um"],v+i*f["row_pitch_um"]],
                       "diameter_um":f["diameter_um"],"tool_id":f["tool_id"]}
                if f["termination"]=="blind":
                    child["depth_um"]=f["depth_um"]
                yield child,f["feature_id"]

def cut_group(p,f,pattern,dims):
    k=f["kind"]
    axis,sign=face(f["face"])
    u,v=[i for i in range(3) if i!=axis]
    end=0 if sign==1 else dims[axis]
    def tag(primitive,tid):
        return dict(primitive,feature_id=f["feature_id"],pattern_id=pattern,source=f,tool_id=tid)
    def cut_box(i,b):
        name=f["feature_id"]+(f"-p{i:02}" if i else "")
        return tag(rectangular_box(name,box_to_world(p,b)),f["tool_id"])
    def prism(lower,upper,h):
        a,b=[0]*3,[0]*3
        a[u],a[v]=lower
        b[u],b[v]=upper
        a[axis],b[axis]=sorted((end,end+sign*h))
        return a+b
    def cut_round(i,c,r,t,offset,h,tid):
        name=f["feature_id"]+(f"-p{i:02}" if i else "")
        xyz=[0]*3
        xyz[u],xyz[v]=c
        xyz[axis]=end+sign*offset
        return tag(round_primitive(name,"cylinder" if r==t else "cone",axis_name(p,axis,sign),
                                   point(p,xyz),h,r,t),tid)
    if k in ("dado","rabbet"):
        try:
            local=cut_bounds(p,f)
        except JobError:
            raise JobError("invalid_input",FEAT) from None
        return [cut_box(0,local)],None
    if k in ("blind_hole","through_hole","counterbore","countersink"):
        center=f["center_um"]
        larger=(f["diameter_um"] if "diameter_um" in f else f["mouth_diameter_um"])//2
        require(all(WEB+larger<=x<=dims[i]-WEB-larger for i,x in zip((u,v),center)),FEAT)
        depth=f.get("depth_um",dims[axis])
        require("depth_um" not in f or depth<=dims[axis]-WEB,FEAT)
        if k in ("counterbore","countersink"):
            small=f["pilot_diameter_um"]//2
            recess=f.get("recess_depth_um",larger-small)
            require(recess<depth,FEAT)
            return [cut_round(1,center,larger,larger if k=="counterbore" else small,0,recess,f["recess_tool_id"]),
                    cut_round(2,center,small,small,recess,depth-recess,f["tool_id"])],None
        return [cut_round(0,center,larger,larger,0,depth,f["tool_id"])],None
    lo=f["lower_um"]
    hi=[x+y for x,y in zip(lo,f["size_um"])]
    extent=(dims[u],dims[v])
    if k in ("mortise","tenon"):
        require(all(WEB<=a<b<=w-WEB for a,b,w in zip(lo,hi,extent)),FEAT)
    else:
        edges=sum(a==0 for a in lo)+sum(b==w for b,w in zip(hi,extent))
        require(2<=edges<=3 and all((a==0 or a>=WEB) and (b==w or b<=w-WEB)
                                   for a,b,w in zip(lo,hi,extent)),FEAT)
    h=f.get("length_um",f.get("depth_um"))
    require(h<=dims[axis]-WEB,FEAT)
    if k!="tenon":
        return [cut_box(0,prism(lo,hi,h))],None
    # Four disjoint end shoulder rectangles. Their union is stock end minus
    # the tongue and meets but never positively overlaps at internal edges.
    regions=(((0,0),(lo[0],extent[1])),((hi[0],0),extent),
             ((lo[0],0),(hi[0],lo[1])),((lo[0],hi[1]),(hi[0],extent[1])))
    return [cut_box(i,prism(a,b,h)) for i,(a,b) in enumerate(regions,1)],box_to_world(p,prism(lo,hi,h))

def contact(ident,kind,gap,a=0,b=0):
    return dict(id=ident,type=kind,gap_um=gap,area_um2=sym(a,b) if not gap else sym(0))

def feature_info(joints_refs, parts, p, f, kinds):
    fid=(p,f)
    require(p in parts and f in parts[p] and fid not in joints_refs,JOINT_ERR)
    value=parts[p][f]
    require(value["row"]["kind"] in kinds,JOINT_ERR)
    joints_refs.add(fid)
    return value

def face_locus(board, f):
    axis,sign=face(f["face"])
    point_local=[0]*3
    if sign<0:
        point_local[axis]=board[DIMS[axis]]
    world=axis_name(board,axis,sign)
    a,d=unpack_axis(world)
    return a,d,point(board,point_local)[a]

def mortise_fit(j,h,g,m,t):
    a,s,plane=face_locus(h["row"],m["row"])
    b,d,origin=face_locus(g["row"],t["row"])
    pocket=m["cuts"][0]["bounds_um"]
    tongue=t["tongue"]
    length=t["row"]["length_um"]
    require(a==b and s==-d and origin+d*length==plane,FIT)
    require(within(tongue,pocket) and overlap(h["stock_bounds_um"],g["stock_bounds_um"]) is not None,FIT)
    require((g["stock_bounds_um"][a+3] if s>0 else g["stock_bounds_um"][a])==origin,FIT)
    direction=sorted(([k for k in range(3) if k!=face(m["row"]["face"])[0]]))
    gaps=[]; cs=[]
    for i,local in enumerate(direction):
        u,sign=basis(h["row"]["axis_permutation"])[local]
        low=tongue[u]-pocket[u]; high=pocket[u+3]-tongue[u+3]
        g_lo,g_hi=(low,high) if sign>0 else (high,low)
        gaps.extend([g_lo,g_hi])
        other=next(k for k in range(3) if k not in (u,a))
        surface=(tongue[other+3]-tongue[other])*length
        cs.extend([contact(("u" if i==0 else "v")+"-low","plane",g_lo,surface),
                   contact(("u" if i==0 else "v")+"-high","plane",g_hi,surface)])
    tip=m["row"]["depth_um"]-length
    require(tip==j["tip_clearance_um"] and gaps==j["side_clearance_um"],FIT)
    dims=[tongue[k+3]-tongue[k] for k in range(3) if k!=a]
    cs.append(contact("tip","plane",tip,prod(dims)))
    return [length],cs,[tongue]

def lap_fit(j,h,g,m,t):
    a,s,pa=face_locus(h["row"],m["row"])
    b,d,pb=face_locus(g["row"],t["row"])
    raw=overlap(h["stock_bounds_um"],g["stock_bounds_um"])
    require(raw is not None and a==b and s==-d and
            h["row"]["stock_thickness_um"]==g["row"]["stock_thickness_um"] and
            all(h["stock_bounds_um"][i]==g["stock_bounds_um"][i] for i in (a,a+3)) and
            h["row"]["grain_axis"]!=g["row"]["grain_axis"],FIT)
    dim=[i for i in range(3) if i!=a]
    require(all(z["cuts"][0]["bounds_um"][i]==raw[i] for z in (m,t) for k in dim for i in (k,k+3)),FIT)
    gap=m["row"]["depth_um"]+t["row"]["depth_um"]-h["row"]["stock_thickness_um"]
    require(gap==j["gap_um"],FIT)
    sizes=[raw[k+3]-raw[k] for k in dim]
    return sizes,[contact("lap","plane",gap,prod(sizes))],[raw]

def legacy_fit(j,h,g,m,n):
    require(not any(x.startswith("-") for c in (h,g) for x in c["row"]["axis_permutation"]),FIT)
    hh={"row":h["row"],"raw":tuple(h["stock_bounds_um"]),"features":{
        j["feature_id"]:{"row":m["row"],"local":cut_bounds(h["row"],m["row"])}}}
    gg={"row":g["row"],"raw":tuple(g["stock_bounds_um"]),"features":{
        x["id"]:{"world":tuple(x["bounds_um"])} for x in g["cuts"]}}
    try:
        r=joint_fit(j,hh,gg)
    except JobError:
        raise JobError("invalid_input",FIT) from None
    bounds=box_to_world(h["row"],r["engagement_bounds_local_um"])
    return ([r["penetration_um"],r["engaged_run_um"]],
            [contact(k,"plane",v["gap_um"],v["contact_area_um2"]) for k,v in sorted(r["walls"].items())],
            [bounds],r["walls"])

def dowel_fit(j,h,g,m,t,pin):
    a,s,plane=face_locus(h["row"],m["row"])
    b,d,next_plane=face_locus(g["row"],t["row"])
    p=pin["solid"]
    require(a==b and s==-d and plane==next_plane and unpack_axis(p["axis"])[0]==a and
            overlap(h["stock_bounds_um"],g["stock_bounds_um"]) is None,FIT)
    center=p["center_um"]
    other=[i for i in range(3) if i!=a]
    start,end=center[a],center[a]+p["length_um"]
    require(start<plane<end,FIT)
    fits=[]; cs=[]; bounds=[]
    for i,(f,direction) in enumerate(((m,s),(t,d))):
        prim=f["cuts"][0]
        require(all(prim["center_um"][k]==center[k] for k in other),FIT)
        radius=p["radius_um"]
        depth=(end-plane if direction>0 else plane-start)
        tip=prim["length_um"]-depth
        radial=prim["radius_um"]-radius
        require(tip==j["tip_clearance_um"][i] and radial==j["radial_clearance_um"][i],FIT)
        fits.append(depth)
        cs.extend([contact(f"{i+1}-side","cylinder",radial,b=2*radius*depth),
                   contact(f"{i+1}-tip","disk",tip,b=radius*radius)])
        loc=list(center);loc[a]=plane
        bounds.append(round_bounds(prim["axis"],loc,depth,radius))
    return fits,cs,bounds

def cylinder_against_box(c,b):
    a,_=unpack_axis(c["axis"])
    cb=c["bounds_um"]
    if cb[a+3]<b[a] or cb[a]>b[a+3]:
        return False
    p=c["center_um"]
    dist=sum(max(b[i]-p[i],p[i]-b[i+3],0)**2 for i in range(3) if i!=a)
    # Tangency and axial end touch are real contact, not admitted for
    # an unrelated pin, even though they do not yield a common volume.
    return dist<=c["radius_um"]**2

def potential_pin_pair(p,q):
    a,_=unpack_axis(p["axis"]); b,_=unpack_axis(q["axis"])
    x=p["center_um"]; y=q["center_um"]
    P=p["bounds_um"]; Q=q["bounds_um"]
    r,s=p["radius_um"],q["radius_um"]
    if a==b:
        return (max(P[a],Q[a])<=min(P[a+3],Q[a+3]) and
                sum((x[i]-y[i])**2 for i in range(3) if i!=a)<=(r+s)**2)
    k=3-a-b
    u=r*r-max(Q[b]-x[b],x[b]-Q[b+3],0)**2
    v=s*s-max(P[a]-y[a],y[a]-P[a+3],0)**2
    if min(u,v)<0:
        return False
    gap=(x[k]-y[k])**2-u-v
    return gap<=0 or gap*gap<=4*u*v

def rect_cells(stock,boxes):
    """Independent rectilinear arrangement volume; cap before cell iteration."""
    from itertools import product
    planes=[sorted({stock[a],stock[a+3],*(v for b in boxes for v in (b[a],b[a+3]))}) for a in range(3)]
    n=prod(len(p)-1 for p in planes)
    require(n<=4096,CAP)
    size=0
    for c in product(*(zip(p,p[1:]) for p in planes)):
        if not any(all(b[i]<=c[i][0]<b[i+3] for i in range(3)) for b in boxes):
            size+=prod(hi-lo for lo,hi in c)
    return n,size

def evaluate(raw):
    data=validate(raw)
    components={}; features={}; cost=0
    counts=dict(boards=len(data["parts"]),pins=len(data["pins"]),components=len(data["parts"])+len(data["pins"]),
                features=0,primitives=0,joints=len(data["joints"]),cells=0)
    for p in sorted(data["parts"],key=lambda v:v["part_id"]):
        pid=p["part_id"]
        p=dict(p,features=sorted(p["features"],key=lambda v:v["feature_id"]))
        dims=[p[k] for k in DIMS]
        stock=box_to_world(p,[0,0,0,*dims])
        bounds_valid(stock)
        groups={}
        cuts=[]
        for f,pattern in expand(p["features"]):
            prim,tongue=cut_group(p,f,pattern,dims)
            fid=f["feature_id"]
            groups[fid]=dict(row=f,cuts=prim,tongue=tongue)
            b=[min(v["bounds_um"][i] for v in prim) for i in range(3)]+[
                max(v["bounds_um"][i] for v in prim) for i in range(3,6)]
            groups[fid]["bounds"]=b
            require(all(within(v["bounds_um"],stock) for v in prim),FEAT)
            require(not any(overlap(x["bounds_um"],y["bounds_um"]) for x,y in combinations(prim,2)),FEAT)
            counts["features"]+=1
            cuts.extend(prim)
        for a,b in combinations(groups.values(),2):
            x,y=a["bounds"],b["bounds"]
            require(any(max(y[i]-x[i+3],x[i]-y[i+3])>=WEB for i in range(3)),OVERLAP)
        ncells,rect_volume=rect_cells(stock,[q["bounds_um"] for q in cuts if q["kind"]=="box"])
        counts["cells"]+=ncells
        require(counts["cells"]<=16384,CAP)
        counts["primitives"]+=len(cuts)
        parts=[physical_volume(q) for q in cuts]
        a,b=sum(v[0] for v in parts),sum(v[1] for v in parts)
        require(rect_volume==volume(stock)-a,FEAT)
        value=sym(rect_volume,-b)
        require(interval(value)[0]>0,FEAT)
        components[pid]=dict(row=p,kind="board",stock_bounds_um=stock,finished_bounds_um=stock,cuts=cuts,
                             stock_volume=sym(volume(stock)),volume=value,solid=rectangular_box("stock",stock),joint_ids=[])
        features[pid]=groups
    for p in sorted(data["pins"],key=lambda v:v["pin_id"]):
        pid=p["pin_id"]
        r=p["diameter_um"]//2
        prim=round_primitive("pin","cylinder",p["axis"],p["start_center_um"],p["length_um"],r,r)
        stock=prim["bounds_um"]
        bounds_valid(stock)
        v=sym(*physical_volume(prim))
        components[pid]=dict(row=p,kind="pin",stock_bounds_um=stock,finished_bounds_um=stock,cuts=[],
                             stock_volume=v,volume=v,solid=prim,joint_ids=[])
    refs=set(); fit_rows=[]; jointpairs={}; pinmap={}
    for j in sorted(data["joints"],key=lambda v:v["joint_id"]):
        kind=j["kind"]
        fid=j["joint_id"]
        if kind in ("dado_fit","rabbet_fit","mortise_tenon"):
            first,second=j["host_id"],j["guest_id"]
        else:
            first,second=j["first_id"],j["second_id"]
        require(first!=second,JOINT_ERR)
        pair=tuple(sorted((first,second)))
        prior=jointpairs.setdefault(pair,[])
        require(not prior or all(k=="dowel_fit" for k,_ in prior) and kind=="dowel_fit",JOINT_ERR)
        prior.append((kind,fid))
        h,g=components[first],components[second]
        if kind!="half_lap_fit":
            require(not any(x.startswith("-") for part in (h,g) for x in part["row"]["axis_permutation"]),FIT)
        additional={}
        if kind in ("dado_fit","rabbet_fit"):
            x=feature_info(refs,features,first,j["feature_id"],(kind.removesuffix("_fit"),))
            engage,c,b,wall=legacy_fit(j,h,g,x,None)
            additional["walls"]=wall
        elif kind=="mortise_tenon":
            x=feature_info(refs,features,first,j["mortise_feature_id"],("mortise",))
            y=feature_info(refs,features,second,j["tenon_feature_id"],("tenon",))
            engage,c,b=mortise_fit(j,h,g,x,y)
        elif kind=="half_lap_fit":
            x=feature_info(refs,features,first,j["first_feature_id"],("half_lap",))
            y=feature_info(refs,features,second,j["second_feature_id"],("half_lap",))
            engage,c,b=lap_fit(j,h,g,x,y)
        else:
            x=feature_info(refs,features,first,j["first_feature_id"],("blind_hole",))
            y=feature_info(refs,features,second,j["second_feature_id"],("blind_hole",))
            pin=j["pin_id"]
            pinmap[pin]=(pair,fid)
            components[pin]["joint_ids"].append(fid)
            engage,c,b=dowel_fit(j,h,g,x,y,components[pin])
        for p in (h,g):
            p["joint_ids"].append(fid)
        fit_rows.append(dict(j,engagement_um=engage,contact=c,engagement_bounds_um=b,
                             finished_intersection_volume_um3="0",**additional))
    for pid,g in features.items():
        for fid,entry in g.items():
            require(entry["row"]["kind"] not in ("tenon","half_lap") or (pid,fid) in refs,JOINT_ERR)
    components=dict(sorted(components.items()))
    board={k:v["stock_bounds_um"] for k,v in components.items() if v["kind"]=="board"}
    pairs=[]
    for x,y in combinations(components,2):
        a,b=components[x],components[y]
        common=overlap(a["stock_bounds_um"],b["stock_bounds_um"])
        jids=[]
        if a["kind"]==b["kind"]=="board":
            jj=jointpairs.get((x,y),[])
            if common:
                require(not any(overlap(common,bounds) for pid,bounds in board.items() if pid not in (x,y)),COLLISION)
                require(bool(jj) and jj[0][0]!="dowel_fit",COLLISION)
            jids=[fid for _,fid in jj]
        elif a["kind"]==b["kind"]=="pin":
            require(not may_contact(a["stock_bounds_um"],b["stock_bounds_um"]) or
                    not potential_pin_pair(a["solid"],b["solid"]),COLLISION)
        else:
            pid,boardid=(x,y) if a["kind"]=="pin" else (y,x)
            pin,part=components[pid],components[boardid]
            allowed,fid=pinmap[pid]
            if boardid in allowed:
                jids=[fid]
            else:
                require(not may_contact(pin["stock_bounds_um"],part["stock_bounds_um"]) or
                        not cylinder_against_box(pin["solid"],part["stock_bounds_um"]),COLLISION)
        pairs.append(dict(component_ids=[x,y],raw_overlap_bounds_um=common,
                          finished_intersection_volume_um3="0",joint_ids=jids))
    return dict(components=components,joints=fit_rows,pairs=pairs,counts=counts,
                tools=sorted(data["tools"],key=lambda t:t["tool_id"]))

def exchange(plan,approved):
    head=dict(schema_version=1,unit="um",coordinate_frame=FRAME,concept_sha256=approved)
    return {"practical-parts":canonical(dict(head,components=[
                dict(component_id=pid,**row) for pid,row in plan["components"].items()],
                tools=plan["tools"])),
            "practical-fit":canonical(dict(head,joints=plan["joints"],pairs=plan["pairs"],
                    claim="nominal-no-positive-volume-intersection"))}
