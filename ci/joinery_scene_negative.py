"""Frozen B-03-V preworker qualification matrix; synthetic cases only."""
import json
import os
import subprocess

from qualify_joinery_scene import INPUTS, digest, dump, encode

LINEAGE = "JOINERY_LINEAGE_MISMATCH"
GEOMETRY = "JOINERY_GEOMETRY_MISMATCH"

def with_json(rows, role, fn, *, rebind=False):
    out = dict(rows)
    data = json.loads(out[role])
    fn(data)
    out[role] = encode(data)
    if rebind:
        index = json.loads(out["cad-manifest"])
        review = next(x for x in index["artifacts"] if x["role"] == role)
        review.update(sha256=digest(out[role]),size=len(out[role]))
        out["cad-manifest"] = encode(index)
    return out

def set_field(k,v):
    return lambda x:x.__setitem__(k,v)

def first_part_with_cut(doc):
    return next(row for row in doc["parts"] if row["features"])

def case_specs(rows, stock_root):
    data = rows["alternate"]
    manifest = "cad-manifest"
    for version in (1,2,3,True):
        yield ("v"+str(version).lower(),"INVALID_SCHEMA",data,
               {"task_edit":set_field("schema_version",version)})
    for op in ("freecad.build-joinery-assembly","blender.render-stock-assembly"):
        yield ("wrong-version-"+op,"INVALID_SCHEMA",data,{"task_edit":set_field("operation",op)})
    yield ("unsupported-mechanical",(3,"unsupported","UNKNOWN_OPERATION",0),data,
           {"task_edit":set_field("operation","blender.render-mechanical-assembly")})
    edits = {
        "bool-limit":("INVALID_LIMIT",lambda t:t["limits"].update(memory_mib=True)),
        "missing-role":("INVALID_SCHEMA",lambda t:t["inputs"].pop()),
        "extra-role":("INVALID_SCHEMA",lambda t:t["inputs"].append({"role":"step","path":"step.json","sha256":"a"*64})),
        "woodworking-role":("INVALID_SCHEMA",lambda t:t["inputs"][-1].update(role="mechanical-parts")),
        "duplicate-role":("INVALID_SCHEMA",lambda t:t["inputs"][-1].update(role="concept")),
        "duplicate-alias":("INVALID_SCHEMA",lambda t:t["inputs"][-1].update(path="concept.json")),
        "task-as-input":("INVALID_SCHEMA",lambda t:t["inputs"][-1].update(path="task.json")),
        "path-traversal":("INVALID_SCHEMA",lambda t:t["inputs"][-1].update(path="../joint-fit.json")),
        "wrong-unit":("INVALID_UNITS",set_field("parameters",{"unit":"mm"})),
        "new-domain-selector":("INVALID_SCHEMA",set_field("domain","woodworking")),
        "output-inventory":("INVALID_OUTPUT_ROLES",lambda t:t["outputs"].pop()),
        "wrong-file-digest":("INPUT_HASH_MISMATCH",lambda t:t["inputs"][-1].update(sha256="a"*64)),
    }
    for name,(code,edit) in edits.items():
        yield(name,code,data,{"task_edit":edit})
    yield("duplicate-key","DUPLICATE_FIELD",data,{"raw_edit":lambda raw:b'{"task_id":"duplicate",'+raw[1:]})
    yield("nonfinite","INVALID_NUMBER",data,{"raw_edit":lambda raw:raw.replace(b'"seconds":90',b'"seconds":NaN')})
    yield("too-large-role","ARTIFACT_SIZE",{**data,manifest:b" "*((2<<20)+1)}, {})
    yield("zero-exchange","ARTIFACT_SIZE",{**data,"joint-fit":b""},{})
    def source_link(path):
        linked = path/INPUTS["joinery-parts"]
        original = linked.read_bytes()
        linked.unlink()
        target = path/"link-target.json"
        target.write_bytes(original)
        linked.symlink_to(target)
    def hard_link(path):
        os.link(path/INPUTS["joinery-parts"],path/"hardlink-target.json")
    def fifo_source(path):
        f = path/INPUTS["joinery-parts"]
        f.unlink()
        os.mkfifo(f)
    yield("symlink","PATH_NOT_CANONICAL",data,{"setup":source_link})
    yield("hardlink","UNSAFE_INPUT",data,{"setup":hard_link})
    yield("fifo","UNSAFE_INPUT",data,{"setup":fifo_source})
    yield("overlapping-roots","OVERLAPPING_ROOTS",data,{"overlap":True})
    yield("occupied-output",(6,"blocked","OUTPUT_EXISTS",0),data,{"sentinel":True})

    yield("missing-cad-approval","UNAPPROVED_CAD_MANIFEST",data,{"omit_manifest":True})
    yield("wrong-cad-approval","UNAPPROVED_CAD_MANIFEST",data,{"cad_approval":"f"*64})
    yield("stale-concept-approval","UNAPPROVED_CONCEPT",data,{"concept_approval":"f"*64})
    yield("old-operation-manifest",LINEAGE,with_json(data,manifest,set_field("operation","freecad.build-table")),{})
    stock = stock_root/"observed/upstream-cabinet/result.json" if stock_root else None
    if stock and stock.is_file():
        yield("v2-stock-result",LINEAGE,{**data,manifest:stock.read_bytes()},{})
    else:
        yield("v2-stock-result-schematic",LINEAGE,with_json(data,manifest,
              lambda j:j.update(schema_version=2,operation="freecad.build-stock-assembly")),{})
    for name,edit in {
        "wrong-cad-schema":set_field("schema_version",4),
        "failed-cad-result":lambda m:m.update(status="failed",code="WORKER_FAILED"),
        "stale-cad-concept":set_field("concept_sha256","a"*64),
        "wrong-cad-task-sha":set_field("task_sha256","not-a-digest"),
        "wrong-freecad-version":set_field("tool_version","26.2.0"),
        "wrong-cad-process-exit":lambda m:m["processes"][0].update(exit=9),
        "cad-process-timeout":lambda m:m["processes"][1].update(timed_out=True),
        "cad-process-boolean-seconds":lambda m:m["processes"][0].update(seconds=True),
        "cad-process-unknown":lambda m:m["processes"][0].update(note="extra"),
        "missing-upstream-check":lambda m:m["checks"].pop(),
        "duplicate-upstream-check":lambda m:m["checks"].__setitem__(0,m["checks"][-1]),
        "duplicate-upstream-role":lambda m:m["artifacts"].__setitem__(0,m["artifacts"][-1]),
        "missing-upstream-role":lambda m:m["artifacts"].pop(),
        "upstream-role-media":lambda m:m["artifacts"][0].update(media_type="application/octet-stream"),
        "upstream-role-path":lambda m:next(x for x in m["artifacts"] if x["role"]=="step").update(path="fake.step"),
        "upstream-role-unit":lambda m:next(x for x in m["artifacts"] if x["role"]=="joinery-parts").update(unit="mm"),
        "upstream-role-sha":lambda m:next(x for x in m["artifacts"] if x["role"]=="joinery-parts").update(sha256="a"*64),
        "upstream-role-size":lambda m:next(x for x in m["artifacts"] if x["role"]=="joinery-parts").update(size=32),
        "upstream-complexity":lambda m:m["measurements"]["complexity"].update(vertices=5),
        "upstream-native-assertion":lambda m:m["measurements"]["native"]["host"].update(volume_mm3=0),
        "upstream-aggregate-cap":lambda m:next(x for x in m["artifacts"] if x["role"]=="step").update(size=64<<20),
    }.items():
        yield(name,LINEAGE,with_json(data,manifest,edit),{})
    for role in ("native-cad","step"):
        changed = with_json(data,manifest,lambda m:next(x for x in m["artifacts"] if x["role"]==role).update(sha256="e"*64))
        yield("unapproved-"+role+"-identity","UNAPPROVED_CAD_MANIFEST",changed,
              {"cad_approval":digest(data[manifest])})
    for role in ("joinery-parts","joinery-mesh","joint-fit"):
        swapped = {**data,role:rows["cabinet"][role]}
        yield("swapped-approved-"+role,LINEAGE,swapped,{})
        yield("swapped-reapproved-"+role,GEOMETRY,with_json(swapped,role,
              set_field("concept_sha256",digest(data["concept"])),rebind=True),{})
    mats = (
        ("mesh-missing-triangle","joinery-mesh",lambda x:x["parts"][0]["triangles"].pop()),
        ("mesh-duplicate-triangle","joinery-mesh",lambda x:x["parts"][0]["triangles"].append(x["parts"][0]["triangles"][0])),
        ("mesh-reversed-winding","joinery-mesh",lambda x:x["parts"][0]["triangles"][0].reverse()),
        ("mesh-collapsed-triangle","joinery-mesh",lambda x:x["parts"][0]["triangles"].__setitem__(0,[0,0,0])),
        ("mesh-extra-vertex","joinery-mesh",lambda x:x["parts"][0]["vertices_um"].append([0,0,0])),
        ("mesh-arbitrary-triangle","joinery-mesh",lambda x:x["parts"][0]["vertices_um"][0].__setitem__(1,87)),
        ("mesh-mislabeled","joinery-mesh",lambda x:x["parts"][0].update(part_id="unrelated-id")),
        ("mesh-substituted-stock-box","joinery-mesh",lambda x:substitute_stock(x,data)),
        ("parts-cut-face","joinery-parts",lambda x:first_part_with_cut(x)["features"][0].update(face="t_mix")),
        ("parts-cut-depth","joinery-parts",lambda x:first_part_with_cut(x)["features"][0].update(depth_um=10)),
        ("parts-feature-id","joinery-parts",lambda x:first_part_with_cut(x)["features"][0].update(feature_id="foreign")),
        ("parts-stock-dimension","joinery-parts",lambda x:first_part_with_cut(x).update(stock_thickness_um=12222)),
        ("parts-finished-volume","joinery-parts",lambda x:first_part_with_cut(x).update(finished_volume_um3="123")),
        ("parts-finished-bounds","joinery-parts",lambda x:first_part_with_cut(x)["finished_bounds_um"].__setitem__(0,-10)),
        ("fit-altered-clearance","joint-fit",lambda x:x["joints"][0]["walls"]["high"].update(gap_um=10_000)),
        ("fit-altered-contact","joint-fit",lambda x:x["pairs"][0].update(finished_face_contact_area_um2=123)),
    )
    for name, role, edit in mats:
        yield(name,GEOMETRY,with_json(data,role,edit,rebind=True),{})
    nonjoinery = with_json(data,"concept",lambda x:first_part_with_cut(x)["features"][0].update(kind="bore"))
    nc = digest(nonjoinery["concept"])
    d = dict(nonjoinery)
    cm = json.loads(d[manifest])
    cm["concept_sha256"] = nc
    cm["inputs"][0].update(sha256=nc,size=len(d["concept"]))
    for r in ("joinery-parts","joinery-mesh","joint-fit"):
        doc = json.loads(d[r])
        doc["concept_sha256"] = nc
        d[r] = encode(doc)
        next(v for v in cm["artifacts"] if v["role"]==r).update(sha256=digest(d[r]),size=len(d[r]))
    d[manifest] = encode(cm)
    yield("reapproved-nonjoinery-bore",GEOMETRY,d,{})

