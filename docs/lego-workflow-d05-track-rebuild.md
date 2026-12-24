# D05 — Hinge-constrained track reconstruction

**Design status: CANDIDATE / NOT CONSTRUCTION-READY.**

## Motivation and confirmed problem
D04 rejected both provisional 34-link loops: 34/34 hinge feature joints failed per side, maximum error about 9.898 LDU. The old 32-LDU center-origin spacing is not the same as the 57518 feature separation.

## Candidate solution
- Use a 30-LDU tread bar-to-clip feature interval (from official 57518 component geometry). Keep 34 treads on each side.
- Use the catalog's 10-tooth description of 57519 to propose **five chord intervals per 180-degree sprocket half**; this angular partition remains a *hypothesis* until real tooth engagement geometry is tested.
- With a 30-LDU chord pitch and 10-tooth interval angle of 36 degrees, derived centerline radius is `R = 30 / (2 sin(π/10)) = 48.5410196625 LDU`.
- Allocate 12 intervals per straight run (360 LDU center separation, wheel centers X = ±180), and five intervals per half sprocket. Loop: 12+5+12+5 = 34 identical 30-LDU links.
- Generate each link transform from successive world hinge coordinates so local bar (0,0,0) and clip (0,0,-30) coincide with the next link's bar within numerical precision.
- Shift the four sprockets, four axles and eight bearing-brick support origins from X = ±192 to ±180; preserve the previously qualified Y/Z centerline relationships.
- Preserve conventional brick/plate chassis and minimally necessary Technic elements. **Sprocket wheel radial/tooth fit and 57518 mating collision remain unqualified.**

## Reproducible commands
`python3 evaluations/lego-a01/test_rebuild_track_d05.py`
`python3 evaluations/lego-a01/rebuild_track_d05.py b03-bearing-centered.mpd d05-loop-candidate.mpd`
`python3 tools/lego_pipeline/track_hinge_validator.py d05-loop-candidate.mpd --report d05-hinges.json`
`python3 tools/lego_pipeline/axis_validator.py d05-loop-candidate.mpd`
`python3 tools/lego_pipeline/bearing_validator.py d05-loop-candidate.mpd`

GitHub [D05 geometric check run 51654153316](https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51654153316) succeeded:
- D04 original loop was correctly rejected.
- D05: two 34-link loops, 34 joints each, **zero hinge-feature mismatch** under current feature model.
- Previously validated four axle/sprocket and eight axle/bearing **axis checks** remain passing.
- Exact D05 MPD and structured reports retained in workflow artifacts (short retention); this script provides regeneration after expiry.

## Remaining blockers
- Current part feature points are simplified authoritative-shape-derived locations and do not prove mechanical clip deformation/tolerance. The loop must be checked against full pinned collision geometry.
- Wheel radius/phase/tooth geometry and true mesh are UNVERIFIED. Ten-tooth symmetry alone is not a tooth-contact test.
- Tread swept-clearance motion, bracing/shaft retention, chassis stud connectivity, blade mechanism, full assembly sequencing, structural quality and complete instructions UNVERIFIED.
- No model acceptance and **no purchasing**.

## Next
Add **real wheel-to-track tooth geometry**, minimum interference tests through representative phases, and proper chassis bearing-brick stud connections. Repair the D05 candidate as needed rather than relaxing validation tolerances.
