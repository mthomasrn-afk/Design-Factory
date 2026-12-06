"""Separate bpy reopen, placements and pixels; does not execute producer code."""
import json
import math
from pathlib import Path
import sys
import bpy
from bpy_extras.object_utils import world_to_camera_view

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from oracle import approx,expect,mesh_checks

def get_scene(p):
    bpy.ops.wm.open_mainfile(filepath=str(p),load_ui=False,use_scripts=False)
    return bpy.context.scene

def geometry(scene,spec):
    expected=expect(spec)
    names=set(o.name for o in scene.objects)
    if names!={*expected,"Camera","StudioFloor","Key","Fill"}:
        raise ValueError("unexpected scene objects")
    if scene.unit_settings.system!="METRIC" or scene.unit_settings.scale_length!=1:
        raise ValueError("wrong scene scale")
    actual=[]
    observed={}
    for partid,(_,material) in expected.items():
        obj=scene.objects[partid]
        if obj.type!="MESH" or obj.get("part_id")!=partid or obj.get("stock_material")!=material or (
                len(obj.data.materials)!=1 or obj.data.materials[0].name!=material):
            raise ValueError("material or identity mismatch")
        vertices=[[float(x*1000) for x in (obj.matrix_world@v.co)] for v in obj.data.vertices]
        bb=[min(v[k] for v in vertices) for k in range(3)]+[max(v[k] for v in vertices) for k in range(3)]
        if not approx(bb,expected[partid][0],.005):
            raise ValueError("world transform deviates")
        # Blender mesh stores single precision. Round only after close-to-mm and bbox validated.
        if any(abs(x-round(x))>.005 for v in vertices for x in v):
            raise ValueError("world mesh differs from integral CAD vertices")
        actual.append({"id":partid,"material":material,"vertices":[[round(x) for x in v] for v in vertices],
                       "triangles":[list(poly.vertices) for poly in obj.data.polygons]})
        observed[partid]=[round(x,6) for x in bb]
    mesh_checks({"schema_version":1,"unit":"mm","axes":"right-handed z-up","parts":actual},spec)
    return observed

def verify(out,spec,trace,scratch):
    model=out/"scene.blend"
    scene=get_scene(model)
    recorded=json.loads((out/"scene.json").read_bytes())
    if (recorded["trace"]!=trace or any(scene.get(k)!=v for k,v in trace.items()) or
            scene.get("input_mm_to_m")!=.001 or scene.get("input_axis_transform")!="identity z-up" or
            recorded["axes"]!="right-handed z-up" or recorded["unit"]!="m" or recorded["input_mm_to_m"]!=.001):
        raise ValueError("missing CAD identity or axes")
    if (recorded["resolution"]!=[480,360] or recorded["renderer"]!={"engine":"CYCLES","device":"CPU","samples":12,"threads":2}
            or scene.render.engine!="CYCLES" or scene.cycles.device!="CPU" or scene.cycles.samples!=12
            or (scene.render.resolution_x,scene.render.resolution_y,scene.render.resolution_percentage)!=(480,360,100)
            or (scene.render.pixel_aspect_x,scene.render.pixel_aspect_y)!=(1,1)
            or scene.render.threads_mode!="FIXED" or scene.render.threads!=2):
        raise ValueError("renderer controls mismatch")
    xyz=geometry(scene,spec)
    camera=scene.camera
    if not camera or camera.name!="Camera" or camera.data.type!="ORTHO" or not approx(
        camera.location,recorded["camera"]["position_m"],1e-6) or not approx(camera.rotation_euler,
        recorded["camera"]["rotation_rad"],1e-6) or not math.isclose(camera.data.ortho_scale,
        recorded["camera"]["ortho_scale_m"],abs_tol=1e-6):
        raise ValueError("camera settings mismatch")
    coordinates=[world_to_camera_view(scene,camera,obj.matrix_world @ vertex.co)
                 for name in xyz for obj in [scene.objects[name]] for vertex in obj.data.vertices]
    if not coordinates or any(not (.055 <= co.x <= .945 and .055 <= co.y <= .945 and camera.data.clip_start < co.z < camera.data.clip_end)
                              for co in coordinates):
        raise ValueError("a critical part projects outside the safe frame")
    bounds=[min(co.x for co in coordinates),min(co.y for co in coordinates),
            max(co.x for co in coordinates),max(co.y for co in coordinates)]
    if not approx([(bounds[0]+bounds[2])/2,(bounds[1]+bounds[3])/2],[.5,.5],.002):
        raise ValueError("camera not centered on critical geometry")
    if not any(abs(bounds[i+2]-bounds[i]-.88)<.002 for i in range(2)):
        raise ValueError("camera framing too loose")
    for name in ("Key","Fill"):
        light=scene.objects[name]
        meta=recorded["lights"][name]
        if light.type!="LIGHT" or light.data.type!="AREA" or not approx(light.location,meta["position_m"],1e-6) or not approx(
                light.rotation_euler,meta["rotation_rad"],1e-6) or not math.isclose(light.data.energy,meta["energy_w"],abs_tol=1e-5) or not math.isclose(
                light.data.size,meta["size_m"],abs_tol=1e-6):
            raise ValueError("light settings mismatch")
    img=bpy.data.images.load(str(out/"render.png"),check_existing=False)
    if tuple(img.size)!=(480,360):
        raise ValueError("wrong image resolution")
    brightness=[]
    for y in range(11,360,18):
        for x in range(11,480,18):
            k=4*(y*480+x)
            channels=img.pixels[k:k+3]
            brightness.append(sum(channels)/3)
    if not all(map(math.isfinite,brightness)) or max(brightness)-min(brightness)<.12 or len({round(x,2) for x in brightness})<10:
        raise ValueError("render is blank or effectively flat")
    bpy.data.images.remove(img)
    start=camera.location.x
    camera.location.x+=.05
    edited=scratch/"camera-edit.blend"
    bpy.ops.wm.save_as_mainfile(filepath=str(edited))
    after=get_scene(edited)
    if not math.isclose(after.camera.location.x,start+.05,abs_tol=1e-6) or geometry(after,spec)!=xyz:
        raise ValueError("camera edit failed or changed geometry")
    return {"version":bpy.app.version_string,"checks":["blend-reopened","metric-part-placement","exact-materials",
            "metric-conversion","scene-matches-camera-lights","all-part-vertices-in-frame","png-raised-contrast","camera-edit-reopened"],
            "world_bounds_mm":xyz,"screen_bounds":bounds,"sampled_luma_range":[round(min(brightness),6),round(max(brightness),6)],
            "trace":trace}

if __name__=="__main__":
    out,spec,trace,scratch=[Path(x) for x in sys.argv[sys.argv.index("--")+1:]]
    r=verify(out,json.loads(spec.read_bytes()),json.loads(trace.read_bytes()),scratch)
    with (scratch/"validation.json").open("x",encoding="utf8") as f:
        json.dump(r,f,sort_keys=True,allow_nan=False)
