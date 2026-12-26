# Design Factory 0.10.0 | synthetic CAD and scene framework

For rectangular cutting plans, see [stock optimization v11](docs/stock-optimization-contract.md). The optimizer is pure Python and needs no CAD executable.

Run two explicit native tools from an agent-neutral Python CLI. FreeCAD produces an editable five-part table, STEP, a millimetre mesh, BOM, dimensioned SVG and provisional concept preview. Blender turns the verified mesh into an editable scene, CPU-rendered PNG and camera/light settings. It does not replace authoritative CAD. All included samples are synthetic and non-load-rated. Not for fabrication, structural evaluation, public uploads of personal files or untrusted CAD/scripts.

## Admitted standalone dependency distributions

The [accepted dependency licensing policy](docs/Factory_Dependency_Licensing_Policy_Amendment.md) and [DF-MESH-01-R1 A02 distribution admission](docs/DF-MESH-01-R1_A02_Distribution_Admission.md) govern these separately usable distributions. A02 admits the administrative register and legal companions, not dependency payloads or new runtime capabilities. The linked admission is the authoritative inventory of exact filenames, platform/ABI, byte counts, SHA-256 pins, acquisition URLs and controlling licensing companion identities.

| Product | Accepted distribution/acquisition disposition (Windows and Linux x64, CPython 3.11) |
| --- | --- |
| Trimesh 5.2.6 (projected wheel `1dfmeshreview`) | Exact notice distribution retained privately; owner-host candidate, not published. Resource exclusions remain applicable. |
| Cython 3.3.2 | Exact platform-specific wheels in complete notice distribution retained privately; owner-host candidates, not published. |
| python-fcl 0.7.0.11 | PASS-UPSTREAM: exact publisher wheel only; no owner mirror. |
| NumPy 2.3.5 | PASS-UPSTREAM: exact publisher wheel only; no owner mirror or separate proprietary-runtime redistribution. |
| SciPy 1.16.3 | PASS-UPSTREAM: exact publisher wheel only; no owner mirror. |

