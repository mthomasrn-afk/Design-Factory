"""Reopen and independently qualify a bounded woodworking visualization.

Only canonical FreeCAD exchange and the established joinery oracle supply
geometry. The producer's scene JSON is an observation, never an expectation.
"""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations
import json
from math import fsum, isfinite
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from design_factory.blender_stock_verify import (
    MM_TOL, RGB_SIZE, SCENE_RENDER, STATES, STUDIO, box_of, close, compare_render,
    is_visible, reopen, require, stock_color, studio,
)
from design_factory.contracts import bounded, json_load
from design_factory.joinery_contract import DIMS, validate
from design_factory.joinery_oracle import evaluate, exchange

OP = "blender.render-joinery-assembly"
CHECKS = tuple("joinery-scene-" + check for check in (
    "two-native-scenes-reopened", "identities-materials-features-and-lineage",
    "translation-units-topology-volume", "exploded-grid-separation",
    "camera-center-and-six-percent-frame", "studio-and-fixed-renderer",
    "two-rgb-pngs-independent-rerender", "scratch-camera-edit-and-explosion-inverse",
))
TRACE = ("concept_sha256", "cad_manifest_sha256", "cad_task_sha256", "joinery_parts_sha256",
         "joinery_mesh_sha256", "joint_fit_sha256", "native_cad_sha256", "step_sha256")


def canonical(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)


def translate(bounds, step):
    return [value + step[i % 3] for i, value in enumerate(bounds)]


