"""Independent native/STEP proof for v5 practical woodworking assemblies.

Never imports the native producer or schedule emitter. Dimensions, cut
parameters, fit expectations and symbolic volume derive from the approved
concept, not from sidecar files or the producer's object properties.
"""
from __future__ import annotations

import sys
from pathlib import Path
if __name__ == "__main__":
    sys.path[:0] = [sys.argv[1], str(Path(__file__).resolve().parents[1])]

import FreeCAD as App
import Part
# The embedded native module may reinitialize the script module globals.
from pathlib import Path
import sys

from collections import Counter
from fractions import Fraction
from itertools import combinations, product
from math import isfinite, prod
from design_factory.contracts import bounded, json_load, write_json
from design_factory.joinery_verify import (assert_that as require, area_tolerance, bounds_of, leaves, near,
                                            object_named, parent_shape, property_values, vector, visibility,
                                            volume_tolerance)
from design_factory.practical_oracle import evaluate

VERSION = "26.3.0"
CHECKS = ("practical-native-reopened","practical-native-feature-history","practical-native-intermediate-solids",
          "practical-native-solid-equivalence","practical-step-reopened","practical-step-solid-equivalence",
          "practical-native-step-fit")
LENGTH_MM = .001
PI_LO = Fraction(314159265358979323846,10**20)
PI_HI = Fraction(314159265358979323847,10**20)
AXES = "xyz"
DIMS = ("stock_length_um","stock_width_um","stock_thickness_um")
NATIVE_TYPES = {"box":"Part::Box","cylinder":"Part::Cylinder","cone":"Part::Cone"}
SURFACES = {"Plane":"plane","Cylinder":"cylinder","Cone":"cone"}


def symbolic(a):
    return int(a[0]), Fraction(int(a[1]),int(a[2]))


def subtract(a,b):
    return a[0]-b[0], a[1]-b[1]


def primitive_volume(p):
    # Independently evaluate formulae in integer µm and rational multiples of pi.
    b=p["bounds_um"]
    if p["kind"]=="box":
        return prod(b[i+3]-b[i] for i in range(3)),Fraction(0)
    r,s,h=p["radius_um"],p["end_radius_um"],p["length_um"]
    return 0,Fraction(h*(r*r+r*s+s*s),3)


def volume_window(terms):
    a,b=terms
    candidates=[(a+b*pi)/10**9 for pi in (PI_LO,PI_HI)]
    return float(min(candidates)),float(max(candidates))


def basis(axis):
    j=AXES.index(axis[-1])
    sign=-1 if axis.startswith("-") else 1
    return tuple(sign if i==j else 0 for i in range(3))


def mmvector(um):
    return App.Vector(*(u/1000 for u in um))


def independent_primitive(p):
    """Direct OCC API, no parametric producer or cutter-object dependency."""
    b=p["bounds_um"]
    if p["kind"]=="box":
        return Part.makeBox(*[(b[i+3]-b[i])/1000 for i in range(3)],mmvector(b[:3]))
    origin=mmvector(p["center_um"])
    axis=App.Vector(*basis(p["axis"]))
    radius=p["radius_um"]/1000
    h=p["length_um"]/1000
    if p["kind"]=="cylinder":
        return Part.makeCylinder(radius,h,origin,axis,360)
    require(p["kind"]=="cone","unknown independent primitive")
    return Part.makeCone(radius,p["end_radius_um"]/1000,h,origin,axis,360)


def single(shape):
    if shape.ShapeType=="Compound":
        children=shape.childShapes()
        require(shape.isValid() and len(children)==1,"unexpected compound or extra solids")
        shape=children[0]
    require(not shape.isNull() and shape.ShapeType=="Solid" and shape.isValid() and shape.isClosed()
            and len(shape.Solids)==1,"expected valid closed single solid")
    return shape


def near_bounds(a,b):
    return all(near(x,y) for x,y in zip(a,b))


def parts_close(a,b,t=1e-8):
    return all(near(x,y,t) for x,y in zip(a,b))


def axis_and_sign(v):
    i=max(range(3),key=lambda k:abs(v[k]))
    s=1 if v[i]>0 else -1
    require(parts_close(v,tuple(s if k==i else 0 for k in range(3))),"non-orthogonal native surface")
    return i,s


