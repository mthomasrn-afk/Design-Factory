#!/usr/bin/env python3
"""D07 3D surface-crossing probe from actual official LDraw triangulated geometry.

Strictly a bounded diagnostic, NOT a watertight solid collision certificate.
Official primitives are downloaded on demand, cached and SHA-256 inventoried.
Does not embed or redistribute LDraw part content in the repository.
"""
import argparse,collections,hashlib,json,math,pathlib,subprocess
from axis_validator import parse,expand,rotate,add
BASE="https://library.ldraw.org/library/official/"
I=((1,0,0),(0,1,0),(0,0,1))
def mm(a,b):return tuple(tuple(sum(a[i][k]*b[k][j] for k in range(3)) for j in range(3)) for i in range(3))
def sub(a,b):return tuple(x-y for x,y in zip(a,b))
def dot(a,b):return sum(x*y for x,y in zip(a,b))
def cross(a,b):return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
def trans(v,t,m):return add(t,rotate(m,v))
def bounds(tri):
    return tuple((min(p[i] for p in tri),max(p[i] for p in tri)) for i in range(3))
def overlaps(a,b,epsilon=1e-6):
    return all(x[0]<=y[1]+epsilon and y[0]<=x[1]+epsilon for x,y in zip(a,b))
def intersect_edge_triangle(a,b,tri,epsilon=1e-6):
    # Moller-Trumbore segment intersection, exclude near-edge/coplanar contacts.
    v0,v1,v2=tri
    d=sub(b,a);e1=sub(v1,v0);e2=sub(v2,v0)
    p=cross(d,e2);det=dot(e1,p)
    if abs(det)<epsilon:return False
    inv=1/det;t=sub(a,v0)
    u=dot(t,p)*inv
    if u<=epsilon or u>=1-epsilon:return False
    q=cross(t,e1);v=dot(d,q)*inv
    if v<=epsilon or u+v>=1-epsilon:return False
    fraction=dot(e2,q)*inv
    return epsilon<fraction<1-epsilon
def surfaces_cross(a,b):
    # Sufficient evidence of transverse surface intersection, not full solid reasoning.
    return (any(intersect_edge_triangle(a[i],a[(i+1)%3],b) for i in range(3))
          or any(intersect_edge_triangle(b[i],b[(i+1)%3],a) for i in range(3)))
class Library:
    def __init__(self,root):
        self.root=root
        self.source_hashes={};self.mesh_cache={};self.names={}
        self.fetch_count=0
    def locate(self,name):
        name=name.replace("\\","/").lower()
        if ".." in name or name.startswith("/") or not name.endswith(".dat"):
            raise ValueError("illegal part path "+name)
        if name in self.names:return self.names[name]
        opts=[("parts",name)] if name.startswith("s/") or name in ("57518.dat","57519.dat") else [("p",name),("parts",name)]
        for prefix,rel in opts:
            local=self.root/("p/" if prefix=="p" else "")/rel
            if not local.exists():
                if self.fetch_count>=120:raise ValueError("source dependency cap 120 exceeded")
                local.parent.mkdir(parents=True,exist_ok=True)
                url=BASE+prefix+"/"+rel
                proc=subprocess.run(["curl","--silent","--show-error","--fail","--location",
                     "--max-time","18","--proto","=https","--proto-redir","=https",url],
                    stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=False)
                if proc.returncode:
                    if b"404" in proc.stderr:continue
                    raise ValueError("unable to fetch "+name+": "+proc.stderr.decode(errors="replace")[:200])
                raw=proc.stdout
                if len(raw)>400000:raise ValueError("oversized library source: "+name)
                if not raw.startswith(b"0 "):raise ValueError("source not LDraw: "+name)
                local.write_bytes(raw);self.fetch_count+=1
            data=local.read_bytes()
            self.source_hashes[f"{prefix}/{rel}"]=hashlib.sha256(data).hexdigest()
            self.names[name]=local
            return local
        raise FileNotFoundError("official LDraw dependency not found: "+name)
    def mesh(self,name,active=()):
        name=name.replace("\\","/").lower()
        if name in active:raise ValueError("LDraw part dependency cycle: "+name)
        if name in self.mesh_cache:return self.mesh_cache[name]
        data=self.locate(name).read_text(encoding="utf-8-sig").splitlines()
        faces=[]
        for line in data:
            f=line.split()
            if not f:continue
            if f[0]=="1":
                if len(f)!=15:raise ValueError("malformed LDraw subpart "+name)
                xyz=tuple(map(float,f[2:5]));n=list(map(float,f[5:14]))
                mat=tuple(tuple(n[j:j+3]) for j in (0,3,6))
                nested=self.mesh(f[14],active+(name,))
                faces.extend(tuple(trans(p,xyz,mat) for p in tri) for tri in nested)
            elif f[0] in ("3","4"):
                count=int(f[0])
                if len(f)!=2+3*count:raise ValueError("malformed surface in "+name)
                n=list(map(float,f[2:]))
                pts=[tuple(n[j:j+3]) for j in range(0,len(n),3)]
                faces.append((pts[0],pts[1],pts[2]))
                if count==4:faces.append((pts[0],pts[2],pts[3]))
        if len(faces)>150000:raise ValueError("part mesh too big "+name)
        self.mesh_cache[name]=faces
        return faces

