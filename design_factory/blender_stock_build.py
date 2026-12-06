"""Trusted Blender producer for the bound, validated stock box exchange."""
import hashlib
import json
import math
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from framing import frame

MM_TO_M = 0.001
PALETTE = ((.64,.35,.14),(.32,.56,.64),(.65,.49,.25),
           (.56,.29,.26),(.35,.55,.38),(.48,.42,.62))
RENDER = {"width":480,"height":360,"engine":"CYCLES","device":"CPU",
          "samples":12,"seed":7,"threads":2,"format":"PNG","color_mode":"RGB"}
LIGHTS = (("StudioFill",(-1.4,-.4,1.4),175),("StudioKey",(1.2,-1.1,2.2),420))
OUTPUTS = ("assembled.blend","assembled.png","exploded.blend","exploded.png","scene.json")


def material(name, color):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    return mat


def aim_direction(obj, direction):
    # Derive direction from the origin-independent basis rather than
    # subtract Blender float32 world coordinates near a remote assembly.
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = Vector(direction).to_track_quat("-Z", "Y")


def configure(scene):
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1
    scene.render.engine = RENDER["engine"]
    scene.cycles.device = RENDER["device"]
    scene.cycles.samples = RENDER["samples"]
    scene.cycles.seed = RENDER["seed"]
    scene.cycles.use_animated_seed = False
    scene.cycles.use_denoising = False
    scene.cycles.use_adaptive_sampling = False
    scene.render.resolution_x, scene.render.resolution_y = RENDER["width"], RENDER["height"]
    scene.render.resolution_percentage = 100
    scene.render.pixel_aspect_x = scene.render.pixel_aspect_y = 1
    scene.render.image_settings.file_format = RENDER["format"]
    scene.render.image_settings.color_mode = RENDER["color_mode"]
    scene.render.image_settings.color_depth = "8"
    scene.render.image_settings.compression = 15
    scene.render.threads_mode = "FIXED"
    scene.render.threads = RENDER["threads"]
    scene.render.film_transparent = False
    scene.render.use_file_extension = True
    scene.display_settings.display_device = "sRGB"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = 0
    scene.view_settings.gamma = 1
    scene.world = bpy.data.worlds.new("Studio ambient")
    scene.world.color = (.27,.27,.27)


def stock_objects(scene, parts):
    materials = {}
    objects = []
    for row in parts:
        part_id, mat_id = row["part_id"], row["material_id"]
        bounds = row["bounds_mm"]
        center = tuple((bounds[i] + bounds[i+3])/2 for i in range(3))
        local = [tuple((vertex[i]-center[i])*MM_TO_M for i in range(3)) for vertex in row["vertices"]]
        shape = bpy.data.meshes.new("mesh__" + part_id)
        shape.from_pydata(local, [], row["triangles"])
        shape.update()
        obj = bpy.data.objects.new("part__" + part_id, shape)
        scene.collection.objects.link(obj)
        if mat_id not in materials:
            key = hashlib.sha256(mat_id.encode("ascii")).digest()[0]
            materials[mat_id] = material("stock__" + mat_id, PALETTE[key % len(PALETTE)])
        shape.materials.append(materials[mat_id])
        dimensions = [row["stock_length_mm"],row["stock_width_mm"],row["stock_thickness_mm"]]
        obj["part_id"] = part_id
        obj["material_id"] = mat_id
        obj["grain_axis"] = row["grain_axis"]
        obj["axis_permutation"] = ",".join(row["axis_permutation"])
        obj["stock_dimensions_mm"] = dimensions
        obj["original_position_mm"] = row["position_mm"]
        record = {"part_id":part_id,"material_id":mat_id,"grain_axis":row["grain_axis"],
                  "axis_permutation":row["axis_permutation"],"stock_dimensions_mm":dimensions,
                  "original_position_mm":row["position_mm"]}
        objects.append((obj, center, row["vertices"], record))
    return objects


def studio(scene):
    bpy.ops.mesh.primitive_plane_add(size=1)
    floor = bpy.context.object
    floor.name = "StudioFloor"
    floor.data.name = "StudioFloorMesh"
    floor.data.materials.append(material("studio__backdrop",(.32,.38,.43)))
    lens = bpy.data.cameras.new("StudioCamera")
    camera = bpy.data.objects.new("StudioCamera",lens)
    scene.collection.objects.link(camera)
    lens.type = "ORTHO"
    lens.clip_start = .001
    scene.camera = camera
    lamps = {}
    for name, _, _ in LIGHTS:
        lamp = bpy.data.lights.new(name, "AREA")
        lamp.shape = "DISK"
        light = bpy.data.objects.new(name, lamp)
        scene.collection.objects.link(light)
        lamps[name] = light
    return floor, camera, lamps


