"""Frozen independent preworker adverse fixtures for the v3 joinery qualification."""
from copy import deepcopy

import os

from joinery_cases import alternate, board, cut, distributed, joint

# Cases return (test id, exact CLI result, fixture kwargs). No production imports.
BAD = (2, "invalid_input")
BLOCKED = (6,"blocked")
UNKNOWN = (3,"unsupported")

def sets(obj, **values):
    obj.update(values)
    return obj

def feature(data, part=0, index=0):
    return data["parts"][part]["features"][index]

def small_bad(mutate):
    data = alternate()
    mutate(data)
    return data

def adjacencies(name, offset):
    data = alternate()
    data["parts"][0]["features"].extend([
        cut(name+"-1","dado","t_min","w",14000,2000,2000),
        cut(name+"-2","dado","t_min","w",offset,2000,2000),
    ])
    return data

def triple():
    # All three raw pairs are declared, so undeclared-overlap cannot mask this.
    # Geometry is deliberately not compatible with the simultaneous declarations.
    d=alternate()
    d["parts"].append(deepcopy(d["parts"][1]))
    sets(d["parts"][2],part_id="third")
    d["parts"][1]["features"]=[cut("intersect","rabbet","t_max","w",0,1000,1000)]
    d["joints"].extend([joint("other","host","high","third"),
                        joint("pair","guest","intersect","third")])
    return d

def neck():
    # Guest local l is world y. Cut its t_max across local l, beginning at
    # world y=99.00 mm (1 mm below the host mouth) and ending before engagement.
    d=alternate()
    d["parts"][1]["features"]=[cut("neck","dado","t_max","w",2010,1000,1000)]
    return d

def intrusion():
    d=alternate()
    d["parts"][1]["features"]=[cut("intrude","rabbet","t_max","w",4000,1000,1000)]
    return d

def short_penetration():
    d=alternate()
    sets(d["parts"][1],position_um=[100000,95990,100000])
    d["joints"][0]["bottom_clearance_um"]=1010
    return d

def insufficient_neck():
    d=alternate()
    sets(d["parts"][1],position_um=[100000,99010,100000],stock_length_um=2980)
    return d

def side_clearance():
    d=alternate()
    d["joints"][0]["side_clearance_high_um"]=20
    return d

def many_features():
    d=distributed()
    # Introduce 33rd cut on a nonpair host; independent count guard rejects it.
    d["parts"][1]["features"].append(cut("extra","dado","t_min","l",6000,1000,1000))
    return d

def many_joints():
    d=distributed()
    d["joints"]=[sets(deepcopy(d["joints"][0]),joint_id=f"j-{i:02}") for i in range(33)]
    return d

def many_boards():
    d=distributed()
    d["parts"].append(board("extra",(1000,1000,1000),(0,0,0)))
    return d

def many_tools():
    d=alternate()
    d["tools"].extend(sets(deepcopy(d["tools"][0]),tool_id=f"bit-{i}") for i in range(8))
    return d

def as_symlink(root):
    (root/"copy.json").write_bytes((root/"concept.json").read_bytes())
    (root/"concept.json").unlink()
    (root/"concept.json").symlink_to("copy.json")

def as_hardlink(root):
    os.link(root/"concept.json",root/"copy.json")

def as_nested(root):
    (root/"nested").mkdir()

def setrole(t, value):
    t["outputs"][-1]=value

