# LEGO upstream-tool integration A01

Status: bounded independent development branch; no production merge.

Option A: use upstream-provisioned applications, no binary redistribution.
Ubuntu 24.04 `leocad=21.06-1build2` is installed during GitHub Actions and is not committed. A pinned commit and digest identify the independently authored Phase 3 Killdozer test model from the public Evaluation-Sandbox.

Synthetic fixture qualifies LDraw import and rendering, not track meshing, physical stability or material strength.
The Phase 3 candidate remains mechanically UNQUALIFIED until hinge geometry and sprocket meshing are tested against actual parts dimensions. LPub3D is identified as a separate GPLv3 upstream application but is deliberately not bundled or provisioned until its exact Linux distribution digest and batch-interface qualification are available.

No artifacts are uploaded, no third-party binaries are redistributed, no secrets or paid runners. The original model is never a purchase approval. The $250 all-in cap remains in force.

Upstream: LeoCAD (GPLv2, standalone process); LPub3D (GPLv3, standalone process); independently licensed LDraw library, if used. Project source remains GPL-3.0-or-later.
