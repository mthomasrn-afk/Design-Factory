#!/usr/bin/env python3
"""Fixture tests of stage gate and MPD inventory; no third-party dependencies."""
import importlib.util, pathlib, tempfile, json, csv
spec=importlib.util.spec_from_file_location("pipeline",pathlib.Path(__file__).with_name("pipeline.py"))
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
with tempfile.TemporaryDirectory() as t:
    root=pathlib.Path(t);source=root/"fixture.mpd"
    source.write_text("""0 FILE root.ldr
1 16 0 0 0 1 0 0 0 1 0 0 0 1 unit.ldr
1 16 0 0 0 1 0 0 0 1 0 0 0 1 unit.ldr
0 FILE unit.ldr
0 STEP
1 4 0 0 0 1 0 0 0 1 0 0 0 1 3001.dat
1 14 0 -24 0 1 0 0 0 1 0 0 0 1 3034.dat
""")
    assert m.run(source,root/"out")==0
    d=json.loads((root/"out"/"qualification.json").read_text())
    assert d["expanded_piece_count"]==4,d
    assert d["construction_ready"] is False
    assert all(x["status"]=="UNVERIFIED" for x in d["gates"].values())
    rows=list(csv.DictReader((root/"out"/"parts-provisional.csv").open()))
    assert len(rows)==2
    assert all(int(r["quantity"])==2 for r in rows)
    source.write_text("0 FILE root.ldr\n1 16 0 0 0 1 0 0 0 1 0 0 0 1 nonexistent.ldr\n")
    try:m.parse(source)
    except ValueError as e:assert "unresolved submodel" in str(e)
    else:raise AssertionError("missing submodel unexpectedly passed")
    print("PASS: expansion, inventory, hard gates, missing-submodel fail-closed")