def face_record(face):
    sf=face.Surface
    kind=SURFACES.get(type(sf).__name__)
    require(kind is not None,"unsupported native BRep surface")
    require(isfinite(face.Area) and face.Area>0 and bool(face.Wires)
            and all(w.isClosed() for w in face.Wires),"invalid independent BRep face")
    axis,sign=axis_and_sign(vector(sf.Axis))
    b=bounds_of(face)
    lo,hi,u,v=face.ParameterRange
    p=vector(face.valueAt((lo+hi)/2,(u+v)/2))
    normal=vector(face.normalAt((lo+hi)/2,(u+v)/2))
    if kind=="plane":
        require(near(b[axis],b[axis+3]) and near(p[axis],b[axis]),"nonplanar projected bounds")
        require(parts_close(normal,tuple(normal[axis] if k==axis else 0 for k in range(3)))
                and near(abs(normal[axis]),1,1e-8),"invalid plane outward normal")
        signature=(float(b[axis]),)
        side=1 if normal[axis]>0 else -1
    else:
        center=vector(sf.Center)
        across=[k for k in range(3) if k!=axis]
        radial_sq=lambda q:sum((q[k]-center[k])**2 for k in across)
        direction=sum((p[k]-center[k])*normal[k] for k in across)
        require(abs(direction)>0,"native curved normal not radial")
        side=1 if direction>0 else -1
        # Use the actual native face at both axial ends; unlike Surface.Radius
        # on a cone, these measured radii do not depend on parameter origin.
        ends=[vector(face.valueAt((lo+hi)/2,w)) for w in (u,v)]
        ends.sort(key=lambda q:q[axis])
        require(near(ends[0][axis],b[axis]) and near(ends[1][axis],b[axis+3]),
                "curved face does not span actual axial bounds")
        require(near(abs(hi-lo),2*3.141592653589793,1e-7),"incomplete circular native wall")
        signature=(*[center[k] for k in across],*(radial_sq(q)**.5 for q in ends))
    return (kind,axis,side,b,signature,float(face.Area),len(face.Wires))


def matching_face(a,b):
    return (a[:3]==b[:3] and near_bounds(a[3],b[3]) and len(a[4])==len(b[4])
            and parts_close(a[4],b[4],LENGTH_MM) and near(a[5],b[5],area_tolerance(b[5])) and a[6]==b[6])


def surfaces(shape,want):
    actual=[face_record(f) for f in shape.Faces]
    expected=[face_record(f) for f in want.Faces]
    require(len(actual)==len(expected),"native plane/curve face inventory")
    unmatched=actual[:]
    for record in expected:
        ix=[i for i,r in enumerate(unmatched) if matching_face(r,record)]
        require(len(ix)==1,"ambiguous or mismatched native face axis/position/radius/extent/orientation")
        unmatched.pop(ix[0])
    counts=Counter(x[0] for x in actual)
    return {x:counts[x] for x in ("plane","cylinder","cone")}


def proof(observed,reference,terms):
    candidate,reference=single(observed),single(reference)
    lo,hi=volume_window(terms)
    require(lo>0,"nonpositive independent volume")
    tol=volume_tolerance(hi)
    expected=float(reference.Volume)
    actual=float(candidate.Volume)
    require(isfinite(expected) and lo-tol<=expected<=hi+tol,"independent OCC reference violates analytic volume")
    require(isfinite(actual) and lo-tol<=actual<=hi+tol,"native solid violates analytic volume")
    bb=bounds_of(candidate)
    require(near_bounds(bb,bounds_of(reference)),"native solid bounds mismatch")
    face_counts=surfaces(candidate,reference)
    # Two *directional* differences, not volume equality or net cancellation.
    missing=float(reference.cut(candidate).Volume)
    excess=float(candidate.cut(reference).Volume)
    require(0<=missing<=tol and 0<=excess<=tol,"native solid symmetric difference exceeds tolerance")
    return {"bounds_mm":list(bb),"volume_mm3":actual,"missing_mm3":missing,"excess_mm3":excess,
            "face_counts":face_counts},candidate


def midpoint(box):
    return [(box[k]+box[k+3])/2 for k in range(3)]


