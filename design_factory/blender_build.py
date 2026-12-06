"""Trusted background Blender adapter. Coordinates are metres in Blender."""
import json
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from framing import frame

def material(name,color):
    m=bpy.data.materials.new(name)
    m.diffuse_color=(*color,1)
    return m

def aim(o,target):
    o.rotation_euler=(Vector(target)-o.location).to_track_quat("-Z","Y").to_euler()

def build(out,mesh,trace):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene=bpy.context.scene
    scene.unit_settings.system="METRIC"
    scene.unit_settings.scale_length=1
    palette=[(.58,.31,.13),(.36,.17,.07)]
    materials={}
    for idx,p in enumerate(mesh["parts"]):
        name=p["id"]
        points=[[x*.001 for x in v] for v in p["vertices"]]
        origin=[sum(v[i] for v in points)/8 for i in range(3)]
        coords=[[q-center for q,center in zip(v,origin)] for v in points]
        shape=bpy.data.meshes.new(name+"Mesh")
        shape.from_pydata(coords,[],p["triangles"])
        shape.update()
        obj=bpy.data.objects.new(name,shape)
        scene.collection.objects.link(obj)
        obj.location=origin
        obj["part_id"]=name
        obj["stock_material"]=p["material"]
        if p["material"] not in materials:
            materials[p["material"]]=material(p["material"],palette[bool(idx)])
        obj.data.materials.append(materials[p["material"]])
    top=next(p for p in mesh["parts"] if p["id"]=="Top")
    w,d,h=(max(v[k] for v in top["vertices"])*.001 for k in range(3))
    s=max(w,d,h)
    view=frame([[x*.001 for x in v] for p in mesh["parts"] for v in p["vertices"]])
    center=view["target"]
    bpy.ops.mesh.primitive_plane_add(size=6*s,location=(w/2,d/2,-.001))
    floor=bpy.context.object
    floor.name="StudioFloor"
    floor.data.materials.append(material("Studio backdrop",(.32,.38,.43)))
    data=bpy.data.cameras.new("Camera")
    camera=bpy.data.objects.new("Camera",data)
    scene.collection.objects.link(camera)
    camera.location=view["camera"]
    aim(camera,center)
    data.type="ORTHO"
    data.ortho_scale=view["scale"]
    data.clip_start=.001
    data.clip_end=max(100.,10*view["scale"])
    scene.camera=camera
    lights={}
    for name,offset,factor in (("Key",(1.2,-1.1,2.2),420),("Fill",(-1.4,-.4,1.4),175)):
        lamp=bpy.data.lights.new(name,"AREA")
        light=bpy.data.objects.new(name,lamp)
        scene.collection.objects.link(light)
        light.location=tuple(a+b*s for a,b in zip(center,offset))
        lamp.energy=factor*s*s
        lamp.shape="DISK"; lamp.size=1.45*s
        aim(light,center)
        lights[name]={"position_m":list(light.location),"rotation_rad":list(light.rotation_euler),
                      "energy_w":lamp.energy,"size_m":lamp.size}
    scene.world=bpy.data.worlds.new("Studio ambient")
    scene.world.color=(.27,.27,.27)
    scene.render.engine="CYCLES"
    scene.cycles.device="CPU"
    scene.cycles.samples=12
    scene.cycles.use_denoising=False
    scene.cycles.seed=7
    scene.render.resolution_x,scene.render.resolution_y=480,360
    scene.render.resolution_percentage=100
    scene.render.pixel_aspect_x=scene.render.pixel_aspect_y=1
    scene.render.image_settings.file_format="PNG"
    scene.render.image_settings.color_mode="RGB"
    scene.render.threads_mode="FIXED"
    scene.render.threads=2
    scene.render.filepath="//render.png"
    for k,v in trace.items():
        scene[k]=v
    scene["input_axis_transform"]="identity z-up"
    scene["input_mm_to_m"]=.001
    bpy.ops.wm.save_as_mainfile(filepath=str(out/"scene.blend"))
    bpy.ops.render.render(write_still=True)
    settings={"schema_version":1,"unit":"m","input_mm_to_m":.001,"axes":"right-handed z-up",
              "tool":bpy.app.version_string,"trace":trace,"resolution":[480,360],
              "camera":{"position_m":list(camera.location),"rotation_rad":list(camera.rotation_euler),
                        "ortho_scale_m":camera.data.ortho_scale},"lights":lights,
              "renderer":{"engine":"CYCLES","device":"CPU","samples":12,"threads":2}}
    with (out/"scene.json").open("x",encoding="utf8") as f:
        json.dump(settings,f,sort_keys=True,indent=2,allow_nan=False)
        f.write("\n")

if __name__=="__main__":
    out,mesh,trace=[Path(x) for x in sys.argv[sys.argv.index("--")+1:]]
    build(out,json.loads(mesh.read_bytes()),json.loads(trace.read_bytes()))
