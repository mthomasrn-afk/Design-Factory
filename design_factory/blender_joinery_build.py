"""Trusted Blender producer for the validated woodworking joinery exchange."""
import hashlib
import json
from pathlib import Path
import sys

import bpy

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from blender_stock_build import PALETTE, RENDER, configure, material, place_studio, studio

OPERATION = "blender.render-joinery-assembly"
STATES = ("assembled", "exploded")
OUTPUTS = ("assembled.blend", "assembled.png", "exploded.blend", "exploded.png", "scene.json")
UM_TO_M = 1e-6


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def joinery_objects(scene, catalog, meshes):
    """Copy oriented triangles exactly, using raw-stock pivots in local coordinates."""
    materials = {}
    objects = {}
    for row, geometry in zip(catalog, meshes, strict=True):
        part_id = row["part_id"]
        if part_id != geometry["part_id"] or part_id in objects:
            raise ValueError("joinery transport part identities differ")
        vertices = geometry["vertices_um"]
        pivot = row["pivot_um"]
        mesh = bpy.data.meshes.new("mesh__" + part_id)
        mesh.from_pydata([tuple((v[i] - pivot[i]) * UM_TO_M for i in range(3))
                          for v in vertices], [], geometry["triangles"])
        mesh.update()
        obj = bpy.data.objects.new("part__" + part_id, mesh)
        scene.collection.objects.link(obj)
        material_id = row["material_id"]
        if material_id not in materials:
            index = hashlib.sha256(material_id.encode("ascii")).digest()[0] % len(PALETTE)
            materials[material_id] = material("stock__" + material_id, PALETTE[index])
        mesh.materials.append(materials[material_id])
        objects[part_id] = obj, row, vertices
    return objects


def build(out, transport):
    if any((out / name).exists() or (out / name).is_symlink() for name in OUTPUTS):
        raise ValueError("joinery visualization requires an empty output workspace")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    configure(scene)
    scene["joinery_lineage"] = canonical(transport["trace"])
    scene["joinery_layout"] = canonical(transport["layout"])
    catalog = transport["parts"]
    objects = joinery_objects(scene, catalog, transport["mesh"]["parts"])
    helpers = studio(scene)
    states = {}
    for state in STATES:
        rows = transport["states"][state]
        if [row["part_id"] for row in rows] != list(objects):
            raise ValueError("joinery transform part identities differ")
        points = []
        for record in rows:
            obj, part, vertices = objects[record["part_id"]]
            delta = record["displacement_um"]
            pivot = part["pivot_um"]
            obj.location = [(pivot[i] + delta[i]) * UM_TO_M for i in range(3)]
            obj["joinery_part"] = canonical(dict(part, displacement_um=delta,
                                                inverse_displacement_um=record["inverse_displacement_um"]))
            points.extend(tuple((v[i] + delta[i]) * UM_TO_M for i in range(3))
                          for v in vertices)
        camera, lights = place_studio(helpers, points)
        scene["joinery_state"] = state
        scene.render.filepath = "//" + state + ".png"
        bpy.ops.wm.save_as_mainfile(filepath=str(out / (state + ".blend")), relative_remap=False)
        bpy.ops.render.render(write_still=True)
        states[state] = {"camera": camera, "lights": lights, "parts": rows}

    metadata = {"schema_version": 1, "operation": OPERATION, "unit": "m", "source_unit": "um",
                "coordinate_frame": "right-handed z-up", "trace": transport["trace"], "render": RENDER,
                "layout": transport["layout"], "parts": catalog, "states": states}
    with (out / "scene.json").open("x", encoding="utf-8") as stream:
        stream.write(canonical(metadata) + "\n")


if __name__ == "__main__":
    out, transport = (Path(arg) for arg in sys.argv[sys.argv.index("--") + 1:])
    build(out, json.loads(transport.read_bytes()))
