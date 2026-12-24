# LEGO workflow D04 — 57518 hinge feature rejection (2026-12-24)

**Status:** Successful execution of negative geometry qualification. **Model FAIL / NOT CONSTRUCTION-READY.**

## Grounded hinge feature data
- LDraw official part 57518 uses subpart `s/57518s01.dat` and symmetric copies of `s/57518s02.dat`.
- The `s/57518s02.dat` clip geometry includes a hinge interface centered near local z = -30 LDU, while the bar holder interface is centered near local z = 0. Hinge axis is along local X. These are *feature approximations* from actual LDraw primitives, not a full collision or tolerance model.
- Library source: https://library.ldraw.org/parts/19487 and https://library.ldraw.org/parts/19486
- Reusable script: `tools/lego_pipeline/track_hinge_validator.py` and negative/partial-positive regressions in `tools/lego_pipeline/test_track_hinge_validator.py`.
- Execute: `python3 tools/lego_pipeline/track_hinge_validator.py assembled.mpd --report hinge-report.json`

## Observed failure
- GitHub Actions run: https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51653888951
- Existing B03 candidate with 34 links per track, left and right.
- 34 sequential hinge joints per side checked with world/local feature transformations.
- Both tracks FAIL: 34/34 joints have incorrect bar-to-clip feature coincidence per side at 0.5-LDU tolerance.
- Minimum feature mismatch 2.000000 LDU; maximum approximately 9.898061 LDU.
- Prior uniform *center-to-center* spacing of 32 LDU was insufficient to establish a physically hinged track.
- Model remains NOT CONSTRUCTION-READY; previously passing axle/bearing centerline tests do not qualify complete chassis.

## Next design increment
1. Freeze current bad track as an explicit negative regression fixture.
2. Solve a new closed loop using 57518 hinge feature points, not part-origin centerlines, with both links' transforms and directional axis alignment.
3. Check segment-to-segment interference, real sprocket tooth contact/clearance at multiple rotations, chassis/sprocket bearing clearance and physical retention.
4. Accept a rebuilt track only when all mandatory feature and collision checks pass; otherwise preserve blocked status.

No purchase evaluation, no LPub3D presentation package, no full Technic chassis, no production merge.