def cutter_void_witness(before,after,cut):
    """Test one interior, and bounded just-inside/outside cut witness points.

    On intentionally open faces an exterior radial or rectangular witness
    can leave the predecessor stock. It must remain unoccupied after cutting.
    """
    b=cut["bounds_um"]
    if cut["kind"]=="box":
        center=midpoint(b)
        probes=[]
        for axis in range(3):
            assert b[axis+3]-b[axis]>=10
            for end, sign in ((b[axis],1),(b[axis+3],-1)):
                p,q=center[:],center[:]
                p[axis],q[axis]=end+2*sign,end-2*sign
                probes.extend(((p,False),(q,None)))
    else:
        k=AXES.index(cut["axis"][-1]); sign=-1 if cut["axis"].startswith("-") else 1
        begin=cut["center_um"][:]
        center=begin[:]
        h=cut["length_um"]
        center[k]+=sign*h/2
        radius=(cut["radius_um"]+cut["end_radius_um"])/2
        probes=[]
        for t in (-2,2,h-2,h+2):
            p=begin[:]; p[k]+=sign*t
            probes.append((p,False if 0<t<h else None))
        for axis in (n for n in range(3) if n!=k):
            for side in (-1,1):
                p,q=center[:],center[:]
                p[axis]+=side*(radius-2)
                q[axis]+=side*(radius+2)
                probes.extend(((p,False),(q,None)))
    inside=lambda shape,p:bool(shape.isInside(mmvector(p),.0001,False))
    require(inside(before,center),"cut interior witness absent from preceding solid")
    require(not inside(after,center),"cut interior witness retained material")
    for p,result in probes:
        if result is None:
            result=inside(before,p)
        require(inside(after,p)==result,"cut boundary witness disagrees with depth/width/radius")


def pose(obj,origin,bases):
    require(parts_close(vector(obj.Placement.Base),tuple(u/1000 for u in origin),LENGTH_MM),"native origin mismatch")
    for k,d in enumerate(bases):
        seen=obj.Placement.Rotation.multVec(App.Vector(*(int(i==k) for i in range(3))))
        require(parts_close(vector(seen),d),"native rotation mismatch")


def no_extra_primitive(obj):
    require(not obj.ExpressionEngine and not obj.OutList and obj.MapMode=="Deactivated"
            and not obj.AttachmentSupport,"unexpected editable primitive dependency")


def local_point(point,origin,bases):
    return tuple(sum((point[i]-origin[i])*d[i] for i in range(3)) for d in bases)


UNIT_BASES=tuple(basis(k) for k in AXES)


def primitive_parameters(obj,p,origin,bases):
    no_extra_primitive(obj)
    if p["kind"]=="box":
        b=p["bounds_um"]
        corners=[local_point(v,origin,bases) for v in product(*[(b[k],b[3+k]) for k in range(3)])]
        lo=tuple(min(a[k] for a in corners) for k in range(3))
        extents=tuple(max(a[k] for a in corners)-lo[k] for k in range(3))
        pose(obj,lo,UNIT_BASES)
        obs=(obj.Length.Value,obj.Width.Value,obj.Height.Value)
        require(parts_close(obs,tuple(x/1000 for x in extents),LENGTH_MM),"native editable box dimensions")
    else:
        start=local_point(p["center_um"],origin,bases)
        axis=local_point(basis(p["axis"]),(0,0,0),bases)
        oriented=vector(obj.Placement.Rotation.multVec(App.Vector(0,0,1)))
        require(parts_close(vector(obj.Placement.Base),tuple(x/1000 for x in start),LENGTH_MM)
                and parts_close(oriented,axis),"native editable curve origin/axis mismatch")
        require(near(obj.Height.Value,p["length_um"]/1000) and near(obj.Angle.Value,360,1e-8),
                "native editable curve length/angle mismatch")
        r,s=p["radius_um"]/1000,p["end_radius_um"]/1000
        if p["kind"]=="cylinder":
            require(near(obj.Radius.Value,r) and near(obj.Radius.Value,s),"native editable cylinder radius mismatch")
        else:
            require(near(obj.Radius1.Value,r) and near(obj.Radius2.Value,s),"native editable cone radii mismatch")


