"""Independent generated-scene Blender verifier for the stock-part visualization lane."""
from array import array
from hashlib import sha256
import json
from math import frexp, isfinite, ldexp, prod
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from design_factory.stock_oracle import expected, wire, check_mesh

MM_TOL = 0.005
RGB_SIZE = (480, 360)
STUDIO = {"StudioFloor", "StudioCamera", "StudioKey", "StudioFill"}
RENDERER = {"engine": "CYCLES", "device": "CPU", "samples": 12, "threads": 2, "seed": 7}
STATES = ("assembled", "exploded")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def close(a, b, tol=1e-6):
    return len(a) == len(b) and all(isfinite(x) and isfinite(y) and abs(x-y) <= tol for x,y in zip(a,b))


def forward(b):
    return [b[i+3]-b[i] for i in range(3)]


def box_of(points):
    return [min(p[i] for p in points) for i in range(3)] + [max(p[i] for p in points) for i in range(3)]


def middle(bounds):
    return [(bounds[i]+bounds[i+3])/2 for i in range(3)]


def overall(bounds):
    return [min(b[i] for b in bounds) for i in range(3)] + [max(b[i+3] for b in bounds) for i in range(3)]


def shifted(b,d):
    return [v+d[i%3] for i,v in enumerate(b)]


def oracle(concept, mesh):
    refs = expected(concept)
    mesh_by_id = {}
    for ref, p in zip(refs, wire(mesh, refs)):
        check_mesh(p, ref)
        require(p["part_id"] not in mesh_by_id, "duplicate stock mesh ID")
        mesh_by_id[p["part_id"]] = p
    center = middle(overall([r["bounds_mm"] for r in refs]))
    displacements = {r["part_id"]: [v-c for v,c in zip(middle(r["bounds_mm"]),center)] for r in refs}
    for i,a in enumerate(refs):
        for b in refs[:i]:
            a0,b0 = a["bounds_mm"],b["bounds_mm"]
            a1,b1 = shifted(a0,displacements[a["part_id"]]),shifted(b0,displacements[b["part_id"]])
            separating = ((a0,b0),(b0,a0))
            axes = [(k, u is a0) for u,v in separating for k in range(3) if u[k+3]<=v[k]]
            require(bool(axes), "approved original overlap")
            for k,a_before in axes:
                lo0,hi0,lo1,hi1 = (a0,b0,a1,b1) if a_before else (b0,a0,b1,a1)
                gap0,gap1 = hi0[k]-lo0[k+3],hi1[k]-lo1[k+3]
                require(gap1 > gap0 >= 0, "explosion fails monotonic separation")
    return refs, mesh_by_id, {state: {r["part_id"]: (displacements[r["part_id"]] if state=="exploded" else [0,0,0])
                                     for r in refs} for state in STATES}


def reopen(p):
    require(bpy.ops.wm.open_mainfile(filepath=str(p),load_ui=False,use_scripts=False)=={"FINISHED"},
            "cannot reopen generated native scene")
    scene = bpy.context.scene
    require(len(bpy.data.scenes)==1 and len(scene.view_layers)==1, "unexpected scene or render layer")
    return scene


def is_visible(obj, scene):
    layer=scene.view_layers[0]
    return (not obj.hide_render and not obj.hide_viewport and not obj.hide_get(view_layer=layer)
            and obj.visible_get(view_layer=layer))


def static_scene(scene, state, trace, refs):
    require(set(o.name for o in scene.objects)==STUDIO|{part_name(r) for r in refs}
            and len(bpy.data.objects)==len(scene.objects), "unexpected native objects")
    require(scene.unit_settings.system=="METRIC" and scene.unit_settings.scale_length==1
            and scene.get("stock_lineage")==json.dumps(trace,sort_keys=True,separators=(",",":"))
            and scene.get("stock_state")==state, "unit, lineage or assembled/exploded state mismatch")
    require(not bpy.data.libraries and not bpy.data.texts
            and all(img.name=="Render Result" and img.source=="VIEWER" and not img.filepath
                    for img in bpy.data.images)
            and not bpy.data.textures and not bpy.data.sounds and not bpy.data.movieclips
            and not bpy.data.node_groups and not bpy.data.cache_files and not scene.use_nodes,
            "external asset, data/script or compositor found")
    require(scene.world is not None and not scene.world.use_nodes
            and close(scene.world.color,(.27,.27,.27)), "studio world mismatch")
    layers=scene.view_layers
    require(layers[0].use and not layers[0].layer_collection.exclude, "main render layer unavailable")
    r=scene.render
    require(r.engine==RENDERER["engine"] and scene.cycles.device==RENDERER["device"]
            and scene.cycles.samples==RENDERER["samples"] and scene.cycles.seed==RENDERER["seed"]
            and not scene.cycles.use_animated_seed and not scene.cycles.use_denoising
            and not scene.cycles.use_adaptive_sampling
            and r.threads_mode=="FIXED" and r.threads==RENDERER["threads"]
            and (r.resolution_x,r.resolution_y,r.resolution_percentage)==(*RGB_SIZE,100)
            and (r.pixel_aspect_x,r.pixel_aspect_y)==(1,1)
            and r.image_settings.file_format=="PNG" and r.image_settings.color_mode=="RGB"
            and r.image_settings.color_depth=="8" and not r.use_border and not r.film_transparent
            and not r.use_motion_blur and r.use_file_extension
            and r.filepath==f"//{state}.png" and scene.display_settings.display_device=="sRGB"
            and scene.view_settings.view_transform=="AgX" and scene.view_settings.look=="None"
            and scene.view_settings.exposure==0 and scene.view_settings.gamma==1,
            "renderer, image or output path mismatch")


