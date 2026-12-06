"""Independent exact rectilinear oracle. Never imports native/producer code."""
from collections import Counter, defaultdict, deque
import csv
from itertools import combinations, product
import io
import json
from math import prod
from .contracts import bounded, require
from .joinery_contract import (DIMS, FRAME, CAPS, BOM, CUTLIST, MACHINING, SMALL, ROLES, WEB)

def intersection(a,b):
    low=tuple(max(a[d],b[d]) for d in range(3))
    high=tuple(min(a[d+3],b[d+3]) for d in range(3))
    return low+high if all(l<h for l,h in zip(low,high)) else None

def volume(b):
    return prod(b[d+3]-b[d] for d in range(3)) if b else 0

def extent(boxes):
    return tuple(min(b[i] for b in boxes) for i in range(3))+tuple(max(b[i] for b in boxes) for i in range(3,6))

def cut_bounds(p,f):
    l,w,t = (p[k] for k in DIMS)
    r=0 if f["run_axis"]=="l" else 1
    cross=(w,l)[r]
    s=f["cross_start_um"]
    hi=s+f["width_um"]
    d=f["depth_um"]
    require(d+WEB<=t and hi<=cross,"INVALID_JOINERY_FEATURE")
    require((s>=WEB and cross-hi>=WEB) if f["kind"]=="dado"
            else ((s==0 and cross-hi>=WEB) or (s>=WEB and hi==cross)),
            "INVALID_JOINERY_FEATURE")
    cross_pair=(s,hi)
    run_pair=(0,(l,w)[r])
    thickness=(0,d) if f["face"]=="t_min" else (t-d,t)
    intervals=(run_pair,cross_pair,thickness) if r==0 else (cross_pair,run_pair,thickness)
    return tuple(i[0] for i in intervals)+tuple(i[1] for i in intervals)

def project(p,box):
    offset=p["position_um"]
    axes=[p["axis_permutation"].index(axis) for axis in "xyz"]
    return tuple(box[k+a]+offset[i] for k in (0,3) for i,a in enumerate(axes))

def pullback(p,box):
    axes=["xyz".index(a) for a in p["axis_permutation"]]
    off=p["position_um"]
    return tuple(box[k+a]-off[a] for k in (0,3) for a in axes)

def budget(key,n):
    require(n<=CAPS[key],"JOINERY_COMPLEXITY_LIMIT")

def merge_cells(cells,planes):
    # Fixed greedy expansion on each axis. Each resulting box is disjoint.
    remaining=set(cells)
    out=[]
    for lo in sorted(cells):
        if lo not in remaining:
            continue
        hi=[x+1 for x in lo]
        for axis in range(3):
            while hi[axis]<len(planes[axis])-1:
                ranges=[range(lo[d],hi[d]) if d!=axis else (hi[d],) for d in range(3)]
                if not all(q in remaining for q in product(*ranges)):
                    break
                hi[axis]+=1
        remaining.difference_update(product(*(range(lo[d],hi[d]) for d in range(3))))
        out.append(tuple(planes[d][idx[d]] for idx in (lo,hi) for d in range(3)))
        budget("cuboids_part",len(out))
    return out