def midpoint(bounds):
    # Every source coordinate is a multiple of 10 um.
    return [(bounds[i] + bounds[i + 3]) // 2 for i in range(3)]


def expected(concept_file, mesh_file, trace):
    require(set(trace) == set(TRACE)
            and all(type(v) is str and len(v) == 64 and set(v) <= set("0123456789abcdef")
                    for v in trace.values()), "invalid independent trace input")
    require(sha256(bounded(concept_file, 65536)).hexdigest() == trace["concept_sha256"],
            "verifier concept identity mismatch")
    oracle = evaluate(validate(json_load(concept_file, 65536)))
    wire = exchange(oracle, trace["concept_sha256"])
    require(bounded(mesh_file, 4 << 20) == wire["joinery-mesh"], "verifier interchange geometry mismatch")
    for role, key in (("joinery-parts", "joinery_parts"), ("joinery-mesh", "joinery_mesh"),
                      ("joint-fit", "joint_fit")):
        require(sha256(wire[role]).hexdigest() == trace[key + "_sha256"],
                "verifier canonical interchange digest mismatch")
    parts = json.loads(wire["joinery-parts"])["parts"]
    fit = json.loads(wire["joint-fit"])
    require(len(fit["pairs"]) == len(parts)*(len(parts)-1)//2
            and all(p["finished_intersection_volume_um3"] == "0" for p in fit["pairs"]),
            "nominal finished collision in assembled source")

    mesh = {k: p["mesh"] for k, p in oracle["parts"].items()}
    catalog, shifts = [], {}
    n = len(parts)
    columns = next(c for c in range(1, 5) if c*c >= n)
    rows = len(range(0, n, columns))
    bounds = [x["stock_bounds_um"] for x in parts]
    extent = [max(b[i+3]-b[i] for b in bounds) for i in range(3)]
    lo = [min(b[k] for b in bounds) for k in range(3)]
    hi = [max(b[k+3] for b in bounds) for k in range(3)]
    quot, rem = divmod(max(extent), 200)
    gap = max(1000, 10*(quot + bool(rem)))
    pitch = [extent[k] + gap for k in range(2)]
    # Packed first centre is half the complete pitch span below assembly midpoint.
    first = [(lo[k]+hi[k]-(slots-1)*pitch[k])//2 for k, slots in enumerate((columns, rows))]
    keys = ("part_id", "material_id", "grain_axis", "axis_permutation", "stock_bounds_um",
            "finished_bounds_um", "stock_volume_um3", "finished_volume_um3",
            "removed_volume_um3", "features")
    for i, p in enumerate(parts):
        ident = p["part_id"]
        pivot = midpoint(p["stock_bounds_um"])
        row, col = divmod(i, columns)
        shift = [first[0]+col*pitch[0]-pivot[0], first[1]+row*pitch[1]-pivot[1],
                 lo[2]-p["stock_bounds_um"][2]]
        shifts[ident] = shift
        catalog.append(dict({k: p[k] for k in keys},
                            stock_dimensions_um=[p[k] for k in DIMS],
                            original_position_um=p["position_um"], pivot_um=pivot,
                            joint_ids=sorted(j["joint_id"] for j in fit["joints"]
                                             if ident in (j["host_id"], j["guest_id"]))))
    layout = dict(kind="separated-grid-v1", columns=columns, rows=rows,
                  gap_um=gap, pitch_um=pitch, order=list(shifts), claim="presentation-only")
    return catalog, mesh, layout, shifts


def states_parts(catalog, shifts, state):
    rows = []
    for row in catalog:
        pid = row["part_id"]
        d = shifts[pid] if state == "exploded" else [0, 0, 0]
        rows.append(dict(part_id=pid, position_um=translate(row["original_position_um"], d),
                         displacement_um=d, inverse_displacement_um=[-x for x in d],
                         finished_bounds_um=translate(row["finished_bounds_um"], d)))
    return rows


def finite_vec(vec, n):
    return (type(vec) is list and len(vec) == n
            and all(type(x) in (float, int) and isfinite(x) for x in vec))


def scene_metadata(out, trace, catalog, layout, shifts):
    record = json_load(out / "scene.json", 1 << 20)
    fields = dict(schema_version=1, operation=OP, unit="m", source_unit="um",
                  coordinate_frame="right-handed z-up", trace=trace, render=SCENE_RENDER,
                  layout=layout, parts=catalog)
    require(type(record) is dict and set(record) == set(fields) | {"states"}
            and canonical({k: record[k] for k in fields}) == canonical(fields),
            "scene catalog, lineage, layout or render metadata mismatch")
    states = record["states"]
    require(type(states) is dict and set(states) == set(STATES), "scene metadata state list")
    for state in STATES:
        row = states[state]
        expected_rows = states_parts(catalog, shifts, state)
        require(type(row) is dict and set(row) == {"parts", "camera", "lights"}
                and canonical(row["parts"]) == canonical(expected_rows),
                "native scene displacement or inverse metadata mismatch")
        c = row["camera"]
        require(type(c) is dict and set(c) == {"location_m", "rotation_quaternion", "ortho_scale_m"}
                and finite_vec(c["location_m"], 3) and finite_vec(c["rotation_quaternion"], 4)
                and finite_vec([c["ortho_scale_m"]], 1), "invalid scene camera metadata")
        lights = row["lights"]
        require(type(lights) is list and len(lights) == 2
                and all(type(a) is dict and set(a) == {"name", "location_m", "energy_w", "size_m"}
                        and finite_vec(a["location_m"], 3) and finite_vec([a["energy_w"], a["size_m"]], 2)
                        for a in lights), "invalid scene light metadata")
    return states


def clean_static(scene, state, trace, layout, part_ids):
    names = STUDIO | {"part__" + p for p in part_ids}
    require(set(scene.objects.keys()) == names == set(bpy.data.objects.keys())
            and set(scene.collection.objects.keys()) == names and not scene.collection.children,
            "unexpected native object or collection inventory")
    require(scene.unit_settings.system == "METRIC" and scene.unit_settings.scale_length == 1
            and scene.get("joinery_lineage") == canonical(trace)
            and scene.get("joinery_layout") == canonical(layout) and scene.get("joinery_state") == state
            and set(scene.keys()) == {"joinery_lineage", "joinery_layout", "joinery_state", "cycles"},
            "native scene unit, lineage or grid metadata mismatch")
    require(not any(getattr(bpy.data, k) for k in (
            "libraries", "texts", "textures", "sounds", "movieclips", "node_groups",
            "cache_files", "actions", "volumes", "pointclouds", "curves", "armatures", "shape_keys"))
            and all(i.name == "Render Result" and i.source == "VIEWER" and not i.filepath
                    for i in bpy.data.images)
            and not scene.use_nodes and scene.node_tree is None and (scene.sequence_editor is None or not scene.sequence_editor.strips)
            and scene.animation_data is None,
            "external asset, data/script or compositor found")
    require(set(bpy.data.meshes.keys()) == {"StudioFloorMesh"} | {"mesh__"+p for p in part_ids}
            and set(bpy.data.lights.keys()) == {"StudioKey", "StudioFill"}
            and set(bpy.data.cameras.keys()) == {"StudioCamera"} and not bpy.data.collections,
            "unexpected native geometry or studio datablock inventory")
    world = scene.world
    require(world is not None and world.name == "Studio ambient" and len(bpy.data.worlds) == 1
            and not world.use_nodes and world.node_tree is None and world.animation_data is None
            and close(world.color, (.27, .27, .27)), "studio world mismatch")
    layer = scene.view_layers[0]
    require(layer.use and not layer.layer_collection.exclude and layer.material_override is None
            and layer.samples == 0, "main render layer unavailable or overridden")
    camera = scene.camera
    require(camera is not None and camera.name == "StudioCamera" and not camera.data.dof.use_dof
            and camera.data.shift_x == camera.data.shift_y == 0 and camera.data.clip_start > 0
            and scene.objects["StudioFloor"].visible_camera,
            "unexpected studio camera, depth of field or floor visibility")
    for obj in scene.objects:
        require(obj.library is None and obj.override_library is None and is_visible(obj, scene)
                and obj.parent is None and not obj.constraints and not obj.modifiers
                and obj.animation_data is None and obj.instance_type == "NONE"
                and obj.data is not None and obj.data.library is None
                and not getattr(obj.data, "animation_data", None),
                "hidden, linked, animated, instanced or distorted native object")
    r = scene.render
    require(r.engine == "CYCLES" and scene.cycles.device == "CPU"
            and scene.cycles.samples == 12 and scene.cycles.seed == 7
            and not scene.cycles.use_animated_seed and not scene.cycles.use_denoising
            and not scene.cycles.use_adaptive_sampling
            and r.threads_mode == "FIXED" and r.threads == 2
            and (r.resolution_x, r.resolution_y, r.resolution_percentage) == (*RGB_SIZE, 100)
            and (r.pixel_aspect_x, r.pixel_aspect_y) == (1, 1)
            and r.image_settings.file_format == "PNG" and r.image_settings.color_mode == "RGB"
            and r.image_settings.color_depth == "8" and r.image_settings.compression == 15
            and not r.use_border and not r.film_transparent and not r.use_motion_blur and not r.use_simplify
            and r.use_file_extension and r.filepath == f"//{state}.png"
            and scene.display_settings.display_device == "sRGB"
            and scene.view_settings.view_transform == "AgX" and scene.view_settings.look == "None"
            and scene.view_settings.exposure == 0 and scene.view_settings.gamma == 1,
            "renderer, image or output path mismatch")


def triangle_key(ids):
    i = ids.index(min(ids))
    return ids[i:] + ids[:i]


POSITIVE = ((0, 1, 2), (1, 2, 0), (2, 0, 1))
NEGATIVE = ((2, 1, 0), (1, 0, 2), (0, 2, 1))


def six_terms(x, y, z, axes=(*POSITIVE, *NEGATIVE)):
    return [x[i]*y[j]*z[k] for i, j, k in axes]


def geometry_volume(vertices, source_um, pivot_um, faces, target_um3):
    """Bound determinant variation by trilinearity, not a relative-only margin.

    x/y/z are pivot-centred local coordinates. Each component uncertainty is
    the measured residual between exact source (converted to mm) and stored
    coordinates, augmented for float64 representation and arithmetic.
    """
    source = [[(v[i]-pivot_um[i])/1000 for i in range(3)] for v in source_um]
    uncertainty = [[abs(a-b) + max(1., abs(a), abs(b))*2**-48 for a, b in zip(got, want)]
                   for got, want in zip(vertices, source)]
    terms, margins = [], []
    for i, j, k in faces:
        x, y, z = (vertices[n] for n in (i, j, k))
        t = six_terms(x, y, z)
        terms.append(fsum(t[:3]+[-v for v in t[3:]]))
        # Bound each product shift by expanding all nonempty residual subsets.
        u, v, w = (uncertainty[n] for n in (i, j, k))
        a, b, c = ([abs(q) for q in source[n]] for n in (i, j, k))
        margins.append(fsum(t for s, r, q in ((u,b,c), (a,v,c), (a,b,w), (u,v,c),
                                             (u,b,w), (a,v,w), (u,v,w))
                            for t in six_terms(s,r,q)) + fsum(map(abs,t))*2**-46)
    measured = fsum(terms) / 6
    target = int(target_um3) / 10**9
    bound = fsum(margins) / 6 + abs(target)*2**-48
    require(measured > 0 and abs(measured-target) <= bound,
            "oriented native signed volume outside propagated representation bound")
    return measured, bound


def topology(obj, trusted):
    data = obj.data
    require(data.name == "mesh__" + trusted["part_id"] and not data.shape_keys and data.users == 1
            and len(data.vertices) == len(trusted["vertices_um"])
            and len(data.polygons) == len(trusted["triangles"]),
            "native mesh identity, vertex count or triangle count mismatch")
    wanted = {triangle_key(tuple(f)) for f in trusted["triangles"]}
    actual = set()
    directed = Counter()
    fans = defaultdict(lambda: defaultdict(set))
    for face in data.polygons:
        tri = tuple(face.vertices)
        require(len(tri) == 3 and len(set(tri)) == 3 and face.area > 0
                and not face.use_smooth and face.material_index == 0,
                "degenerate or unexpected native triangle")
        key = triangle_key(tri)
        require(key in wanted and key not in actual, "native oriented triangle topology mismatch")
        actual.add(key)
        i, j, k = tri
        for x, y, z in ((i,j,k), (j,k,i), (k,i,j)):
            directed[x,y] += 1
            fans[x][y].add(z)
            fans[x][z].add(y)
    require(actual == wanted and set(fans) == set(range(len(data.vertices)))
            and len(data.edges) * 2 == len(directed)
            and all(n == 1 and directed.get((y,x)) == 1 for (x,y), n in directed.items())
            and all(tuple(e.vertices) in directed for e in data.edges),
            "native open/nonmanifold mesh, extra edge or unused vertex")
    for link in fans.values():
        stack = [next(iter(link))]
        seen = set(stack)
        while stack:
            at = stack.pop()
            require(len(link[at]) == 2, "native nonmanifold vertex fan")
            for nb in link[at] - seen:
                seen.add(nb)
                stack.append(nb)
        require(len(seen) == len(link), "native disconnected vertex fan")
    return sorted(actual)


def prove_geometry(scene, catalog, metadata, mesh, override=None):
    override = override or {}
    objects, points, raw_points = {}, [], {}
    for row, placement in zip(catalog, metadata):
        pid = row["part_id"]
        obj = scene.objects["part__"+pid]
        d = placement["displacement_um"]
        inv = placement["inverse_displacement_um"]
        actual_d = override.get(pid, d)
        require(obj.type == "MESH" and obj.visible_camera and not obj.hide_select
                and set(obj.keys()) == {"joinery_part"}
                and obj.get("joinery_part") == canonical(dict(row, displacement_um=d,
                                                               inverse_displacement_um=inv)),
                "machining, lineage or visibility object metadata mismatch")
        mats = obj.material_slots
        require(len(mats) == 1 and mats[0].link == "DATA" and mats[0].material is not None
                and mats[0].material.name == "stock__"+row["material_id"]
                and mats[0].material.library is None and not mats[0].material.use_nodes
                and not mats[0].material.animation_data
                and close(mats[0].material.diffuse_color, stock_color(row["material_id"])),
                "native part material mismatch")
        piv = row["pivot_um"]
        loc = [(piv[k]+actual_d[k])/1000 for k in range(3)]
        m = obj.matrix_world
        require(all(tuple(m[k][:3]) == tuple(int(i == k) for i in range(3)) for k in range(3))
                and tuple(obj.scale) == tuple(obj.delta_scale) == (1,1,1)
                and tuple(obj.delta_location) == (0,0,0)
                and obj.rotation_mode == "XYZ" and tuple(obj.rotation_euler) == (0,0,0)
                and tuple(obj.delta_rotation_euler) == (0,0,0)
                and close([v*1000 for v in obj.location], loc, MM_TOL),
                "native nontranslation, pivot or placement mismatch")
        faces = topology(obj, mesh[pid])
        coords = mesh[pid]["vertices_um"]
        world = [m @ v.co for v in obj.data.vertices]
        points.extend(world)
        world_mm = [[v*1000 for v in p] for p in world]
        local_mm = [[v*1000 for v in p.co] for p in obj.data.vertices]
        require(all(isfinite(v) for vertices in (world_mm, local_mm)
                    for point in vertices for v in point), "non-finite native mesh coordinate")
        err = max(abs(got[k]-(v[k]+actual_d[k])/1000)
                  for got,v in zip(world_mm,coords) for k in range(3))
        local_err = max(abs(a[k]-(v[k]-piv[k])/1000)
                        for a,v in zip(local_mm,coords) for k in range(3))
        require(max(err, local_err) <= MM_TOL, "native joinery vertex outside precision tolerance")
        bounds = box_of(world_mm)
        require(close(bounds, [x/1000 for x in translate(row["finished_bounds_um"], actual_d)], MM_TOL),
                "native finished bounds mismatch")
        target = row["finished_volume_um3"]
        volume, volume_bound = geometry_volume(local_mm, coords, piv, faces, target)
        objects[pid] = dict(bounds_mm=bounds, vertex_count=len(coords), triangle_count=len(faces),
                            volume_mm3=volume, volume_error_bound_mm3=volume_bound,
                            source_volume_um3=target, worst_error_mm=err)
        b = row["stock_bounds_um"]
        raw_pts = [m @ Vector([(b[k+3*bool(mask & (1 << k))]-piv[k])*1e-6 for k in range(3)])
                   for mask in range(8)]
        raw_points[pid] = box_of([[x*1000 for x in a] for a in raw_pts])
        require(close(raw_points[pid], [a/1000 for a in translate(b, actual_d)], MM_TOL),
                "native translated raw-envelope bound outside precision tolerance")
    return objects, points, raw_points


def separation(catalog, shifts, layout, raw):
    exact = {r["part_id"]: translate(r["stock_bounds_um"], shifts[r["part_id"]]) for r in catalog}
    minima, measured = [], []
    def gaps(a, b):
        return [max(a[k]-b[k+3], b[k]-a[k+3]) for k in range(2)]
    for i, j in combinations(range(len(layout["order"])), 2):
        a, b = layout["order"][i], layout["order"][j]
        # Different columns always separate on X, same column on Y, even
        # when the other axis has a greater clearance. Report the minimum
        # best-axis clearance over all pairs, not merely the designated one.
        axis = int(i % layout["columns"] == j % layout["columns"])
        exact_axis = gaps(exact[a], exact[b])
        native_axis = gaps(raw[a], raw[b])
        require(exact_axis[axis] >= layout["gap_um"] and native_axis[axis] > 0
                and all(abs(got-want/1000) <= 2*MM_TOL for got,want in zip(native_axis,exact_axis)),
                "native exploded grid separation failed")
        minima.append(max(exact_axis))
        measured.append(max(native_axis))
    return dict(exact_min_gap_um=min(minima), native_min_gap_mm=min(measured),
                pairs_checked=len(minima))


def fingerprint(scene, exclude=()):
    # The scratch edit may touch one camera location and one part location;
    # preserve exact local geometry, stable identities and unrelated transforms.
    return {o.name: (tuple(tuple(r) for r in o.matrix_world) if o.name not in exclude
                     else tuple(tuple(r[:3]) for r in o.matrix_world),
                     tuple(o.scale), tuple(sorted(o.items())), o.data.name,
                     ((tuple(tuple(v.co) for v in o.data.vertices),
                       tuple(tuple(p.vertices) for p in o.data.polygons)) if o.type == "MESH"
                      else (o.data.type, o.data.ortho_scale, o.data.clip_start, o.data.clip_end)
                      if o.type == "CAMERA" else (o.data.type, o.data.shape, o.data.energy, o.data.size)))
            for o in scene.objects}


def scratch_proof(model, scratch, state, trace, layout, catalog, placements, mesh):
    scene = reopen(model)
    camera = list(scene.camera.location)
    moved = None
    override = {}
    if state == "exploded":
        choice = min(placements, key=lambda r: (-sum(v*v for v in r["displacement_um"]), r["part_id"]))
        moved = choice["part_id"]
        require(any(choice["displacement_um"]), "no nonzero movement to invert")
        override[moved] = [0,0,0]
    exclude = ("StudioCamera",) + (("part__"+moved,) if moved else ())
    before = fingerprint(scene, exclude)
    scene.camera.location.x += .05
    if moved:
        scene.objects["part__"+moved].location += Vector([x*1e-6 for x in choice["inverse_displacement_um"]])
    scene.view_layers[0].update()
    dest = scratch / f"{state}-controlled-edit.blend"
    require(bpy.ops.wm.save_as_mainfile(filepath=str(dest), relative_remap=False) == {"FINISHED"},
            "cannot save controlled native edit")
    later = reopen(dest)
    clean_static(later, state, trace, layout, [c["part_id"] for c in catalog])
    camera[0] += .05
    require(close(later.camera.location, camera, 5e-6)
            and fingerprint(later, exclude) == before, "scratch edit changed unrelated native objects")
    data, _, _ = prove_geometry(later, catalog, placements, mesh, override)
    return dict(camera_shift_m=[.05,0,0], inverted_part_id=moved,
                inverted_bounds_mm=data[moved]["bounds_mm"] if moved else None,
                worst_error_mm=max(r["worst_error_mm"] for r in data.values()))


def verify(generated, concept_file, mesh_file, trace, scratch):
    catalog, mesh, layout, shifts = expected(concept_file, mesh_file, trace)
    metarecords = scene_metadata(generated, trace, catalog, layout, shifts)
    mat_ids = {"stock__"+p["material_id"] for p in catalog} | {"studio__backdrop"}
    results, worst = {}, 0.
    with TemporaryDirectory(prefix="joinery-verify-", dir=scratch) as folder:
        temp = Path(folder)
        for state in STATES:
            model = generated / f"{state}.blend"
            scene = reopen(model)
            clean_static(scene, state, trace, layout, layout["order"])
            require(set(bpy.data.materials.keys()) == mat_ids
                    and all(m.node_tree is None and not m.use_nodes for m in bpy.data.materials),
                    "unexpected native material inventory or shader nodes")
            placements = states_parts(catalog, shifts, state)
            objects, points, raw = prove_geometry(scene, catalog, placements, mesh)
            # The reused studio verifier consumes mm bounds, while vertices
            # and native transforms independently checked above remain metres.
            bounds = [min(r["finished_bounds_um"][i] for r in placements)/1000 for i in range(3)]
            bounds += [max(r["finished_bounds_um"][i] for r in placements)/1000 for i in range(3,6)]
            screen, guard = studio(scene, metarecords[state], points, bounds)
            sep = separation(catalog, shifts, layout, raw) if state == "exploded" else None
            image = compare_render(scene, generated/f"{state}.png", temp/f"{state}-independent.png")
            edit = scratch_proof(model, temp, state, trace, layout, catalog, placements, mesh)
            worst = max(worst, edit["worst_error_mm"], max(p["worst_error_mm"] for p in objects.values()))
            results[state] = dict(parts=objects, screen_bounds=screen, frame_guard_m=guard,
                                  image=image, scratch_edit=edit, separation=sep)
    return dict(version=bpy.app.version_string, checks=list(CHECKS),
                worst_error_mm=worst, states=results)


if __name__ == "__main__":
    generated, concept, mesh, trace_file, scratch, metrics = [
        Path(x) for x in sys.argv[sys.argv.index("--")+1:]]
    result = verify(generated, concept, mesh, json_load(trace_file, 16384), scratch)
    with metrics.open("x", encoding="utf-8") as f:
        f.write(canonical(result) + "\n")