def part_name(ref):
    return "part__"+ref["part_id"]


def base_geometry(scene, refs, trusted, displacement, use_location=None):
    measured={}
    worst=0.
    points=[]
    for ref in refs:
        partid=ref["part_id"]
        b=ref["bounds_mm"]
        p=trusted[partid]
        d=displacement[partid]
        actual_d=d if use_location is None else use_location.get(partid,d)
        obj=scene.objects[part_name(ref)]
        ord_dims=[ref[f"stock_{x}_mm"] for x in ("length","width","thickness")]
        named_stock="stock__"+ref["material_id"]
        require(obj.type=="MESH" and is_visible(obj,scene) and obj.visible_camera and not obj.hide_select
                and not obj.modifiers and not obj.constraints and obj.parent is None
                and obj.animation_data is None and obj.data.shape_keys is None and obj.data.users==1,
                "hidden, animated, instanced or distorted critical part")
        require(obj.get("part_id")==partid and obj.get("material_id")==ref["material_id"]
                and obj.get("grain_axis")==ref["grain_axis"]
                and obj.get("axis_permutation")==",".join(ref["axis_permutation"])
                and list(obj.get("stock_dimensions_mm",[]))==ord_dims
                and list(obj.get("original_position_mm",[]))==ref["position_mm"]
                and close(list(obj.get("displacement_mm",[])),d,MM_TOL),
                "native stock metadata mismatch")
        m=obj.matrix_world
        require(all(close(list(m[row][:3]),[int(i==row) for i in range(3)]) for row in range(3)),
                "stock transform contains non-translation")
        expected_object_position=[x+y for x,y in zip(middle(b),actual_d)]
        require(close([x*1000 for x in obj.location],expected_object_position,MM_TOL),
                "native stock center position mismatch")
        mats=obj.material_slots
        require(len(mats)==1 and mats[0].link=="DATA" and mats[0].material is not None
                and mats[0].material.name==named_stock
                and not mats[0].material.use_nodes
                and close(mats[0].material.diffuse_color, stock_color(ref["material_id"])),
                "native stock palette/material slot mismatch")
        require(len(obj.data.vertices)==8 and len(obj.data.polygons)==12
                and all(not poly.use_smooth and poly.material_index==0 for poly in obj.data.polygons)
                and [list(poly.vertices) for poly in obj.data.polygons]==p["triangles"],
                "native stock triangle topology or face material mismatch")
        vertices=[m@v.co for v in obj.data.vertices]
        points.extend(vertices)
        mm=[[float(x)*1000 for x in v] for v in vertices]
        for got, want in zip(mm,p["vertices"]):
            known=[a+v for a,v in zip(want,actual_d)]
            error=max(abs(x-y) for x,y in zip(got,known))
            require(error<=MM_TOL,"m-to-mm native stock vertex mismatch")
            worst=max(worst,error)
        dims=forward(box_of(mm))
        target=prod(ord_dims)
        # Propagate per-axis coordinate uncertainty into volume conservatively;
        # oriented source triangle volume was independently checked before use.
        margin=2*MM_TOL
        product=prod(dims)
        require(prod(max(0,x-margin) for x in dims)<=target<=prod(x+margin for x in dims),
                "native stock bbox volume mismatch")
        measured[partid]={"bounds_mm":[round(x,7) for x in box_of(mm)],
                          "volume_mm3":round(product,7)}
    return measured, points, worst

