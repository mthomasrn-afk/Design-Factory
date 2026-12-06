# B-03-V: Woodworking Joinery Visualization

**Contract:** v4 task/result, scene metadata v1. CPython 3.10+ stdlib front door,
Linux x64; Blender 4.5.17 LTS is the pinned visualizer. FreeCAD 26.3.0 supplies
the independently approved v3 woodworking exchange. The visualizer does not
launch FreeCAD, reopen its native or STEP files, or change its concept/CAD.
It checks upstream assertions against the independent rectilinear oracle.
SHA-256 gives byte identity, not proof of writer or operator approval.

| Route | Domain admission |
|---|---|
| v1 FreeCAD/Blender table | Existing table contract, unchanged |
| v2 FreeCAD/Blender stock assembly | Existing general stock box contract, unchanged |
| v3 FreeCAD joinery assembly | Existing woodworking contract, unchanged |
| v4 Blender joinery visualization | Woodworking only; exact v3 joinery source and five verified input roles below |
| Mechanical machining or mixed-domain assembly | Unsupported |

Exact operation and schema control dispatch; no inferred route, generic mesh
fallback or global domain switch. Existing contract source, schemas and native
workers remain unchanged. The new preflight uses the existing joinery parser,
oracle and v3 metric assessment. The producer reuses only existing Blender
render/studio/material helpers; the independent verifier reuses the native
reopen, studio, palette and pixel checks, not the stock box oracle, radial
layout or producer implementation.

| Input role | Limit |
|---|---:|
| concept | 64 KiB |
| cad-manifest | 2 MiB |
| joinery-parts | 1 MiB |
| joinery-mesh | 4 MiB |
| joint-fit | 1 MiB |

The exact v4 task has unit `um`; all inputs are distinct, regular, single-link
files under an owned canonical input root. Supply trusted `--approved-concept`
and `--approved-cad-manifest` SHA-256 values separately. The v3 manifest,
source and each canonical exchange must agree. Native-CAD, STEP, and v3 task
identities are upstream assertions carried in the trace, not file inputs to
this operation. Task, source files, staged copies, normalized worker inputs,
and generated artifacts are verified across native processes. Existing
time/memory/artifact limits and no-clobber commit are used; success marker last.

## A synthetic cabinet, start to finish

Follow the v3 cabinet example in the [README](../README.md#b-03-nominal-woodworking-joinery)
on pinned tools. Review the resulting v3 manifest and proof, independently
adopt its hash, and set `cad` to its completed directory. The variable `work`
below is that example's scratch root. Commands assume you are in the source
root and have reviewed the synthetic concept and manifest. For other work use
approval digests from trusted context, not automatic approval of presented bytes.

```sh
cad="$work/out/joinery-cabinet"
mkdir "$work/vis-in" "$work/vis-out"
cp "$work/in/concept.json" "$work/vis-in/concept.json"
cp "$cad/result.json" "$work/vis-in/cad-result.json"
cp "$cad/"{joinery-parts,joinery-mesh,joint-fit}.json "$work/vis-in/"
# Enter the independently reviewed v3 result SHA-256 here.
: "${APPROVED_CAD_SHA256:?set the reviewed v3 manifest SHA-256}"
python3 -B - "$work/vis-in" "$approved" <<'PY'
from pathlib import Path
from hashlib import sha256
import sys, json
from design_factory.joinery_scene import OP, OUTPUTS
root=Path(sys.argv[1])
paths={"concept":"concept.json","cad-manifest":"cad-result.json",
       **{k:k+".json" for k in ("joinery-parts","joinery-mesh","joint-fit")}}
inputs=[dict(role=k,path=p,sha256=sha256((root/p).read_bytes()).hexdigest())
        for k,p in paths.items()]
task=dict(schema_version=4,task_id="cabinet-views",operation=OP,concept_sha256=sys.argv[2],
          inputs=inputs,parameters=dict(unit="um"),outputs=list(OUTPUTS),
          limits=dict(seconds=90,memory_mib=6144,artifact_mib=64))
with (root/"task.json").open("x") as f:
    json.dump(task,f)
PY
python3 -B -m design_factory run --task task.json --input-root "$work/vis-in" \
  --output-root "$work/vis-out" --approved-concept "$approved" \
  --approved-cad-manifest "$APPROVED_CAD_SHA256" --blender /absolute/approved/blender
```

Open `assembled.blend` or `exploded.blend` in Blender. Select `part__<id>`
and inspect its `joinery_part` custom property for machining records, joint IDs
and shifts. The local vertices are centred about the raw-stock midpoint (on
a 5 µm grid) and scaled from micrometres to metres. Each native object has
identity rotation and scale; axis permutation is already baked into the
source coordinates. The separated layout uses a lexical ordering and an XY
grid, min Z alignment and a gap of at least 1 mm or 5% of max stock extent
rounded up to 10 µm. You can rotate the view and isolate a board to inspect
otherwise hidden features. Edit copies, not the verified deliverables.
No physical fit, fabrication, strengths or actual collision-free disassembly
path is certified; no all-part visibility promise at 480×360. Blender output
is not a source of new CAD dimensions.

Five deliverables: `assembled.blend`, `assembled.png`, `exploded.blend`,
`exploded.png`, `scene.json`. The v4 result lists exact hashes, the 13 frozen
checks, the bounded producer/verifier process records and native observations.
Numerical world-coordinate bound is 0.005 mm, not fabrication tolerance;
volume proof combines exact source with a conservative measured-coordinate
error bound. Separate native reopen verifies oriented mesh topology, identities,
unit/transform and grid invariants, camera framing, actual RGB PNGs against an
independent rerender, and scratch copies with a camera move and one part inverse
translation. See the included standalone schemas. They express structural
bounds; role uniqueness, canonical paths, strict JSON types, trusted approvals,
native limits and geometry are further checked by the CLI.

For synthetic qualification, reuse the pinned workflow's existing B-03 outputs:
`python3 -B ci/qualify_joinery_scene.py /absolute/new-visual-evidence --joinery-root /absolute/joinery-evidence --blender /absolute/blender`.
Pass `--stock-root /absolute/fresh-stock-cad` for the v2 cross-route denial.
Existing workflows keep their predecessor checks. No external assets, Python
dependencies, native binaries or local Windows/macOS qualification.
