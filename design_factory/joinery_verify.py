"""Independent B-03 native geometry proof. Never import the producer."""
from __future__ import annotations

# Bind worker module names after FreeCAD initializes the embedded interpreter.
if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, sys.argv[1])
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import FreeCAD as App
import Part

from bisect import bisect_left
from collections import defaultdict
from itertools import combinations
import math
from pathlib import Path
import sys

from design_factory.contracts import json_load, write_json
from design_factory.joinery_contract import CHECKS, DIMS
from design_factory.joinery_oracle import evaluate

LENGTH_MM = .001
PAIR_VOLUME_MM3 = .001
AXES = "xyz"


def assert_that(condition, error):
    if not condition:
        raise ValueError(error)


def vector(v):
    return float(v.x), float(v.y), float(v.z)


def near(a, b, tolerance=LENGTH_MM):
    return math.isfinite(a) and abs(a-b) <= tolerance


def volume_tolerance(expected_mm3):
    return min(.1, max(.001, 1e-10 * expected_mm3))


def area_tolerance(expected_mm2):
    return min(.1, max(.001, 1e-9 * expected_mm2))


def bounds_of(shape):
    bb = shape.BoundBox
    return tuple(float(getattr(bb, a + side)) for side in ("Min","Max") for a in "XYZ")


def match_bounds(observed, expected):
    return all(near(o, e/1000) for o, e in zip(observed, expected))


def snap(value, planes):
    um = value * 1000
    assert_that(math.isfinite(um), "nonfinite vertex")
    i = bisect_left(planes, um)
    possible = [p for p in planes[max(0,i-1):i+1] if abs(p-um) <= LENGTH_MM*1000]
    assert_that(len(possible)==1, "vertex lies outside unique expected plane tolerance")
    return possible[0]


def rect_area(rect):
    return (rect[2]-rect[0]) * (rect[3]-rect[1])


def rect_overlap(a, b):
    result = (max(a[0],b[0]),max(a[1],b[1]),min(a[2],b[2]),min(a[3],b[3]))
    if result[2]>result[0] and result[3]>result[1]:
        return result
    return None


def crossings(lines, x2, y2):
    """Parity of an orthogonal closed wire, including hole wires by XOR."""
    return sum(x0 == x1 and 2*x0>x2 and 2*min(y0,y1)<y2<2*max(y0,y1)
               for (x0,y0),(x1,y1) in lines) % 2