def negative_cases():
    def r(name,code,**opts): return name,(*BAD,code),opts
    def c(name,code,f): return r(name,code,concept=small_bad(f))
    yield r("task-missing","INVALID_SCHEMA",task=lambda t:t.pop("parameters"))
    yield r("task-extra","INVALID_SCHEMA",task=lambda t:sets(t,custom_script="none"))
    yield r("task-bool","INVALID_SCHEMA",task=lambda t:sets(t,schema_version=True))
    yield r("task-known-wrong-version","INVALID_SCHEMA",task=lambda t:sets(t,schema_version=2))
    yield "task-unknown-operation",(*UNKNOWN,"UNKNOWN_OPERATION"),dict(task=lambda t:sets(t,operation="freecad.unknown"))
    yield r("task-invalid-id","INVALID_TASK_ID",task=lambda t:sets(t,task_id="bad/alias"))
    yield r("task-invalid-units","INVALID_UNITS",task=lambda t:sets(t,parameters={"unit":"mm"}))
    yield r("task-path-alias","UNSAFE_ARTIFACT_NAME",task=lambda t:sets(t["inputs"][0],path="../concept.json"))
    yield r("task-duplicate-role","INVALID_OUTPUT_ROLES",task=lambda t:setrole(t,t["outputs"][0]))
    yield r("task-unsupported-role","INVALID_OUTPUT_ROLES",task=lambda t:setrole(t,"extra"))
    yield r("task-limit-time","INVALID_LIMIT",task=lambda t:sets(t["limits"],seconds=91))
    yield r("task-limit-memory","INVALID_LIMIT",task=lambda t:sets(t["limits"],memory_mib=255))
    yield r("task-limit-artifact","INVALID_LIMIT",task=lambda t:sets(t["limits"],artifact_mib=65))
    yield r("bad-task-bytes","INVALID_JSON",task_raw=b"{ malformed")
    yield r("duplicate-task-keys","DUPLICATE_FIELD",task_raw=b'{"schema_version":3,"schema_version":3}')
    yield r("oversize-task","ARTIFACT_SIZE",task_raw=b" "*65537)
    yield r("malformed-concept","INVALID_JSON",raw=b"{ malformed")
    yield r("duplicate-concept-key","DUPLICATE_FIELD",raw=b'{"schema_version":1,"schema_version":1}')
    yield r("nonfinite-concept","INVALID_NUMBER",raw=b'{"schema_version":Infinity}')
    yield r("oversize-concept","ARTIFACT_SIZE",raw=b" "*65537)
    yield r("forged-approval","UNAPPROVED_CONCEPT",concept=small_bad(lambda d:sets(d,label="Unapproved copy")),approval="0"*64)
    yield r("forged-input-hash","INPUT_HASH_MISMATCH",task=lambda t:sets(t["inputs"][0],sha256="0"*64))
    yield r("source-link","PATH_NOT_CANONICAL",prepare=as_symlink)
    yield r("source-hardlink","UNSAFE_INPUT",prepare=as_hardlink)
    yield r("root-overlap","OVERLAPPING_ROOTS",prepare=as_nested,root_mode="nested")
    yield "no-clobber",(*BLOCKED,"OUTPUT_EXISTS"),dict(sentinel=True)
    yield "tool-missing",(*BLOCKED,"MISSING_TOOL"),dict(omit_tool=True)
    yield c("negative-dimension","INVALID_JOINERY_CONCEPT",lambda d:sets(d["parts"][0],stock_thickness_um=-1000))
    yield c("zero-dimension","INVALID_JOINERY_CONCEPT",lambda d:sets(d["parts"][0],stock_thickness_um=0))
    yield c("bool-integer","INVALID_JOINERY_CONCEPT",lambda d:sets(d["parts"][0],stock_thickness_um=True))
    yield c("float-integer","INVALID_JOINERY_CONCEPT",lambda d:sets(d["parts"][0],stock_thickness_um=18250.0))
    yield c("fractional-grid","INVALID_JOINERY_CONCEPT",lambda d:sets(d["parts"][0],stock_thickness_um=18251))
    yield c("missing-feature-member","INVALID_JOINERY_FEATURE",lambda d:feature(d).pop("depth_um"))
    yield c("unknown-feature-member","INVALID_JOINERY_FEATURE",lambda d:sets(feature(d),stop_um=1000))
    yield c("unsupported-hole","INVALID_JOINERY_FEATURE",lambda d:sets(feature(d),kind="hole"))
    yield c("unsupported-pattern","INVALID_JOINERY_FEATURE",lambda d:sets(feature(d),kind="pattern"))
    yield c("unsupported-stopped","INVALID_JOINERY_FEATURE",lambda d:sets(feature(d),kind="stopped_dado"))
    yield c("concept-units","INVALID_UNITS",lambda d:sets(d,unit="mm"))
    yield c("part-id","INVALID_JOINERY_CONCEPT",lambda d:sets(d["parts"][0],part_id="a/../b"))
    yield c("duplicate-part","INVALID_JOINERY_CONCEPT",lambda d:sets(d["parts"][1],part_id="host"))
    yield c("wrong-cyclic-basis","INVALID_JOINERY_CONCEPT",lambda d:sets(d["parts"][0],axis_permutation=list("xzy")))
    yield c("wrong-grain","INVALID_JOINERY_CONCEPT",lambda d:sets(d["parts"][0],grain_axis="x"))
    yield c("position-range","INVALID_JOINERY_CONCEPT",lambda d:d["parts"][0]["position_um"].__setitem__(1,4096010))
    yield c("out-of-bounds-cut","INVALID_JOINERY_FEATURE",lambda d:sets(feature(d),width_um=30310))
    yield c("nonedge-rabbet","INVALID_JOINERY_FEATURE",lambda d:sets(feature(d),cross_start_um=1000))
    yield c("edge-dado","INVALID_JOINERY_FEATURE",lambda d:sets(feature(d),kind="dado"))
    yield c("all-width-rabbet","INVALID_JOINERY_FEATURE",lambda d:sets(feature(d),width_um=30300))
    def bad_depth(d,depth):
        sets(feature(d),depth_um=depth)
        d["tools"][0]["max_depth_um"]=20000
    yield c("through-thickness","INVALID_JOINERY_FEATURE",lambda d:bad_depth(d,18250))
    yield c("below-minimum-web","INVALID_JOINERY_FEATURE",lambda d:bad_depth(d,17260))
    yield r("touching-cuts","FEATURE_OVERLAP",concept=adjacencies("touch",16000))
    yield r("overlapping-cuts","FEATURE_OVERLAP",concept=adjacencies("overlap",15990))
    yield r("below-cut-spacing","FEATURE_OVERLAP",concept=adjacencies("gap",16990))
    yield c("duplicate-feature","INVALID_JOINERY_FEATURE",lambda d:d["parts"][0]["features"].append(deepcopy(feature(d))))
    yield c("dangling-tool","INVALID_JOINERY_TOOL",lambda d:sets(feature(d),tool_id="missing"))
    yield c("duplicate-tool","INVALID_JOINERY_TOOL",lambda d:d["tools"].append(deepcopy(d["tools"][0])))
    yield c("unused-tool","INVALID_JOINERY_TOOL",lambda d:d["tools"].append(sets(deepcopy(d["tools"][0]),tool_id="unused")))
    yield c("tool-too-wide","INVALID_JOINERY_TOOL",lambda d:sets(d["tools"][0],cut_width_um=3010))
    yield c("tool-too-shallow","INVALID_JOINERY_TOOL",lambda d:sets(d["tools"][0],max_depth_um=1990))
    yield c("dangling-feature","INVALID_JOINT",lambda d:sets(d["joints"][0],feature_id="missing"))
    yield c("dangling-part","INVALID_JOINT",lambda d:sets(d["joints"][0],guest_id="missing"))
    yield c("duplicate-joint","INVALID_JOINT",lambda d:d["joints"].append(deepcopy(d["joints"][0])))
    yield c("duplicate-pair","INVALID_JOINT",lambda d:d["joints"].append(joint("other","host","high","guest")))
    yield r("board-limit","INVALID_JOINERY_CONCEPT",concept=many_boards())
    yield r("feature-part-limit","INVALID_JOINERY_FEATURE",concept=small_bad(
        lambda d:d["parts"][0]["features"].extend(cut(f"over-{i}","dado","t_max","w",12000,2000,1800) for i in range(6))))
    yield r("feature-total-limit","INVALID_JOINERY_FEATURE",concept=many_features())
    yield r("joint-limit","INVALID_JOINT",concept=many_joints())
    yield r("tool-limit","INVALID_JOINERY_TOOL",concept=many_tools())
    yield r("undeclared-raw-overlap","UNDECLARED_RAW_OVERLAP",concept=small_bad(
        lambda d:d["parts"].extend([board("third",(1000,1000,1000),(119000,100010,119000))])))
    yield r("triple-raw-overlap","TRIPLE_RAW_OVERLAP",concept=triple())
    yield r("false-gap","JOINT_FIT_MISMATCH",concept=side_clearance())
    yield c("false-open-edge-gap","JOINT_FIT_MISMATCH",lambda d:sets(d["joints"][0],side_clearance_low_um=10))
    yield c("wrong-entry-face","JOINT_FIT_MISMATCH",lambda d:sets(feature(d),face="t_max"))
    yield r("subminimal-penetration","JOINT_FIT_MISMATCH",concept=short_penetration())
    yield r("absent-neck","JOINT_FIT_MISMATCH",concept=insufficient_neck())
    yield r("guest-neck-cut","JOINT_FIT_MISMATCH",concept=neck())
    yield r("guest-engagement-cut","JOINT_FIT_MISMATCH",concept=intrusion())
