"""Independent FreeCAD reader of the generated FCStd and neutral STEP profile."""
from pathlib import Path
import sys
if __name__=='__main__':sys.path[:0]=[sys.argv[1],str(Path(__file__).resolve().parents[1])]
import FreeCAD as App
import Part,Sketcher
from pathlib import Path
import json,math,sys
from design_factory.contracts import json_load

MM=0.001
DEG=0.001

def require(ok,code):
    if not ok:raise ValueError(code)
def vec(p,offset=(0,0,0)):
    return App.Vector(*((q+t)/1000 for q,t in zip((*p,0),offset)))
def close(a,b):return (a-b).Length<=MM
def nearby(value,target,eps=MM):return abs(value-target)<=eps
def compare_inventory(want,have,who):
    require(len(want)==len(have),who+'_EDGE_COUNT')
    for a in want:
        candid=[i for i,b in enumerate(have) if match(a,b)]
        require(len(candid)==1,who+'_EDGE_INCIDENCE_OR_CURVE')
        have.pop(candid[0])
def match(a,b):
    points=b.Vertexes
    if len(points)!=2:return False
    p,q=(v.Point for v in points)
    aa,bb=a[0],a[1]
    if not (close(aa,p) and close(bb,q) or close(aa,q) and close(bb,p)):return False
    if a[2]=='line':return isinstance(b.Curve,Part.Line) and nearby((aa-bb).Length,b.Length)
    if not isinstance(b.Curve,Part.Circle):return False
    c,r=a[3],a[4]
    if not (close(c,b.Curve.Location) and nearby(r,b.Curve.Radius)):return False
    u,v=(aa-c),(bb-c)
    theta=math.degrees(math.atan2(u.cross(v).Length,u.dot(v)))
    if not nearby(math.degrees(b.Length/b.Curve.Radius),theta,DEG):return False
    # Match minor-arc side, including π where endpoints/center/radius
    # alone cannot disambiguate the two semicircles. Do not infer CAD from
    # these comparisons; nominal geometry remains the exact native edge.
    m=b.valueAt((b.FirstParameter+b.LastParameter)/2)
    trial=a[5]
    if (bb-aa).cross(trial-aa).z*(bb-aa).cross(m-aa).z<=0:return False
    return abs(b.Curve.Axis.z)>=1-1e-10
def expected_edges(loop,offset=(0,0,0)):
    result=[]
    for e in loop:
        a,b=map(lambda t:vec(e[t],offset),('start_um','end_um'))
        if e['kind']=='line':result.append((a,b,'line'));continue
        m=vec(e['via_um'],offset)
        # Independent perpendicular-bisector calculation in physical mm. No
        # producer construction or preflight evaluator runs in this verifier.
        u,v=m-a,b-a
        denom=2*(u.x*v.y-u.y*v.x)
        require(denom!=0,'ARC_COLLINEAR')
        c=a+App.Vector((u.Length**2*v.y-v.Length**2*u.y)/denom,(u.x*v.Length**2-v.x*u.Length**2)/denom,0)
        result.append((a,b,'arc',c,(a-c).Length,m))
    return result
def expect_nominal_area(part):
    total=0.0
    for loop in (part['outer'],*part['holes']):
        for row in expected_edges(loop):
            a,b,k,*data=row
            total+=(a.x*b.y-b.x*a.y)*0.5
            if k=='arc':
                c,r,m=data
                u,v=a-c,b-c
                angle=math.atan2(u.cross(v).Length,u.dot(v))
                sweep=math.copysign(angle,(m-a).cross(b-a).z)
                total+=(r*r*sweep-u.cross(v).z)*0.5
    return total
def solid_native(shape):
    require(not shape.isNull() and shape.isValid() and len(shape.Solids)==1,'NATIVE_INVALID_SOLID')
    while shape.ShapeType=='Compound':
        children=shape.childShapes()
        require(len(children)==1,'NATIVE_EXTRA_SOLID_GEOMETRY')
        shape=children[0]
    require(shape.ShapeType=='Solid' and shape.isClosed(),'NATIVE_NOT_SOLID')
    return shape
