from itertools import product
import json
from pathlib import Path
import unittest
from agctl.context import replay

ROOT=Path(__file__).resolve().parents[2] / 'examples/context'

class BoundaryTests(unittest.TestCase):
    def setUp(self):self.c=json.loads((ROOT/'replay.json').read_text())

    def test_reference_replay(self):
        r=replay(self.c)['policies']
        self.assertFalse(r['never']['feasible'])
        for name in ('fixed','adaptive','hindsight_oracle'):
            self.assertTrue(r[name]['feasible'])
            self.assertEqual(r[name]['completed_units'],20)
        self.assertLessEqual(r['hindsight_oracle']['cost_usd'],r['adaptive']['cost_usd'])
        self.assertLess(r['adaptive']['cost_usd'],r['fixed']['cost_usd'])

    def test_oracle_matches_independent_exhaustive_enumeration(self):
        c=self.c;c['units']=c['units'][:8];c['current_context']=120000
        c['units'][2]['successor']['handoff_mode']='separate';c['units'][2]['successor']['handoff_fresh_tokens']=200
        r=replay(c)['policies']['hindsight_oracle']
        best=float('inf');limit=c['context_window']-c['output_reserve'];p=c['pricing']
        for actions in product((False,True),repeat=len(c['units'])):
            n=c['current_context'];cost=0;ok=True
            for u,reset in zip(c['units'],actions):
                s=u['successor']
                if reset:
                    if n+s.get('handoff_fresh_tokens',0)>limit:ok=False;break
                    cost+=s['orientation_cost_usd']+s['handoff_output_tokens']*p['output']/1e6
                    if s['handoff_mode']=='separate':cost+=(n*p['cache_read']+s.get('handoff_fresh_tokens',0)*p['fresh'])/1e6
                    n=s['ready_context']
                for row in u['steps']:
                    cost+=(n*p['cache_read']+row['growth']*p['fresh']+row['output']*p['output'])/1e6;n+=row['growth']
                    if n>limit:ok=False;break
                if not ok:break
            if ok:best=min(best,cost)
        self.assertTrue(r['feasible']);self.assertAlmostEqual(r['cost_usd'],best)

    def test_no_midunit_reset_when_unit_wont_fit(self):
        c=self.c;c['units']=c['units'][:1];c['units'][0]['steps']=[dict(growth=500000,output=10)]
        for r in replay(c)['policies'].values():self.assertFalse(r['feasible'])

    def test_no_terminal_reset(self):
        c=self.c;c['units']=c['units'][:1];r=replay(c)['policies']['hindsight_oracle']
        self.assertEqual(r['resets'],0)

if __name__=='__main__':unittest.main()
