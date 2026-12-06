"""Bind the accepted exchange and two native Blender passes to one transaction."""
from itertools import combinations
import struct
import time
from .contracts import JobError, json_load, sha, write_json
from .joinery_scene import CHECKS, INPUT_LIMITS, NATIVE_VERSION, OUTPUTS, numeric, preflight, successful_process

def volume_receipt_ceiling(part, triangle_count):
    """Conservative determinant error ceiling at the existing 5 um tolerance.

    Each source coordinate is inside the pivot-centred stock envelope. For
    each triangle, the six signed products have the same axis-wise absolute
    upper bound; division by six cancels the six terms. Expand the seven
    nonempty error products, then allow the verifier's float64 arithmetic
    margins. This is an upper bound, not a substitute for native measurement.
    """
    b, pivot = part["stock_bounds_um"], part["pivot_um"]
    x, y, z = [max(abs(b[i]-pivot[i]), abs(b[i+3]-pivot[i]))/1000
               for i in range(3)]
    e = .005 + (max(1., x, y, z)+.005)*2**-48
    margin = e*(x*y+x*z+y*z) + e*e*(x+y+z) + e**3
    rounding = (x+e)*(y+e)*(z+e)*2**-46
    target = int(part["finished_volume_um3"])/1e9
    return (triangle_count*(margin+rounding)+target*2**-48)*(1+2**-40)+1e-12


def valid_contrast(values):
    # Native verifier rounds luma endpoints to six decimals. Permit only that
    # rounding allowance, never a blank or reversed range or too few bins.
    return (type(values) is list and len(values)==3 and
            all(numeric(x,0,1) for x in values[:2]) and
            type(values[2]) is int and 5<=values[2]<=256 and
            values[1]-values[0]>=.035-1e-6-1e-12)


