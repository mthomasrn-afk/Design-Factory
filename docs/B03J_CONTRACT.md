# B-03-J: practical woodworking joinery

The v5 **freecad.build-practical-joinery-assembly** operation writes editable
FreeCAD, STEP, practical parts, mesh and fit exchange, BOM, cutlist, machining
schedule, and nominal dimensioned SVG. Features are parametric stock and
cutter primitives linked by an editable history. The v6
**blender.render-practical-joinery-assembly** operation stages the exact v5
practical concept, separately approved v5 result manifest, parts, mesh and fit.
It emits assembled and separated editable Blender scenes, two RGB PNGs and
scene settings. The result marker is written last as in predecessor routes.
The v1–v4 schemas, engineering contracts and native geometries are unchanged.
No automatic migration or alias. No new dependency on a Python package or
separately distributed native library; use the pinned existing toolchain
(Ubuntu 24.04 x64, FreeCAD 26.3.0, Blender 4.5.17 LTS).

## Geometry and fit semantics

- Stock and nominal features use integer micrometres on a 10 µm input grid.
  Circular diameters use 20 µm increments. Face coordinates (u,v) follow
  the remaining local L/W/T axes in that order. Depth is inward. Flat-bottom
  blind and truly through drills are distinct. In a hole grid each column
  advances local u and each row advances v, and both pitch and count are
  explicit. Countersinks use a 90° truncated cone followed by a pilot.
- Mortises have square corners; the straight integral tenon leaves four
  shoulders. Cross-grain half-laps use opposed thickness cuts. The one
  admitted signed stock transform (L→+Y, W→−X, T→+Z) is proper and specific
  to half-lap participants. Dowel joints declare opposed round blind holes
  and an explicit nominal cylindrical wooden pin. Gap/engagement are derived
  in world coordinates; zero nominal fit does not mean strength or assembly
  feasibility. Unrelated raw stock overlap and unintended pin intersection
  fail closed. Geometry contacts are not structural/adhesive properties.
- The machining schedule documents feature datums, shapes and nominal tool
  capacity; neither it nor the detail sheet is a safe cutting plan. Tool
  access, jigs, feeds, actual tolerances, moisture, deflection, anchoring and
  strength are not assessed. No metalworking, threads, arbitrary angles,
  dovetails, arbitrary toolpaths, stock optimizer, bandsaw/profile cuts,
  structural certification, or mixed-domain input.
- Separate native reopen checks all FreeCAD stages and final STEP against
  native reference geometry, surface descriptors plus linear/volume bounds,
  and checks geometry of nominal fits. For rectilinear features exact
  integer/rational calculations bind the volumes. The exact analytic volume
  of curved features is symbolic a+bπ; it is not replaced by the faceted
  mesh volume.
- The tessellated proxy stores canonical integer micrometre vertices, oriented
  triangles and analytic patch ranges. It has a 50 µm capped chord allowance
  and separately computed exact rational signed volume with a conservative
  geometric difference bound. V6 independently checks all lineage and
  certified patch data before launching Blender; the native verifier checks
  transfer to 5 µm (5 µm is not CAD mesh chord tolerance). FreeCAD stays the
  dimensional authority; Blender does not reopen FCStd/STEP or feed back new
  geometry. Grid separation is just visual arrangement, not a disassembly
  path. Thin/occluded features may require rotating/selecting the object in
  the Blender scene; 480×360 CPU previews cannot show every feature clearly.

## Reproduce

All supplied examples are synthetic. Existing CI pins the official tool
packages by SHA-256. These are independent test fixtures, not permission to
auto-approve another person's source.

    python3 -B -m unittest discover -s tests -v
    python3 -B ci/schema_practical.py
    python3 -B ci/qualify_practical.py /absolute/fresh-evidence --freecad-python /absolute/freecad-python --freecad-lib /absolute/freecad-lib --blender /absolute/blender

The six positive fixture families cover the listed woodworking forms, followed
by an input-order repeat and denials. Use the lane-generated v5/v6 tasks in
the evidence as working examples. For real work, obtain separately approved
digests before invoking the exact public CLI, never copying approvals from an
untrusted task:

    python3 -B -m design_factory run --task task.json --input-root /absolute/input --output-root /absolute/output --approved-concept APPROVED_SHA --freecad-python /absolute/freecad-python --freecad-lib /absolute/freecad-lib
    python3 -B -m design_factory run --task task.json --input-root /absolute/visualization-input --output-root /absolute/visualization-output --approved-concept APPROVED_SHA --approved-cad-manifest APPROVED_V5_SHA --blender /absolute/blender

Use disjoint canonical roots; populate the five v6 inputs per its schema and
fresh task ID. Worker limits per route remain 1–90 seconds, 256–6144 MiB
and 1–64 MiB final artifacts; normative input caps and geometry caps are
enforced separately. A successful CAD/Blender installation on Windows/macOS
is not established here. Unchanged GPL-3.0-or-later licensing and NOTICE;
no native binaries are redistributed.