def stage(raw,cuts):
    planes=tuple(tuple(sorted({b[k] for b in (raw,*cuts) for k in (d,d+3)})) for d in range(3))
    cellcount=prod(len(p)-1 for p in planes)
    budget("cells_part",cellcount)
    centers=[tuple(a+b for a,b in zip(p,p[1:])) for p in planes]
    cells=set()
    for idx in product(*(range(len(c)) for c in centers)):
        sample=tuple(c[i] for c,i in zip(centers,idx))
        if not any(all(2*b[d]<sample[d]<2*b[d+3] for d in range(3)) for b in cuts):
            cells.add(idx)
    require(bool(cells),"INVALID_JOINERY_FEATURE")
    pending=deque([min(cells)])
    reached=set(pending)
    patches=[]
    while pending:
        q=pending.popleft()
        for axis in range(3):
            i,j=(axis+1)%3,(axis+2)%3
            for sign in (-1,1):
                nb=tuple(x+sign if k==axis else x for k,x in enumerate(q))
                if nb in cells:
                    if nb not in reached:
                        reached.add(nb)
                        pending.append(nb)
                else:
                    patches.append((axis,planes[axis][q[axis]+int(sign>0)],sign,
                                    planes[i][q[i]],planes[j][q[j]],planes[i][q[i]+1],planes[j][q[j]+1]))
    require(reached==cells,"INVALID_JOINERY_FEATURE")
    boxes=merge_cells(cells,planes)
    total=sum(map(volume,boxes))
    require(total==volume(raw)-sum(map(volume,cuts)),"INVALID_JOINERY_FEATURE")
    return {"boxes":boxes,"patches":sorted(patches),"planes":planes,"volume":total,"bounds":extent(boxes),
            "cells":cellcount}

def mesh_for(pid,patches,wanted_volume):
    vertices=set()
    tris=[]
    for axis,plane,sign,a,b,c,d in patches:
        pts=[]
        for x,y in ((a,b),(c,b),(c,d),(a,d)):
            q=[0,0,0]
            q[axis],q[(axis+1)%3],q[(axis+2)%3]=plane,x,y
            pts.append(tuple(q))
        if sign<0:
            pts.reverse()
        first=pts.index(min(pts))
        p,q,r,s=pts[first:]+pts[:first]
        vertices.update(pts)
        tris.extend(((p,q,r),(p,r,s)))
    coords=sorted(vertices)
    key={p:i for i,p in enumerate(coords)}
    faces=sorted(tuple(key[x] for x in t) for t in tris)
    require(len(set(faces))==len(faces),"INVALID_JOINERY_FEATURE")
    edges=Counter()
    fans=defaultdict(lambda:defaultdict(set))
    signed=0
    for i,j,k in faces:
        a,b,c=(coords[n] for n in (i,j,k))
        signed+=sum(a[d]*(b[(d+1)%3]*c[(d+2)%3]-b[(d+2)%3]*c[(d+1)%3]) for d in range(3))
        for x,y,z in ((i,j,k),(j,k,i),(k,i,j)):
            edges[x,y]+=1
            fans[x][y].add(z)
            fans[x][z].add(y)
    require(signed==6*wanted_volume and all(n==1 and edges.get((j,i))==1 for (i,j),n in edges.items()),
            "INVALID_JOINERY_FEATURE")
    for link in fans.values():
        stack=[next(iter(link))]
        seen=set(stack)
        while stack:
            at=stack.pop()
            require(len(link[at])==2,"INVALID_JOINERY_FEATURE")
            for nb in link[at]-seen:
                seen.add(nb); stack.append(nb)
        require(len(seen)==len(link),"INVALID_JOINERY_FEATURE")
    return {"part_id":pid,"vertices_um":coords,"triangles":faces}

def pair_contact(a,b):
    # Opposite signed, coplanar exposed patches only; disjoint interiors on
    # each side prevent double counting even when the two subdivisions differ.
    if any(a["bounds"][i+3]<b["bounds"][i] or b["bounds"][i+3]<a["bounds"][i] for i in range(3)):
        return 0
    index=defaultdict(list)
    for axis,plane,sign,*rect in b["patches"]:
        index[axis,plane,-sign].append(rect)
    total=0
    for axis,plane,sign,x,y,z,w in a["patches"]:
        for i,j,k,l in index[axis,plane,sign]:
            total+=max(0,min(z,k)-max(x,i))*max(0,min(w,l)-max(y,j))
    return total