def measured_faces(shape, planes, expected):
    """Reconstruct oriented elementary plane coverage from actual OCC wires.

    Native faces may have merged coplanar edges and holes, not necessarily the
    same rectangle decomposition as the oracle. Split at independently expected
    grid planes, query actual wire parity, compare exact oriented patch inventory,
    and cross-check per-face numerical area.
    """
    covered = set()
    records = defaultdict(list)
    total_area = 0
    for face in shape.Faces:
        assert_that(type(face.Surface).__name__=="Plane" and len(face.Wires)>0,
                    "not a supported native planar face")
        assert_that(all(type(edge.Curve).__name__=="Line" for edge in face.Edges),
                    "native face has curved boundary")
        outlines, actual = [], []
        for wire in face.Wires:
            ordered = [vector(vertex.Point) for vertex in wire.OrderedVertexes]
            assert_that(3<=len(ordered)==len(wire.Edges) and wire.isClosed(),
                        "native face has invalid closed wire")
            actual.extend(ordered)
            outlines.append([tuple(snap(value, planes[k]) for k,value in enumerate(p))
                             for p in ordered])
        vertices = [p for wire in outlines for p in wire]
        axes = [k for k in range(3) if len({p[k] for p in vertices})==1]
        assert_that(len(axes)==1, "native face is not uniquely orthogonal")
        axis = axes[0]
        a,b = (axis+1)%3,(axis+2)%3
        plane = vertices[0][axis]
        u0,u1,v0,v1 = face.ParameterRange
        normal = vector(face.normalAt((u0+u1)/2,(v0+v1)/2))
        side = 1 if normal[axis]>0 else -1
        assert_that(all(near(actual_n, side if k==axis else 0, 1e-8)
                        for k,actual_n in enumerate(normal)), "non-axis native outward normal")
        lines=[]
        for outline in outlines:
            loop = [(point[a],point[b]) for point in outline]
            assert_that(len(set(loop))==len(loop), "snapped native loop repeats a vertex")
            for start,end in zip(loop,loop[1:]+loop[:1]):
                assert_that(sum(x!=y for x,y in zip(start,end))==1,
                            "native face edge is not rectilinear")
                lines.append((start,end))
        lo_a, hi_a = min(p[a] for p in vertices),max(p[a] for p in vertices)
        lo_b, hi_b = min(p[b] for p in vertices),max(p[b] for p in vertices)
        cuts_a = planes[a][bisect_left(planes[a],lo_a):bisect_left(planes[a],hi_a)+1]
        cuts_b = planes[b][bisect_left(planes[b],lo_b):bisect_left(planes[b],hi_b)+1]
        rects=[]
        key = (axis,plane,side)
        for low_a,high_a in zip(cuts_a,cuts_a[1:]):
            for low_b,high_b in zip(cuts_b,cuts_b[1:]):
                if not crossings(lines,low_a+high_a,low_b+high_b):
                    continue
                rect=(low_a,low_b,high_a,high_b)
                patch=(*key,*rect)
                assert_that(patch in expected and patch not in covered,
                            "native boundary has unexpected or duplicate oriented coverage")
                covered.add(patch)
                rects.append(rect)
        area = sum(rect_area(r) for r in rects)
        assert_that(area>0 and near(float(face.Area),area/1e6,area_tolerance(area/1e6)),
                    "native face area differs from snapped coverage")
        total_area += area
        actual_plane=math.fsum(p[axis] for p in actual)/len(actual)
        records[key].append((face,tuple(rects),actual_plane))
    assert_that(covered==expected,"missing native oriented boundary coverage")
    return records,total_area


def proof(solid, expected):
    # Part::Cut can persist a singleton Compound around a solid, depending
    # on OCC. Reject siblings and nested/non-solid topology, not the wrapper.
    if solid.ShapeType=="Compound":
        children=solid.childShapes()
        assert_that(solid.isValid() and len(children)==1,"unexpected compound around native solid")
        solid=children[0]
    want=expected["volume"]/1e9
    epsilon=volume_tolerance(want)
    assert_that(solid.ShapeType=="Solid" and len(solid.Solids)==1 and solid.isValid(),
                "expected one valid connected solid")
    bounds=bounds_of(solid)
    assert_that(match_bounds(bounds,expected["bounds"]), "native solid bounds mismatch")
    volume=float(solid.Volume)
    assert_that(near(volume,want,epsilon),"native solid volume mismatch")
    patches,area=measured_faces(solid,expected["planes"],set(map(tuple,expected["patches"])))
    # Sum independent disjoint expected cuboid overlaps. This detects missing
    # material and extra material separately, not just their net difference.
    overlaps=[]
    for box in expected["boxes"]:
        base=App.Vector(*(coord/1000 for coord in box[:3]))
        length=[(box[i+3]-box[i])/1000 for i in range(3)]
        common=float(solid.common(Part.makeBox(*length,base)).Volume)
        assert_that(math.isfinite(common) and common>=0 and
                    common<=math.prod(length)+epsilon, "native Boolean common invalid")
        overlaps.append(common)
    shared=math.fsum(overlaps)
    missing,excess=want-shared,volume-shared
    assert_that(near(missing,0,epsilon) and near(excess,0,epsilon),
                "native solid has missing or excess volume")
    metrics={"bounds_mm":list(bounds),"volume_mm3":volume,"missing_mm3":max(0.0,missing),
             "excess_mm3":max(0.0,excess),"coverage_um2":str(area)}
    return metrics,(solid,patches,bounds)


