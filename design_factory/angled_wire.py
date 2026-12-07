"""Strict additive v7/v8 routes in the existing sealed Linux transaction."""
import time

from .contracts import JobError, bounded, json_load, require, sha, shape, write_json
from .joinery_scene import basename, digest, numeric, successful_process
from .practical_wire import (V6_ROLES, LIMITS, ENVELOPE, CAD_PIN, BLENDER_PIN,
                             check_inputs, check_render_headers)

CAD_OP = "freecad.build-angled-woodworking-assembly"
SCENE_OP = "blender.render-angled-woodworking-assembly"
V7_ROLES = {"native-cad": ("assembly.FCStd", "application/x-freecad", "mm"),
            "step": ("assembly.step", "model/step", "mm"),
            **{r: (r + ".json", "application/json", "um")
               for r in ("angled-parts", "angled-mesh", "angled-fit")},
            **{r: (r + ".csv", "text/csv", "um") for r in ("bom", "cutlist", "machining")},
            "drawing": ("drawing.svg", "image/svg+xml", "mm")}
CAPS = {"concept": 65536, "cad-manifest": 2 << 20, "angled-parts": 1 << 20,
        "angled-mesh": 4 << 20, "angled-fit": 1 << 20,
        **dict.fromkeys(("bom", "cutlist", "machining", "drawing"), 1 << 20)}
INPUTS = {7: {"concept": CAPS["concept"]}, 8: {k: CAPS[k] for k in
          ("concept", "cad-manifest", "angled-parts", "angled-mesh", "angled-fit")}}
ROLES = {7: V7_ROLES, 8: V6_ROLES}
OPS = {7: CAD_OP, 8: SCENE_OP}
TRACE_ROLES = ("angled-parts", "angled-mesh", "angled-fit", "native-cad", "step")
CAD_CHECKS = ("angled-concept-geometry", "angled-native-history-and-solids",
              "angled-step-independent-reopen", "angled-mesh-certified",
              "angled-nominal-documents", "angled-inputs-and-artifacts-immutable")
SCENE_CHECKS = ("angled-scene-lineage", "angled-scene-exchange-certified",
                "angled-scene-native-reopen-rerender", "angled-scene-transfer-and-scratch-verified",
                "angled-scene-inputs-and-artifacts-immutable")


def task(raw, bound_version, task_filename):
    shape(raw, ("schema_version", "task_id", "operation", "concept_sha256",
                "inputs", "outputs", "parameters", "limits"))
    require(type(raw["schema_version"]) is int and raw["schema_version"] == bound_version
            and raw["operation"] == OPS[bound_version])
    require(basename(raw["task_id"]), "INVALID_TASK_ID")
    require(digest(raw["concept_sha256"]))
    require(raw["parameters"] == {"unit": "um"}, "INVALID_UNITS")
    expected = INPUTS[bound_version]
    rows = raw["inputs"]
    require(type(rows) is list and len(rows) == len(expected))
    for row in rows:
        shape(row, ("role", "path", "sha256"))
        require(type(row["role"]) is str and row["role"] in expected and basename(row["path"])
                and row["path"] != task_filename and digest(row["sha256"]))
    require({r["role"] for r in rows} == set(expected)
            and len({r["path"] for r in rows}) == len(expected))
    outs = raw["outputs"]
    require(type(outs) is list and all(type(o) is str for o in outs)
            and sorted(outs) == sorted(ROLES[bound_version]), "INVALID_OUTPUT_ROLES")
    limits = raw["limits"]
    shape(limits, LIMITS)
    for key, (lo, hi) in LIMITS.items():
        require(type(limits[key]) is int and lo <= limits[key] <= hi, "INVALID_LIMIT")
    return raw


