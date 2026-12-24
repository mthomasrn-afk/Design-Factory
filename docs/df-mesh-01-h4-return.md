# H4 — DF-MESH-01: Deterministic Mesh Engineering Integration

**Date:** 2026-12-24  
**Executor:** Instant — Design Factory engineering coordinator  
**Status:** FUNCTIONAL PASS_BOUNDED; mechanical solid clearance and redistribution acceptance HOLD  
**Branch:** `eval/df-mesh-01` (not merged or released)  
**Reference contract:** frozen Factory Contract Standard v1.0.0

## 1. Architectural disposition

Retain Trimesh as the mesh data, integrity and transform library, plus upstream FCL through python-fcl as the binary proximity/collision engine. Expose a single bounded JSON spec/JSON evidence Python CLI, `python -m design_factory.mesh_engineering spec.json --output report.json`. No duplicate collision geometry implementation is approved. FreeCAD remains separately available for parametric and solid engineering.

Pinned native test stack on CPython 3.11:
- Trimesh 5.2.6
- python-fcl 0.7.0.11
- NumPy 2.3.5
- SciPy 1.16.3 (observed required via Trimesh/FCL convexity path)
- Cython 3.3.2 (python-fcl runtime package dependency; independently pinned)

All version claims are for tested Python packages, not independent proof of the embedded FCL/CCD/OctoMap/Eigen binary source composition.

## 2. Native qualification

`https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51683446249`:
15 deterministic synthetic checks passed on Ubuntu 24.04 and Windows Server 2022, 30 successful platform-check executions. Checked known 1-unit separated boxes, face coplanar contact, edge tangency, partial overlap, complete containment, open mesh, degenerate face, nested rigid parent transforms, cycle rejection, three-part assembly, discrete pose variants, path security, mesh round trip and winding/watertight/vertex-weld instrumentation, repeated results. Negative cases classified fail closed, not deceptively certified clear.

`https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51683397897`:
D07 consumer replay of preserved exact candidate, original part-source acquisition and FCL engine. 4 sprockets and 68 links identified. 48 nearby sprocket/link pairs screened, 24 FCL collision flags, zero consumer runtime failures; physical penetration, acceptable tooth mating, 360-degree clearance and continuous articulation remain UNQUALIFIED. No Killdozer design changes made.

Wheel audit: https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51683622810 — 5 pinned wheels examined per native platform, 15/15 tests on each. Inventories contain wheel SHA-256, license-file SHA-256, metadata and native-library filenames (167 file entries Linux, 273 Windows; entries include extension modules, not necessarily 167/273 separate external libraries). Artifacts: [Linux wheel inventory](https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51683622810/artifacts/17807841652), [Windows wheel inventory](https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51683622810/artifacts/17806804864). Audit execution succeeded, but redistribution remains unapproved pending legal/source correspondence.

## 3. Capability matrix

| ID | Status | Engineering boundary |
|---|---|---|
| M01 | PASS_BOUNDED | STL tested, Trimesh native export demonstrated; other formats not all tested |
| M02 | PASS_BOUNDED | Triangles, AABB, degenerate faces and source hash; not a full self-intersection test |
| M03 | PASS_BOUNDED | Watertightness and consistent winding flagged; signed volume observed; not repair certification |
| M04 | PASS_BOUNDED | Rigid transformations and parent chains; nonrigid rejected |
| M05 | PASS_BOUNDED | AABB and upstream collision-manager indexing; no performance/cost bound |
| M06 | PASS_BOUNDED | FCL collision flags from synthetic + D07 official geometry |
| M07 | PASS_BOUNDED | Exactly separated synthetic box distance; contact and penetration not conflated |
| M08 | PARTIAL | Upstream contact-point samples recorded; exact physical contact localization unqualified |
| M09 | PASS_BOUNDED | All-pair 3-part synthetic assembly; limit 64 parts; no global clearance proof |
| M10 | PARTIAL | Independent sampled poses; no swept/continuous collision qualification |
| M11 | PARTIAL | Exact-coordinate duplicate vertex welding counted; general mesh repair not implemented |
| M12 | PASS_BOUNDED | Machine-readable JSON evidence with source digest, versions, units, tolerance, classifications |

