# DF-MESH-01 — bounded evaluation, NOT accepted

Branch: `eval/df-mesh-01`. Frozen Factory Contract Standard v1.0.0 applies.
Upstream: Trimesh 5.2.6 (MIT), python-fcl 0.7.0.11 (BSD-3-Clause), NumPy 2.3.5 (BSD-3-Clause), SciPy 1.16.3 (BSD-3-Clause), Cython 3.3.2 (Apache-2.0); wheel-native license obligations remain under review.
Other native FCL components (FCL, CCD, OctoMap, Eigen and their wheel contents) have NOT been approved for redistribution. CI installs PyPI wheels temporarily; no wheels or third-party parts are committed.

## Architectural scope
- `design_factory.mesh_engineering` is a small deterministic JSON-in/JSON-out façade.
- Trimesh handles input, export-capable geometry, watertight/winding checks, rigid transforms and bounds.
- FCL through Trimesh CollisionManager handles collision flags, sampled contact points, and minimum separations.
- A Boolean collision is **not** a qualified penetration certificate. Tangency, coplanar contact and overlap may require richer geometry/physical acceptance.
- Open or degenerate meshes are **INDETERMINATE**, not accepted as clear.
- Representative rigid poses are discrete; continuous motion remains unqualified.
- Units and tolerance are explicit; reported numerical distance uses model units.
- No third-party redistributable binary artifact is included in this branch.

## Input
```json
{"unit":"mm","tolerance":0.00001,"parts":[{"id":"a","file":"a.stl"},{"id":"b","file":"b.stl","transform":[[1,0,0,3],[0,1,0,0],[0,0,1,0],[0,0,0,1]]}]}
```
Run `python -m design_factory.mesh_engineering input.json --output evidence.json`.
Relative mesh paths are resolved against the input JSON directory; paths cannot escape it.

## Qualification boundaries
M01-M05 and M12: 15 bounded deterministic fixture tests on both Windows and Linux, not exhaustive.
M06-M09: FCL-backed fixtures and D07 real-world consumer, no independently qualified penetration depth; whole assembly all-pairs baseline, not optimized broad phase.
M10: representative poses can be passed as separate inputs; no mechanism dynamics or continuous certification.
M11: explicit exact-coordinate vertex welding with counts; other geometry repair and modification validation NOT IMPLEMENTED.

Outstanding controls: comprehensive numerical contact-depth qualification, self-intersecting and malformed meshes beyond tested cases, large assembly scale, independently verified solid penetration and continuous collision, exact binary dependency and corresponding-source obligations.
Do not merge or publish this branch to production before owner acceptance.

## Qualifying evidence
- Windows/Linux synthetic: https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51683446249 — 15/15 per OS.
- D07 FCL replay: https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51683397897 — 4 wheels, 68 tread links, 48 nearby pairs, 24 FCL collision flags, 0 runtime errors; no clearance certificate.
- Consolidated owner-gated return: `docs/df-mesh-01-h4-return.md`.