def origin_inventory(group):
    origin=group.Origin
    roles={"Origin":"App::Point","X_Axis":"App::Line","Y_Axis":"App::Line","Z_Axis":"App::Line",
           "XY_Plane":"App::Plane","XZ_Plane":"App::Plane","YZ_Plane":"App::Plane"}
    require(origin and origin.TypeId=="App::Origin" and not visibility(origin)
            and not origin.ExpressionEngine and not origin.Group
            and len(origin.OriginFeatures)==len(roles)
            and {o.Role:o.TypeId for o in origin.OriginFeatures}==roles
            and all(o.getParentGeoFeatureGroup()==group and not visibility(o)
                    and not o.ExpressionEngine for o in origin.OriginFeatures),"unexpected native origin inventory")
    return origin


def inspect_native(doc,plan):
    import json
    metrics,solids,references,inventory={},{},{},set()
    for i,(pid,p) in enumerate(sorted(plan["components"].items()),1):
        try:
            row=p["row"]
            board=p["kind"]=="board"
            origin=row["position_um"] if board else (0,0,0)
            bases=tuple(basis(a) for a in row["axis_permutation"]) if board else UNIT_BASES
            g=object_named(doc,f"{'Board' if board else 'PinGroup'}{i:03}",f"{pid} container","App::Part")
            pose(g,origin,bases)
            require(visibility(g) and not g.ExpressionEngine,"native group visibility/dependency")
            attrs=dict(PartId=pid,MaterialId=row["material_id"],ComponentKind=p["kind"])
            if board:
                attrs.update(GrainAxis=row["grain_axis"],AxisPermutation=",".join(row["axis_permutation"]),
                             StockDimensionsUm=",".join(str(row[k]) for k in DIMS))
            else:
                attrs.update(PinAxis=row["axis"])
            property_values(g,attrs)
            root=origin_inventory(g)
            inventory.update([g.Name,root.Name,*[f.Name for f in root.OriginFeatures]])
            initial=p["solid"]
            first=object_named(doc,f"{'Stock' if board else 'Pin'}{i:03}",
                               f"{pid} stock" if p["cuts"] else pid,NATIVE_TYPES[initial["kind"]])
            primitive_parameters(first,initial,origin,bases)
            ref=independent_primitive(initial)
            vv=primitive_volume(initial)
            require(symbolic(p["stock_volume"])==vv,"inconsistent independent stock symbolic volume")
            m,observed=proof(parent_shape(first,g),ref,vv)
            stages=[m]
            children=[first]
            prior=first
            for j,c in enumerate(p["cuts"],1):
                name=f"{i:03}_{j:03}"
                tool=object_named(doc,"Cutter"+name,f"{pid} cutter {c['id']}",NATIVE_TYPES[c["kind"]])
                next_cut=object_named(doc,"Cut"+name,pid if j==len(p["cuts"]) else f"{pid} cut {c['id']}","Part::Cut")
                require(next_cut.Base==prior and next_cut.Tool==tool and next_cut.Refine is True
                        and not next_cut.ExpressionEngine and {o.Name for o in next_cut.OutList}=={prior.Name,tool.Name},
                        "broken native parametric cut chain")
                pose(next_cut,(0,0,0),UNIT_BASES)
                source=c["source"]
                property_values(tool,dict(PrimitiveId=c["id"],FeatureId=c["feature_id"],FeatureKind=source["kind"],
                                           Face=source["face"],ToolId=c.get("tool_id",source["tool_id"]),
                                           PatternId=c["pattern_id"] or "",
                                           EditGeometry=json.dumps(source,sort_keys=True,separators=(",",":"))))
                primitive_parameters(tool,c,origin,bases)
                tool_ref=independent_primitive(c)
                removed=primitive_volume(c)
                proof(parent_shape(tool,g),tool_ref,removed)
                ref=single(ref.cut(tool_ref).removeSplitter())
                vv=subtract(vv,removed)
                m,after=proof(parent_shape(next_cut,g),ref,vv)
                cutter_void_witness(observed,after,c)
                stages.append(m)
                children.extend((tool,next_cut))
                observed,prior=after,next_cut
            require(symbolic(p["volume"])==vv and near_bounds(bounds_of(observed),[v/1000 for v in p["finished_bounds_um"]]),
                    "native final solid disagrees with independent finished bounds/volume")
            require(list(g.Group)==children and {o.Name for o in g.OutList}=={root.Name,*[o.Name for o in children]}
                    and all(o.getParentGeoFeatureGroup()==g and visibility(o)==(o==prior) for o in children),
                    "native child order/scope/visibility")
            inventory.update(o.Name for o in children)
            metrics[pid]={**stages[-1],"stages":stages}
            solids[pid]=observed
            references[pid]=ref
        except (AssertionError,ValueError) as e:
            raise ValueError(f"native component {pid}: {e}") from e
    require(set(o.Name for o in doc.Objects)==inventory and len(doc.Objects)==len(inventory),
            "unexpected native assembly object inventory")
    return metrics,solids,references


