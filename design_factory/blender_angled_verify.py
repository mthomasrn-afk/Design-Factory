"""Independent v8 scene reopen, rerender, geometry and scratch edit checks."""
from fractions import Fraction
from hashlib import sha256
from math import dist
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

import bpy
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from design_factory.angled_emit import exchange
from design_factory.angled_mesh import certify
from design_factory.angled_oracle import derive
from design_factory.angled_scene_plan import CHECKS, OP, POLICY, STATES, TRACE, catalog_for, placements
from design_factory.blender_joinery_verify import (
    SCENE_RENDER, canonical, clean_static, compare_render, finite_vec,
    reopen, require, separation, studio,
)
from design_factory.blender_practical_verify import geometry, scratch_proof
from design_factory.contracts import SHA, bounded, json_load


def independent_grid(catalog):
    """Recreate the separation grid by rational centres.

    Outward-rounded AABBs can have half-micrometre centres. Floor the
    centre *difference*, not each individual centre.
    """
    order=sorted(catalog)
    columns=next(k for k in range(1,5) if k*k>=len(order))
    rows=len(range(0,len(order),columns))
    raw={pid:catalog[pid]["stock_bounds_um"] for pid in order}
    boxes=list(raw.values())
    limits=[max(b[d+3]-b[d] for b in boxes) for d in range(3)]
    gap=max(1000,10*((max(limits)+199)//200))
    pitch=[limits[d]+gap for d in range(2)]
    center=[Fraction(min(b[d] for b in boxes)+max(b[d+3] for b in boxes),2)
            for d in range(2)]
    first=[center[d]-Fraction((n-1)*pitch[d],2) for d,n in enumerate((columns,rows))]
    z=min(b[2] for b in boxes)
    layout=dict(kind="separated-grid-v1",columns=columns,rows=rows,gap_um=gap,
                pitch_um=pitch,order=order,claim="presentation-only")
    moves={}
    for k,pid in enumerate(order):
        row,col=divmod(k,columns)
        b=raw[pid]
        moves[pid]=[(first[d]+i*pitch[d]-Fraction(b[d]+b[d+3],2)).__floor__()
                    for d,i in enumerate((col,row))]+[z-b[2]]
    return layout,moves


def expected(concept_path, mesh_path, trace):
    require(type(trace) is dict and set(trace)==set(TRACE)
            and all(type(s) is str and SHA.fullmatch(s) for s in trace.values()),
            "incorrect angled trace")
    digest = trace["concept_sha256"]
    require(sha256(bounded(concept_path, 65536)).hexdigest()==digest, "angled concept identity mismatch")
    require(sha256(bounded(mesh_path, 4<<20)).hexdigest()==trace["angled_mesh_sha256"],
            "angled mesh identity mismatch")
    mesh = json_load(mesh_path,4<<20)
    concept = json_load(concept_path,65536)
    plan = derive(concept)
    for role, raw in exchange(concept,plan,digest).items():
        require(sha256(raw).hexdigest()==trace[role.replace("-","_")+"_sha256"],
                "angled canonical exchange identity mismatch")
    # The pure orchestrator authorizes and authenticates the complete
    # manifest, including the verified upstream CAD and STEP assertions.
    catalog = catalog_for(plan,mesh,certify(mesh,plan,digest))
    layout,moves = independent_grid(catalog)
    return catalog,{r["part_id"]:r for r in mesh["parts"]},layout,moves


def metadata(generated,trace,catalog,layout,moves,*,operation=OP,policy=POLICY):
    record = json_load(generated/"scene.json",1<<20)
    fields = dict(schema_version=1,operation=operation,unit="m",source_unit="um",
                  coordinate_frame="right-handed z-up",trace=trace,render=SCENE_RENDER,
                  layout=layout,parts=list(catalog.values()),policy=policy)
    require(type(record) is dict and set(record)==set(fields)|{"states"}
            and canonical({k:record[k] for k in fields})==canonical(fields),
            "angled catalog, lineage, layout or projection policy mismatch")
    states = record["states"]
    require(type(states) is dict and set(states)==set(STATES),"invalid angled scene states")
    for state in STATES:
        row = states[state]
        require(type(row) is dict and set(row)=={"parts","camera","lights"}
                and canonical(row["parts"])==canonical(placements(catalog,moves,state)),
                "incorrect angled geometry movement or inverse metadata")
        c,lights = row["camera"],row["lights"]
        require(type(c) is dict and set(c)=={"location_m","rotation_quaternion","ortho_scale_m"}
                and finite_vec(c["location_m"],3) and finite_vec(c["rotation_quaternion"],4)
                and finite_vec([c["ortho_scale_m"]],1),"invalid angled camera report")
        require(type(lights) is list and len(lights)==2 and all(
                type(lamp) is dict and set(lamp)=={"name","location_m","energy_w","size_m"}
                and finite_vec(lamp["location_m"],3) and finite_vec([lamp["energy_w"],lamp["size_m"]],2)
                for lamp in lights),"invalid angled lights report")
    return states


def euclidean_errors(scene,catalog,rows,mesh,invert=None):
    """Bind the 5 µm transfer gate in 3D distance, not per-axis only."""
    result={}
    for row in rows:
        pid=row["part_id"]
        delta=[0,0,0] if pid==invert else row["displacement_um"]
        pivot=catalog[pid]["pivot_um"]
        obj=scene.objects["part__"+pid]
        worst=0.
        for native,approved in zip(obj.data.vertices,mesh[pid]["vertices_um"],strict=True):
            local=[(a-b)/1000 for a,b in zip(approved,pivot)]
            world=[(a+b)/1000 for a,b in zip(approved,delta)]
            observed=[v*1000 for v in (obj.matrix_world @ native.co)]
            worst=max(worst,dist(observed,world),dist([v*1000 for v in native.co],local))
        require(worst<=.005,"angled Blender three-dimensional transfer tolerance")
        result[pid]=worst
    return result


def verify_scenes(generated,trace,scratch,catalog,mesh,layout,moves,*,operation=OP,policy=POLICY):
    meta = metadata(generated,trace,catalog,layout,moves,operation=operation,policy=policy)
    mats = {"stock__"+r["material_id"] for r in catalog.values()}|{"studio__backdrop"}
    results,worst = {},0.
    with TemporaryDirectory(prefix="angled-scene-",dir=scratch) as directory:
        temp = Path(directory)
        for state in STATES:
            model = generated/f"{state}.blend"
            scene = reopen(model)
            clean_static(scene,state,trace,layout,layout["order"])
            require(set(bpy.data.materials.keys())==mats
                    and all(m.node_tree is None and not m.use_nodes for m in bpy.data.materials),
                    "incorrect angled material roster or nodes")
            rows = placements(catalog,moves,state)
            parts,points,raw = geometry(scene,catalog,rows,mesh)
            for pid,error in euclidean_errors(scene,catalog,rows,mesh).items():
                parts[pid]["worst_error_mm"] = error
            ref = [min(r["mesh_bounds_um"][i] for r in rows)/1000 for i in range(3)]
            ref.extend(max(r["mesh_bounds_um"][i] for r in rows)/1000 for i in range(3,6))
            screen,guard = studio(scene,meta[state],points,ref)
            sep = None
            if state=="exploded":
                sep = (separation(list(catalog.values()),moves,layout,raw) if len(catalog)>1 else
                       dict(exact_min_gap_um=None,native_min_gap_mm=None,pairs_checked=0))
            image = compare_render(scene,generated/f"{state}.png",temp/f"{state}-independent.png")
            # A lone component or an assembly already at every grid cell
            # can have identity translations. Still verify all visual and
            # separation claims, but do not pretend an inverse was edited.
            if state=="exploded" and not any(any(d) for d in moves.values()):
                from design_factory.blender_joinery_verify import close, fingerprint
                scene = reopen(model)
                before = fingerprint(scene,("StudioCamera",))
                new = list(scene.camera.location)
                new[0] += .05
                scene.camera.location.x += .05
                scene.view_layers[0].update()
                dest = temp/"exploded-camera-only.blend"
                require(bpy.ops.wm.save_as_mainfile(filepath=str(dest),relative_remap=False)=={"FINISHED"},
                        "cannot save identity-layout camera edit")
                scene = reopen(dest)
                clean_static(scene,state,trace,layout,layout["order"])
                require(close(scene.camera.location,new,5e-6) and fingerprint(scene,("StudioCamera",))==before,
                        "identity-layout scratch changed unrelated objects")
                proof,_,_ = geometry(scene,catalog,rows,mesh)
                edit = dict(camera_shift_m=[.05,0,0],inverted_part_id=None,
                            inverted_bounds_mm=None,worst_error_mm=max(r["worst_error_mm"] for r in proof.values()))
            else:
                edit = scratch_proof(model,temp,state,trace,layout,catalog,rows,mesh)
            edit["worst_error_mm"] = max(euclidean_errors(
                bpy.context.scene,catalog,rows,mesh,edit["inverted_part_id"]).values())
            worst = max(worst,edit["worst_error_mm"],max(r["worst_error_mm"] for r in parts.values()))
            results[state] = dict(parts=parts,screen_bounds=screen,frame_guard_m=guard,image=image,
                                  scratch_edit=edit,separation=sep)
    return dict(version=bpy.app.version_string,checks=list(CHECKS[4:12]),worst_error_mm=worst,states=results)


if __name__=="__main__":
    if bpy.app.version_string != "4.5.17 LTS":
        print("UNSUPPORTED_NATIVE_VERSION: " + bpy.app.version_string, flush=True)
        raise SystemExit(64)
    out,concept,mesh,trace_file,scratch,metrics = [Path(p) for p in sys.argv[sys.argv.index("--")+1:]]
    trace = json_load(trace_file,16384)
    proof = verify_scenes(out,trace,scratch,*expected(concept,mesh,trace))
    with metrics.open("x",encoding="utf-8") as f:
        f.write(canonical(proof)+"\n")