def joint_fit(j,host,guest):
    cutter=host["features"][j["feature_id"]]
    f=cutter["row"]
    cut=cutter["local"]
    h=host["row"]
    r=0 if f["run_axis"]=="l" else 1
    c=1-r
    axis_thickness=h[DIMS[2]]
    projected=pullback(h,guest["raw"])
    low_gap=j["side_clearance_low_um"]
    high_gap=j["side_clearance_high_um"]
    bottom_gap=j["bottom_clearance_um"]
    tmin=f["face"]=="t_min"
    require(projected[c]==cut[c]+low_gap and projected[c+3]==cut[c+3]-high_gap,
            "JOINT_FIT_MISMATCH")
    closed_low=cut[c]>0
    closed_high=cut[c+3]<h[DIMS[c]]
    depth=f["depth_um"]-bottom_gap
    require(depth>=WEB and (closed_low or low_gap==0) and (closed_high or high_gap==0),
            "JOINT_FIT_MISMATCH")
    if tmin:
        require(projected[2]<=-WEB and projected[5]==depth,"JOINT_FIT_MISMATCH")
    else:
        require(projected[5]>=axis_thickness+WEB and projected[2]==axis_thickness-depth,"JOINT_FIT_MISMATCH")
    engage=intersection(projected,cut)
    require(engage is not None and engage[r+3]-engage[r]>=WEB,"JOINT_FIT_MISMATCH")
    raw=intersection(host["raw"],guest["raw"])
    require(raw==project(h,engage),"JOINT_FIT_MISMATCH")
    neck=list(engage)
    neck[2 if tmin else 5]=-WEB if tmin else axis_thickness+WEB
    neck_world=project(h,neck)
    require(not any(intersection(neck_world,gm["world"]) for gm in guest["features"].values()),
            "JOINT_FIT_MISMATCH")
    run=engage[r+3]-engage[r]
    def wall(present,gap,area):
        return {"present":present,"gap_um":gap,"contact_area_um2":area if present and gap==0 else 0}
    return dict(j,engagement_bounds_local_um=list(engage),penetration_um=depth,engaged_run_um=run,
                run_overhang_low_um=max(0,-projected[r]),run_overhang_high_um=max(0,projected[r+3]-cut[r+3]),
                raw_overlap_volume_um3=str(volume(raw)),finished_intersection_volume_um3="0",
                walls={"low":wall(closed_low,low_gap,depth*run),"high":wall(closed_high,high_gap,depth*run),
                       "bottom":wall(True,bottom_gap,(engage[c+3]-engage[c])*run)})

def evaluate(spec):
    counts=dict(cells=0,cuboids=0,triangles=0,vertices=0)
    parts={}
    for part in sorted(spec["parts"],key=lambda p:p["part_id"]):
        row=dict(part,features=sorted(part["features"],key=lambda f:f["feature_id"]))
        raw=project(row,(0,0,0,*(row[k] for k in DIMS)))
        features={}
        for cut in row["features"]:
            local=cut_bounds(row,cut)
            world=project(row,local)
            for prior in features.values():
                b=prior["world"]
                require(any(max(world[d]-b[d+3],b[d]-world[d+3])>=WEB for d in range(3)),"FEATURE_OVERLAP")
            features[cut["feature_id"]]={"local":local,"world":world,"row":cut}
        cuts=[f["world"] for f in features.values()]
        stages=[stage(raw,cuts[:n]) for n in range(len(cuts)+1)]
        final=stages[-1]
        pid=row["part_id"]
        mesh=mesh_for(pid,final["patches"],final["volume"])
        for key,n in (("cells",final["cells"]),("cuboids",len(final["boxes"])),
                      ("vertices",len(mesh["vertices_um"])),("triangles",len(mesh["triangles"]))):
            counts[key]+=n
            budget(key,counts[key])
        parts[pid]=dict(final,row=row,raw=raw,features=features,stages=stages,mesh=mesh)
    pairfit={tuple(sorted((j["host_id"],j["guest_id"]))):j for j in spec["joints"]}
    overlaps={}
    for ids in combinations(parts,2):
        a,b=(parts[k] for k in ids)
        common=intersection(a["raw"],b["raw"])
        if common:
            overlaps[ids]=common
    # Raw triple denial before individual pair/fit disposition.
    for (x,y),overlap in overlaps.items():
        require(not any(z!=x and z!=y and intersection(overlap,p["raw"]) for z,p in parts.items()),
                "TRIPLE_RAW_OVERLAP")
    require(set(overlaps)<=set(pairfit),"UNDECLARED_RAW_OVERLAP")
    fits=[joint_fit(j,parts[j["host_id"]],parts[j["guest_id"]])
          for j in sorted(spec["joints"],key=lambda j:j["joint_id"])]
    pairs=[]
    for ids in combinations(parts,2):
        a,b=(parts[k] for k in ids)
        raw=overlaps.get(ids)
        if raw:
            # Clip candidate boxes to their local overlap window before testing.
            aa=[h for x in a["boxes"] if (h:=intersection(x,raw))]
            bb=sorted(h for x in b["boxes"] if (h:=intersection(x,raw)))
            for x in aa:
                for y in bb:
                    if y[0]>=x[3]: break
                    require(intersection(x,y) is None,"FINISHED_COLLISION")
        pairs.append(dict(part_ids=list(ids),raw_overlap_volume_um3=str(volume(raw)),
                          finished_intersection_volume_um3="0",finished_face_contact_area_um2=pair_contact(a,b)))
    return dict(parts=parts,joints=fits,pairs=pairs,counts=counts,
                tools=sorted(spec["tools"],key=lambda t:t["tool_id"]))

