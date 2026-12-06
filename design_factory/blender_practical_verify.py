"""Independent V6 reopen and render verification; measures faceted volume, not CAD."""
from fractions import Fraction
from hashlib import sha256
from math import fsum, isfinite
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from design_factory.blender_joinery_verify import (
    MM_TOL, SCENE_RENDER, box_of, canonical, clean_static, close, compare_render, finite_vec,
    fingerprint, reopen, require, separation, six_terms, stock_color, studio, topology,
)
from design_factory.contracts import SHA, bounded, json_load
from design_factory.practical_scene_plan import (
    CHECKS, OP, POLICY, STATES, TRACE, catalog_for, placements, shift,
)


def independent_grid(catalog):
    """Recalculate the layout from its first centre, not the producer's shifts."""
    ns = len(catalog)
    order = sorted(catalog)
    columns = next(x for x in range(2, 5) if x*x >= ns)
    rows = len(range(0, ns, columns))
    stock = {pid: catalog[pid]["stock_bounds_um"] for pid in order}
    limits = [max(b[d+3] - b[d] for b in stock.values()) for d in range(3)]
    whole_gap, partial_gap = divmod(max(limits), 200)
    gap = max(1000, 10*(whole_gap + (partial_gap > 0)))
    pitch = [limits[d]+gap for d in range(2)]
    low = [min(b[d] for b in stock.values()) for d in range(3)]
    high = [max(b[d+3] for b in stock.values()) for d in range(3)]
    first_center = [(low[d]+high[d]-(size-1)*pitch[d])//2
                    for d,size in enumerate((columns,rows))]
    moves = {}
    for k, pid in enumerate(order):
        y,x = divmod(k, columns)
        b = stock[pid]
        moves[pid] = [first_center[0]+x*pitch[0]-(b[0]+b[3])//2,
                      first_center[1]+y*pitch[1]-(b[1]+b[4])//2,
                      low[2]-b[2]]
    return dict(kind="separated-grid-v1", columns=columns, rows=rows, gap_um=gap,
                pitch_um=pitch, order=order, claim="presentation-only"), moves


def expected(concept, mesh_path, trace):
    """Read audited source stage bytes afresh; never use Blender-generated expectations."""
    from design_factory.practical_oracle import evaluate, exchange
    from design_factory.practical_mesh import certify
    require(type(trace) is dict and set(trace) == set(TRACE)
            and all(type(s) is str and SHA.fullmatch(s) for s in trace.values()),
            "incorrect practical trace")
    digest = trace["concept_sha256"]
    require(sha256(bounded(concept, 65536)).hexdigest() == digest, "practical concept identity mismatch")
    require(sha256(bounded(mesh_path, 4 << 20)).hexdigest() == trace["practical_mesh_sha256"],
            "practical mesh identity mismatch")
    mesh = json_load(mesh_path, 4 << 20)
    plan = evaluate(json_load(concept, 65536))
    wire = exchange(plan, digest)
    for role in ("practical-parts","practical-fit"):
        require(sha256(wire[role]).hexdigest() == trace[role.replace("-", "_")+"_sha256"],
                "practical canonical exchange identity mismatch")
    certificate = certify(mesh, plan, digest)
    catalog = catalog_for(plan, mesh, certificate)
    layout, moves = independent_grid(catalog)
    return catalog, {r["part_id"]: r for r in mesh["parts"]}, layout, moves


def scene_metadata(generated, trace, catalog, layout, moves):
    record = json_load(generated / "scene.json", 1 << 20)
    fields = dict(schema_version=1, operation=OP, unit="m", source_unit="um",
                  coordinate_frame="right-handed z-up", trace=trace, render=SCENE_RENDER,
                  layout=layout, parts=list(catalog.values()), policy=POLICY)
    require(type(record) is dict and set(record) == set(fields) | {"states"}
            and canonical({k: record[k] for k in fields}) == canonical(fields),
            "scene catalog, lineage, layout or proxy policy mismatch")
    states = record["states"]
    require(type(states) is dict and set(states) == set(STATES), "invalid practical scene states")
    for state in STATES:
        row = states[state]
        require(type(row) is dict and set(row) == {"parts", "camera", "lights"} and
                canonical(row["parts"]) == canonical(placements(catalog, moves, state)),
                "incorrect practical geometry movement or inverse metadata")
        c, lights = row["camera"], row["lights"]
        require(type(c) is dict and set(c) == {"location_m","rotation_quaternion","ortho_scale_m"}
                and finite_vec(c["location_m"],3) and finite_vec(c["rotation_quaternion"],4)
                and finite_vec([c["ortho_scale_m"]],1), "invalid practical camera report")
        require(type(lights) is list and len(lights) == 2 and all(
                type(lamp) is dict and set(lamp) == {"name","location_m","energy_w","size_m"}
                and finite_vec(lamp["location_m"],3) and finite_vec([lamp["energy_w"],lamp["size_m"]],2)
                for lamp in lights), "invalid practical lights report")
    return states