def approved_manifest(staged, ids, approved_concept, approved_manifest):
    require(digest(approved_manifest) and ids["cad-manifest"][0] == approved_manifest,
            "UNAPPROVED_CAD_MANIFEST")
    code = "ANGLED_LINEAGE_MISMATCH"

    def link(ok):
        require(ok, code)

    try:
        cad = json_load(staged["cad-manifest"], CAPS["cad-manifest"])
        shape(cad, ENVELOPE, code)
        link(type(cad["schema_version"]) is int and cad["schema_version"] == 7
             and cad["operation"] == CAD_OP and basename(cad["task_id"])
             and digest(cad["task_sha256"]) and cad["status"] == "success"
             and cad["code"] == "OK" and cad["concept_sha256"] == approved_concept
             and cad["tool_version"] == CAD_PIN and cad["checks"] == list(CAD_CHECKS))
        procs = cad["processes"]
        link(type(procs) is list and len(procs) == 2 and all(successful_process(p) for p in procs))
        inputs = cad["inputs"]
        link(type(inputs) is list and len(inputs) == 1)
        c = inputs[0]
        shape(c, ("role", "path", "sha256", "size"), code)
        link(c["role"] == "concept" and basename(c["path"]) and type(c["size"]) is int
             and (c["sha256"], c["size"]) == ids["concept"] and c["sha256"] == approved_concept)
        assets = cad["artifacts"]
        link(type(assets) is list and len(assets) == len(V7_ROLES))
        index = {}
        for item in assets:
            shape(item, ("role", "path", "sha256", "size", "media_type", "unit"), code)
            role = item["role"]
            link(type(role) is str and role in V7_ROLES and role not in index
                 and (item["path"], item["media_type"], item["unit"]) == V7_ROLES[role]
                 and digest(item["sha256"]) and type(item["size"]) is int
                 and 0 < item["size"] <= CAPS.get(role, 64 << 20))
            index[role] = item
        link(sum(x["size"] for x in index.values()) <= 64 << 20)
        link(all(role in index and ids[role] == (index[role]["sha256"], index[role]["size"])
                 for role in ids.keys() - {"concept", "cad-manifest"}))
        link(type(cad["measurements"]) is dict and
             numeric(cad["measurements"].get("preflight_seconds"), 0, 90))
        return cad, index
    except (JobError, OSError, TypeError, KeyError, ValueError):
        raise JobError("invalid_input", code) from None


def _assets(directory, roles, budget, identity, exact=True):
    paths = {r: directory / row[0] for r, row in roles.items()}
    if exact and {f.name for f in directory.iterdir()} != {p.name for p in paths.values()}:
        raise JobError("failed", "UNEXPECTED_ARTIFACT")
    for role, path in paths.items():
        if role in CAPS:
            sha(path, CAPS[role])
    return paths, identity(paths, budget)


def assess_native(metrics, plan, mesh, *, source=False):
    from .angled_receipt import assess
    assess(metrics, plan, mesh, source=source)


