"""Editable V8 woodworking scene producer using the qualified Blender studio."""
import json
from pathlib import Path
import sys

import bpy
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from design_factory.blender_joinery_build import (
    OUTPUTS, RENDER, UM_TO_M, canonical, configure, joinery_objects, place_studio, studio,
)
from design_factory.angled_scene_plan import OP, POLICY, STATES


def build(out, transport, *, operation=OP, policy=POLICY):
    if any((out / name).exists() or (out / name).is_symlink() for name in OUTPUTS):
        raise ValueError("angled visualization requires an empty output workspace")
    if bpy.ops.wm.read_factory_settings(use_empty=True) != {"FINISHED"}:
        raise ValueError("cannot initialize Blender studio")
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
        if [r["part_id"] for r in rows] != list(objects):
            raise ValueError("angled transform part identities differ")
        points = []
        for row in rows:
            obj, component, vertices = objects[row["part_id"]]
            delta = row["displacement_um"]
            origin = component["pivot_um"]
            obj.location = [(a + b) * UM_TO_M for a, b in zip(origin, delta)]
            obj["joinery_part"] = canonical(dict(component, displacement_um=delta,
                                                inverse_displacement_um=row["inverse_displacement_um"]))
            points.extend(tuple((v[k] + delta[k]) * UM_TO_M for k in range(3)) for v in vertices)
        camera, lights = place_studio(helpers, points)
        scene["joinery_state"] = state
        scene.render.filepath = f"//{state}.png"
        if bpy.ops.wm.save_as_mainfile(filepath=str(out / (state + ".blend")),
                                      relative_remap=False) != {"FINISHED"}:
            raise ValueError("cannot save editable angled scene")
        if bpy.ops.render.render(write_still=True) != {"FINISHED"}:
            raise ValueError("cannot render angled scene")
        states[state] = dict(camera=camera, lights=lights, parts=rows)
    metadata = dict(schema_version=1, operation=operation, unit="m", source_unit="um",
                    coordinate_frame="right-handed z-up", trace=transport["trace"],
                    render=RENDER, layout=transport["layout"], parts=catalog, states=states,
                    policy=policy)
    with (out / "scene.json").open("x", encoding="utf-8") as f:
        f.write(canonical(metadata) + "\n")


if __name__ == "__main__":
    if bpy.app.version_string != "4.5.17 LTS":
        print("UNSUPPORTED_NATIVE_VERSION: " + bpy.app.version_string, flush=True)
        raise SystemExit(64)
    output, data = [Path(p) for p in sys.argv[sys.argv.index("--")+1:]]
    with data.open(encoding="utf-8") as f:
        build(output, json.load(f))