def simple_box(box):
    """Independent exact expectation for a cutter's single rectangular prism."""
    patches=[]
    for k in range(3):
        a,b=(k+1)%3,(k+2)%3
        rect=(box[a],box[b],box[a+3],box[b+3])
        patches.extend([(k,box[k],-1,*rect),(k,box[k+3],1,*rect)])
    return {"bounds":box,"planes":tuple((box[i],box[i+3]) for i in range(3)),
            "volume":math.prod(box[i+3]-box[i] for i in range(3)),
            "patches":patches,"boxes":[box]}


def object_named(doc,name,label,typeid):
    obj=doc.getObject(name)
    assert_that(obj is not None and obj.Name==name and obj.Label==label and obj.TypeId==typeid,
                "mismatched native object type/name/label: "+name)
    return obj


def parent_shape(obj,group):
    shape=obj.Shape.copy()
    shape.Placement=group.Placement.multiply(shape.Placement)
    return shape


def visibility(obj):
    # The model-level property is available in headless builds. Never treat
    # an unavailable view provider as a successful visibility observation.
    if "Visibility" in obj.PropertiesList:
        return obj.Visibility
    assert_that(obj.ViewObject is not None,"native visibility was not readable")
    return obj.ViewObject.Visibility


def pose(obj,origin,axis_order="xyz"):
    assert_that(all(near(x, y/1000) for x,y in zip(vector(obj.Placement.Base),origin)),
                "native object origin mismatch")
    for local,axis in enumerate(axis_order):
        expected=tuple(float(k==axis) for k in AXES)
        unit=App.Vector(*(float(i==local) for i in range(3)))
        seen=vector(obj.Placement.Rotation.multVec(unit))
        assert_that(all(near(x,y,1e-8) for x,y in zip(seen,expected)),
                    "native object rotation mismatch")


def verify_box_properties(obj,box):
    pose(obj,box[:3])
    dimensions=(obj.Length.Value,obj.Width.Value,obj.Height.Value)
    assert_that(all(near(value,(box[i+3]-box[i])/1000) for i,value in enumerate(dimensions)),
                "native box editable dimensions mismatch")
    assert_that(not obj.ExpressionEngine and not obj.OutList and
                obj.MapMode=="Deactivated" and not obj.AttachmentSupport,
                "unexpected native box expression or attachment")


def property_values(obj,expected):
    for key,value in expected.items():
        wanted_type = "App::PropertyInteger" if type(value) is int else "App::PropertyString"
        assert_that(key in obj.PropertiesList and obj.getTypeIdOfProperty(key)==wanted_type
                    and getattr(obj,key)==value,"native metadata mismatch: "+key)


