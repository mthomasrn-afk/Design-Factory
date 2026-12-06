import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from design_factory.contracts import CAD,JobError,json_load,validate_concept,validate_task
from design_factory.execution import run
from design_factory.__main__ import identity

REPO=Path(__file__).resolve().parents[1]
class Foundation(unittest.TestCase):
    def setUp(self):
        sc=tempfile.TemporaryDirectory()
        self.addCleanup(sc.cleanup)
        self.root=Path(sc.name).resolve()
        self.src=self.root/"source"
        self.out=self.root/"out"
        self.src.mkdir()
        self.out.mkdir()
        payload=(REPO/"examples/concept.json").read_bytes()
        self.concept=self.src/"concept.json"
        self.concept.write_bytes(payload)
        self.approved=hashlib.sha256(payload).hexdigest()
        self.request={"schema_version":1,"task_id":"job","operation":"freecad.build-table","concept_sha256":self.approved,
                      "parameters":{"unit":"mm"},"inputs":[{"role":"concept","path":"concept.json","sha256":self.approved}],
                      "outputs":list(CAD),"limits":{"seconds":3,"memory_mib":1024,"artifact_mib":4}}

    def call(self,task=None,authority=None,root=None):
        self.target=self.src/"task.json"
        if task is not None:
            self.target.write_text(task if isinstance(task,str) else json.dumps(task))
        elif not self.target.exists():
            self.target.write_text(json.dumps(self.request))
        proc=subprocess.run([sys.executable,"-B","-m","design_factory","run","--task","task.json",
                             "--input-root",str(self.src),"--output-root",str(root or self.out),
                             "--approved-concept",authority or self.approved],cwd=REPO,capture_output=True)
        data=json.loads(proc.stdout)
        self.assertNotEqual(proc.returncode,0)
        self.assertEqual(data["artifacts"],[])
        self.assertFalse(any(self.out.glob("*/result.json")))
        self.assertFalse(any(self.out.glob(".design-*")))
        return data["status"],data["code"]

    def test_invalid_json_and_duplicate_key(self):
        for raw,code in (("{","INVALID_JSON"),('{"operation":1,"operation":2}',"DUPLICATE_FIELD")):
            self.assertEqual(self.call(raw),("invalid_input",code))

    def test_unsupported_and_nested_command_reject(self):
        self.assertEqual(self.call(dict(self.request,operation="shell.execute")),("unsupported","UNKNOWN_OPERATION"))
        self.assertEqual(self.call(dict(self.request,argv=["tool"])),("invalid_input","INVALID_SCHEMA"))

    def test_traversal_units_and_limits(self):
        item=self.request["inputs"][0]
        self.assertEqual(self.call(dict(self.request,inputs=[dict(item,path="../private")])),("invalid_input","INVALID_SCHEMA"))
        self.assertEqual(self.call(dict(self.request,parameters={"unit":"inch"})),("invalid_input","INVALID_UNITS"))
        self.assertEqual(self.call(dict(self.request,limits={"seconds":900,"memory_mib":1024,"artifact_mib":4})),
                         ("invalid_input","INVALID_LIMIT"))

    def test_bad_concept_type_and_overlap(self):
        d=json_load(self.concept)
        for bad in (dict(d,leg_width=True),dict(d,top_depth=200,leg_width=90,inset=30)):
            with self.assertRaises(JobError):
                validate_concept(bad)

    def test_symlink_and_mismatched_identity(self):
        original=self.root/"other.json"
        self.concept.replace(original)
        self.concept.symlink_to(original)
        self.assertEqual(self.call(),("invalid_input","PATH_NOT_CANONICAL"))
        self.concept.unlink()
        self.concept.write_bytes(b"{}")
        self.assertEqual(self.call(),("invalid_input","INPUT_HASH_MISMATCH"))

    def test_no_overwrite_missing_dependency_and_scope(self):
        self.assertEqual(self.call(authority="a"*64),("invalid_input","UNAPPROVED_CONCEPT"))
        self.assertEqual(self.call(root=self.src),("invalid_input","OVERLAPPING_ROOTS"))
        self.assertEqual(self.call(),("blocked","MISSING_TOOL"))
        f=self.out/"job"
        f.mkdir()
        (f/"preserve.txt").write_text("first")
        self.assertEqual(self.call(),("blocked","OUTPUT_EXISTS"))
        self.assertEqual((f/"preserve.txt").read_text(),"first")

    def test_timeout_nonzero_bounded_logs_and_child_cleanup(self):
        exe=str(Path(sys.executable).resolve())
        lim={"seconds":1,"memory_mib":1024,"artifact_mib":4}
        result=run([exe,"-c","import sys; print('x'*65536); sys.exit(9)"],self.root,lim)
        self.assertEqual(result["exit"],9)
        self.assertEqual(len(result["log"]),32768)
        self.assertTrue(result["log_at_limit"])
        leaf="import time; from pathlib import Path; time.sleep(1.4); Path('late').touch()"
        launcher="import subprocess,sys; subprocess.Popen([sys.executable,'-c',sys.argv[1]]); import time; time.sleep(8)"
        result=run([exe,"-c",launcher,leaf],self.root,lim)
        self.assertTrue(result["timed_out"])
        time.sleep(.5)
        self.assertFalse((self.root/"late").exists())

    def test_missing_empty_and_overlimit_output(self):
        hypothetical=self.root/"document.FCStd"
        for b in (None,b"",b"12345"):
            if b is not None:
                hypothetical.write_bytes(b)
            with self.subTest(b=b),self.assertRaises(JobError) as failure:
                identity({"native-cad":hypothetical},4)
            self.assertEqual(failure.exception.code,"INVALID_ARTIFACT")
