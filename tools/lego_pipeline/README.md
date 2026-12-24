# Reusable LEGO build workflow v0.1

**Goal:** independently reproduce the generation-to-validation-to-documentation process for LEGO builds, including Killdozer. Current status is **intake-only**: it does not qualify a construction design.

## Source of truth
- An LDraw MPD is the canonical build source. Freeze its exact SHA-256 and required part-library revision.
- Model components and subassemblies must be versioned; generators and tools are pinned and independently provisioned.
- Do not overwrite or silently replace earlier acceptance evidence.

## Stage gates
| Stage | Expected input | Required evidence | Current capability |
| --- | --- | --- | --- |
| S0 intake | MPD | parse, submodel recursion, provisional piece/color counts, digest | IMPLEMENTED |
| S1 part catalog | MPD and pinned official LDraw parts | identity/color support, licenses, dependency closure | UNVERIFIED |
| S2 physical geometry | real part solids and connection metadata | studs/pins/hinges, sprocket mesh, sweep/collision, chassis | UNVERIFIED |
| S3 mechanisms | verified geometry | free tracks, axle bearings, blade positions/retention | UNVERIFIED |
| S4 construction plan | verified assemblies | feasible build order, accessibility, count reconciliation | UNVERIFIED |
| S5 documentation | frozen accepted MPD | dimensioned drawings, inventory CSV/PDF, illustrated instructions PDF | UNVERIFIED |
| S6 final review | signed exact frozen deliverables | complete evidence register with residual physical caveat | UNVERIFIED |

An implemented test can only mark its own gate. No test is allowed to mark untested geometry PASS. Any required UNVERIFIED or FAIL gates prohibit construction-ready status. Maintain an explicit defect register and revise until closure.

## Repeatable local or GitHub invocation
`python3 tools/lego_pipeline/pipeline.py path/to/model.mpd --out output/`
`python3 tools/lego_pipeline/test_pipeline.py`

Output: `qualification.json`, `parts-provisional.csv`, `SUMMARY.md`. These are *intake evidence*, not a verified parts shopping list.

## Cost and licensing
Genuine LEGO, primarily brick/plate construction; only minimal necessary mechanism components. The existing $250 delivered ceiling is reserved for a later purchase decision. **Do not price or purchase while engineering qualification is incomplete.**

Option A: upstream tools installed at runtime, not committed/distributed. Preserve component-specific license and LDraw library attribution. LPub3D remains unqualified for automated instructions. Outputs carry model provenance and do not automatically inherit the tool's license.

## Future build onboarding
Create a dedicated build folder with its canonical MPD, required features and acceptance criteria; run S0, then implement S1–S6 incrementally. Killdozer is the first consumer; its provisional Phase 3/4 files are not buildable prototypes. Keep experimental work off main until separately accepted.