All statuses are bounded to the implemented controls. An observed collision flag is a *candidate* interference, not demonstrated solid penetration; an open or degenerate mesh is indeterminate. Fully enclosed solids require an explicit containment guard because surface-only collision can miss them. AABB nesting alone does not prove actual containment.

## 4. Licensing / redistribution

**Primary package review:** Trimesh MIT; python-fcl BSD-3-Clause; NumPy BSD-3-Clause; SciPy BSD-3-Clause; Cython Apache-2.0.

**Native build-source *candidate* closure, not exact wheel correspondence:** upstream python-fcl dependency build scripts specify FCL v0.7.0 (BSD), libccd v2.1 (BSD), OctoMap v1.9.8 (New BSD library), Eigen v3.3.9 (primarily MPL-2.0). OctoMap's *octovis* viewer is GPL and is not necessary here; do not bundle it. Exact wheel binaries, compiled/linked components, included notices, vendored source and LGPL/GPL/MPL obligations require final per-platform audit before any binary redistribution. NumPy/SciPy wheels may contain further compiled third-party code. A BSD or MIT Python wrapper license is not sufficient evidence of permissive binary redistribution.

**Disposition:** pure source code of our bounded integration staged in the public evaluation branch; no third-party wheels, official LDraw geometry or compiled binary artifacts committed. Third-party binary redistribution NOT YET APPROVED. Use pinned PyPI wheel installation on runner for testing only. Preserve license/sources/notice manifests and wheel SHA-256 in generated short-retention evidence; no historical ZIP preservation required.

## 5. Residual gaps

- R01: Actual D07 contact point, localized surface geometry and physically reasonable mating tolerance remain unqualified.
- R02: Independent solid penetration/clearance oracle for open, touching, nested and complex LEGO parts not yet established.
- R03: Continuous sweep / all-phase articulation remains unqualified; discrete samples must not be represented as CCD.
- R04: Native wheel binary/license/corresponding-source closure awaits complete audited manifest for each platform.
- R05: End-to-end reproducible `--require-hashes`/offline wheelhouse not yet built (this trial uses exact package-version pins and binary-only installation).
- R06: More mesh formats, broadphase performance, large assemblies and full mesh repair remain bounded or unqualified.
- R07: Factory Contract Standard v1.0.0 mapping and independent acceptance evidence have not been independently signed off.
- R08: Numerical uncertainty for native FCL contact/penetration depth is not independently calibrated.

## 6. Inference efficiency

A single JSON call now performs mesh loading, transformed assembly screening, collision/distance checks, error classification and evidence generation without repeated LLM interpretation or AI-generated triangle intersection algorithms. This directly replaces model-generated geometric collision logic. No measured inference-token baseline or savings percentage exists; do not invent a quantified improvement.

## 7. Owner recommendation

**Conditional acceptance for the bounded Trimesh/FCL engineering evaluator, but HOLD on production merge, binary redistribution and any assertion of Killdozer physical or mechanical clearance.** The reusable architecture and native synthetic suite are qualified for evaluation only. Final owner review should require R04 evidence and deliberate disposition of R01/R02/R03.

## 8. D07 handoff

After owner acceptance, the Killdozer campaign may consume `evaluations/df-mesh-01/consumer_d07.py` with the existing frozen D07 MPD candidate and LDraw source cache, then read `df-mesh-01-d07-result.json`. Results label wheel and link indices, collision flag, distance, geometry integrity and source SHA-256. Treat flagged pairs as priority candidates for independent solid contact classification, not automatic geometry corrections. Retain the D07 original surface-crossing diagnostic as comparison only. Do not resume model design, BOM or construction until true mechanical clearance and mating constraints are independently demonstrated.

**No merge, production release, purchasing, or design modification authorized by this return.**
