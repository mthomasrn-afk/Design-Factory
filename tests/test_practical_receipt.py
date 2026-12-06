"""Independent receipt-boundary regressions for admitted woodworking geometry."""
from copy import deepcopy
import json
from math import pi
from pathlib import Path
import unittest

from design_factory.practical_oracle import evaluate
from design_factory.practical_wire import CAD_CHECKS, native_assess

ROOT = Path(__file__).resolve().parents[1]


def drilling_receipt():
    # N1 uses 9 panel bores and one end-grain bore. All bounds remain stock
    # bounds; the uncut stock has six plane faces. Use independent cylinder
    # volume/plane-count arithmetic, rather than the production certificate.
    model = evaluate(json.loads((ROOT/'examples/practical-n1-drilling.json').read_text()))
    native, step = {}, {}
    for pid, c in model['components'].items():
        stock = c['stock_bounds_um']
        length, width, height = (stock[i+3]-stock[i] for i in range(3))
        volume = length*width*height/10**9
        bounds = [v/1000 for v in stock]
        nplane = 6
        stages = []
        def record(n):
            return dict(bounds_mm=bounds[:], volume_mm3=volume, missing_mm3=0., excess_mm3=0.,
                        face_counts=dict(plane=nplane, cylinder=n, cone=0))
        stages.append(record(0))
        for i, cut in enumerate(c['cuts'], 1):
            assert cut['kind']=='cylinder'
            volume -= pi*cut['radius_um']**2*cut['length_um']/10**9
            k='xyz'.index(cut['axis'][-1])
            nplane += int(cut['length_um'] < stock[k+3]-stock[k])
            stages.append(record(i))
        native[pid] = dict(deepcopy(stages[-1]), stages=stages)
        step[pid] = deepcopy(stages[-1])
    contacts = dict(joints=model['joints'], pairs=[dict(component_ids=['endgrain','panel'], intersection_mm3=0.)])
    cert = {'bounded-test-certificate':True}
    receipt = dict(tool_version='26.3.0', checks=list(CAD_CHECKS[2:9]), native=native, step=step,
                   native_contacts=contacts, step_contacts=deepcopy(contacts), mesh=cert)
    return receipt, model, cert


class TestPracticalNativeReceipt(unittest.TestCase):
    def test_genuine_family_geometry_and_contradictory_receipts(self):
        receipt, model, cert = drilling_receipt()
        native_assess(receipt, model, cert)
        cases = {
            'missing curved surface':lambda r:r['native']['panel']['face_counts'].update(cylinder=0),
            'unrelated intermediate bounds':lambda r:r['native']['panel']['stages'][1].update(bounds_mm=[1,2,3,4,5,6]),
            'incorrect STEP face inventory':lambda r:r['step']['panel']['face_counts'].update(plane=1),
            'invalid initial stock':lambda r:r['native']['panel']['stages'][0]['face_counts'].update(plane=1),
            'unrelated final stage receipt':lambda r:r['native']['panel']['stages'][-1].update(missing_mm3=.0001),
            'spurious planar face':lambda r:r['step']['panel']['face_counts'].update(plane=100),
        }
        for label, mutate in cases.items():
            with self.subTest(label=label):
                altered=deepcopy(receipt)
                mutate(altered)
                with self.assertRaisesRegex(ValueError,'practical CAD verifier receipt mismatch'):
                    native_assess(altered, model, cert)
