import json, unittest
from oracle import ROOT, simulate, reduce_faults, examples
class TestModel(unittest.TestCase):
    def setUp(self):
        self.s=json.loads((ROOT/'examples/retry.json').read_text())
    def test_fixture(self):
        self.assertEqual(examples(), json.loads((ROOT/'examples/expected.json').read_text()))
    def test_controls(self):
        r=examples()
        self.assertEqual([v['status'] for v in r.values()],['violation','violation','pass','pass'])
        self.assertEqual([e['ms'] for e in r['original']['events'] if e['outcome']=='debit committed'],[10,50])
        self.assertTrue(r['fixed']['events'][-1]['acked'])
    def test_reduction(self):
        self.assertEqual([f['id'] for f in reduce_faults(self.s)['faults']],['restart'])
    def test_budget(self):
        for limits in [dict(max_events=2),dict(horizon_ms=49)]:
            self.assertEqual(simulate(dict(self.s,**limits))['status'],'inconclusive')
    def test_lost_ack_only(self):
        r=simulate(dict(self.s,faults=[dict(id='lost',kind='drop_ack',attempt=1)]))
        self.assertEqual(r['status'],'pass')
        self.assertEqual(r['events'][-1]['debits'],1)
    def test_order(self):
        r=simulate(dict(self.s,faults=[dict(id='f',kind='outage',start_ms=15,end_ms=22)]))
        self.assertEqual([e['event'] for e in r['events'] if e['ms']==15],['crash','flush'])
    def test_repeat(self):
        self.assertEqual([simulate(self.s) for _ in range(100)],[simulate(self.s)]*100)
if __name__=='__main__':
    unittest.main()