Verify exact publisher, name, size, SHA-256 and ABI against the register before acquisition; fail closed without automatic substitutions. Preserve all notice, source, relinking, privacy and eligibility holds. Full legal companions and accepted register are retained privately; their content identities are in the linked admission. [Factory-controlled mise 2026.12.13](https://github.com/mthomasrn-afk/Software-Factory/releases/tag/uae-01-a02) is the preferred native acquisition capability for supported exact pinned HTTPS assets, SHA-256/size verification and verified fresh offline extraction. See the [canonical bootstrap and native invocation](https://github.com/mthomasrn-afk/Software-Factory/blob/af47fe702d9fe83b8f1fd9fa43288355fd33fd9b/MISE.md) and [distribution pins](https://github.com/mthomasrn-afk/Software-Factory/blob/af47fe702d9fe83b8f1fd9fa43288355fd33fd9b/acquisition/bootstrap-pins.json). UAE-01-A02 supersedes the historical owner-host redistribution HOLD for the exact Factory-controlled mise distributions only. ScanCode remains an Evaluation Lab instrument, not a Factory dependency.

Existing standalone installation/import/pip-check evidence is bounded to the accepted distributions; it does not establish integrated runtime, numerical, mechanical, consumer, complete offline or local-host qualification. The optional mesh.assess command is discoverable through the Design Factory CLI capability catalog; see [mesh assessment contract](docs/mesh-assessment-contract.md). Existing CAD routes remain unchanged and Linux-only. Factory Contract Standard v1.0.0 is unchanged.

### Standalone provisioning (A04 verification route)

This provides standalone input provisioning for the optional mesh CLI, separate from the native CAD runtime. Use a fresh authorized x64 CPython 3.11 environment (Linux 3.11.14 or Windows 3.11.9 for the accepted package witness). Follow the exact platform rows and SHA-256/byte counts in the [A02 distribution admission](docs/DF-MESH-01-R1_A02_Distribution_Admission.md), not an unconstrained package resolver.

1. Obtain the complete exact Trimesh and Cython notice wrappers from authorized private custody; verify each outer archive identity and extract only the matching admitted wheel into a fresh wheel directory. Retain complete accompanying notices. Do not substitute the publisher's unprojected Trimesh wheel or publish either wrapper.
2. Retrieve the exact platform-specific NumPy, SciPy and python-fcl wheels directly from the publisher URL recorded in A02. Verify filenames, SHA-256, byte counts and compatible ABI for all five wheel files before installation. No automatic dependency fetch, mirroring, substitution or version drift.
3. Create an isolated environment: `python -m venv .venv`. Use `.venv/bin/python` on Linux or `.venv\Scripts\python.exe` on Windows. With that interpreter run `-m pip install --no-index --no-deps <five exact verified wheel paths>`, then `-m pip check` and `-m pip list --format=json`. A nonzero status or version/identity mismatch is a failure, not an instruction to resolve from the network.
4. In the same interpreter import `trimesh, numpy, scipy, fcl, Cython`. Native A04 exact-content witnesses passed installation, imports, dependency checks and 12/12 generic synthetic checks on Ubuntu 24.04 / CPython 3.11.14 and Windows Server 2022 / CPython 3.11.9. The bounded software functionality was independently exercised using the exact five admitted wheel payloads. No project-specific, mechanical or consumer qualification is implied.

5. Run the [generic standalone synthetic witness](https://github.com/mthomasrn-afk/Evaluation-Sandbox/blob/c3842b137731e813449029c49f8fd8cf1db43057/evaluations/df-mesh-a04/synthetic.py) in that same isolated interpreter with `-B`. The witness covers independent primitive creation and ingestion, vertex/face/edge enumeration, watertightness and Euler characteristic, exact bounds, OBJ and PLY round trips, NumPy and SciPy numerical checks, native python-fcl extension loading, Cython availability and malformed-input refusal. The [Linux run](https://github.com/mthomasrn-afk/Evaluation-Sandbox/actions/runs/51809186360) and [Windows corrective run](https://github.com/mthomasrn-afk/Evaluation-Sandbox/actions/runs/51809304526) each passed all 12 cases with identical semantic results and within-platform byte-identical repeat reporting. Native archive and output hashes are evidenced in A04. A04 itself did not qualify glTF validation, collision, mechanical, consumer or integrated Factory runtime behavior; OP integrated witness is tracked separately.

**Operational disposition:** generic standalone functional capability PASS within the native exact-content witness. Full private-wrapper cold delivery is CONDITIONAL: complete original wrappers were independently verified in private custody, but public runners did not retrieve those private wrapper archives directly. This is not a new distribution route or publication authorization.

The private-wrapper route is not an anonymous GitHub download. For a public hosted evaluation, any independently reproduced exact constituent wheel bytes are a content-identity witness only; this does not transfer or publish the private complete notice wrappers, establish an alternative distribution policy, or demonstrate disconnected recovery. The existing policy and all redistribution restrictions remain in force.

### Optional native mesh assessment

Discover with `python -B -m design_factory capabilities`. See [mesh assessment contract](docs/mesh-assessment-contract.md) for pinned provisioning, input and output schema, bounds and example. Invoke `python -B -m design_factory mesh --input examples/mesh-synthetic/assembly.json --output report.json` using the verified isolated CPython 3.11 x64 environment. The command reports bounded static triangle mesh clearance only, not structural or mechanical acceptance. Other Factory commands need no mesh dependencies. Hosted integration candidate commit 15c94c7e3aeb4a4671d2033cf1a747633e893ced passed [native Linux/Windows synthetic workflow 51825042304](https://github.com/mthomasrn-afk/Design-Factory/actions/runs/51825042304): 19/19 CLI observations per platform (M01–M15, repeat, correction pair and separate consumer), prior focused 15/15 each, Linux foundation 8/8, pin-mismatch refusal and dependency-free discovery. This is executor-side bounded evidence; independent acceptance remains separate. Exact constituent public CI provisioning does not establish direct delivery of complete private wrappers. The generic fixture is DF-MESH-SYNTH-01.

### Reproduce on Linux
Preferred synthetic qualification: Ubuntu 24.04 x64, FreeCAD 26.3.0 and Blender 4.5.17 LTS, qualified on GitHub-hosted runners. Exact SHA-256-pinned upstream provisioning and native test commands are in `.github/workflows/modern.yml`. The accepted 0.1.1 baseline also passed the pinned workflow in the public repository. The B-01 stock assembly operation passed bounded independent engineering review and hosted synthetic qualification; no physical or local-host acceptance is implied.

**Historical reference only:** older distro packages are retained for synthetic regression comparison, not for processing external files.

Use a disposable Ubuntu 22.04 x64 environment with the package set in ci/native-packages.lock. Native tools are installed separately by the operator, not the application. The provisioning helper is intended for a disposable runner; it uses sudo/apt only when you explicitly invoke it. No private dependency and no Python dependencies beyond Python 3.10+ stdlib. Use the distro Python for FreeCAD, whose compiled module ABI must match. Unpack the source and run:

    python3 -B -m design_factory --version
    python3 -B -m design_factory capabilities
    python3 -B -m unittest discover -s tests -v
    native="$(dpkg -L libfreecad-python3-0.19 | grep '/FreeCAD.so$')"
    /usr/bin/python3 -B ci/qualify.py /absolute/fresh-campaign-output --freecad-python /usr/bin/python3 --freecad-lib "$(dirname "$native")" --blender /usr/bin/blender

The suite generates separate input/task and output folders, confirmed geometry, matching rerenders, a second parameter set, four boundary configurations and two rejected intermediates. Geometry-derived camera and preview fitting use a nominal 6% margin; the native scene verifier separately checks framing. Inspect observed/cad-a/table.FCStd, table.step, drawing.svg and bom.csv, and observed/scene-a/scene.blend and render.png. Each job's result.json has hashes/sizes, stable checks, exit context and bounded logs. A failed job will not return a success marker. No post-provision network requirement. Native FreeCAD headless mode is the core Python binding, not an X server/GUI or custom macro interpreter. The package lock records the v0.1.0 hosted reference environment; the historical workflow is manual-only. Windows/macOS and other native package versions are outside the tested boundary.

### CLI interface
The qualification driver uses the public CLI; it is also a worked recipe for constructing both JSON tasks. An operator supplies separate canonical, owned input/output roots, expected concept hash, and known absolute tool layout. All declared inputs are single relative basenames; nesting and symlinks are excluded. The Blender handoff additionally requires the independently trusted hash of the completed CAD result. Scene and result bind this source manifest, mesh, CAD and STEP identities. Frozen source and local module/executable arguments are operator inputs, never task-supplied paths. See schemas and docs/DESIGN.md. Treat resulting local logs and inputs as private if using an authorized local adaptation.

## B-01 stock assembly

The additive v2 task route `freecad.build-stock-assembly` accepts 3–16
axis-aligned rectangular boards in integer millimetres, with stable part IDs,
nominal materials, placements and longitudinal grain. It emits editable
FreeCAD boxes, neutral STEP, per-part mesh and metadata, an orthographic
outline, a provisional preview, a material-aware BOM and an unoptimized cut
list. The v1 table and Blender scene contracts are unchanged; the old Blender
operation does not accept stock assemblies. No structural certification,
physical fit, fastening, purchase, joinery or manufacture is implied.

From the source root, reuse the pinned FreeCAD provisioning in
`.github/workflows/modern.yml`. The same Python binding and library paths are
used by the public CLI tests:

    python3 -B ci/qualify_stock.py "$PWD/fresh-stock-evidence" --freecad-python /absolute/freecad-python --freecad-lib /absolute/freecad-lib
    python3 -B ci/qualify_legacy_smoke.py "$PWD/fresh-v1-evidence" --freecad-python /absolute/freecad-python --freecad-lib /absolute/freecad-lib --blender /absolute/blender

See `docs/B01_CONTRACT.md` and `examples/stock-cabinet.json`. The qualification
driver creates exact task and approval hashes and captures independently
verified native results. Do not use test fault hooks outside disposable synthetic CI.
The modern workflow supports unprivileged synthetic pull-request qualification. See docs/PR-CI-PROPOSAL.md for its trust boundary.

## B-02 stock assembly visualization

`blender.render-stock-assembly` is a distinct schema-v2 route from stock CAD
and legacy table rendering. It takes an approved B-01 concept and success
manifest, plus their per-part mesh and metadata files. Provide independently
approved concept and CAD manifest hashes. FreeCAD source and STEP remain
authoritative upstream; Blender does not load or reopen them. The command
produces separate assembled/exploded editable scenes, their PNGs and settings.
The exploded figure illustrates part separation, not a physically valid
assembly path, structural result, fabrication instruction, or guarantee that
a very thin part is visually distinguishable at this resolution.

On a disposable Linux x64 runner with the pinned native tools, try the
standalone synthetic example (the workflow lists the upstream application
downloads and exact byte hashes):

    python3 -B ci/qualify_stock_scene.py /absolute/fresh-b02-evidence --freecad-python /absolute/freecad-python --freecad-lib /absolute/lib --blender /absolute/blender

The driver demonstrates constructing and running both v2 tasks through the CLI
and retaining approvals, results and independent native evidence. Rendering
already verified stock inputs does not require a FreeCAD runtime. No personal
models, external assets, custom scripts or new Python dependencies. See
`docs/B02_CONTRACT.md`. B-02 passed bounded independent engineering review and hosted synthetic
qualification. Fixed 480x360 previews may not distinguish extremely thin
parts; editable geometry is independently verified. No physical or local-host
acceptance is implied.

## License

Design Factory's original source, scripts, workflows, schemas, documentation and synthetic examples are licensed under **GNU GPL-3.0-or-later**: version 3 of the GNU General Public License, or (at your option) any later version published by the Free Software Foundation. See [LICENSE](LICENSE) for the full license and [NOTICE.md](NOTICE.md) for scope, third-party dependencies and attribution. There is no warranty, to the extent permitted by applicable law. FreeCAD and Blender remain separately licensed upstream applications; neither is distributed in this repository.

## B-03: nominal woodworking joinery

Use `freecad.build-joinery-assembly` (task/result v3) for approved synthetic or
operator-prepared concepts containing rectangular boards, full-run dados or
rabbets, and explicit mating pairs. Input geometry is integer micrometres in
10 µm increments; `1 inch = 25400 µm` exactly. For example, 3/4 inch is
19050 µm. Convert once during concept preparation. The operation returns
editable native CAD, final-solid STEP, a derived closed mesh, stock/finished
metadata, nominal gap/contact results, BOM, cutlist, machining schedule, and
two-face SVG machining details.

This is **nominal geometry, not fabrication approval or machining
instructions**. Declared tool capacities are checks on the approved input,
not recommendations. No physical fit, assembly path, structural capacity,
toolpath, or optimization is implied. The old stock renderer does not accept
joinery data. See [the v3 contract](docs/B03_CONTRACT.md) and the
[synthetic cabinet](examples/joinery-cabinet.json).

Example using a trusted FreeCAD 26.3.0 Python executable and module directory:

```sh
set -eu
work=$(mktemp -d)
mkdir "$work/in" "$work/out"
cp examples/joinery-cabinet.json "$work/in/concept.json"
approved=$(sha256sum "$work/in/concept.json" | cut -d ' ' -f 1)
python3 -B - "$work/in/task.json" "$approved" <<'PY'
import json, sys
from design_factory.joinery_contract import OP, ROLES
with open(sys.argv[1], "x") as f:
    json.dump(dict(schema_version=3, task_id="joinery-cabinet", operation=OP,
                   concept_sha256=sys.argv[2], parameters={"unit":"um"},
                   inputs=[dict(role="concept", path="concept.json", sha256=sys.argv[2])],
                   outputs=list(ROLES), limits=dict(seconds=75,memory_mib=4096,artifact_mib=48)),f)
PY
python3 -B -m design_factory run --task task.json --input-root "$work/in" \
  --output-root "$work/out" --approved-concept "$approved" \
  --freecad-python /absolute/freecad-python --freecad-lib /absolute/freecad-lib
```

For real designs, use a separately trusted approval digest rather than
automatically approving the file presented to the CLI. Do not modify a
completed job directory. Copy its FCStd into scratch for edits; edits no
longer match the evidence and require a separately approved concept/rebuild
for a new verified result. See the workflow for the bounded hosted native
test and targeted predecessor smoke commands.

## B-03-V: woodworking joinery visualization

The separate v4 command `blender.render-joinery-assembly` makes two editable
Blender scenes and matching PNGs from authorized v3 **finished** woodworking
geometry. It retains exact dado/rabbet meshes, IDs, material and grain records,
and nominal joint metadata. The separated grid keeps all parts in their
original orientation and is only a presentation, not a disassembly trajectory.
FreeCAD remains the dimensional authority. Small or occluded grooves can be
hard to read in the fixed PNG; inspect individual parts in the editable scenes
and consult the upstream drawings and machining schedule for dimensions.

See [the v4 contract and synthetic cabinet walkthrough](docs/B03V_CONTRACT.md).
No arbitrary meshes, mechanical machining, or Blender-to-CAD feedback; the
existing v1–v3 operations and contracts remain available without migration.

## B-03-J: practical woodworking joinery

The v5 FreeCAD and v6 Blender routes add round blind/through holes and
patterns, stepped counterbores and 90° countersinks, square mortise/straight
tenon, perpendicular half-laps and explicit wooden dowel pairs. They model
nominal woodworking geometry; source CAD remains dimensional authority.
See [the practical joinery contract and reproducible fixtures](docs/B03J_CONTRACT.md).
No mechanical features, angled cuts, dovetails, arbitrary profiles, CAM,
engineering fit guarantees or changes to the accepted v1–v4 routes.

## B-03-U: exact measurement input and shop documents

Normalize inch, feet-and-inch or metric lengths into the existing CAD
contracts. Exact mode refuses off-grid values; opt-in rounding records the
difference and reruns the original geometry/fit checks. Review and approve
the resulting concept before running the ordinary CAD command. From approved
CAD results, generate metric, fractional-inch, decimal-inch and both dual
profiles without rebuilding or changing geometry. See the
[measurement contract and command walkthrough](docs/B03U_CONTRACT.md).

## Straight angled woodworking (v7/v8)

Convex polygon frames, straight miter/bevel end planes and orthogonal
through dovetails have separate, additive routes. See the [B-03-A
contract](docs/B03A_CONTRACT.md) for limits, editable native history,
measurement v2 and reproducible qualification commands.

### Bandsaw-oriented woodworking profiles (v0.9.0)
The additive v9 FreeCAD and v10 Blender routes support explicit line and circular
arc profiles, optional closed openings, and an unscaled digital template.
See [profile woodworking](docs/profile-woodworking.md) for scope and the
measurement v3 interface.


## Preferred pinned tool acquisition — UAE-01-A03/A04

**Standard operating rule (A04):** Factory-controlled mise 2026.12.13 is the preferred acquisition mechanism for supported pinned external applications. Prefer Factory-hosted distributions where redistribution is cleared; otherwise use approved pinned upstream acquisition. Operational admission is restricted to pinned application acquisition, platform selection, asset identity and checksum verification, archive extraction and verified offline reuse. Task orchestration, build management, general environment management and automatic dependency upgrades are outside the accepted scope. Adopt incrementally in subsequent applicable operations; do not mandate wholesale migration or replace frozen or unsupported acquisition configurations. x64dbg remains UPSTREAM_ONLY.

**OPERATIONAL_PASS_BOUNDED (native Windows x64/Linux x86-64).** Use the [canonical bootstrap and invocation](https://github.com/mthomasrn-afk/Software-Factory/blob/af47fe702d9fe83b8f1fd9fa43288355fd33fd9b/MISE.md) with the Design Factory [reviewed native profile](acquisition/mise.toml). In the isolated profile directory invoke `mise trust`, `mise install http:task-reference`, `mise where http:task-reference`. The [native integration witness](https://github.com/mthomasrn-afk/Evaluation-Sandbox/actions/runs/51980868132) verified exact published mise and exact Task 3.54.0 upstream reference archives, independent member correspondence, fresh offline reuse and wrong-checksum refusal on both platforms. Task is an acquisition-only reference, not a new admitted orchestration dependency; no target execution or mechanical, CAD, mesh or numerical requalification. Existing CAD and mesh provisioning remains unchanged, including all distribution restrictions and pinned admission documents. No private development artifacts or model call required during the standard acquisition route. Offline-after-staging is not OS-level isolation.
