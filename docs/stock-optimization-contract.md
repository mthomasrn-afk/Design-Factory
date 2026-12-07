# Stock optimization (v11)
The existing Linux task runner accepts the additive `woodworking.optimize-stock`
operation. Concept schema v1 has either a typed manual demand list or 1–4
approved CAD source bundles (v2, v3, v5, v7, v9). A separately approved SHA-256
of the request is required; CAD concept and CAD manifest approval pairs
are supplied separately on the CLI. Native workers are not involved.

Lengths use the existing explicit measurement grammar, converted exactly to
integer 1/16 µm ticks. Metric/imperial display choices live in the task only; they
never change fabrication dimensions, fit, inventory or the canonical plan.
4096 mm = 65,536,000 ticks; 4,096 mm cubic stock and 32-stock totals use bounded
arbitrary-precision integers. 1/16, 1/32, 1/64 and 1/128 inch are representable.
The plan never substitutes inventory dimensions for approved raw blanks.

Modes: `crosscut` (exact width/thickness, grain along length or explicitly
neutral), `guillotine` (same thickness, 0/90° with explicit grain and rotation).
Trim strips include their own kerf, and are charged before modeled cuts. A
positive remainder smaller than a full kerf is not representable in this model.
Remnants count only when all declared reusable minimums are met. Zero kerf
denotes an idealized plan. Purchase flags suggest pieces only from the provided
finite inventory; no prices, purchases or inventory changes.

## Run a synthetic example

Run in the source root. The task is built against exactly the distributed request bytes.

```sh
in=$(mktemp -d)
out=$(mktemp -d)
cp examples/stock-optimization/request.json "$in/request.json"
python3 - "$in" <<'PY'
import hashlib, json, sys
from pathlib import Path
d = Path(sys.argv[1])
b = (d / "request.json").read_bytes()
h = hashlib.sha256(b).hexdigest()
t = {
  "schema_version": 11, "operation": "woodworking.optimize-stock", "task_id": "sample",
  "concept_sha256": h, "inputs": [{"role": "request", "path": "request.json", "sha256": h, "size": len(b)}],
  "presentation": {"mode": "dual-fraction", "fraction_denominator": 64,
                   "inch_decimal_places": 4, "metric_decimal_places": 3, "metric_unit": "mm"}
}
(d / "task.json").write_text(json.dumps(t))
PY
sha=$(sha256sum "$in/request.json" | cut -d' ' -f1)
python3 -B -m design_factory run --task task.json --input-root "$in" --output-root "$out" --approved-concept "$sha"
cat "$out/sample/result.json"
```

For CAD, supply the digest pair of the actual accepted concept and result
manifest as `--approved-stock-source CONCEPT_SHA256:MANIFEST_SHA256` once per
assembly. Under `assemblies`, set the assembly ID, CAD task version, the two
digests, exact source-to-inventory material map, and a default or exact
per-demand overrides for mode, rotation and allowance. Each required task
input role is prefixed with the assembly ID and a colon, e.g. `frame:concept`;
map each to a distinct safe flat staged filename and explicit digest and byte
size. Files expected by each route are in
`design_factory/optimization/sources.py`. Explicit cylinder exclusions use the
exact `<concept digest>:<source row ID>@1` and reason `unsupported-cylinder`.
Do not use an expected digest computed from a source you have not approved.

`stock-plan.json` is authoritative **for the modeled planning result**, not for
manufacturing. Check `coverage` and `result.status`: cleanly evaluated jobs can
return `NO_PLAN_FOUND` or `PROVEN_INFEASIBLE`; these commit only diagnostics,
not a cut schedule or layout. `SCOPED_PLAN` means explicit omitted entries.
A proven optimum in the CLI is confined to the independent zero-waste/cut
lower bound. Other valid plans are labeled feasible even if a test oracle
finds their score optimal. The solver's small-job improvement explores only
bounded corner-extraction candidates, not every guillotine tree. With coverage
held fixed, priority is acquisition count, acquired gross volume, all consumed
volume, unrecoverable waste, then cut count; deterministic order breaks ties.

To replay the pure qualification: `python3 -B ci/qualify_stock_optimization.py /absolute/new-output-directory`.
Pass a second argument containing the exact accepted fixture bundles (as
described in the private qualification handoff) to replay the admitted CAD
source proof tests. Optimization and certificate checks are standard-library
only. Native dependencies and lock/cache policy for prior operations are unchanged.