PALETTE=((.64,.35,.14),(.32,.56,.64),(.65,.49,.25),(.56,.29,.26),(.35,.55,.38),(.48,.42,.62))
SCENE_RENDER={"width":480,"height":360,**RENDERER,"format":"PNG","color_mode":"RGB"}


def stock_color(m):
    return (*PALETTE[sha256(m.encode("ascii")).digest()[0]%6],1.)


def settings_contract(records, trace):
    require(type(records) is dict and set(records)=={"schema_version","unit","source_unit",
            "coordinate_frame","trace","render","states"} and type(records["schema_version"]) is int
            and records["schema_version"]==1 and records["unit"]=="m" and records["source_unit"]=="mm"
            and records["coordinate_frame"]=="right-handed z-up" and records["trace"]==trace
            and records["render"]==SCENE_RENDER and type(records["states"]) is dict
            and set(records["states"])==set(STATES),"scene.json contract mismatch")


def recorded_parts(state_meta, refs, displacement):
    rows=[]
    for r in refs:
        d=displacement[r["part_id"]]
        rows.append({"part_id":r["part_id"],"material_id":r["material_id"],"grain_axis":r["grain_axis"],
                     "axis_permutation":r["axis_permutation"],"stock_dimensions_mm":[r[f"stock_{x}_mm"]
                        for x in ("length","width","thickness")],"original_position_mm":r["position_mm"],
                     "position_mm":[v+x for v,x in zip(r["position_mm"],d)],"displacement_mm":d,
                     "inverse_displacement_mm":[-x for x in d]})
    require(type(state_meta) is dict and set(state_meta)=={"camera","lights","parts"}
            and state_meta["parts"]==rows,"scene.json placement metadata mismatch")


def studio(scene,state_meta,points,expected_bounds):
    camera=scene.camera
    require(camera is not None and camera.name=="StudioCamera" and is_visible(camera,scene)
            and camera.type=="CAMERA" and camera.data.type=="ORTHO" and camera.parent is None
            and not camera.constraints and camera.animation_data is None,
            "studio camera invalid")
    c=state_meta["camera"]
    quat=camera.matrix_world.to_quaternion()
    require(type(c) is dict and set(c)=={"location_m","rotation_quaternion","ortho_scale_m"}
            and close(camera.location,c["location_m"],5e-6)
            and (close(quat,c["rotation_quaternion"],5e-6)
                 or close(quat,[-x for x in c["rotation_quaternion"]],5e-6))
            and close([camera.data.ortho_scale],[c["ortho_scale_m"]],5e-6),
            "scene.json camera mismatch")
    right=quat@Vector((1,0,0))
    up=quat@Vector((0,1,0))
    back=quat@Vector((0,0,1))
    reference_back=Vector((1.58,-2.25,1.44)).normalized()
    reference_right=Vector((0,0,1)).cross(reference_back).normalized()
    require(close(back,reference_back,5e-6) and close(right,reference_right,5e-6),
            "camera view changed")
    projected=[world_to_camera_view(scene,camera,p) for p in points]
    require(projected and all(.06-1e-7<=q.x<=.94+1e-7 and .06-1e-7<=q.y<=.94+1e-7
                and camera.data.clip_start<q.z<camera.data.clip_end for q in projected),
            "stock vertices outside 6 percent safe frame")
    b=box_of(projected)
    target=Vector((0,0,0))
    ranges=[]
    for axis in (right,up,back):
        proj=[axis.dot(p) for p in points]
        lo,hi=min(proj),max(proj)
        target+=axis*((lo+hi)/2)
        ranges.append(hi-lo)
    s=max(forward(expected_bounds))*.001
    span=max(ranges[0],ranges[1]*480/360)/.88
    want_camera=target+back*max(span,ranges[2])*3
    require(close(camera.location,want_camera,2e-5),"geometry-derived camera position mismatch")
    # Blender world/object positions and camera projection use float32. Reserve
    # four ULPs at the largest world coordinate for camera/vertex rounding,
    # plus a two-ppm scale term for composed projection arithmetic.
    # An absolute 6% minimum still applies to actual projected Blender vertices.
    magnitude=max(abs(t) for p in [*points,camera.location] for t in p)
    guard=4*ldexp(1.,frexp(magnitude)[1]-24)+2e-6*span
    design_scale=span+2*guard*(480/360)/.88
    require(close([camera.data.ortho_scale],[design_scale],max(guard*2,span*2e-6)),
            "precision-guarded ortho scale mismatch")
    half_pixel=(.5/480,.5/360)
    center=middle(b)
    area=(camera.data.ortho_scale,camera.data.ortho_scale*360/480)
    for k in (0,1):
        screen_guard=max(1e-5,min(half_pixel[k],guard/area[k]))
        require(abs(center[k]-.5)<=screen_guard
                and abs((b[k+3]-b[k])-ranges[k]/area[k])<=2*screen_guard,
                "stock camera not centered or framing too loose")

    lights=state_meta["lights"]
    require(type(lights) is list and [row["name"] for row in lights]==["StudioFill","StudioKey"],
            "scene.json light inventory")
    lighting={"StudioKey":((1.2,-1.1,2.2),420),"StudioFill":((-1.4,-.4,1.4),175)}
    for rec in lights:
        name=rec["name"]
        require(set(rec)=={"name","location_m","energy_w","size_m"},"scene.json light shape")
        lamp=scene.objects[name]
        off,factor=lighting[name]
        desired=target+Vector(off)*s
        # Energy is stored as float32 (allow its bounded representation error).
        watts=factor*s*s
        energy_tol=max(1e-8,abs(watts)*2e-7)
        require(lamp.type=="LIGHT" and is_visible(lamp,scene) and lamp.data.type=="AREA"
                and lamp.data.shape=="DISK" and lamp.parent is None and not lamp.constraints
                and close(lamp.location,desired,2e-5) and close(lamp.location,rec["location_m"],5e-6)
                and close([lamp.data.energy],[watts],energy_tol)
                and close([lamp.data.energy],[rec["energy_w"]],energy_tol)
                and close([lamp.data.size],[1.45*s],5e-6)
                and close([lamp.data.size],[rec["size_m"]],5e-6)
                and close(lamp.matrix_world.to_quaternion()@Vector((0,0,-1)),
                          (-Vector(off)).normalized(),5e-6),"studio light geometry or settings mismatch")
    floor=scene.objects["StudioFloor"]
    floor_pos=[v*.001 for v in middle(expected_bounds)]
    floor_pos[2]=expected_bounds[2]*.001-max(.0001,.001*s)
    require(floor.type=="MESH" and is_visible(floor,scene) and floor.parent is None
            and not floor.modifiers and not floor.constraints
            and len(floor.data.vertices)==4 and len(floor.data.polygons)==1,
            "unexpected studio floor geometry")
    floor_points=[floor.matrix_world@v.co for v in floor.data.vertices]
    floor_bounds=box_of(floor_points)
    desired=[floor_pos[0]-3*s,floor_pos[1]-3*s,floor_pos[2],
             floor_pos[0]+3*s,floor_pos[1]+3*s,floor_pos[2]]
    mats=floor.material_slots
    require(close(floor_bounds,desired,2e-5) and len(mats)==1 and mats[0].material
            and mats[0].material.name=="studio__backdrop" and not mats[0].material.use_nodes
            and close(mats[0].material.diffuse_color,(.32,.38,.43,1.)),
            "studio floor bounds or material mismatch")
    return [round(b[k],8) for k in (0,1,3,4)],guard


