"""Regression probes from independent stock optimization acceptance."""
import json
import unittest
from xml.etree import ElementTree as ET
from design_factory.contracts import JobError
from design_factory.optimization import model, report, solver, verify


class StockReview(unittest.TestCase):
    def demand(self, width=4, mode='crosscut'):
        return model.Demand('d@1',mode,'oak',(10,width,2),(0,0,0),'length',False,{})

    def stock(self, width, mode='crosscut'):
        return model.Stock('s@1',mode,'oak',(30,width,2),'length',False,(0,0,0,0),1,(1,1,1))

    def test_crosscut_width_mismatch(self):
        for width in (3,5,6,20):
            with self.subTest(width=width):
                d,s=[self.demand()],[self.stock(width)]
                result=solver.solve(d,s)
                self.assertEqual(result['status'],'PROVEN_INFEASIBLE')
                self.assertEqual(result['shortages'],['d@1'])
                self.assertEqual(verify.verify(result,d,s),[])
        d,s=[self.demand()],[self.stock(4)]
        self.assertTrue(verify.verify(solver.solve(d,s),d,s))
        # A wider sheet is valid only in the explicitly admitted rip mode.
        d,s=[self.demand(mode='guillotine')],[self.stock(6,mode='guillotine')]
        self.assertTrue(verify.verify(solver.solve(d,s),d,s))

    def test_layout_label_position_and_size(self):
        d,s=[self.demand()],[self.stock(4)]
        solved=solver.solve(d,s)
        plan=report.plan_document(solved,verify.verify(solved,d,s),d,s,[],{})
        settings={'mode':'metric','fraction_denominator':64,'inch_decimal_places':4,
                  'metric_decimal_places':6,'metric_unit':'mm'}
        docs=report.render(plan,settings)
        report.verify_docs(docs,settings)
        for kind in ('blank-label','stock-label'):
            for attr, value in (('x','999999999'),('y','999999999'),('font-size','0'),('x',None)):
                with self.subTest(kind=kind,attr=attr,value=value):
                    tampered=dict(docs)
                    root=ET.fromstring(docs['stock-layout'])
                    label=next(x for x in root.iter() if x.get('data-kind')==kind)
                    if value is None:
                        del label.attrib[attr]
                    else:
                        label.set(attr,value)
                    tampered['stock-layout']=ET.tostring(root)
                    tampered['artifact-manifest']=report.canonical(report.make_manifest(tampered))
                    with self.assertRaises(JobError) as error:
                        report.verify_docs(tampered,settings)
                    self.assertEqual(error.exception.code,'OPTIMIZATION_REPORT')