def inspect_step(path,plan,refs):
    shape=Part.Shape()
    shape.read(str(path))
    remaining=list(leaves(shape,[0]))
    require(len(remaining)==len(refs),"STEP component count mismatch")
    metrics,solids={},{}
    for pid,ref in sorted(refs.items()):
        p=plan["components"][pid]
        matches=[]
        for i,s in enumerate(remaining):
            if near_bounds(bounds_of(s),bounds_of(ref)):
                try:
                    stats,valid=proof(s,ref,symbolic(p["volume"]))
                except ValueError:
                    continue
                matches.append((i,stats,valid))
        require(len(matches)==1,f"STEP component {pid} missing, altered or ambiguous")
        i,metrics[pid],solids[pid]=matches[0]
        remaining.pop(i)
    require(not remaining,"unexpected STEP solid inventory")
    return metrics,solids


def joint_primitives(j,plan,keys):
    result=[]
    for pid,fid in keys:
        cand=[c for c in plan["components"][pid]["cuts"] if c["feature_id"]==fid]
        require(bool(cand),"declared joint feature did not bind an independently modeled cutter")
        result.append(cand)
    return result


def curve_observation(shape,p,side):
    expected_axis=AXES.index(p["axis"][-1])
    bounds=[x/1000 for x in p["bounds_um"]]
    center=[p["center_um"][k]/1000 for k in range(3) if k!=expected_axis]
    want_radius=p["radius_um"]/1000
    candidates=[]
    for f in shape.Faces:
        if type(f.Surface).__name__!="Cylinder":
            continue
        _,k,d,b,sig,_,_ = face_record(f)
        if (k==expected_axis and d==side and near_bounds(b,bounds) and
                parts_close(sig,(*center,want_radius,want_radius),LENGTH_MM)):
            candidates.append((b,sig[2],sig[:2]))
    require(len(candidates)==1,"joint bore or pin lacks uniquely observed native/STEP curved face")
    return candidates[0]


def plane_direction(side):
    return 1 if side.endswith("_min") else -1


def local_face_axis(comp,c):
    local="lwt".index(c["source"]["face"][0])
    axis=comp["row"]["axis_permutation"][local]
    return AXES.index(axis[-1]), plane_direction(c["source"]["face"])*(-1 if axis.startswith("-") else 1)


def actual_end(shape,test,k,coord,material_side):
    """Recover a native plane crossing via a bounded line-section.

    Use a small window centered at the analytically expected face, but
    calculate the actual coordinate from the overlaid solid's line geometry.
    This also detects absent or inverted plane occupancy.
    """
    a,b=test[:],test[:]
    a[k]=coord-4
    b[k]=coord+4
    section=shape.common(Part.makeLine(mmvector(a),mmvector(b)))
    require(len(section.Edges)==1,"joint plane has no bounded material crossing")
    e=section.Edges[0]
    lo,hi=sorted(vector(v.Point)[k] for v in e.Vertexes)
    expected_open=coord/1000
    if material_side>0:
        require(near(hi,b[k]/1000,.00001) and near(lo,expected_open),"unexpected native rising face position")
        return lo
    require(near(lo,a[k]/1000,.00001) and near(hi,expected_open),"unexpected native falling face position")
    return hi


def overlap_box(a,b):
    return [*[max(x,y) for x,y in zip(a[:3],b[:3])],*[min(x,y) for x,y in zip(a[3:],b[3:])]]