def pixels(path):
    # The independent decoder must actually read the deliverable, not Render Result.
    with path.open("rb") as f:
        header=f.read(33)
    require(len(header)==33 and header[:8]==b"\x89PNG\r\n\x1a\n" and header[12:16]==b"IHDR"
            and int.from_bytes(header[16:20],"big")==RGB_SIZE[0]
            and int.from_bytes(header[20:24],"big")==RGB_SIZE[1]
            and header[24:26]==bytes((8,2)),"output not expected RGB8 PNG")
    img=bpy.data.images.load(str(path),check_existing=False)
    try:
        require(tuple(img.size)==RGB_SIZE and img.channels==4,"wrong PNG decode dimensions")
        a=array('f',[0])*(4*RGB_SIZE[0]*RGB_SIZE[1])
        img.pixels.foreach_get(a)
        return a
    finally:
        bpy.data.images.remove(img)


def contrast(a):
    values=[]
    # Dense grid avoids missing thin near-edge objects; this is global contrast,
    # not a claim that each board is individually readable.
    for y in range(3,360,6):
        for x in range(3,480,6):
            k=4*(y*480+x)
            r,g,b=a[k:k+3]
            values.append(.2126*r+.7152*g+.0722*b)
    lo,hi=min(values),max(values)
    bins=len(set(round(v,2) for v in values))
    require(all(map(isfinite,values)) and hi-lo>=.035 and bins>=5,"blank or effectively flat stock render")
    return [round(lo,6),round(hi,6),bins]


