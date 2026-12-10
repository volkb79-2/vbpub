import json
import math
from dataclasses import replace
from pathlib import Path
import unittest
import agctl.context as context_package
from agctl.context import *


class ModelTests(unittest.TestCase):
    def setUp(self):
        root = Path(__file__).resolve().parents[2] / 'examples/context'
        self.s = scenario_from_dict(json.loads((root/'scenarios.json').read_text())['scenarios'][0])

    def test_orientation(self):
        result=orientation_ledger(self.s)
        self.assertEqual(result['ready_context'],70000)
        self.assertEqual(sum(r['new_cold_tokens'] for r in result['rows']),70000)
        self.assertEqual(sum(r['expected_cached_tokens'] for r in result['rows']),115000)
        self.assertAlmostEqual(result['cost_usd'],.02313)

    def test_analytic_optimum(self):
        for w in [self.s.workload,replace(self.s.workload,miss_probability=.03,miss_fraction=.5),replace(self.s.workload,growth=2500,extra_fresh_tokens=500)]:
            for handoff in [0,1500]:
                s=replace(self.s,workload=w,handoff_output_tokens=handoff,handoff_fresh_tokens=100 if handoff else 0)
                optimum=optimize(s)
                brute=min((cycle(s,i) for i in range(1,optimum['max_interval']+1)),key=lambda c:c['cost_per_productive_request_usd'])
                self.assertEqual(optimum['interval'],brute['interval'])

    def test_forecast(self):
        for horizon in [1,50,100,1000]:
            for initial in [False,True]:
                s=replace(self.s,horizon=horizon)
                interval=optimize(s)['interval']; threshold=s.ready_context+interval*s.workload.growth
                expected=0; n=s.current_context; resets=0
                if initial:
                    expected+=reset_cost(s,n); n=s.ready_context; resets+=1
                for _ in range(horizon):
                    if n+s.workload.growth>threshold:
                        expected+=reset_cost(s,n); n=s.ready_context; resets+=1
                    expected+=productive_cost(s,n,1); n+=s.workload.growth
                r=forecast(s,interval,reset_now=initial)
                self.assertAlmostEqual(r['cost_usd'],expected)
                self.assertEqual((r['resets'],r['end_context']),(resets,n))

    def test_no_terminal_reset(self):
        s=replace(self.s,current_context=self.s.ready_context,horizon=10)
        self.assertEqual(forecast(s,10)['resets'],0)

    def test_finite_break_even(self):
        s=replace(self.s,context_window=1_000_000,horizon=100)
        a=analyze(s); f=a['forecasts']; k=a['current_reset_cost_usd']
        self.assertAlmostEqual(f['continue_without_reset']['cost_usd']-f['reset_now_then_continue']['cost_usd'],100*(s.current_context-s.ready_context)*s.history_rate-k)

    def test_zero_growth_and_window(self):
        s=replace(self.s,workload=replace(self.s.workload,growth=0))
        self.assertIsNone(optimize(s)['interval'])
        self.assertFalse(forecast(self.s,None)['feasible'])
        with self.assertRaises(ValueError):
            replace(self.s,current_context=999999)

    def test_review_regressions(self):
        s=replace(self.s,orientation=self.s.orientation+(OrientationStep(0,100),))
        self.assertEqual(orientation_ledger(s)['ready_context'],70000)
        self.assertFalse(forecast(s,100000)['feasible'])
        with self.assertRaises(ValueError):productive_cost(s,-10,1)
        with self.assertRaises(ValueError):replace(s,handoff_output_tokens=s.output_reserve+1)

    def test_write_and_misses(self):
        s=replace(self.s,pricing=Pricing(.3,.006,1.2,.4,.5),orientation_miss_fraction=.1)
        ledger=orientation_ledger(s)
        self.assertAlmostEqual(sum(r['expected_cold_tokens'] for r in ledger['rows']),81500)
        self.assertAlmostEqual(ledger['cost_usd'],81500*.35/1e6+103500*.006/1e6+1200*1.2/1e6)

    def test_missing_cache_miss_inputs_are_refused_by_name(self):
        root = Path(__file__).resolve().parents[2] / 'examples/context'
        raw = json.loads((root/'scenarios.json').read_text())['scenarios'][0]
        del raw['workload']['miss_probability']
        with self.assertRaisesRegex(ValueError, 'miss_probability'):
            scenario_from_dict(raw)
        raw = json.loads((root/'scenarios.json').read_text())['scenarios'][0]
        del raw['orientation_miss_fraction']
        with self.assertRaisesRegex(ValueError, 'orientation_miss_fraction'):
            scenario_from_dict(raw)

    def test_missing_price_growth_and_headroom_inputs_are_refused_by_name(self):
        root = Path(__file__).resolve().parents[2] / 'examples/context'
        original = json.loads((root/'scenarios.json').read_text())['scenarios'][0]
        for section, key in (('pricing', 'fresh'), ('workload', 'growth'), (None, 'context_window')):
            raw = json.loads(json.dumps(original))
            if section is None:
                del raw[key]
            else:
                del raw[section][key]
            with self.subTest(field=key), self.assertRaisesRegex(ValueError, key):
                scenario_from_dict(raw)

    def test_infeasible_forecast_has_reason_and_unavailable_cost_status(self):
        forecast_result = forecast(self.s, None)
        analysis = analyze(self.s)

        self.assertFalse(forecast_result['feasible'])
        self.assertIsNone(forecast_result['cost_usd'])
        self.assertTrue(forecast_result['reason'])
        self.assertFalse(analysis['forecasts']['continue_without_reset']['feasible'])
        self.assertEqual(analysis['availability']['current_reset_cost_usd']['state'], 'available')

    def test_an_unfeasible_handoff_cost_has_a_reason(self):
        scenario = replace(self.s, handoff_fresh_tokens=40000)
        analysis = analyze(scenario)

        self.assertIsNone(analysis['current_reset_cost_usd'])
        self.assertEqual(analysis['availability']['current_reset_cost_usd']['state'], 'unavailable')
        self.assertIn('handoff request', analysis['availability']['current_reset_cost_usd']['reason'])

    def test_cache_write_price_requires_an_explicit_write_fraction(self):
        with self.assertRaisesRegex(ValueError, 'write_fraction is required'):
            Pricing(.3, .006, 1.2, .4)

    def test_context_package_refuses_unknown_public_names(self):
        with self.assertRaisesRegex(AttributeError, 'unknown_name'):
            context_package.unknown_name


if __name__=='__main__':
    unittest.main()