def native(doc,wanted):
    """Inspect the reopened editable graph, each stock, cutter, and cut stage."""
    metrics,final,inventory={},{},set()
    # Validate serialized shapes before any recompute could repair a corrupt
    # object. The controlled-edit lane separately tests native recomputation.
    for i,(pid,part) in enumerate(sorted(wanted["parts"].items()),1):
        row=part["row"]
        group=object_named(doc,f"Board{i:03}",f"{pid} container","App::Part")
        stock=object_named(doc,f"Stock{i:03}",
                           f"{pid} stock" if row["features"] else pid,"Part::Box")
        dims=tuple(row[key] for key in DIMS)
        axis_order="".join(row["axis_permutation"])
        pose(group,row["position_um"],axis_order)
        assert_that(not group.ExpressionEngine,"unexpected native part expression")
        property_values(group,{"PartId":pid,"MaterialId":row["material_id"],"GrainAxis":row["grain_axis"],
                               "AxisPermutation":axis_order,"StockDimensionsUm":",".join(map(str,dims))})
        verify_box_properties(stock,(0,0,0,*dims))
        assert_that(visibility(group),"native part container is not visible")
        visible_final=stock
        # FreeCAD 26.3 creates an origin point and six reference features.
        # Require exactly this passive native inventory, not an empty allowlist.
        native_origin=group.Origin
        assert_that(native_origin and native_origin.TypeId=="App::Origin"
                    and not visibility(native_origin) and not native_origin.ExpressionEngine
                    and not native_origin.Group,"invalid visible or extended native origin")
        origin_features=native_origin.OriginFeatures
        roles={"Origin":"App::Point","X_Axis":"App::Line","Y_Axis":"App::Line","Z_Axis":"App::Line",
               "XY_Plane":"App::Plane","XZ_Plane":"App::Plane","YZ_Plane":"App::Plane"}
        assert_that(len(origin_features)==len(roles) and
                    {o.Role:o.TypeId for o in origin_features}==roles and
                    all(o.getParentGeoFeatureGroup()==group and not visibility(o)
                        and not o.ExpressionEngine for o in origin_features),
                    "invalid native origin feature inventory")
        inventory.update([group.Name,native_origin.Name,*[o.Name for o in origin_features]])
        children=[stock]
        stage_stats=[]
        try:
            stats,measured=proof(parent_shape(stock,group),part["stages"][0])
        except ValueError as e:
            raise ValueError(f"native {pid} stock proof failed") from e
        stage_stats.append(stats)
        for j,f in enumerate(sorted(row["features"],key=lambda f:f["feature_id"]),1):
            fid=f["feature_id"]
            cutter=object_named(doc,f"Cutter{i:03}_{j:03}",f"{pid} cutter {fid}","Part::Box")
            last=j==len(row["features"])
            stage=object_named(doc,f"Cut{i:03}_{j:03}",pid if last else f"{pid} cut {fid}","Part::Cut")
            assert_that(stage.Base==visible_final and stage.Tool==cutter and stage.Refine is True
                        and not stage.ExpressionEngine and
                        {obj.Name for obj in stage.OutList}=={visible_final.Name,cutter.Name},
                        "broken native cut parametric links")
            pose(stage,(0,0,0))
            expected_cutter=part["features"][fid]
            verify_box_properties(cutter,expected_cutter["local"])
            property_values(cutter,{"FeatureId":fid,"FeatureKind":f["kind"],"Face":f["face"],
                                    "RunAxis":f["run_axis"],"ToolId":f["tool_id"],
                                    "CrossStartUm":f["cross_start_um"],"WidthUm":f["width_um"],
                                    "DepthUm":f["depth_um"]})
            try:
                proof(parent_shape(cutter,group),simple_box(expected_cutter["world"]))
                stats,measured=proof(parent_shape(stage,group),part["stages"][j])
            except ValueError as e:
                raise ValueError(f"native {pid}/{fid} intermediate proof failed") from e
            stage_stats.append(stats)
            children.extend([cutter,stage])
            visible_final=stage
        assert_that(list(group.Group)==children and
                    {obj.Name for obj in group.OutList}=={native_origin.Name,*[o.Name for o in children]},
                    "native group child inventory/order is invalid")
        for obj in children:
            assert_that(obj.getParentGeoFeatureGroup()==group and visibility(obj)==(obj==visible_final),
                        "native graph placement scope or visibility mismatch")
        inventory.update(obj.Name for obj in children)
        final[pid]=measured
        metrics[pid]={**stage_stats[-1],"stages":stage_stats}
    assert_that({obj.Name for obj in doc.Objects}==inventory and len(doc.Objects)==len(inventory),
                "native file has unexpected object inventory")
    return metrics,final


def leaves(shape,count,depth=0):
    assert_that(depth<=16 and shape.isValid(),"invalid or overnested STEP shape")
    if shape.ShapeType=="Compound":
        for child in shape.childShapes():
            yield from leaves(child,count,depth+1)
    else:
        assert_that(shape.ShapeType=="Solid","unexpected non-solid STEP leaf")
        count[0]+=1
        assert_that(count[0]<=16,"STEP solid count exceeded")
        yield shape