def mesh_volume(vertices, source_um, pivot_um, faces, target_um3):
    """Use the oriented mesh determinant target as a rational, never CAD volume."""
    ref = [[(v[k]-pivot_um[k])/1000 for k in range(3)] for v in source_um]
    uncertainty = [[abs(x-y)+max(1.,abs(x),abs(y))*2**-48 for x,y in zip(a,b)]
                   for a,b in zip(vertices,ref)]
    terms, errors = [], []
    for i,j,k in faces:
        exactish = six_terms(*(vertices[n] for n in (i,j,k)))
        terms.append(fsum(exactish[:3]+[-a for a in exactish[3:]]))
        a,b,c = ([abs(v) for v in ref[n]] for n in (i,j,k))
        x,y,z = (uncertainty[n] for n in (i,j,k))
        # Multilinear propagation with signs removed plus float64 guard.
        errors.append(fsum(v for p in ((x,b,c),(a,y,c),(a,b,z),(x,y,c),
                                       (x,b,z),(a,y,z),(x,y,z)) for v in six_terms(*p))
                      +fsum(map(abs,exactish))*2**-46)
    measured = fsum(terms)/6
    reference = float(Fraction(target_um3)/10**9)
    allowance = fsum(errors)/6+abs(reference)*2**-48
    require(isfinite(measured) and isfinite(allowance) and
            measured>0 and abs(measured-reference)<=allowance,
            "oriented native mesh volume outside coordinate bound")
    return measured, allowance


def geometry(scene, catalog, states, mesh, override=None):
    alternate = override or {}
    result, points, raw = {}, [], {}
    for placement in states:
        pid = placement["part_id"]
        row = catalog[pid]
        obj = scene.objects["part__"+pid]
        seated = placement["displacement_um"]
        delta = alternate.get(pid, seated)
        require(obj.type == "MESH" and obj.visible_camera and not obj.hide_select
                and set(obj.keys()) == {"joinery_part"}
                and obj["joinery_part"] == canonical(dict(row, displacement_um=seated,
                    inverse_displacement_um=placement["inverse_displacement_um"])),
                "practical machining, lineage or visibility mismatch")
        slots = obj.material_slots
        require(len(slots)==1 and slots[0].link=="DATA" and slots[0].material is not None
                and slots[0].material.name=="stock__"+row["material_id"]
                and slots[0].material.library is None and not slots[0].material.animation_data
                and not slots[0].material.use_nodes and slots[0].material.node_tree is None
                and close(slots[0].material.diffuse_color,stock_color(row["material_id"])),
                "practical native material mismatch")
        center = row["pivot_um"]
        position = [(center[d]+delta[d])/1000 for d in range(3)]
        m = obj.matrix_world
        require(all(tuple(m[d][:3]) == tuple(int(i==d) for i in range(3)) for d in range(3))
                and tuple(obj.scale)==tuple(obj.delta_scale)==(1,1,1) and tuple(obj.delta_location)==(0,0,0)
                and obj.rotation_mode=="XYZ" and tuple(obj.rotation_euler)==tuple(obj.delta_rotation_euler)==(0,0,0)
                and close([v*1000 for v in obj.location],position,MM_TOL), "practical Blender transform mismatch")
        trusted = mesh[pid]
        faces = topology(obj, trusted)
        coords = trusted["vertices_um"]
        world = [m @ v.co for v in obj.data.vertices]
        points.extend(world)
        world_mm = [[v*1000 for v in p] for p in world]
        local_mm = [[v*1000 for v in p.co] for p in obj.data.vertices]
        require(all(isfinite(v) for ctr in (world_mm,local_mm) for p in ctr for v in p),
                "nonfinite practical vertex")
        err = max(max(abs(got[d]-(v[d]+delta[d])/1000)
                      for got,v in zip(world_mm,coords) for d in range(3)),
                  max(abs(got[d]-(v[d]-center[d])/1000)
                      for got,v in zip(local_mm,coords) for d in range(3)))
        measured_bounds = box_of(world_mm)
        require(err<=MM_TOL and close(measured_bounds,[x/1000 for x in shift(row["mesh_bounds_um"],delta)],MM_TOL),
                "practical faceted vertices or bounds outside transfer tolerance")
        volume, error = mesh_volume(local_mm,coords,center,faces,row["mesh_volume_um3"])
        result[pid] = dict(bounds_mm=measured_bounds, vertex_count=len(coords),
                           triangle_count=len(faces), volume_mm3=volume,
                           volume_error_bound_mm3=error, source_volume_um3=row["mesh_volume_um3"],
                           worst_error_mm=err)
        b = row["stock_bounds_um"]
        corners = [m @ Vector([(b[d+3*bool(k & (1<<d))]-center[d])*1e-6
                                for d in range(3)]) for k in range(8)]
        raw[pid] = box_of([[x*1000 for x in p] for p in corners])
        require(close(raw[pid], [x/1000 for x in shift(b,delta)],MM_TOL),
                "practical native raw envelope mismatch")
    return result,points,raw