def probe(model,lib,threshold=25,max_candidates=1200000):
    entries=expand(parse(model))
    wheels=[(p,m) for n,p,m,sub,ln in entries if n=="57519.dat"]
    links=[(p,m) for n,p,m,sub,ln in entries if n=="57518.dat"]
    if len(wheels)!=4 or len(links)!=68:raise ValueError("D07 candidate inventory changed")
    wt=lib.mesh("57519.dat");lt=lib.mesh("57518.dat")
    # Limit to one representative sprocket per side, plus all links within 100 LDU.
    result=[];unverified=True
    for wi,(wp,wm) in enumerate((wheels[0],wheels[2])):
        wheeltris=[tuple(trans(p,wp,wm) for p in tri) for tri in wt]
        wb=[bounds(t) for t in wheeltris]
        voxel=8.0;grid=collections.defaultdict(set)
        for idx,bb in enumerate(wb):
            lo=[math.floor(bb[i][0]/voxel) for i in range(3)]
            hi=[math.floor(bb[i][1]/voxel) for i in range(3)]
            for a in range(lo[0],hi[0]+1):
                for b in range(lo[1],hi[1]+1):
                    for c in range(lo[2],hi[2]+1):
                        grid[(a,b,c)].add(idx)
        candidates=0;crossings=0;tested_links=0;reached_limit=False
        for lp,lm in links:
            if math.dist(lp,wp)>105:continue
            tested_links+=1
            for tri in lt:
                t=tuple(trans(p,lp,lm) for p in tri);bb=bounds(t)
                lo=[math.floor(bb[i][0]/voxel) for i in range(3)]
                hi=[math.floor(bb[i][1]/voxel) for i in range(3)]
                indices=set()
                for a in range(lo[0],hi[0]+1):
                    for b in range(lo[1],hi[1]+1):
                        for c in range(lo[2],hi[2]+1):
                            indices.update(grid.get((a,b,c),()))
                for idx in indices:
                    if not overlaps(bb,wb[idx]):continue
                    candidates+=1
                    if surfaces_cross(t,wheeltris[idx]):crossings+=1
                    if candidates>=max_candidates or crossings>=threshold:
                        reached_limit=True;break
                if reached_limit:break
            if reached_limit:break
        result.append({"wheel_index":wi,"local_wheel_triangles":len(wt),
            "local_tread_triangles":len(lt),"nearby_links_sampled":tested_links,
            "triangle_aabb_candidate_pairs":candidates,
            "strict_surface_crossings_detected":crossings,"early_stop":reached_limit,
            "classification":"POTENTIAL_INTERFERENCE" if crossings else "NO_STRICT_CROSSINGS_IN_SAMPLED_GEOMETRY"})
    return {"schema":"lego-d07-surface-crossing-probe-v1","source_sha256":lib.source_hashes,
        "wheel_samples":result,
        "actual_solid_clearance":"UNVERIFIED",
        "continuous_movement":"UNVERIFIED",
        "limitations":["source meshes may be non-watertight; exact contact tolerances absent",
         "only two of four sprockets and nearby tread positions sampled",
         "surface crossings are interference candidates, not penetration volume proof",
         "absence of surface crossings is not proof of clearance or retention"],
        "construction_ready":False}
if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("model",type=pathlib.Path);ap.add_argument("--source-dir",type=pathlib.Path,required=True)
    ap.add_argument("--report",type=pathlib.Path);a=ap.parse_args()
    try:
        library=Library(a.source_dir)
        d=probe(a.model,library)
        if a.report:a.report.write_text(json.dumps(d,indent=2)+"\n")
        print(json.dumps({"source_files":len(library.source_hashes),
             "results":d["wheel_samples"],"solid_clearance":"UNVERIFIED"}))
    except (OSError,ValueError) as e:
        print("D07_GEOMETRY_BLOCKER:",e);raise SystemExit(3)
