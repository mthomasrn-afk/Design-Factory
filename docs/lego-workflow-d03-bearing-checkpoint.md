# Killdozer D03 — Bearing-axis geometry gate

## Verified evidence
- GitHub Actions run: https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51653671254 — **success**.
- Uses existing public `eval/lego-tools-upstream-a01` branch; no change to production main.
- B02 retained exactly four shaft references `3707.dat` and eight bearing brick references `3700.dat`.
- Official LDraw `3700.dat`: bore axis is local Z; peghole axis intersects local center `(0,10,0)`, not brick origin. See https://library.ldraw.org/parts/6755
- B02 has shaft centerline Y = -5 LDU, while bearing-hole Y = +5 LDU because bearing brick origin Y = -5 and bore center offset +10. Result: four shaft support tests FAIL, 10 LDU radial mismatch.
- B03 keeps the same brick-based architecture but moves eight provisional `3700.dat` origins to Y = -15, placing bore centerlines at Y = -5. Each of four axles has two distinct, axis-coincident support-brick holes within its 8L span.
- Regression checks confirm misplaced supports fail and B03 passes the **axis-only bearing test**; axes are also rechecked against the four sprockets.
- Generated MPD and structured geometry reports retained as short-lived GitHub Actions artifacts in the successful run.

## Strict qualification boundaries
- **B03 has passed only bearing / shaft / sprocket axis positioning.**
- Round Technic holes permit axle rotation in principle, but no evidence yet establishes bearing brick stud attachments, shaft retention, clearance inside the surrounding chassis, or actual ability to rotate freely.
- `57518.dat` tread hinge-pivot position and `57519.dat` sprocket tooth engagement remain **UNVERIFIED**, as do the blade mechanism, full-body geometry, collisions and assembly sequence.
- Digital qualification cannot imply physical load strength.
- The model is **NOT CONSTRUCTION-READY**. No shopping, seller comparisons, or purchase decision.

## Next bounded increment
1. Obtain authoritative geometry for 57518, including nested hinge subpart definitions, and verified sprocket engagement geometry for 57519.
2. Define explicit feature points and feature axes with pinned source identity.
3. Prove consecutive tread-link hinge coincidence and full closed-loop connectivity, then sprocket tooth/track clearance over representative positions.
4. Correct the model, preserving brick-built chassis and minimal Technic components; retain deterministic tests and negative fixtures.
