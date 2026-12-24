# D06 — Sprocket tooth-phase proxy (mechanical acceptance still BLOCKED)

## Outcome
GitHub Actions: https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51672722038
Branch: `eval/lego-tools-upstream-a01`, not main.
Tool: `tools/lego_pipeline/sprocket_phase_d06.py`.
Corrector: `evaluations/lego-a01/phase_sprockets_d06.py`.

D05 uses 30 LDU nominal hinge feature spacing, 34 links/track and 10-tooth wheel candidate with nominal 36-degree tooth cadence. Official LDraw 57519.dat places s/57519s01.dat at repeated angular stations; s/57519s01.dat contains the outer tooth surface near local +Y with radius roughly 51 LDU. This is a **feature proxy**, not physical contact proof.

A deterministic regression checks the wheel's angular phase against five tread hinge chords wrapping each half-wheel:
- Original wheel phase: FAIL this phase proxy.
- D06: rotate all four 57519 wheels and four matching keyed 3707 axle frames together **+18°** around common world Z to preserve their relative angular mounting. D06: PASS phase proxy in negative/positive test.
- D05 hinge feature coincidence and axle/bearing axes are run again unchanged by the angular phase adjustment.
- Corrected MPD, phase, hinge, axle, bearing reports are produced by the reusable GitHub workflow and retained temporarily as CI artifacts.

## Limitations
This is a **necessary geometric diagnostic, not validated sprocket meshing**. The modeled reference radius is not a verified contact tolerance. No 3D solid-to-solid swept collision test was performed. The following remain UNVERIFIED:
- true tooth geometry into the links' openings, correct real-world shaft/hole cross-sectional fit,
- no interference or chain derailment throughout full motion,
- tension, physical stud connectivity, shaft retention, chassis clearance,
- blade mechanism and documented construction process.

**Do not issue construction-ready status, blueprints, finalized inventory or instructions.** Purchasing remains out of scope until a complete digitally accepted model is available.

## Next single mechanical gate
Compute 57519/57518 **three-dimensional solid clearance and swept mesh** from an exact, pinned official LDraw part library (triangulate primitive dependencies). Sample wheel phases and articulated track configurations; classify intentionally meshing contacts versus unintended intersections. If the solid geometry/kinematic test cannot be made reliable, return explicit blocker instead of manufacturing a PASS.

## Sources
- https://library.ldraw.org/parts/10301
- https://library.ldraw.org/parts/19488
- https://www.bricklink.com/v2/catalog/catalogitem.page?P=57519
