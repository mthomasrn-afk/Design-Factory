# Killdozer D02 — Real axle-axis validation and correction

**Observed outcome:** deterministic shaft-axis test established a genuine placement defect in the provisional Phase 4 support study, then a minimal correction passed that specific test. **The LEGO model is NOT CONSTRUCTION-READY.**

## Authoritative part-specific geometry
- Official LDraw 3707.dat (8L Technic axle) has its shaft longitudinal axis along the **local X** axis (e.g. endpoints at X = ±80 LDU).
- Official LDraw 57519.dat (large tread sprocket) contains an axle hole along **local Z**, with axial features at Z = ±10 LDU.
- Model references are evaluated with the actual chain of LDraw submodel transforms, not per-subassembly local coordinates.
- Sources (CC BY 4.0; upstream parts are not included in our repo):
  - https://library.ldraw.org/parts/6767
  - https://library.ldraw.org/parts/10301

## Regression evidence
- GitHub Actions run [51653289937](https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51653289937): known-bad support study rejected.
- The uncorrected model has all four axles **perpendicular** to their respective sprocket bore axes (parallel cosine 0.0). The axles are also 40 LDU off the sprocket centerlines. All four axle checks FAIL.
- GitHub Actions run [51653371891](https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51653371891): new B02 orientation correction passed all four axle-to-sprocket **axis** checks. Shaft local X rotated onto world Z, preserving shaft position inboard of the sprockets by 40 LDU, within the nominal 8L axle half-length of 80 LDU.
- This is a **single-constraint correction**, not comprehensive physical design qualification.
- Repeatable commands: run `tools/lego_pipeline/test_axis_validator.py`; use `evaluations/lego-a01/brick_support_b01.py` then `evaluations/lego-a01/align_axles_b02.py`, and `tools/lego_pipeline/axis_validator.py`. The workflow retains the candidate MPD and JSON reports in its ephemeral CI artifacts.

## Outstanding mandatory blockers
- Confirm Technic 3700 hole center and axis against official part definition and actual B02 coordinates. A visually plausible bearing brick is not evidence of an aligned shaft.
- Validate tread hinge-to-hinge pitch and connector envelope for 57518, complete loop closure and sprocket tooth engagement.
- Validate chassis brick connectivity, shaft retention, shaft/bracket collisions, and realistic rotation clearances.
- Replace blade placeholder with mechanically justified adjustable/position-retaining linkage; only then complete body.

## Scope
Conventional brick chassis, minimal Technic mechanisms, no purchasing or price analysis, no production merge. Source and test are stored in the evaluation branch and suitable for reuse in future LEGO models.