def step(path,wanted):
    """Reopen neutral interchange and uniquely match by actual solid geometry."""
    compound=Part.Shape()
    compound.read(str(path))
    remaining=list(leaves(compound,[0]))
    assert_that(len(remaining)==len(wanted["parts"]),"STEP part count mismatch")
    metrics,final={},{}
    for pid,part in sorted(wanted["parts"].items()):
        hits=[]
        last_error=None
        for i,solid in enumerate(remaining):
            if not match_bounds(bounds_of(solid),part["bounds"]):
                continue
            try:
                stats,measured=proof(solid,part["stages"][-1])
            except ValueError as e:
                last_error=e
            else:
                hits.append((i,stats,measured))
        if len(hits)!=1:
            raise ValueError("STEP part does not match expected solid uniquely: "+pid) from last_error
        i,metrics[pid],final[pid]=hits[0]
        remaining.pop(i)
    return metrics,final


def contact_rows(a,b):
    """Enumerate observed opposing coplanar rectangles and native face pairs."""
    for (axis,plane,side),first in a.items():
        for a_face,a_rects,_ in first:
            for b_face,b_rects,_ in b.get((axis,plane,-side),()):
                area=sum(rect_area(overlap) for ra in a_rects for rb in b_rects
                         if (overlap:=rect_overlap(ra,rb)) is not None)
                if area:
                    yield area,a_face,b_face


def cover(records,rectangle):
    """Clip actual observed face coverage to the engagement projection."""
    area=0
    coords=[]
    for _,rects,plane in records:
        sub=sum(rect_area(overlap) for r in rects
                if (overlap:=rect_overlap(r,rectangle)) is not None)
        if sub:
            area+=sub
            coords.append(plane)
    return area,coords


def observed_joint(joint,parts,solids):
    h,g=joint["host_id"],joint["guest_id"]
    host,guest=parts[h],parts[g]
    f=next(f for f in host["row"]["features"] if f["feature_id"]==joint["feature_id"])
    run,cross=(0,1) if f["run_axis"]=="l" else (1,0)
    host_planes=solids[h][1]; guest_planes=solids[g][1]
    feature=host["features"][f["feature_id"]]["world"]
    rotation=host["row"]["axis_permutation"]
    cross_w,run_w,thickness=(AXES.index(rotation[i]) for i in (cross,run,2))
    origin=host["row"]["position_um"]
    local_bounds=joint["engagement_bounds_local_um"]
    region=[0]*6
    for local,axis_name in enumerate(rotation):
        k=AXES.index(axis_name)
        region[k]=local_bounds[local]+origin[k]
        region[k+3]=local_bounds[local+3]+origin[k]
    t_min=f["face"]=="t_min"
    planes={
        "low":(cross_w,feature[cross_w],1,region[cross_w]),
        "high":(cross_w,feature[cross_w+3],-1,region[cross_w+3]),
        "bottom":(thickness,feature[thickness+(3 if t_min else 0)],-1 if t_min else 1,
                  region[thickness+(3 if t_min else 0)])
    }
    walls={}
    for name,(k,wall,normal,guest_plane) in planes.items():
        a,b=(k+1)%3,(k+2)%3
        rectangle=(region[a],region[b],region[a+3],region[b+3])
        projected=rect_area(rectangle)
        h_area,h_planes=cover(host_planes.get((k,wall,normal),()),rectangle)
        g_area,g_planes=cover(guest_planes.get((k,guest_plane,-normal),()),rectangle)
        assert_that(g_area==projected,"actual mating guest plane has missing engagement coverage")
        intended=joint["walls"][name]
        present=bool(h_area)
        assert_that(present==intended["present"],"actual wall/open edge presence differs")
        if present:
            assert_that(h_area==projected,"actual joint wall has missing engagement coverage")
            gap=normal*(guest_plane-wall)
            assert_that(gap==intended["gap_um"] and
                        all(near(normal*(guest_coord-wall_coord),gap/1000)
                            for wall_coord in h_planes for guest_coord in g_planes),
                        "actual joint wall gap differs")
        else:
            gap=0
        area=projected if present and gap==0 else 0
        assert_that(area==intended["contact_area_um2"],"actual declared wall contact patch differs")
        walls[name]={"present":present,"gap_um":gap,"contact_area_um2":area}
    # Actual finished bounds preserve the extrema in this finite cut family:
    # every supported machining feature leaves a web and an opposite cross
    # boundary. The complete solid proof plus nominal no-cut neck predicate
    # establishes continuity throughout the corresponding engagement region.
    h_bounds,g_bounds=solids[h][2],solids[g][2]
    side=thickness+(0 if t_min else 3)
    mouth=h_bounds[side]
    actual_depth=(g_bounds[thickness+3]-mouth if t_min else mouth-g_bounds[thickness])
    beyond=(mouth-g_bounds[thickness] if t_min else g_bounds[thickness+3]-mouth)
    actual_run=min(h_bounds[run_w+3],g_bounds[run_w+3])-max(h_bounds[run_w],g_bounds[run_w])
    penetration=region[thickness+3]-region[thickness]
    run_length=region[run_w+3]-region[run_w]
    assert_that(penetration==joint["penetration_um"] and run_length==joint["engaged_run_um"]
                and near(actual_depth,penetration/1000) and near(actual_run,run_length/1000)
                and beyond>=1-LENGTH_MM,"actual engagement extent differs")
    return {"joint_id":joint["joint_id"],"walls":walls,"penetration_um":penetration,
            "engaged_run_um":run_length}