def bounds(points):
    return ([min(point[i] for point in points) for i in range(3)],
            [max(point[i] for point in points) for i in range(3)])


def place_studio(objects, points):
    floor, camera, lamps = objects
    minimum, maximum = bounds(points)
    span = max(maximum[i]-minimum[i] for i in range(3))
    world_center = [(minimum[i]+maximum[i])/2 for i in range(3)]
    camera_fit = frame(points)
    target = camera_fit["target"]
    floor.location = (world_center[0],world_center[1],minimum[2]-max(.0001,.001*span))
    floor.scale = (6*span,6*span,1)
    camera.location = camera_fit["camera"]
    aim_direction(camera, [-v for v in camera_fit["back"]])
    # Leave four float32 world ULPs and a small relative projection term
    # per side before the renderer's 6% margin. The aspect ratio maps the
    # worst (vertical) error to horizontal orthographic scale.
    magnitude = max(abs(component) for point in [*points, camera_fit["camera"]]
                    for component in point)
    guard = 4 * math.ldexp(1.0, math.frexp(magnitude)[1] - 24) + 2e-6 * camera_fit["scale"]
    camera.data.ortho_scale = camera_fit["scale"] + 2 * guard * (480 / 360) / .88
    camera.data.clip_end = max(100., 10*camera_fit["scale"])
    camera_out = {"location_m":list(camera.location),
                  "rotation_quaternion":list(camera.rotation_quaternion),
                  "ortho_scale_m":camera.data.ortho_scale}
    lights = []
    for name, offset, watts in LIGHTS:
        light = lamps[name]
        light.location = [target[i] + offset[i]*span for i in range(3)]
        light.data.energy = watts*span*span
        light.data.size = 1.45*span
        aim_direction(light, [-v for v in offset])
        lights.append({"name":name,"location_m":list(light.location),
                       "energy_w":light.data.energy,"size_m":light.data.size})
    return camera_out, lights


def build(out, mesh, trace):
    if any((out/name).exists() or (out/name).is_symlink() for name in OUTPUTS):
        raise ValueError("stock visualization requires an empty output workspace")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure(scene)
    scene["stock_lineage"] = json.dumps(trace,sort_keys=True,separators=(",",":"),allow_nan=False)
    parts = sorted(mesh["parts"],key=lambda row: row["part_id"])
    stock = stock_objects(scene, parts)
    helpers = studio(scene)
    minimum, maximum = bounds([v for _,_,verts,_ in stock for v in verts])
    assembly_center = [(minimum[i]+maximum[i])/2 for i in range(3)]
    states = {}
    for state in ("assembled","exploded"):
        points = []
        records = []
        for obj, center, verts, record in stock:
            delta = [0.0]*3 if state=="assembled" else [center[i]-assembly_center[i] for i in range(3)]
            obj["displacement_mm"] = delta
            obj.location = [(center[i]+delta[i])*MM_TO_M for i in range(3)]
            points.extend(tuple((v[i]+delta[i])*MM_TO_M for i in range(3)) for v in verts)
            position = [record["original_position_mm"][i]+delta[i] for i in range(3)]
            records.append(dict(record,position_mm=position,displacement_mm=delta,
                                inverse_displacement_mm=[-d if d else 0.0 for d in delta]))
        camera, lights = place_studio(helpers,points)
        scene["stock_state"] = state
        scene.render.filepath = "//" + state + ".png"
        bpy.ops.wm.save_as_mainfile(filepath=str(out/(state+".blend")),relative_remap=False)
        bpy.ops.render.render(write_still=True)
        states[state] = {"camera":camera,"lights":lights,"parts":records}
    metadata = {"schema_version":1,"unit":"m","source_unit":"mm","coordinate_frame":"right-handed z-up",
                "trace":trace,"render":RENDER,"states":states}
    with (out/"scene.json").open("x",encoding="utf-8") as f:
        json.dump(metadata,f,sort_keys=True,indent=2,allow_nan=False)
        f.write("\n")


if __name__ == "__main__":
    out, mesh, trace = [Path(x) for x in sys.argv[sys.argv.index("--")+1:]]
    build(out,json.loads(mesh.read_bytes()),json.loads(trace.read_bytes()))