def canonical(data):
    return (json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()

def exchange(oracle,approved):
    header=dict(schema_version=1,unit="um",coordinate_frame=FRAME,concept_sha256=approved)
    data=[]
    for item in oracle["parts"].values():
        p=item["row"]
        info=[]
        for f in item["features"].values():
            info.append(dict(f["row"],local_cut_bounds_um=list(f["local"]),removed_volume_um3=str(volume(f["local"]))))
        data.append(dict(p,features=info,stock_bounds_um=list(item["raw"]),finished_bounds_um=list(item["bounds"]),
                         stock_volume_um3=str(volume(item["raw"])),finished_volume_um3=str(item["volume"]),
                         removed_volume_um3=str(volume(item["raw"])-item["volume"])))
    return {
        "joinery-parts":canonical(dict(header,parts=data,tools=oracle["tools"])),
        "joinery-mesh":canonical(dict(header,parts=[p["mesh"] for p in oracle["parts"].values()])),
        "joint-fit":canonical(dict(header,joints=oracle["joints"],pairs=oracle["pairs"])),
    }

def mm(v):
    q=v//10
    return "%d.%02d"%divmod(q,100)

def schedules(oracle):
    groups=Counter()
    cutlist=[]
    machining=[]
    tools={t["tool_id"]:t for t in oracle["tools"]}
    for p in oracle["parts"].values():
        row=p["row"]
        group=(row["material_id"],*(mm(row[k]) for k in DIMS))
        groups[group]+=1
        cutlist.append((row["part_id"],*group,row["grain_axis"],"".join(row["axis_permutation"])))
        for f in row["features"]:
            t=tools[f["tool_id"]]
            machining.append((row["part_id"],f["feature_id"],f["kind"],f["face"],f["run_axis"],
                              *(mm(f[k]) for k in ("cross_start_um","width_um","depth_um")),
                              f["tool_id"],t["kind"],mm(t["cut_width_um"]),mm(t["max_depth_um"])))
    # BOM sorts by material and numeric stock triplet, not lexical decimal spellings.
    bom=[(*g,groups[g]) for g in sorted(groups,key=lambda g:(g[0],*(int(x.replace(".","")) for x in g[1:])))]
    expected={}
    for role,header,rows in (("bom",BOM,bom),("cutlist",CUTLIST,cutlist),("machining",MACHINING,machining)):
        s=io.StringIO(newline="")
        writer=csv.writer(s,lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
        expected[role]=s.getvalue().encode()
    return expected

def preflight(oracle,approved):
    expected=exchange(oracle,approved)
    expected.update(schedules(oracle))
    for role,content in expected.items():
        require(len(content)<=SMALL[role],"JOINERY_COMPLEXITY_LIMIT")
    return expected

def verify_exchange(directory,expected,oracle):
    for role,content in expected.items():
        if bounded(directory/ROLES[role][0],SMALL[role])!=content:
            raise ValueError(role+" independent content mismatch")
    verify_drawing(bounded(directory/ROLES["drawing"][0],SMALL["drawing"]),oracle)

def verify_drawing(raw,oracle):
    from xml.etree import ElementTree
    from .joinery_contract import SVG_TITLE
    if b"<!" in raw or b"<?" in raw or b"&" in raw:
        raise ValueError("active SVG declaration or entity")
    root=ElementTree.fromstring(raw)
    ns="{http://www.w3.org/2000/svg}"
    def exact(element,tag,attrs,content=None,child_count=0):
        if (element.tag!=ns+tag or element.attrib!=attrs or (element.text or "").strip()!=(content or "")
                or (element.tail or "").strip() or len(element)!=child_count):
            raise ValueError("SVG "+tag+" mismatch")
    def positioned(x,y,**extra):
        return {"x":mm(x),"y":mm(y),**extra}
    # 2-decimal signed datum offsets.
    def coord(v):
        return ("-" if v<0 else "")+mm(abs(v))
    columns=45000+max(450000,*(p["row"][DIMS[0]] for p in oracle["parts"].values()))
    rows=[]
    y=60000
    for item in oracle["parts"].values():
        row=item["row"]
        a,b,t=(row[k] for k in DIMS)
        ordered=[[m for m in row["features"] if m["face"]==face] for face in ("t_min","t_max")]
        rows.append((row,a,b,t,ordered,y))
        y+=b+80000+16000*max(map(len,ordered))
    width,height=mm(columns*2+20000),mm(y+30000)
    exact(root,"svg",{"data-unit":"mm","viewBox":f"0 0 {width} {height}"},
          child_count=2+3*len(rows))
    exact(root[0],"title",{},SVG_TITLE)
    exact(root[1],"text",positioned(20000,24000),SVG_TITLE)
    cursor=2
    for p,a,b,t,ordered,y in rows:
        pid=p["part_id"]
        exact(root[cursor],"text",positioned(20000,y-26000,**{"data-part":pid}),
              f"{pid}: stock {mm(a)} x {mm(b)} x {mm(t)} mm; grain {p['grain_axis']}")
        for i,fname in enumerate(("t_min","t_max")):
            group=root[cursor+i+1]
            fs=ordered[i]
            exact(group,"g",{"data-part":pid,"data-face":fname,
                              "transform":f"translate({mm(20000+i*columns)} {mm(y)})"},
                  child_count=2+2*len(fs))
            exact(group[0],"text",{"x":"0.00","y":coord(-9000)},f"{fname}: datum (0,0); +L right; +W down")
            exact(group[1],"rect",positioned(0,0,width=mm(a),height=mm(b),
                  fill="none",stroke="#26384a",**{"data-stock":"blank"}))
            for fi,f in enumerate(fs):
                # Read the independent local prism rather than deriving its shape as the producer does.
                fid=f["feature_id"]
                cut=oracle["parts"][pid]["features"][fid]["local"]
                exact(group[2+2*fi],"rect",positioned(cut[0],cut[1],
                      width=mm(cut[3]-cut[0]),height=mm(cut[4]-cut[1]),
                      fill="#b7d4e4",stroke="#26384a",**{"data-feature":fid}))
                exact(group[3+2*fi],"text",positioned(0,b+15000+16000*fi,**{"data-feature":fid}),
                      f"{fid}: start {mm(f['cross_start_um'])} mm; width {mm(f['width_um'])} mm; depth {mm(f['depth_um'])} mm")
        cursor+=3
