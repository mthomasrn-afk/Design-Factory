# Bandsaw-oriented planar profiles

The v9 FreeCAD route creates nominal editable planar line/circular-arc profiles
from 1–8 rectangular blanks with translation-only placement and explicit grain.
Closed openings are legitimate design geometry, but their fabrication may
require another process or access cut. The optional blade-data screen is a
conservative nominal numerical comparison, not verification of machine
access, physical suitability, safety, or machining instructions.

Use the v9 concept/task schemas and the ordinary explicitly SHA-approved CLI.
The included `examples/profile/` inputs range from rectangle to the combined
part-and-edge cap. The CAD workflow keeps exact native line and arc geometry
and verifies both reopened FCStd and reopened STEP. The v10 scene consumes
only the exact approved CAD manifest, concept, and enumerated exchange JSON.
A separately certified 1 µm-grid proxy bounds chord sagitta to 0.05 mm;
the visual mesh never drives authoritative geometry.

The template is a passive actual-coordinate SVG in millimetres with two
100 mm references outside the stock. Physical printer scaling and machine
setup are not qualified. Measurement v3 is additive, target v9 only:
`python -m design_factory.units capabilities-v3`. Explicit exact units
normalize to the same canonical grid; nearest-grid rounding requires opt-in
and reruns the geometric preflight. Five presentation profiles produce typed
source-bound ledgers and shop documents. The template copy is byte-identical.

No new runtime dependency, font, model, imagery or external hosted service is
included. Pinned native qualification uses the existing FreeCAD and Blender
runners. See LICENSE and NOTICE.md; their terms are unchanged. Not supported:
arbitrary imports, spline geometry, CAM, kerf-offset toolpaths, stock nesting,
structural or fabrication certification, or machine control.
