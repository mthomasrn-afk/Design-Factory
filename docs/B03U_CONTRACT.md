# B-03-U: universal measurement input and document presentation

Two independent standard-library CLI stages, neither calls CAD or Blender.
The ordinary Design Factory v1–v6 route/version pairs, accepted model schemas,
native editors, pins, and default artifact formats are unchanged. These are
inches and feet, not engineering standards for fits or threads.

| CAD target | Original canonical grid |
|---|---|
| freecad.build-table v1 | whole mm |
| freecad.build-stock-assembly v2 | whole mm |
| freecad.build-joinery-assembly v3 | 10 µm |
| freecad.build-practical-joinery-assembly v5 | 10 µm except diameters at 20 µm |

Input conversion is exact rational: 1 in = 25.4 mm and 1 ft = 304.8 mm.
Use explicit ASCII units, e.g. 500 mm, 2.54 cm, 0.635 m, 2 in, 3/4 in,
1 5/8 in, 5 ft 3 1/2 in (also ASCII quote shortcuts). Feet/inch compounds
must have 0 ≤ inch segment < 12. Fractions use denominators 1–4096.
Core signed values are supported, but existing geometry cannot accept
negative coordinates where it did not before. Angles stay degrees; the
current countersink contract is exactly 90 deg. No bare numeric string,
scientific notation, JSON floats/booleans as dimensions, implicit units, or
lumber label inference. Explicit canonical integers inside the target
concept retain its original declared base unit. No mechanical, dovetail,
angled-cut or bandsaw geometry, no stock optimization or new fabrication claim.

## Normalize first, then independently approve the canonical result

The supplied example is an ordinary synthetic table request. In a disposable
scratch workspace with disjoint canonical absolute input/output roots:

    python3 -B -m design_factory.units capabilities
    python3 -B -m design_factory.units normalize --request table-inch.json --input-root /absolute/input --output-root /absolute/output --approved-request REVIEWED_SHA

Copy examples/measurement-table-inch.json to the input root under the request
name, review the request bytes, and supply that independent SHA-256. The
request embeds the v1 concept with original unit mm (including fields whose
input is explicit inches). This example produces exactly 635 mm top width.
The output request-id folder contains concept.json and normalization.json,
the latter written last. Review canonical values and the signed rational
per-field error ledger. Exact mode refuses off-grid results. The alternative
rounding policy is mode nearest-grid and integer max_error_um 1–500.
Nearest uses half away from zero. For example 1/16 in is 1587.5 µm; if the
target field allows it and 10 µm grid rounding is explicitly enabled with a
3 µm budget, the resulting 1590 µm dimension has +2.5 µm proposed error.
This is not automatically authorized for use as a CAD concept. Full
geometry/fit validation rejects inconsistent normalized assemblies. No fit
gap is altered to fix such a mismatch.

Copy the canonical concept to a new ordinary CAD input root. Construct its
task using the corresponding **unchanged** legacy task schema under schemas/
and the examples/workflows in README.md. Independently approve the actual
canonical concept SHA-256 and invoke existing python3 -B -m design_factory
run with the original trusted tool flags. The measurement CLI does not
create or approve this task. No normalized input automatically approves
geometry, mechanical compliance, physical fit or safety.

## Present an independently verified existing CAD result

In a separate canonical root stage only the supported source roles. Required
role inventories: concept, cad-manifest and BOM/drawing/preview for v1; add
parts, parts-mesh, cutlist for v2; use joinery-parts, joinery-mesh, joint-fit,
BOM, cutlist, machining and drawing for v3; use practical-parts,
practical-mesh, practical-fit, BOM, cutlist, machining and drawing for v5.
Use measurement-present-request-v1.schema.json. Supply independently reviewed
SHA-256 of request, canonical concept and complete CAD result manifest
rather than blessing a substituted source.

    python3 -B -m design_factory.units present --request present.json --input-root /absolute/source --output-root /absolute/presentation --approved-request REQUEST_SHA --approved-concept CONCEPT_SHA --approved-cad-manifest CAD_RESULT_SHA

All profiles specify mode, fraction_denominator (16/32/64),
inch_decimal_places (2–6), metric_decimal_places (0–6) and metric_unit
(mm/cm/m). Available modes: metric, inch-fraction, inch-decimal,
dual-fraction and dual-decimal. Separate derived BOM/cutlist/machining/fit CSVs
appear as appropriate to the target; table only has a BOM. Import CSV as text
where applicable. Drawing geometry, original metric attributes and viewBox
stay the same; D callouts link to the companion legend SVG and
drawing-dimensions.csv. The table drawing preserves physical paper attributes;
other existing drawings are not newly calibrated for print. The ledger records
authoritative canonical rational values with exact display error, symbolic
area/volume coefficients, unit and warnings. A ~ denotes an approximate
display. Nonzero lengths displayed as zero include an exact mm fallback.
Changing the profile never feeds display values back into the model.
Presentation trusts the independently approved native assertion; it will
not launch or reopen FreeCAD or Blender and does not certify physical fit.

Standalone schemas document exact wire shapes; semantic bounds and source
checks additionally run in the stdlib front door. Existing Ubuntu
24.04/FreeCAD 26.3.0/Blender 4.5.17 LTS are used by the native qualification
harness, not new dependencies of the measurement commands. Test with
python3 -B -m unittest discover -s tests -v and python3 -B ci/schema_units.py.
Original GPL-3.0-or-later licence and NOTICE unchanged.
