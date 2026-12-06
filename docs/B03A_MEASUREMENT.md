# Stage 3 measurement interface (v2)

The existing measurement v1 request, receipt, operations and default
`capabilities` response are unchanged. Discover the additive v2 target with:

    python3 -B -m design_factory.units capabilities-v2

Use the same `normalize` and `present` entry points and flags as v1, but pass
`schema_version: 2`, `target_operation: "freecad.build-angled-woodworking-assembly"`
and `target_task_schema_version: 7` in the request. V2 admits only this target.
See the five standalone v2 measurement schemas under `schemas/`. Their
reproducible generation/consistency check is
`python3 -B ci/schema_angled_measurement.py`.

## Exact input, explicit conversion

Use explicit supported unit strings or integers in the declared µm base.
For example, A3's 19050 µm frame thickness is exactly `3/4 in`. A
`1/16 in` offset is 1587.5 µm and not on the approved 10 µm grid. An
explicit `nearest-grid` request with a 3 µm error budget can propose
1590 µm for an admitted offset, with +2.5 µm error; all dimensions and fit
are revalidated together. An insufficient budget, a nominal lumber size,
units on slope/count fields or an invalid normalized design fails closed.
Rounding is not implied by requesting a display profile or provisioning a
CAD job. Review and independently approve the resulting canonical concept
SHA before invoking CAD.

    python3 -B -m design_factory.units normalize --request normalize.json --input-root /absolute/input --output-root /absolute/output --approved-request REVIEWED_REQUEST_SHA

## Nominal presentation, not new geometry

Stage exactly concept, CAD manifest, angled parts, mesh and fit, BOM,
cutlist, machining CSV, and drawing SVG. Independently approve the request,
the bound canonical concept and the successful CAD manifest, then invoke:

    python3 -B -m design_factory.units present --request present.json --input-root /absolute/input --output-root /absolute/output --approved-request REQUEST_SHA --approved-concept CONCEPT_SHA --approved-cad-manifest CAD_MANIFEST_SHA

`metric`, `inch-fraction`, `inch-decimal`, `dual-fraction` and
`dual-decimal` use the same settings as v1. Linear dimensions can be
fractional inches; area and volume use decimal views. Degrees never change
units or use a length conversion. For example the exact octagon angle off
square may display as `22.500000 deg`. A `~` indicates an approximation.
For an interval, its canonical reduced rational endpoints and source/method
are retained, the midpoint sets nominal rounding, and the displayed
value's certified error is the maximum distance to either endpoint.
Nonzero dimensions that round to zero are called out with an exact rational
or interval fallback where known.

Outputs include new BOM/cutlist/machining/fit CSVs, unchanged original SVG
bytes, companion callout dimensions/legend and a complete source-bound
display ledger, all written before the presentation receipt. The input
geometry, fit metadata, drawing coordinates and viewBox do not change
between profiles. All approvals and artifact digests are independent
inputs. V2 never invokes CAD or Blender and cannot certify fabrication,
machine settings or print scale.