def compare_render(scene, rendered_path, rerender_path):
    candidate=pixels(rendered_path)
    stats=contrast(candidate)
    original_target=scene.render.filepath
    scene.render.filepath=str(rerender_path)
    try:
        require(bpy.ops.render.render(write_still=True)=={"FINISHED"},"independent CPU render did not finish")
        comparator=pixels(rerender_path)
    finally:
        scene.render.filepath=original_target
    peak=0.
    total=0.
    diff1=0
    n=0
    for i,(a,b) in enumerate(zip(candidate,comparator)):
        if i%4==3:
            continue
        delta=abs(a-b)
        require(isfinite(delta),"non-finite pixel")
        peak=max(peak,delta)
        total+=delta
        diff1+=delta>1/255+1e-7
        n+=1
    require(peak<=4/255+1e-7 and total/n<=.0002 and diff1/n<=.001,
            "PNG does not agree with independent reopened-scene render")
    return {"sampled_luma_range_and_bins":stats,"rgb_max_abs":round(peak,9),
            "rgb_mean_abs":round(total/n,9),"rgb_diff_over_one_code":diff1}


def edit_reopen(model_path, scratch, state, trace, refs, trusted, original_d, original_bounds):
    scene=reopen(model_path)
    state_camera=list(scene.camera.location)
    camera_delta=.05
    scene.camera.location.x+=camera_delta
    edit_id=None
    location={}
    if state=="exploded":
        edit_id=max(original_d,key=lambda k:(sum(v*v for v in original_d[k]),k))
        require(any(v!=0 for v in original_d[edit_id]),"no exploded part available to invert")
        scene.objects["part__"+edit_id].location-=Vector([v*.001 for v in original_d[edit_id]])
        location[edit_id]=[0,0,0]
    scene.view_layers[0].update()
    edited=scratch/f"{state}-controlled-edit.blend"
    require(bpy.ops.wm.save_as_mainfile(filepath=str(edited),relative_remap=False)=={"FINISHED"},"cannot save scratch edit")
    later=reopen(edited)
    static_scene(later,state,trace,refs)
    state_camera[0]+=camera_delta
    require(close(later.camera.location,state_camera,5e-6),"controlled camera edit did not reopen")
    observed,_,error=base_geometry(later,refs,trusted,original_d,use_location=location)
    require(all(close(item["bounds_mm"],original_bounds[k]["bounds_mm"],MM_TOL)
                for k,item in observed.items() if k!=edit_id),"controlled edit changed unrelated stock")
    return {"camera_shift_m":[camera_delta,0,0],"inverted_part_id":edit_id,
            "inverted_bounds_mm":observed[edit_id]["bounds_mm"] if edit_id else None,
            "worst_error_mm":error}


def verify(out,concept,mesh,trace,scratch):
    refs,trusted,places=oracle(concept,mesh)
    records=json.loads((out/"scene.json").read_bytes())
    settings_contract(records,trace)
    states={}
    worst=0.
    with TemporaryDirectory(prefix="stock-verify-",dir=scratch) as folder:
        tmp=Path(folder)
        for state in STATES:
            model=out/f"{state}.blend"
            state_meta=records["states"][state]
            disp=places[state]
            recorded_parts(state_meta,refs,disp)
            scene=reopen(model)
            static_scene(scene,state,trace,refs)
            measured,points,error=base_geometry(scene,refs,trusted,disp)
            expected_bounds=overall([shifted(r["bounds_mm"],disp[r["part_id"]]) for r in refs])
            screen,guard=studio(scene,state_meta,points,expected_bounds)
            image=compare_render(scene,out/f"{state}.png",tmp/f"{state}-independent.png")
            edit=edit_reopen(model,tmp,state,trace,refs,trusted,disp,measured)
            worst=max(worst,error,edit["worst_error_mm"])
            states[state]={"parts":measured,"screen_bounds":screen,"frame_guard_m":guard,"image":image,"scratch_edit":edit}
    return {"version":bpy.app.version_string,"checks":["stock-two-native-scenes-reopened",
            "stock-identities-materials-and-lineage","stock-translation-units-topology-volume",
            "stock-exploded-strict-separation","stock-camera-center-and-six-percent-frame",
            "stock-studio-and-fixed-renderer","stock-two-rgb-pngs-independent-rerender",
            "stock-scratch-camera-edit-and-explosion-inverse"],
            "worst_error_mm":worst,"states":states}


if __name__=="__main__":
    gen,concept_file,mesh_file,trace_file,verify_dir=[Path(x) for x in sys.argv[sys.argv.index("--")+1:]]
    result=verify(gen,json.loads(concept_file.read_bytes()),json.loads(mesh_file.read_bytes()),
                  json.loads(trace_file.read_bytes()),verify_dir)
    with (verify_dir/"validation.json").open("x",encoding="utf8") as f:
        json.dump(result,f,sort_keys=True,allow_nan=False)