def boundary(shape,p,world):
    s=solid_native(shape); dims=p['stock_thickness_um']
    shift=p['position_um'] if world else (0,0,0)
    ref=[e for loop in (p['outer'],*p['holes']) for e in expected_edges(loop,shift)]
    z0,z1=shift[2]/1000,(shift[2]+dims)/1000
    area=expect_nominal_area(p);vol=area*dims/1000
    require(nearby(s.Volume,vol,max(.1,vol*1e-7)),'NATIVE_VOLUME')
    # Both end faces must be planar, uniquely present, have the right wires
    # and carry exactly the source curve inventory (surface is not volume only).
    for z in (z0,z1):
        faces=[f for f in s.Faces if isinstance(f.Surface,Part.Plane)
            and all(nearby(v.Point.z,z) for v in f.Vertexes)]
        require(len(faces)==1,'NATIVE_PLANAR_BOUNDARY_FACE')
        f=faces[0]
        require(nearby(f.Area,area,max(.001,area*1e-7)) and len(f.Wires)==1+len(p['holes']),'NATIVE_HOLE_OR_AREA')
        target=[tuple(App.Vector(v.x,v.y,z) if isinstance(v,App.Vector) else v for v in row) for row in ref]
        compare_inventory(target,list(f.Edges),'NATIVE_BOUNDARY')
    require(all(nearby(v.Point.z,z0) or nearby(v.Point.z,z1) for v in s.Vertexes),'NATIVE_BETWEEN_FACE_VERTEX')
    sides=[f for f in s.Faces if not (all(nearby(v.Point.z,z0) for v in f.Vertexes)
                                      or all(nearby(v.Point.z,z1) for v in f.Vertexes))]
    require(len(sides)==len(ref) and len(s.Faces)==len(ref)+2,'NATIVE_EXTRA_SURFACE')
    remainder=list(ref)
    for sf in sides:
        top_edges=[e for e in sf.Edges if e.Vertexes and all(nearby(v.Point.z,z1) for v in e.Vertexes)]
        bottom_edges=[e for e in sf.Edges if e.Vertexes and all(nearby(v.Point.z,z0) for v in e.Vertexes)]
        require(len(top_edges)==len(bottom_edges)==1,'NATIVE_SIDE_THROUGH_TOPOLOGY')
        def at_z(row,z):
            return tuple(App.Vector(x.x,x.y,z) if isinstance(x,App.Vector) else x for x in row)
        selected=[i for i,row in enumerate(remainder) if match(at_z(row,z1),top_edges[0]) and match(at_z(row,z0),bottom_edges[0])]
        require(len(selected)==1,'NATIVE_SIDE_CURVE_MISMATCH')
        row=remainder.pop(selected[0]);surface=sf.Surface
        if row[2]=='line':
            require(isinstance(surface,Part.Plane) and abs(surface.Axis.z)<=1e-8,'NATIVE_NONPRISMATIC_SIDE')
        else:
            require(isinstance(surface,Part.Cylinder) and abs(surface.Axis.z)>=1-1e-10 and nearby(surface.Radius,row[4]),
                    'NATIVE_NONCYLINDRICAL_SIDE')
            center=surface.Center
            require(math.hypot(center.x-row[3].x,center.y-row[3].y)<=MM,'NATIVE_CYLINDER_AXIS')
    require(not remainder,'NATIVE_SIDE_INVENTORY')

    return {'volume_mm3':s.Volume,'area_mm2':area,'edges':len(ref),'holes':len(p['holes']),
       'bounds_mm':[s.BoundBox.XMin,s.BoundBox.YMin,s.BoundBox.ZMin,s.BoundBox.XMax,s.BoundBox.YMax,s.BoundBox.ZMax]}
