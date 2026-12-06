# Straight angled woodworking and dovetails

Design Factory 0.8 adds freecad.build-angled-woodworking-assembly (task and result v7) and
blender.render-angled-woodworking-assembly (v8). The v1–v6 model routes remain usable.
Measurement request/receipt v2 adds only v7; v1 retains its existing targets and schema.

## Geometry contracts

Approved input lengths use integer micrometres on a 10 µm grid. Native FreeCAD uses
millimetres; Blender receives a quantized planar mesh in metres. A Blender mesh,
SVG or measurement label must never be used to reconstruct the approved geometry.

* **Polygon frames:** regular triangle, square, hexagon or octagon, or 3–12 counterclockwise
  strictly convex explicit points. A regular frame starts in the +X direction and an
  explicit frame starts at its lexicographic minimum point. Members share width and
  thickness. The inset must remain strictly convex. Nominal miters share exact seams;
  there is no automatic repositioning or allowance.
* **Straight stock:** 1–16 nonoverlapping raw blanks. Both end planes use intercepts at the
  two transverse datums. Per board the end-plane family is miter or bevel, never both.
  Signed angles are off square in the declared geometry reference, not saw settings.
* **Through dovetails:** two orthogonal blanks with 1–8 equally spaced tails. The reduced
  slope is measured per flank. Positive clearance expands each socket flank in the y
  direction; normal clearance is separately reported. Pin webs and tail bands must
  remain above the declared minima at root and tip. Machining rows describe the
  actual waste-slot widths at each end, not the retained tail widths. Outer
  waste slots have one sloped flank; inner waste slots have two. The reported
  geometric flank angle is the nominal slope magnitude, not a machine setting;
  pitch refers to the tail-center spacing (zero for a single centered tail).

Exact values are reduced rational pairs. Irrational lengths and angles retain
directed rational intervals and source pointers, never rounded CAD drivers.
Regular closure is symbolic; explicit offsets share exact construction identities
and independently evaluated supporting half-planes. Neither native nor displayed
geometry certifies physical tolerances, machine suitability, safe setup, strength,
print scale or assembly path. There is no compound or angle-driven cut, concave
frame, half-blind/sliding dovetail, bandsaw, stock optimizer or mechanical machining.

## Run v7/v8

Synthetic designs A01–A10 are in examples/angled/. Use the corresponding closed
task-v7 or task-v8 schema under schemas/. Independently review the actual input
hash. Put it in the task and separately pass that hash to the CLI. Use disjoint
canonical roots and make a new task ID each time.

    python3 -B -m design_factory run --task task.json --input-root /absolute/input --output-root /absolute/output --approved-concept REVIEWED_SHA --freecad-python /absolute/freecad-python --freecad-lib /absolute/freecad-library

The CAD result binds FCStd, STEP, planar parts/fit/mesh JSON, BOM, cutlist,
machining CSV and passive SVG. Quantity cells use canonical µm, µm³ or degrees
according to column. FreeCAD history keeps editable stock boxes, native sketch
line segments with linked endpoints, native extrusions and linked cuts. Edits in
a separate native copy do not change the canonical input. For a changed design,
regenerate a separately approved result.

V8 stages only the concept, approved v7 result manifest and three angled
exchange files, not FCStd/STEP. Use the v8 task schema and the same run
command with --approved-cad-manifest REVIEWED_RESULT_SHA --blender /absolute/blender.
The 480×360 CPU renders are functional previews of the editable scenes.
The separation grid is not a physical disassembly path.

## Measurements

Run python3 -B -m design_factory.units capabilities-v2 to discover the additive
measurement requests. Use the v2 normalize/present schemas, target CAD operation
above and target task schema 7. Exact mode requires no rounding. Nearest-grid mode
requires a deliberate error budget and a separate approval of the resulting
complete normalized design before using v7. Angles are derived, not input.
Nominal lumber labels never imply actual dimensions.

Profiles are metric, inch-fraction, inch-decimal, dual-fraction and dual-decimal.
Presentation binds independently approved source bytes and complete measurement
inventory; SVG/viewBox geometry remains unchanged. Its separate legend
and ledger distinguish approximate display from analytic geometry. Nonzero
values displayed as zero have a retained reference value. Display never changes fit.

## Reproduce

Use the existing source workflow's pinned Ubuntu 24.04 x64, FreeCAD 26.3.0 and
Blender 4.5.17 LTS setup and ci/native-packages.lock. No new/native dependency or
bundled binary; no Windows/macOS qualification is claimed.

    python3 -B -m unittest discover -s tests -v
    python3 -B ci/schema_angled.py
    python3 -B ci/schema_angled_measurement.py
    python3 -B ci/qualify_angled.py /absolute/fresh-evidence --freecad-python /absolute/freecad-python --freecad-lib /absolute/freecad-library --blender /absolute/blender

Use source-controlled fixtures and isolated evidence directories. A completed
lane retains independently replayable arithmetic, native receipts, scratch
edits, equivalent inputs, presentation and resource measurements.
