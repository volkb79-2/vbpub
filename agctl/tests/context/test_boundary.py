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

    def test_replay_rejects_bad_top_level_and_unit_shapes(self):
        invalid = [
            [],
            {**self.c, 'unknown': True},
            {**self.c, 'history_miss_fraction': 1.1},
            {**self.c, 'output_reserve': self.c['context_window']},
            {**self.c, 'units': []},
            {**self.c, 'units': None},
        ]
        for config in invalid:
            with self.subTest(config=config), self.assertRaises(ValueError):
                replay(config)

        missing = dict(self.c)
        del missing['pricing']
        with self.assertRaisesRegex(ValueError, 'invalid replay config'):
            replay(missing)

        extra_key = json.loads(json.dumps(self.c))
        extra_key['units'][0]['unexpected'] = True
        with self.assertRaisesRegex(ValueError, 'unknown work unit keys'):
            replay(extra_key)

        empty_steps = json.loads(json.dumps(self.c))
        empty_steps['units'][0]['steps'] = []
        with self.assertRaisesRegex(ValueError, 'productive requests'):
            replay(empty_steps)

        malformed_step = json.loads(json.dumps(self.c))
        malformed_step['units'][0]['steps'] = [{'growth': 1}]
        with self.assertRaisesRegex(ValueError, 'invalid replay config'):
            replay(malformed_step)

    def test_fixed_policy_resets_or_continues_and_adaptive_policy_is_feasible(self):
        def config(fixed_threshold):
            return {
                'pricing': {'fresh': .3, 'cache_read': .006, 'output': 1.2},
                'context_window': 1000,
                'output_reserve': 100,
                'current_context': 200,
                'history_miss_fraction': 0,
                'initial_growth': 10,
                'fixed_threshold': fixed_threshold,
                'units': [{
                    'name': 'u',
                    'steps': [{'growth': 10, 'output': 2}],
                    'successor': {'ready_context': 100, 'orientation_cost_usd': .1},
                    'estimated_requests': 1,
                    'estimated_growth_tokens': 10,
                }],
            }

        resetting = replay(config(205))['policies']
        continuing = replay(config(500))['policies']
        self.assertEqual(resetting['fixed']['trace'][0]['action'], 'reset')
        self.assertEqual(continuing['fixed']['trace'][0]['action'], 'continue')
        self.assertTrue(resetting['adaptive']['feasible'])

    def test_unavailable_resets_and_infeasible_work_leave_oracle_reason(self):
        def config(successor, *, current=850, growth=100, replaced_tail=0):
            return {
                'pricing': {'fresh': .3, 'cache_read': .006, 'output': 1.2},
                'context_window': 1000,
                'output_reserve': 100,
                'current_context': current,
                'history_miss_fraction': 0,
                'initial_growth': growth,
                'fixed_threshold': 500,
                'units': [{
                    'steps': [{'growth': growth, 'output': 2, 'replaced_tail': replaced_tail}],
                    'successor': successor,
                    'estimated_requests': 1,
                    'estimated_growth_tokens': growth,
                }],
            }

        separate_handoff = {
            'ready_context': 100,
            'orientation_cost_usd': .1,
            'handoff_mode': 'separate',
            'handoff_fresh_tokens': 100,
        }
        by_fresh_tokens = replay(config(separate_handoff))['policies']['hindsight_oracle']
        self.assertFalse(by_fresh_tokens['feasible'])
        self.assertIn('no feasible', by_fresh_tokens['reason'])

        output_over_reserve = dict(separate_handoff, handoff_fresh_tokens=0, handoff_output_tokens=101)
        by_output = replay(config(output_over_reserve))['policies']['hindsight_oracle']
        self.assertFalse(by_output['feasible'])
        self.assertIn('no feasible', by_output['reason'])

        too_small_for_replacement = replay(
            config({'ready_context': 10, 'orientation_cost_usd': .1}, current=10, growth=10, replaced_tail=20)
        )['policies']['hindsight_oracle']
        self.assertFalse(too_small_for_replacement['feasible'])
        self.assertIn('no feasible', too_small_for_replacement['reason'])

    def test_adaptive_catches_successor_without_handoff_headroom(self):
        config = {
            'pricing': {'fresh': .3, 'cache_read': .006, 'output': 1.2},
            'context_window': 1000,
            'output_reserve': 100,
            'current_context': 200,
            'history_miss_fraction': 0,
            'initial_growth': 10,
            'fixed_threshold': 500,
            'units': [{
                'steps': [{'growth': 10, 'output': 2}],
                'successor': {
                    'ready_context': 795,
                    'orientation_cost_usd': .1,
                    'handoff_mode': 'separate',
                    'handoff_fresh_tokens': 100,
                },
                'estimated_requests': 1,
                'estimated_growth_tokens': 10,
            }],
        }
        report = replay(config)
        self.assertTrue(report['policies']['adaptive']['feasible'])
        self.assertTrue(report['policies']['hindsight_oracle']['feasible'])

    def test_oracle_replaces_a_costlier_path_when_boundary_states_merge(self):
        config = {
            'pricing': {'fresh': 0, 'cache_read': 1, 'output': 0},
            'context_window': 10000,
            'output_reserve': 100,
            'current_context': 800,
            'history_miss_fraction': 0,
            'initial_growth': 10,
            'fixed_threshold': 900,
            'units': [
                {
                    'name': 'expensive-predecessor',
                    'steps': [{'growth': 10, 'output': 0}],
                    'successor': {'ready_context': 100, 'orientation_cost_usd': .00001},
                    'estimated_requests': 1,
                    'estimated_growth_tokens': 10,
                },
                {
                    'name': 'merged-boundary',
                    'steps': [{'growth': 10, 'output': 0}],
                    'successor': {'ready_context': 110, 'orientation_cost_usd': 0},
                    'estimated_requests': 1,
                    'estimated_growth_tokens': 10,
                },
            ],
        }

        oracle = replay(config)['policies']['hindsight_oracle']

        self.assertEqual([row['action'] for row in oracle['trace']], ['reset', 'continue'])
        self.assertAlmostEqual(oracle['cost_usd'], .00022)

if __name__=='__main__':unittest.main()
