# Killdozer D07 — Actual LDraw mesh surface-crossing assessment

**Status:** Source acquisition and bounded surface-crossing diagnostic **EXECUTED**; **track clearance NOT QUALIFIED**. The current D06 layout must not be accepted for construction.

## Evidence
- GitHub Actions job: https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51676473465 (success at executing the diagnostic).
- Official source: https://library.ldraw.org/library/official/parts/57519.dat
- Official 57519.dat contains **20 mirrored s/57519s01 subpart instances forming ten angular tooth stations** (two mirrored half-sectors at each station). An initial hypothesis that the 20 instances represented two staggered ten-tooth rings was **incorrect**, and was caught by a negative source audit; corrected against the actual official source before running geometry.
- Source integrity: 5 principal official part/subpart files SHA-256 recorded, 64 dependency source files resolved in all during the 3D probe; 3D triangulation expanded 57519 to **8,828 triangles** and 57518 to **1,332 triangles**. Source digests are recorded in the generated D07 report.
- The geometry code works on **actual full triangle surfaces**, including recursively resolved official subpart and primitive transforms, not only schematic 30-LDU hinge points.
- Two representative sprockets (one per track) were sampled at the current static D06 pose.
- Each sample reached the early-stop criterion of **25 strict transverse triangle-surface crossings** after only the first nearby tread. At each sample, 158 broad-phase candidate triangle pairs were examined before cutoff.
- Result on both sides: `POTENTIAL_INTERFERENCE`. **Not a full penetration certificate:** triangle surface crossings alone are insufficient for watertight-solid/tolerance conclusions; intended mating geometry, numerical tolerances and continuous articulation have not been resolved.
- Diagnostic scripts:
  - `tools/lego_pipeline/source_geometry_d07.py`
  - `tools/lego_pipeline/mesh_clearance_d07.py`
  - `tools/lego_pipeline/test_mesh_clearance_d07.py`
- Evidence `d07-surface-probe.json`, `official-geometry-d07.json`, MPD candidates and exact part-source files are retained in the successful workflow's short-retention GitHub artifact. The source acquisition code is committed for repeated execution.

## Acceptance judgment
- Source / geometry loading: PASS within current evaluated scope.
- Tread hinge point coincidence: PASS from prior tests, but does not certify real mating.
- Axle and bearing axis alignment: PASS from prior tests, not mechanical anchorage.
- Actual three-dimensional sprocket/tread interference: **UNVERIFIED, with detected potential intersection**.
- All-phase rotation, full four-wheel coverage, contact physics, shaft retention, chassis attachment, tension: UNVERIFIED.
- Finished design, blueprints, full BOM and instructions: NOT READY. No purchasing.

## Bounded correction to perform next
1. Localize exact crossing events by link index, wheel triangle and 3D coordinates; eliminate the current early stop after first tread via per-link caps and sampling all arc links.
2. Identify whether each crossing corresponds to impossible solid penetration or a candidate intended contact near nominal mating boundaries; use watertightness/solid classification or conservative gap measurements to avoid false positives.
3. Correct sprocket radius/phase or tread profile pose only when demonstrated by full geometric evidence; retain current D06 layout as regression negative candidate.
4. Test representative angular phases and independent motion before acceptance.

Conventional brick chassis and minimum Technic mechanisms remain unchanged. Public GitHub runners; no production merge or purchasing.
