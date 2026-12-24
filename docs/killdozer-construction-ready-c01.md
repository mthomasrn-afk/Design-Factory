# Killdozer LEGO model — construction-ready acceptance contract (C01)

Status: **REQUIREMENTS FROZEN / ENGINEERING NOT ACCEPTED**

## Objective
Deliver a genuine-LEGO, brick-built Killdozer model that is mechanically plausible, digitally validated to high confidence, and reproducible from exact construction documents. Existing Phase 3/4 prototypes are **not** accepted as buildable. Do not confuse parser/rendering success with geometry or mechanical acceptance.

## Mandatory final deliverables
1. **Editable canonical model:** complete LDraw MPD with all submodels, correct parts and colors, plus importable BrickLink Studio model where tooling permits. Freeze file hashes and version.
2. **Blueprints:** PDF dimensioned orthographic front, side, plan, and isometric views; overall measurements in inches; track, axle, and blade assembly drawings with relevant interfaces, offsets, parts IDs and actuation limits. Must match frozen canonical model.
3. **Construction instructions:** illustrated step-by-step PDF in buildable order, numbered subassemblies and steps, part callouts/quantities per step, orientation cues, track closing and blade pivot installation. Every BOM part must appear in assembly instructions, with legitimate optional spares labeled.
4. **Shopping parts inventory:** CSV plus readable PDF, exact LEGO design IDs, colors, quantities, condition-independent descriptions, and cross-reference to assemblies. An itemized inventory is a *parts shopping list*, not approval to purchase; prices and seller sourcing are expressly out of scope until model acceptance.
5. **Validation evidence:** reproducible deterministic command, pinned part library/version and identities, machine-readable checks, rendered viewpoints, model-to-BOM-to-instructions reconciliation, defect and residual-risk list.

## Physical architecture constraints
- Conventional LEGO brick-and-plate chassis and armored shell.
- Minimum necessary LEGO Technic axle/bearing/pin/hinge elements only; **no default Technic frame**.
- Two independently rolling tread loops and manually positioned blade, with a mechanism that holds the blade at selected positions.
- Genuine LEGO parts only; no cutting/gluing/drilling; no power, motors or functional weapon mechanism.
- Original hard purchase ceiling remains $250 all-in when purchasing is eventually considered, but **no prices or purchase advice until final design acceptance**.

## Mandatory deterministic design gates
A. **Part existence and provenance:** every part ID and color resolves to an authoritative pinned parts catalog; model/library version hashes recorded. No missing subfiles.
B. **Connectivity:** each brick or structure is attached by validated stud-tube, axle-hole, pin-hole, or hinge mating geometry; component graph connected except intentional articulations.
C. **Tracks:** verified hinge pivot locations and pitch from part geometry; successive links mate under allowable rotation and close without forcing; sprocket position, tooth engagement and bearing support verified. Compare swept motion to clearance geometry.
D. **Blade:** secure pivot(s), repeatable manually adjustable range, position-retention solution, no interference across selected operating angles.
E. **Collision and assembly:** detect unintended solid-volume intersections, verify deliberate snug fits, check accessible assembly order and free motion. Use real part geometry, not bounding boxes alone.
F. **Structure:** reasoned chassis rigidity and anchor/bracing review. Digital checks cannot guarantee physical durability; list residual physical uncertainties.
G. **Document reconciliation:** canonical MPD, bill of materials and instruction steps agree exactly; generated views and dimensions refer to same frozen revision.

**Gate outcomes:** PASS, FAIL, or UNVERIFIED; only PASS against evidence counts as closure. Unimplemented tests are UNVERIFIED, never PASS. Cosmetic CAD success is insufficient. At any FAIL or UNVERIFIED mandatory gate, model remains **NOT CONSTRUCTION-READY**.

## Workflow scope
Build/repair chassis and track first, then blade, then armor, then finalize model, blueprint, BOM and instructions. Do not commence seller price comparisons or purchasing until model and documents pass all digitally verifiable gates. Preserve residual physical-test caveat; user has expressly accepted digital high confidence rather than a physical guarantee.

Do not merge this experimental branch to main without a separate production acceptance review. No new external binaries distributed under Option A.