def tongue_box(p,cuts):
    """Independently recover the surviving tongue from shoulder removed cells."""
    b=p["stock_bounds_um"]
    k,orientation=local_face_axis(p,cuts[0])
    shoulder_min=max(c["bounds_um"][k] for c in cuts)
    shoulder_max=min(c["bounds_um"][k+3] for c in cuts)
    planes=[sorted({b[i],b[i+3],*(c["bounds_um"][i] for c in cuts),*(c["bounds_um"][i+3] for c in cuts)})
            if i!=k else [shoulder_min,shoulder_max] for i in range(3)]
    cells=[]
    for row in product(*(list(zip(p,p[1:])) for p in planes)):
        bb=[*(x[0] for x in row),*(x[1] for x in row)]
        mid=midpoint(bb)
        if not any(all(c["bounds_um"][i]<mid[i]<c["bounds_um"][i+3] for i in range(3)) for c in cuts):
            cells.append(bb)
    require(len(cells)==1,"shoulders did not delimit one rectangular tongue")
    return cells[0],k,orientation


def verify_fit(j,solids,plan):
    """Measure the end/side curves and planes used by the declared joinery.

    Full shape equivalence and symmetric differences were established first;
    these independent section measurements additionally falsify plausible
    wrong native clearances even if user metadata still looks correct.
    """
    components=plan["components"]
    kind=j["kind"]
    if kind=="dowel_fit":
        a,b,pi=j["first_id"],j["second_id"],j["pin_id"]
        ca,cb=joint_primitives(j,plan,[(a,j["first_feature_id"]),(b,j["second_feature_id"])])
        pin=components[pi]["solid"]
        pbound,pr,pcenter=curve_observation(solids[pi],pin,1)
        k=AXES.index(pin["axis"])
        for index,(pid,c) in enumerate(((a,ca[0]),(b,cb[0]))):
            bore,rad,center=curve_observation(solids[pid],c,-1)
            direction=1 if not c["axis"].startswith("-") else -1
            entry=bore[k] if direction>0 else bore[k+3]
            bottom=bore[k+3] if direction>0 else bore[k]
            tip=pbound[k+3] if direction>0 else pbound[k]
            require(parts_close(center,pcenter,LENGTH_MM) and near(rad-pr,j["radial_clearance_um"][index]/1000)
                    and near(direction*(bottom-tip),j["tip_clearance_um"][index]/1000)
                    and near(direction*(tip-entry),j["engagement_um"][index]/1000),
                    "actual bore/pin coaxiality, radial fit, tip or engagement gap mismatch")
        return
    if kind=="half_lap_fit":
        a,b=j["first_id"],j["second_id"]
        ca,cb=joint_primitives(j,plan,[(a,j["first_feature_id"]),(b,j["second_feature_id"])])
        ia,da=local_face_axis(components[a],ca[0])
        ib,db=local_face_axis(components[b],cb[0])
        require(ia==ib and da==-db,"opposed half-lap floor orientation")
        z0=ca[0]["bounds_um"][ia+(3 if da>0 else 0)]
        z1=cb[0]["bounds_um"][ib+(3 if db>0 else 0)]
        center=midpoint(overlap_box(ca[0]["bounds_um"],cb[0]["bounds_um"]))
        x=actual_end(solids[a],center,ia,z0,da)
        y=actual_end(solids[b],center,ib,z1,db)
        require(near((x-y)*da,j["gap_um"]/1000),"actual half-lap floor clearance")
        return
    h,g=j["host_id"],j["guest_id"]
    if kind=="mortise_tenon":
        mortise,shoulders=joint_primitives(j,plan,[(h,j["mortise_feature_id"]),(g,j["tenon_feature_id"])])
        pocket=mortise[0]["bounds_um"]
        k,d=local_face_axis(components[h],mortise[0])
        tongue,kt,dt=tongue_box(components[g],shoulders)
        require(k==kt and d==-dt,"mortise/tenon insertion direction")
        mid=midpoint(tongue)
        tip=tongue[k+(3 if d>0 else 0)]
        floor=pocket[k+(3 if d>0 else 0)]
        a=actual_end(solids[h],mid,k,floor,d)
        b=actual_end(solids[g],mid,k,tip,-d)
        require(near(d*(a-b),j["tip_clearance_um"]/1000),"actual mortise/tenon tip clearance")
        axes=[AXES.index(x[-1]) for x in components[h]["row"]["axis_permutation"]]
        directions=[-1 if x.startswith("-") else 1 for x in components[h]["row"]["axis_permutation"]]
        inline=[(a,s) for a,s in zip(axes,directions) if a!=k]
        for z,(axis,s) in enumerate(inline):
            for w,sg in enumerate((s,-s)):
                edge=axis+(0 if sg>0 else 3)
                a=actual_end(solids[h],mid,axis,pocket[edge],-sg)
                b=actual_end(solids[g],mid,axis,tongue[edge],sg)
                require(near(sg*(b-a),j["side_clearance_um"][2*z+w]/1000),
                        "actual mortise/tenon side clearance")
        return
    # Legacy v3-compatible dado/rabbet branch has exact wall records.
    cut=joint_primitives(j,plan,[(h,j["feature_id"])])[0][0]
    box=cut["bounds_um"]
    guest=components[g]["stock_bounds_um"]
    center=midpoint(overlap_box(box,guest))
    p=components[h]
    ax,d=local_face_axis(p,cut)
    across=1 if cut["source"]["run_axis"]=="l" else 0
    cross=AXES.index(p["row"]["axis_permutation"][across][-1])
    for name,k,edge,sign in (("low",cross,cross,1),("high",cross,cross+3,-1),("bottom",ax,ax+(3 if d>0 else 0),-d)):
        wanted=j["walls"][name]
        if wanted["present"]:
            hp=actual_end(solids[h],center,k,box[edge],-sign)
            gp=actual_end(solids[g],center,k,guest[edge],sign)
            require(near(sign*(gp-hp),wanted["gap_um"]/1000),"actual legacy wall clearance")


