"""Native editable profile assembly worker, isolated from existing operations."""
from pathlib import Path
import json,sys
if __name__=='__main__': sys.path[:0]=[sys.argv[1],str(Path(__file__).resolve().parents[1])]
import FreeCAD as App
import Part,Sketcher
from pathlib import Path
import json,sys
from design_factory.contracts import json_load
from design_factory.joinery_build import property_value,visible
from design_factory.profile_contract import evaluate
from design_factory.profile_documents import encode
from design_factory.profile_mesh import build_piece,certify
from hashlib import sha256


def v(p):return App.Vector(*(x/1000 for x in (*p,0)))
def native_edge(e):
    if e['kind']=='line':return Part.LineSegment(v(e['start_um']),v(e['end_um']))
    return Part.Arc(v(e['start_um']),v(e['via_um']),v(e['end_um']))
def close_orientation(p1,p2,s,e):
    def near(a,b):return (a-b).Length<=1e-8
    ps,pe=v(s),v(e)
    if near(p1,ps) and near(p2,pe):return 1,2
    if near(p2,ps) and near(p1,pe):return 2,1
    raise ValueError('SKETCH_ENDPOINT_SEMANTICS_CHANGED')

def sketch_geometry(sketch,loop):
    sketch.addGeometry([native_edge(x) for x in loop],False)
    bindings=[close_orientation(sketch.getPoint(i,1),sketch.getPoint(i,2),e['start_um'],e['end_um']) for i,e in enumerate(loop)]
    for i,(_,end) in enumerate(bindings):
        nxt=(i+1)%len(loop)
        sketch.addConstraint(Sketcher.Constraint('Coincident',i,end,nxt,bindings[nxt][0]))

def one_solid(shape,name):
    if shape.isNull() or not shape.isValid() or len(shape.Solids)!=1:
        raise ValueError(f'INVALID_SOLID_{name}')
    # Stacked native boolean features may wrap exactly one solid in nested
    # one-child compounds. Reject other leaves; do not discard loose geometry.
    while shape.ShapeType=='Compound':
        children=shape.childShapes()
        if len(children)!=1:raise ValueError(f'EXTRA_NATIVE_GEOMETRY_{name}')
        shape=children[0]
    if shape.ShapeType!='Solid' or not shape.isClosed():raise ValueError(f'NON_SOLID_{name}')
    return shape

def run(source,out,approved):
    exact='.'.join(App.Version()[:3])
    if exact!='26.3.0':
        print(f'UNSUPPORTED_NATIVE_VERSION: {exact}',flush=True)
        raise SystemExit(64)
    plan=evaluate(source)
    if not out.is_dir() or any(out.iterdir()):raise ValueError('PROFILE_WORK_DIRECTORY_NOT_FRESH')
    doc=App.newDocument('ProfileWoodworkingAssembly')
    doc.Label=source['label']
    solids=[]; root_names=[]
    try:
        for idx,p in enumerate(source['parts']):
            group=doc.addObject('App::Part',f'Board{idx:03d}')
            group.Label=p['part_id']
            group.Placement.Base=App.Vector(*(q/1000 for q in p['position_um']))
            property_value(group,'PartId',p['part_id'])
            property_value(group,'MaterialId',p['material'])
            property_value(group,'GrainAxis',p['grain_axis'])
            blank=doc.addObject('Part::Box',f'Blank{idx:03d}');group.addObject(blank)
            blank.Length,blank.Width,blank.Height=(p['stock_'+k+'_um']/1000 for k in ('length','width','thickness'))
            stock=[blank]
            prior=None
            for j,loop in enumerate((p['outer'],*p['holes'])):
                sketch=doc.addObject('Sketcher::SketchObject',f'Loop{idx:03d}_{j}')
                group.addObject(sketch); property_value(sketch,'LoopId',f'{p["part_id"]}/loop-{j}')
                sketch_geometry(sketch,loop)
                doc.recompute()
                if len(sketch.Shape.Wires)!=1 or not sketch.Shape.Wires[0].isClosed():
                    raise ValueError(f'PROFILE_OPEN_NATIVE {idx} {j} {sketch.SolverMessages if hasattr(sketch,"SolverMessages") else ""}')
                ext=doc.addObject('Part::Extrusion',f'Extrude{idx:03d}_{j}');group.addObject(ext)
                ext.Base=sketch;ext.DirMode='Custom';ext.Dir=App.Vector(0,0,1)
                ext.LengthFwd=p['stock_thickness_um']/1000;ext.Solid=True
                ext.setExpression('LengthFwd',f'{blank.Name}.Height')
                stock.extend([sketch,ext])
                if prior is None:prior=ext
                else:
                    cut=doc.addObject('Part::Cut',f'Opening{idx:03d}_{j}');group.addObject(cut)
                    cut.Base=prior;cut.Tool=ext;cut.Refine=False;prior=cut
                    stock.append(cut)
            doc.recompute()
            visible(group,True)
            visible(group.Origin,False)
            for g in group.Origin.OriginFeatures:visible(g,False)
            for ob in stock:visible(ob,ob==prior)
            prior.Label=p['part_id']
            shape=one_solid(prior.Shape,prior.Name).copy()
            shape.Placement=group.Placement.multiply(shape.Placement)
            solids.append(shape);root_names.append(prior.Name)
        doc.saveAs(str(out/'assembly.FCStd'))
        Part.Compound(solids).exportStep(str(out/'assembly.step'))
        pieces=[]
        for solid,p in zip(solids,source['parts'],strict=True):
            pos=p['position_um'];z=(pos[2]+p['stock_thickness_um'])/1000
            caps=[face for face in solid.Faces if isinstance(face.Surface,Part.Plane) and all(abs(x.Point.z-z)<1e-7 for x in face.Vertexes)]
            if len(caps)!=1:raise ValueError('PROFILE_MESH_NATIVE_CAP')
            vertices,triangles=caps[0].tessellate(.01)
            for v in vertices: v.x-=pos[0]/1000;v.y-=pos[1]/1000
            pieces.append(build_piece(vertices,triangles,p))
        mesh={'schema_version':1,'concept_sha256':approved,'parts':pieces}
        certify(mesh,source,plan,approved)
        (out/'profile-mesh.json').write_bytes(encode(mesh))

    finally: App.closeDocument(doc.Name)
    return {'version':App.Version()[:3],'roots':root_names,'volumes':[x.Volume for x in solids]}

if __name__=='__main__':
    p=Path(sys.argv[3]); print(json.dumps(run(json_load(p,65536),Path(sys.argv[2]),sha256(p.read_bytes()).hexdigest())))