def substitute_stock(doc,rows):
    host = first_part_with_cut(json.loads(rows["joinery-parts"]))
    b = host["stock_bounds_um"]
    x,y,z,X,Y,Z = b
    part = next(p for p in doc["parts"] if p["part_id"]==host["part_id"])
    part.update(vertices_um=[[x,y,z],[X,y,z],[X,Y,z],[x,Y,z],[x,y,Z],[X,y,Z],[X,Y,Z],[x,Y,Z]],
                triangles=[[0,2,1],[0,3,2],[0,1,5],[0,5,4],[1,2,6],[1,6,5],
                           [2,3,7],[2,7,6],[3,0,4],[3,4,7],[4,5,6],[4,6,7]])

def exercise(lane,rows,stock_root):
    specs = {(f"deny-{name}"):((2,"invalid_input",expect,0) if type(expect) is str else expect, data, kw)
             for name,expect,data,kw in case_specs(rows,stock_root)}
    freeze = {name:{"expected":expect,"required_result_marker":False}
              for name,(expect,data,kw) in specs.items()}
    dump(lane.root/"denial-expectations.json",freeze)
    observations = {}
    for name,(expect,data,kw) in specs.items():
        try:
            _,observations[name] = lane.run(name,data,expected=expect,**kw)
        except (ValueError,OSError,AssertionError,KeyError,subprocess.SubprocessError) as exc:
            observations[name] = {"status":"FAIL","detail":str(exc)[:2500],"expected":expect}
            print(name,"FAIL",str(exc)[:300],flush=True)
    bad = sum(x["status"]=="FAIL" for x in observations.values())
    dump(lane.root/"preworker.json",{"status":"FAIL" if bad else "PASS","failures":bad,
                                    "count":len(observations),"cases":observations})
    print(f"preworker matrix: {len(observations)-bad}/{len(observations)} passed",flush=True)
    return observations