def native_doc(doc,source):
    observations=[]
    for i,p in enumerate(source['parts']):
        board,blank=(doc.getObject(f'{k}{i:03d}') for k in ('Board','Blank'))
        require(board and blank and board.TypeId=='App::Part' and blank.TypeId=='Part::Box','NATIVE_HISTORY')
        require((board.PartId,board.MaterialId,board.GrainAxis)==(p['part_id'],p['material'],p['grain_axis']),'NATIVE_PART_IDENTITY')
        require(close(board.Placement.Base,vec((0,0),p['position_um'])),'NATIVE_PLACEMENT')
        require(all(nearby(getattr(blank,f).Value,p['stock_'+k+'_um']/1000)
                    for f,k in [('Length','length'),('Width','width'),('Height','thickness')]),'NATIVE_STOCK')
        prior=None
        for j,loop in enumerate((p['outer'],*p['holes'])):
            sketch,ext=(doc.getObject(f'{k}{i:03d}_{j}') for k in ('Loop','Extrude'))
            require(sketch and ext and sketch.TypeId=='Sketcher::SketchObject' and ext.TypeId=='Part::Extrusion' and ext.Base==sketch,'NATIVE_SKETCH_EXTRUSION_LINK')
            require(len(sketch.Constraints)==len(loop) and all(c.Type=='Coincident' for c in sketch.Constraints),'NATIVE_LINKED_ENDPOINTS')
            require(sketch.LoopId==f"{p['part_id']}/loop-{j}",'NATIVE_LOOP_ID')
            compare_inventory(expected_edges(loop),list(sketch.Shape.Edges),'NATIVE_SKETCH')
            # The native sketch edge roster is ordered. Unlike STEP's
            # topology ordering, one native index is the semantic edge ID.
            require(sketch.GeometryCount==len(loop),'NATIVE_INDEXED_EDGE_COUNT')
            for edge_index,wanted in enumerate(expected_edges(loop)):
                require(match(wanted,sketch.Geometry[edge_index].toShape()),'NATIVE_INDEXED_EDGE_IDENTITY')
            if j:
                cut=doc.getObject(f'Opening{i:03d}_{j}')
                require(cut and cut.TypeId=='Part::Cut' and cut.Base==prior and cut.Tool==ext,'NATIVE_HOLE_LINK')
                prior=cut
            else:prior=ext
        observations.append(boundary(prior.Shape,p,False))
    return observations
def neutral(step,source):
    shape=Part.read(str(step)); parts=list(shape.Solids)
    require(shape.isValid() and len(parts)==len(source['parts']),'STEP_SOLID_COUNT')
    def leaves(node):
        if node.ShapeType in ('Compound','CompSolid'):
            return [leaf for c in node.childShapes() for leaf in leaves(c)]
        return [node]
    require(all(x.ShapeType=='Solid' for x in leaves(shape)),'STEP_EXTRA_GEOMETRY')
    out=[]
    for p in source['parts']:
        candidates=[]
        for j,s in enumerate(parts):
            try:answer=boundary(s,p,True)
            except ValueError:continue
            candidates.append((j,answer))
        require(len(candidates)==1,'STEP_CURVE_OR_PART_MISMATCH')
        i,e=candidates[0];parts.pop(i);out.append(e)
    return out
if __name__=='__main__':
    out,src,receipt=map(Path,sys.argv[2:5]);source=json_load(src,65536)
    require('.'.join(App.Version()[:3])=='26.3.0','UNSUPPORTED_NATIVE_VERSION')
    d=App.openDocument(str(out/'assembly.FCStd'))
    try:native=native_doc(d,source)
    finally:App.closeDocument(d.Name)
    r={'native':native,'step':neutral(out/'assembly.step',source),'tool_version':'26.3.0'}
    with receipt.open('x',encoding='utf8') as f:json.dump(r,f,indent=2,sort_keys=True)