def assess(metrics, plan):
    """Validate closed, bounded, semantically bound verifier receipts, not arbitrary prose."""
    def check(ok):
        if not ok:
            raise ValueError("invalid joinery scene measurement")
    def vector(v,n,lo,hi):
        return type(v) is list and len(v)==n and all(numeric(x,lo,hi) for x in v)
    def keys(v,k):
        return type(v) is dict and set(v)==set(k.split())
    def count(v,lo,hi):
        return type(v) is int and lo<=v<=hi
    check(keys(metrics,"version checks worst_error_mm states"))
    if metrics["version"]!=NATIVE_VERSION:
        raise JobError("blocked","UNSUPPORTED_NATIVE_VERSION")
    check(metrics["checks"]==list(CHECKS[4:12]) and numeric(metrics["worst_error_mm"],0,.005) and
          keys(metrics["states"],"assembled exploded"))
    static={p["part_id"]:p for p in plan["parts"]}
    mesh={p["part_id"]:p for p in plan["mesh"]["parts"]}
    worst=0
    for name,state in metrics["states"].items():
        parts=state.get("parts") if type(state) is dict else None
        check(keys(state,"parts screen_bounds frame_guard_m image scratch_edit separation") and
              type(parts) is dict and set(parts)==set(static) and
              vector(state["screen_bounds"],4,.06,.94) and numeric(state["frame_guard_m"],0,.01))
        x0,y0,x1,y1=state["screen_bounds"]
        check(x0<x1 and y0<y1 and abs(x0+x1-1)<=(1/480+1e-8) and abs(y0+y1-1)<=(1/360+1e-8))
        rows={p["part_id"]:p for p in plan["states"][name]}
        for pid,p in parts.items():
            check(keys(p,"bounds_mm vertex_count triangle_count volume_mm3 volume_error_bound_mm3 source_volume_um3 worst_error_mm"))
            v=static[pid]["finished_volume_um3"]
            check(vector(p["bounds_mm"],6,-32768,32768) and
                  all(abs(x-y/1000)<=.005 for x,y in zip(p["bounds_mm"],rows[pid]["finished_bounds_um"])) and
                  count(p["vertex_count"],len(mesh[pid]["vertices_um"]),len(mesh[pid]["vertices_um"])) and
                  count(p["triangle_count"],len(mesh[pid]["triangles"]),len(mesh[pid]["triangles"])) and
                  p["source_volume_um3"]==v and numeric(p["worst_error_mm"],0,.005) and
                  numeric(p["volume_mm3"],0,1e12) and p["volume_mm3"]>0 and
                  numeric(p["volume_error_bound_mm3"],0, min(1e12,
                          volume_receipt_ceiling(static[pid],p["triangle_count"]))) and
                  abs(p["volume_mm3"]-int(v)/1e9)<=p["volume_error_bound_mm3"])
            worst=max(worst,p["worst_error_mm"])
        im=state["image"]
        check(keys(im,"sampled_luma_range_and_bins rgb_max_abs rgb_mean_abs rgb_diff_over_one_code") and
              valid_contrast(im["sampled_luma_range_and_bins"]) and
              numeric(im["rgb_max_abs"],0,4/255+1e-7+5e-10) and
              numeric(im["rgb_mean_abs"],0,.0002000005) and count(im["rgb_diff_over_one_code"],0,518))
        scratch=state["scratch_edit"]
        check(keys(scratch,"camera_shift_m inverted_part_id inverted_bounds_mm worst_error_mm") and
              scratch["camera_shift_m"]==[.05,0,0] and numeric(scratch["worst_error_mm"],0,.005))
        worst=max(worst,scratch["worst_error_mm"])
        if name=="assembled":
            check(state["separation"] is None and scratch["inverted_part_id"] is None and
                  scratch["inverted_bounds_mm"] is None)
            continue
        def rank(pid):
            return -sum(d*d for d in rows[pid]["displacement_um"]),pid
        pid=min(rows,key=rank)
        check(rank(pid)[0]<0 and scratch["inverted_part_id"]==pid and
              vector(scratch["inverted_bounds_mm"],6,-32768,32768) and all(
              abs(x-y/1000)<=.005 for x,y in zip(scratch["inverted_bounds_mm"],static[pid]["finished_bounds_um"])))
        boxes={p:[v+rows[p]["displacement_um"][i%3] for i,v in enumerate(z["stock_bounds_um"])]
               for p,z in static.items()}
        exact=min(max(max(a[i]-b[i+3],b[i]-a[i+3]) for i in range(2))
                  for a,b in combinations(boxes.values(),2))
        s=state["separation"]
        check(keys(s,"exact_min_gap_um native_min_gap_mm pairs_checked") and
              count(s["exact_min_gap_um"],exact,exact) and exact>=plan["layout"]["gap_um"] and
              count(s["pairs_checked"],len(parts)*(len(parts)-1)//2,len(parts)*(len(parts)-1)//2) and
              numeric(s["native_min_gap_mm"],exact/1000-.01,exact/1000+.01))
    check(metrics["worst_error_mm"]==worst)

def adapt(a,work,staged,generated,limits,records,*,here,configure,execute,identity,source_check,source_ids):
    def ensure(extra=()):
        try:
            source_check()
            if any(sha(staged[r],INPUT_LIMITS[r])!=source_ids[r] for r in staged):
                raise ValueError()
            if any(sha(path,cap)!=before for path,cap,before in extra):
                raise ValueError()
        except (OSError,JobError,ValueError):
            raise JobError("failed","WORKER_MUTATED_INPUT") from None
    start=time.perf_counter()
    ensure()
    trace, counts, plan=preflight(staged,source_ids,a.approved_concept,a.approved_cad_manifest)
    exe=configure(a.blender)
    trace_file=work/"trace.json"
    transport=work/"transport.json"
    write_json(trace_file,trace)
    write_json(transport,plan)
    bindings=[(p,n,sha(p,n)) for p,n in ((trace_file,65536),(transport,16<<20))]
    args=[exe,"--background","--factory-startup","--disable-autoexec","--threads","2",
          "--python-exit-code","7","--python"]
    ensure(bindings)
    duration=round(time.perf_counter()-start,6)
    try:
        execute([*args,here/"blender_joinery_build.py","--",generated,transport],
                work,limits,records,scratch_mib=256)
    finally:
        ensure(bindings)
    assets={r:generated/p for r,p in OUTPUTS.items()}
    inventory=set(OUTPUTS.values())
    if {p.name for p in generated.iterdir()}!=inventory:
        raise JobError("failed","UNEXPECTED_ARTIFACT")
    before=identity(assets,limits["artifact_mib"]<<20)
    for role in ("assembled-render","exploded-render"):
        with assets[role].open("rb") as f:
            h=f.read(29)
        if (len(h)!=29 or h[:16]!=b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
            or struct.unpack(">IIBBBBB",h[16:])!=(480,360,8,2,0,0,0)):
            raise JobError("failed","JOINERY_SCENE_VALIDATION")
    try:
        settings=json_load(assets["scene-settings"],1<<20)
        if type(settings) is not dict or settings.get("trace")!=trace:
            raise ValueError()
    except (OSError,JobError,ValueError):
        raise JobError("failed","JOINERY_SCENE_VALIDATION") from None
    scratch=work/"verify"
    scratch.mkdir()
    metric_file=scratch/"validation.json"
    ensure(bindings)
    try:
        execute([*args,here/"blender_joinery_verify.py","--",generated,staged["concept"],staged["joinery-mesh"],
                 trace_file,scratch,metric_file],work,limits,records,scratch_mib=256)
    except JobError as e:
        if e.code=="WORKER_FAILED":
            raise JobError("failed","JOINERY_SCENE_VALIDATION") from None
        raise
    finally:
        ensure(bindings)
        if {p.name for p in generated.iterdir()}!=inventory or identity(assets,limits["artifact_mib"]<<20)!=before:
            raise JobError("failed","VALIDATOR_MUTATED_ARTIFACT")
    try:
        metrics=json_load(metric_file,1<<20)
        assess(metrics,plan)
        if len(records)!=2 or not all(successful_process(p) for p in records):
            raise ValueError()
    except JobError as e:
        if e.status=="blocked":
            raise
        raise JobError("failed","JOINERY_SCENE_VALIDATION") from None
    except (OSError,ValueError,KeyError,TypeError,ArithmeticError):
        raise JobError("failed","JOINERY_SCENE_VALIDATION") from None
    return assets,NATIVE_VERSION,list(CHECKS),dict(metrics,trace=trace,complexity=counts,preflight_seconds=duration)