def scratch_proof(model, temp, state, trace, layout, catalog, rows, mesh):
    scene = reopen(model)
    origin = list(scene.camera.location)
    which = None
    if state=="exploded":
        choice = min(rows,key=lambda r:(-sum(d*d for d in r["displacement_um"]),r["part_id"]))
        which = choice["part_id"]
        require(any(choice["displacement_um"]), "no nonzero practical grid move to invert")
    permitted = ("StudioCamera",)+(("part__"+which,) if which else ())
    before = fingerprint(scene, permitted)
    scene.camera.location.x += .05
    origin[0] += .05
    if which:
        scene.objects["part__"+which].location += Vector([d*1e-6 for d in choice["inverse_displacement_um"]])
    scene.view_layers[0].update()
    dest = temp / f"{state}-controlled-edit.blend"
    require(bpy.ops.wm.save_as_mainfile(filepath=str(dest),relative_remap=False)=={"FINISHED"},
            "cannot save practical scratch edit")
    scene = reopen(dest)
    clean_static(scene,state,trace,layout,layout["order"])
    require(close(scene.camera.location,origin,5e-6) and fingerprint(scene,permitted)==before,
            "practical scratch movement changed unrelated objects")
    proof,_,_ = geometry(scene,catalog,rows,mesh,{which:[0,0,0]} if which else {})
    return dict(camera_shift_m=[.05,0,0], inverted_part_id=which,
                inverted_bounds_mm=proof[which]["bounds_mm"] if which else None,
                worst_error_mm=max(r["worst_error_mm"] for r in proof.values()))


def verify_scenes(generated,trace,scratch,catalog,mesh,layout,moves):
    meta = scene_metadata(generated,trace,catalog,layout,moves)
    mats = {"stock__"+r["material_id"] for r in catalog.values()} | {"studio__backdrop"}
    results,worst = {},0.
    with TemporaryDirectory(prefix="practical-scene-",dir=scratch) as directory:
        temp = Path(directory)
        for state in STATES:
            model = generated / f"{state}.blend"
            scene = reopen(model)
            clean_static(scene,state,trace,layout,layout["order"])
            require(set(bpy.data.materials.keys())==mats
                    and all(m.node_tree is None and not m.use_nodes for m in bpy.data.materials),
                    "incorrect practical material roster or nodes")
            rows = placements(catalog,moves,state)
            parts,points,raw = geometry(scene,catalog,rows,mesh)
            ref = [min(r["mesh_bounds_um"][i] for r in rows)/1000 for i in range(3)]
            ref.extend(max(r["mesh_bounds_um"][i] for r in rows)/1000 for i in range(3,6))
            screen,guard = studio(scene,meta[state],points,ref)
            sep = separation(list(catalog.values()),moves,layout,raw) if state=="exploded" else None
            image = compare_render(scene,generated/f"{state}.png",temp/f"{state}-independent.png")
            edit = scratch_proof(model,temp,state,trace,layout,catalog,rows,mesh)
            worst = max(worst, edit["worst_error_mm"], max(r["worst_error_mm"] for r in parts.values()))
            results[state] = dict(parts=parts,screen_bounds=screen,frame_guard_m=guard,image=image,
                                  scratch_edit=edit,separation=sep)
    return dict(version=bpy.app.version_string,checks=list(CHECKS[4:12]),worst_error_mm=worst,states=results)


if __name__=="__main__":
    out, concept, mesh, trace_file, scratch, metrics = [Path(p) for p in sys.argv[sys.argv.index("--")+1:]]
    trace = json_load(trace_file,16384)
    proof = verify_scenes(out,trace,scratch,*expected(concept,mesh,trace))
    with metrics.open("x",encoding="utf-8") as f:
        f.write(canonical(proof)+"\n")