def adapt(a, work, staged, generated, limits, records, *, version, here,
          configure, execute, identity, source_check, source_ids):
    from .angled_oracle import derive
    from .angled_emit import build_documents, exchange
    from .angled_mesh import certify

    start = time.perf_counter()
    extras = ()

    def unchanged():
        check_inputs(source_check, staged, source_ids, extras, caps=CAPS)

    unchanged()
    concept = json_load(staged["concept"], CAPS["concept"])
    if version == 8:
        cad, idx = approved_manifest(staged, source_ids, a.approved_concept, a.approved_cad_manifest)
    plan = derive(concept)
    budget = limits["artifact_mib"] << 20
    scratch = work / "verification"
    scratch.mkdir()
    metrics_path = scratch / "validation.json"
    expected = exchange(concept, plan, a.approved_concept)
    def mesh_model(path):
        mesh = json_load(path, CAPS["angled-mesh"])
        return mesh, certify(mesh, plan, a.approved_concept)

    if version == 7:
        documents = build_documents(concept, plan)
        if any(not 0 < len(raw) <= CAPS[role] for role, raw in (expected | documents).items()):
            raise JobError("invalid_input", "ANGLED_EXCHANGE_LIMIT")
        native = configure(a.freecad_python)
        lib = configure(a.freecad_lib, True)
        if not (lib / "FreeCAD.so").is_file():
            raise JobError("blocked", "MISSING_FREECAD_LIBRARY")
        producer = [native, "-B", here / "angled_build.py", lib, generated, staged["concept"]]
        verifier = [native, "-B", here / "angled_verify.py", lib, generated, staged["concept"], metrics_path]
    else:
        try:
            for role, raw in expected.items():
                require(bounded(staged[role], CAPS[role]) == raw, "ANGLED_EXCHANGE_MISMATCH")
            mesh, certificate = mesh_model(staged["angled-mesh"])
        except (JobError, ValueError, KeyError, TypeError, ArithmeticError):
            raise JobError("invalid_input", "ANGLED_EXCHANGE_MISMATCH") from None
        try:
            assess_native(cad["measurements"], plan, mesh, source=True)
        except (JobError, ValueError, KeyError, TypeError, ArithmeticError):
            raise JobError("invalid_input", "ANGLED_LINEAGE_MISMATCH") from None
        from .angled_scene_plan import transport
        from .angled_scene_receipt import assess as assess_scene
        trace = {"concept_sha256": a.approved_concept, "cad_manifest_sha256": a.approved_cad_manifest,
                 "cad_task_sha256": cad["task_sha256"],
                 **{r.replace("-", "_") + "_sha256": idx[r]["sha256"] for r in TRACE_ROLES}}
        plan_for_scene = transport(plan, mesh, trace, certificate)
        trace_path, transport_path = work / "trace.json", work / "transport.json"
        write_json(trace_path, trace)
        write_json(transport_path, plan_for_scene)
        extras = tuple((p, n, sha(p, n)) for p, n in ((trace_path, 65536), (transport_path, 16 << 20)))
        native = configure(a.blender)
        args = [native, "--background", "--factory-startup", "--disable-autoexec",
                "--threads", "2", "--python-exit-code", "7", "--python"]
        producer = [*args, here / "blender_angled_build.py", "--", generated, transport_path]
        verifier = [*args, here / "blender_angled_verify.py", "--", generated, staged["concept"],
                    staged["angled-mesh"], trace_path, scratch, metrics_path]

    preflight = round(time.perf_counter() - start, 6)
    unchanged()

    def invoke(argv):
        try:
            execute(argv, work, limits, records, scratch_mib=256 if version == 8 else 0)
        except JobError as error:
            if error.code == "WORKER_FAILED" and records and any(
                    line.startswith("UNSUPPORTED_NATIVE_VERSION: ") for line in records[-1]["log"].splitlines()):
                raise JobError("blocked", "UNSUPPORTED_NATIVE_VERSION") from None
            raise

    try:
        invoke(producer)
    finally:
        unchanged()
    if version == 7:
        _assets(generated, {r: V7_ROLES[r] for r in ("native-cad", "step", "angled-mesh")}, budget, identity)
        try:
            mesh, certificate = mesh_model(generated / V7_ROLES["angled-mesh"][0])
        except (JobError, ValueError, KeyError, TypeError, ArithmeticError):
            raise JobError("failed", "ANGLED_MESH_CERTIFICATE") from None
        for role, raw in (expected | documents).items():
            with (generated / V7_ROLES[role][0]).open("xb") as stream:
                stream.write(raw)
    paths, before = _assets(generated, ROLES[version], budget, identity)
    if version == 8:
        try:
            check_render_headers(paths)
        except JobError:
            raise JobError("failed", "ANGLED_SCENE_VALIDATION") from None
    try:
        invoke(verifier)
    finally:
        unchanged()
        try:
            intact = _assets(generated, ROLES[version], budget, identity)[1] == before
        except (JobError, OSError):
            intact = False
        if not intact:
            raise JobError("failed", "VALIDATOR_MUTATED_ARTIFACT")
    try:
        metrics = json_load(metrics_path, 1 << 20)
        if len(records) != 2 or not all(successful_process(p) for p in records):
            raise ValueError("worker receipts")
        if version == 7:
            assess_native(metrics, plan, mesh)
            return paths, CAD_PIN, list(CAD_CHECKS), dict(metrics, preflight_seconds=preflight)
        assess_scene(metrics, plan_for_scene)
        if json_load(paths["scene-settings"], 1 << 20).get("trace") != trace:
            raise ValueError("scene transport identity")
        return paths, BLENDER_PIN, list(SCENE_CHECKS), dict(metrics, preflight_seconds=preflight)
    except (JobError, OSError, ValueError, TypeError, KeyError, ArithmeticError):
        raise JobError("failed", "ANGLED_NATIVE_VALIDATION" if version == 7
                       else "ANGLED_SCENE_VALIDATION") from None
