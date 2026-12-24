#!/usr/bin/env python3
"""Bounded syntax/reference inventory only; does not establish buildability."""
import collections, json, pathlib, sys
def main(path):
    text=path.read_text(encoding="utf-8-sig")
    counts=collections.Counter()
    model_names=set()
    for n,line in enumerate(text.splitlines(),1):
        fields=line.split()
        if len(fields)>1 and fields[:2]==["0","FILE"]:
            model_names.add(" ".join(fields[2:]).lower())
        if fields and fields[0]=="1":
            if len(fields)!=15:
                raise ValueError(f"line {n}: expected 15 tokens, got {len(fields)}")
            for item in fields[2:14]: float(item)
            counts[fields[-1].lower()]+=1
    if not counts: raise ValueError("no parts")
    print(json.dumps({"model":path.name,"record_count":sum(counts.values()),"parts":counts,"submodel_headers":sorted(model_names),"qualification":"SYNTAX_ONLY"},indent=2))
if __name__=="__main__": main(pathlib.Path(sys.argv[1]))