def contacts(solids,wanted):
    """Measured native/STEP intersections plus declared and undeclared contacts."""
    pairs=[]
    expected={tuple(p["part_ids"]):p for p in wanted["pairs"]}
    for a,b in combinations(sorted(solids),2):
        a_shape,a_planes,a_bounds=solids[a]
        b_shape,b_planes,b_bounds=solids[b]
        disjoint=any(a_bounds[k+3]<b_bounds[k]-LENGTH_MM or b_bounds[k+3]<a_bounds[k]-LENGTH_MM
                     for k in range(3))
        actual_volume=0.0
        area=0
        if not disjoint:
            actual_volume=float(a_shape.common(b_shape).Volume)
            assert_that(0<=actual_volume<=PAIR_VOLUME_MM3,"native finished positive-volume intersection")
            contacted=list(contact_rows(a_planes,b_planes))
            area=sum(value for value,_,_ in contacted)
            numeric=math.fsum(float(f.common(g).Area) for _,f,g in contacted)
            assert_that(near(numeric,area/1e6,area_tolerance(area/1e6)),
                        "native numeric finished contact area differs")
        nominal=expected[(a,b)]
        assert_that(nominal["finished_intersection_volume_um3"]=="0"
                    and area==nominal["finished_face_contact_area_um2"],
                    "native finished contact differs from the independent part-pair oracle")
        pairs.append({"part_ids":[a,b],"intersection_mm3":actual_volume,"face_contact_area_um2":area})
    return {"pairs":pairs,"joints":[observed_joint(j,wanted["parts"],solids) for j in wanted["joints"]]}


def main(out, concept, report):
    wanted=evaluate(json_load(concept,65536))
    doc=App.openDocument(str(out/"assembly.FCStd"))
    try:
        native_metrics,native_solids=native(doc,wanted)
        native_contacts=contacts(native_solids,wanted)
    finally:
        App.closeDocument(doc.Name)
    step_metrics,step_solids=step(out/"assembly.step",wanted)
    step_contacts=contacts(step_solids,wanted)
    write_json(report/"validation.json",{
        "tool_version":".".join(p for p in App.Version()[:3] if p),
        "checks":list(CHECKS[3:10]),"native":native_metrics,"step":step_metrics,
        "native_contacts":native_contacts,"step_contacts":step_contacts})


if __name__=="__main__":
    main(*(Path(p) for p in sys.argv[2:5]))
