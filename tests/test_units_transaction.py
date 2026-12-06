"""Actual entry point transaction tests with a controlled private-style I/O seam."""
from argparse import Namespace
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from design_factory.units import __main__ as cli

def h(data):
    return hashlib.sha256(data).hexdigest()

class TestMeasurementTransaction(unittest.TestCase):
    def setUp(self):
        self.temp=TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()
        self.inbox=self.root/"in"; self.out=self.root/"out"
        self.inbox.mkdir();self.out.mkdir()
        self.req=self.inbox/"request.json"
        self.request={"schema_version":1,"request_id":"scratch","target_operation":"freecad.build-table",
                      "target_task_schema_version":1,"rounding":{"mode":"exact","max_error_um":0},
                      "concept":{"schema_version":1,"label":"Fixture","unit":"mm","top_material":"Oak",
                         "leg_material":"Maple","top_width":"25 in","top_depth":400,"top_thickness":24,
                         "leg_width":40,"leg_height":450,"inset":20}}
        self.original=cli.encode(self.request)
        self.req.write_bytes(self.original)

    def run_cli(self, approved=None):
        with patch.object(sys,"argv",["units","normalize","--request","request.json","--input-root",str(self.inbox),
                "--output-root",str(self.out),"--approved-request",approved or h(self.original)]), redirect_stdout(io.StringIO()) as log:
            code=cli.main()
            return code,json.loads(log.getvalue())

    def test_success_then_no_clobber(self):
        code,r=self.run_cli()
        self.assertEqual((code,r["status"],r["processes"]),(0,"success",[]))
        final=self.out/"scratch"
        raw=(final/"concept.json").read_bytes()
        self.assertEqual((json.loads(raw)["top_width"],h(raw)),(635,r["concept"]["sha256"]))
        self.assertEqual(json.loads((final/"normalization.json").read_bytes()),r)
        denied,j=self.run_cli()
        self.assertEqual((denied,j["code"]),(6,"OUTPUT_EXISTS"))
        self.assertEqual((final/"concept.json").read_bytes(),raw)

    def test_verifier_mutates_source_fails_closed(self):
        def attempted_external_mutation(req,doc,measurements):
            b=self.req.read_bytes()
            self.req.write_bytes(b[:-1]+b" ")
            return True
        with patch.object(cli,"verify_normalization",attempted_external_mutation):
            code,r=self.run_cli()
        self.assertEqual((code,r["code"],r["artifacts"],r["processes"]),(4,"SOURCE_MUTATED",[],[]))
        self.assertEqual(list(self.out.iterdir()),[])
        self.assertEqual(self.req.read_bytes(),self.original[:-1]+b" ") # no second/rollback write by CLI

    def test_partial_install_cleaned_without_marker(self):
        original=Path.replace
        def outage(path,dest):
            if path.name=="normalization.json":
                raise OSError("synthetic failure at marker publication")
            return original(path,dest)
        with patch.object(Path,"replace",outage):
            code,r=self.run_cli()
        self.assertEqual((code,r["status"],r["artifacts"]),(4,"failed",[]))
        self.assertEqual(list(self.out.iterdir()),[])
        self.assertEqual(self.req.read_bytes(),self.original)

    def test_false_receipt_denied_by_actual_entrypoint(self):
        original=cli.normalize
        def forged(req):
            data,measures=original(req)
            measures["records"][0]["error"]={"numerator":"1","denominator":"1"}
            return data,measures
        with patch.object(cli,"normalize",forged):
            code,r=self.run_cli()
        self.assertEqual(code,4)
        self.assertEqual((r["status"],r["artifacts"],r["processes"]),("failed",[],[]))
        self.assertEqual(list(self.out.iterdir()),[])