def observed_contacts(solids,plan):
    pairs=[]
    for a,b in combinations(sorted(solids),2):
        aa,bb=bounds_of(solids[a]),bounds_of(solids[b])
        disjoint=any(aa[k]>bb[k+3]+LENGTH_MM or bb[k]>aa[k+3]+LENGTH_MM for k in range(3))
        overlap=0.0 if disjoint else float(solids[a].common(solids[b]).Volume)
        require(0<=overlap<=.001,f"positive-volume finished component intersection {a}/{b}")
        pairs.append({"component_ids":[a,b],"intersection_mm3":overlap})
    for j in plan["joints"]:
        try:
            verify_fit(j,solids,plan)
        except ValueError as e:
            raise ValueError(f"joint {j['joint_id']}: {e}") from e
    return {"pairs":pairs,"joints":plan["joints"]}


def main(out,concept,metrics):
    from hashlib import sha256
    from design_factory.practical_mesh import certify
    from design_factory.practical_tessellate import check_native
    version=".".join(filter(None,App.Version()[:3]))
    if version!=VERSION:
        print(f"UNSUPPORTED_NATIVE_VERSION: {version}",flush=True)
        raise SystemExit(64)
    approved=sha256(bounded(concept,65536)).hexdigest()
    raw=json_load(concept,65536)
    plan=evaluate(raw)
    from design_factory.practical_verify_schedules import check_schedules
    check_schedules(out,plan,raw)
    doc=App.openDocument(str(out/"assembly.FCStd"))
    try:
        native,solids,refs=inspect_native(doc,plan)
        fit=observed_contacts(solids,plan)
    finally:
        App.closeDocument(doc.Name)
    step,step_solids=inspect_step(out/"assembly.step",plan,refs)
    step_fit=observed_contacts(step_solids,plan)
    mesh=json_load(out/"practical-mesh.json",4<<20)
    check_native(mesh,solids,plan)
    mesh_proof=certify(mesh,plan,approved)
    write_json(metrics,{"tool_version":version,"checks":list(CHECKS),"native":native,"step":step,
                        "native_contacts":fit,"step_contacts":step_fit,"mesh":mesh_proof})


if __name__=="__main__":
    main(*(Path(p) for p in sys.argv[2:5]))
