"""Actual linked-sketch edits in a detached scratch copy; never writes source."""
from pathlib import Path
import sys
if __name__=='__main__':sys.path[:0]=[sys.argv[1],str(Path(__file__).resolve().parents[1])]
import FreeCAD as App
import Part
from pathlib import Path
from shutil import copyfile
from hashlib import sha256
import json,sys
from design_factory.contracts import json_load
from design_factory.profile_contract import evaluate
from design_factory.profile_build import sketch_geometry,one_solid
from design_factory.profile_verify import native_doc,neutral

def hashfile(p):return sha256(p.read_bytes()).hexdigest()
def hashset(path):return {x.name:hashfile(x) for x in sorted(path.iterdir()) if x.is_file()}
def main(root,src,alt,dest,receipt):
    if '.'.join(App.Version()[:3])!='26.3.0':raise ValueError('UNSUPPORTED_NATIVE_VERSION')
    if not dest.is_dir() or any(dest.iterdir()) or dest==root or root in dest.parents:raise ValueError('PROFILE_SCRATCH_FRESH_DISJOINT')
    src_h=hashfile(src);alt_h=hashfile(alt);original=hashset(root)
    before=json_load(src,65536);after=json_load(alt,65536);evaluate(before);evaluate(after)
    if len(before['parts'])!=len(after['parts']):raise ValueError('PROFILE_SCRATCH_IDENTITY')
    temp=dest/'edit-copy.FCStd';copyfile(root/'assembly.FCStd',temp)
    d=App.openDocument(str(temp)); edits=[]
    try:
        objects=tuple((x.Name,x.TypeId) for x in d.Objects)
        old=native_doc(d,before)
        for i,(a,b) in enumerate(zip(before['parts'],after['parts'],strict=True)):
            keys=set(a)-{'outer','holes'}
            if keys!=set(b)-{'outer','holes'} or any(a[k]!=b[k] for k in keys):raise ValueError('PROFILE_SCRATCH_IDENTITIES')
            if len(a['holes'])!=len(b['holes']):raise ValueError('PROFILE_SCRATCH_HOLE_ROSTER')
            for j,(u,v) in enumerate(zip((a['outer'],*a['holes']),(b['outer'],*b['holes']),strict=True)):
                if u==v:continue
                if [x['kind'] for x in u]!=[x['kind'] for x in v]:raise ValueError('PROFILE_SCRATCH_EDGE_IDENTITY')
                ob=d.getObject(f'Loop{i:03d}_{j}')
                for n in reversed(range(ob.GeometryCount)):ob.delGeometry(n)
                sketch_geometry(ob,v);edits.append([a['part_id'],j])
        if not edits:raise ValueError('PROFILE_SCRATCH_NO_EDIT')
        d.recompute()
        if tuple((x.Name,x.TypeId) for x in d.Objects)!=objects:raise ValueError('PROFILE_SCRATCH_HISTORY_DRIFT')
        new=native_doc(d,after)
        if not any(a!=b for a,b in zip(old,new,strict=True)):raise ValueError('PROFILE_SCRATCH_GEOMETRY_UNCHANGED')
        solids=[]
        for i,p in enumerate(after['parts']):
            n=len(p['holes'])
            root_name=f'Opening{i:03d}_{n}' if n else f'Extrude{i:03d}_0'
            solid=one_solid(d.getObject(root_name).Shape,root_name).copy()
            solid.Placement=d.getObject(f'Board{i:03d}').Placement.multiply(solid.Placement)
            solids.append(solid)
        d.saveAs(str(dest/'assembly.FCStd'));Part.Compound(solids).exportStep(str(dest/'assembly.step'))
    finally:App.closeDocument(d.Name)
    temp.unlink()
    if hashset(root)!=original or hashfile(src)!=src_h or hashfile(alt)!=alt_h:raise ValueError('PROFILE_SCRATCH_PARENT_MUTATED')
    with receipt.open('x',encoding='utf8') as f:
        json.dump({'source_immutable':True,'source_sha256':src_h,'edited_source_sha256':alt_h,'original':original,'edited':hashset(dest),
                   'edited_loops':edits,'native_objects':len(objects),'before':old,'after':new,'step_after':neutral(dest/'assembly.step',after)},f,sort_keys=True)
if __name__=='__main__':main(*map(Path,sys.argv[2:7]))
