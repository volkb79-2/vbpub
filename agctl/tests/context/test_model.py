import json
import math
from dataclasses import replace
from pathlib import Path
import unittest
import agctl.context as context_package
from agctl.context import *
from agctl.context.model import number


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

    def test_pricing_and_workload_refuse_invalid_miss_and_write_fractions(self):
        with self.assertRaisesRegex(ValueError, 'write_fraction must be <= 1'):
            Pricing(.3, .006, 1.2, .4, 1.1)
        with self.assertRaisesRegex(ValueError, 'requires cache_write'):
            Pricing(.3, .006, 1.2, None, .5)
        with self.assertRaisesRegex(ValueError, 'miss_fraction must be <= 1'):
            replace(self.s.workload, miss_fraction=1.1)

    def test_numeric_input_validator_rejects_nonfinite_noninteger_and_below_minimum(self):
        invalid = (
            (True, {}),
            ('1', {}),
            (math.inf, {}),
            (-1, {}),
            (1.5, {'integer': True}),
            (0, {'minimum': 1}),
        )
        for value, options in invalid:
            with self.subTest(value=value, options=options), self.assertRaises(ValueError):
                number('value', value, **options)
        self.assertEqual(number('value', 1, integer=True, minimum=1), 1)

    def test_scenario_rejects_invalid_name_orientation_and_handoff_budget(self):
        invalid = (
            lambda: replace(self.s, name="  "),
            lambda: replace(self.s, orientation=()),
            lambda: replace(self.s, orientation=(OrientationStep(0, 1),)),
            lambda: replace(self.s, orientation_miss_fraction=1.1),
            lambda: replace(self.s, handoff_output_tokens=self.s.output_reserve + 1),
        )
        for build in invalid:
            with self.subTest(build=build), self.assertRaises(ValueError):
                build()

    def test_scenario_refuses_replaced_tail_and_unfit_growth_or_handoff(self):
        large_tail = replace(self.s.workload, extra_fresh_tokens=self.s.ready_context + 1)
        too_much_growth = replace(self.s.workload, growth=self.s.limit)

        with self.assertRaisesRegex(ValueError, 'extra_fresh_tokens'):
            replace(self.s, workload=large_tail)
        with self.assertRaisesRegex(ValueError, 'one productive request cannot fit'):
            replace(self.s, workload=too_much_growth)
        with self.assertRaisesRegex(ValueError, 'plus handoff cannot fit'):
            replace(self.s, handoff_fresh_tokens=self.s.limit - self.s.ready_context,
                    handoff_output_tokens=1)

        smaller_current = replace(
            self.s,
            current_context=self.s.ready_context - 1,
            workload=replace(self.s.workload, extra_fresh_tokens=self.s.ready_context - 1),
        )
        self.assertEqual(smaller_current.workload.extra_fresh_tokens, self.s.ready_context - 1)
        with self.assertRaisesRegex(ValueError, 'extra_fresh_tokens'):
            replace(smaller_current, current_context=self.s.ready_context - 2,
                    workload=replace(smaller_current.workload, extra_fresh_tokens=self.s.ready_context - 1))

        with self.assertRaisesRegex(ValueError, 'ready/current context exceeds'):
            replace(self.s, context_window=self.s.ready_context + self.s.output_reserve - 1,
                    current_context=0)

    def test_scenario_reader_and_orientation_ledger_validate_public_inputs(self):
        with self.assertRaisesRegex(ValueError, 'scenario must be an object'):
            scenario_from_dict([])
        with self.assertRaisesRegex(ValueError, 'invalid scenario'):
            scenario_from_dict({})
        with self.assertRaisesRegex(ValueError, 'positive first cold prompt'):
            orientation_cost_for_steps(self.s.pricing, (), 0)
        with self.assertRaisesRegex(ValueError, 'positive first cold prompt'):
            orientation_cost_for_steps(self.s.pricing, (OrientationStep(0, 1),), 0)
        with self.assertRaisesRegex(ValueError, 'orientation_miss_fraction'):
            orientation_cost_for_steps(self.s.pricing, self.s.orientation, 1.1)

    def test_productive_cost_rejects_start_smaller_than_replaced_tail(self):
        scenario = replace(
            self.s,
            workload=replace(self.s.workload, extra_fresh_tokens=500),
        )
        with self.assertRaisesRegex(ValueError, 'smaller than replaced tail'):
            productive_cost(scenario, 499, 1)

    def test_zero_rate_optimization_ties_and_window_limited_cases(self):
        free = replace(self.s, pricing=Pricing(0, 0, 0), extra_reset_cost=0)
        tied = optimize(free)
        self.assertIsNone(tied['unconstrained_interval'])
        self.assertEqual(tied['interval'], 1)

        priced_reset = replace(free, extra_reset_cost=.001)
        limited = optimize(priced_reset)
        self.assertIsNone(limited['unconstrained_interval'])
        self.assertEqual(limited['interval'], limited['max_interval'])

    def test_no_growth_analysis_chooses_reset_only_when_it_can_pay(self):
        no_growth = replace(self.s, workload=replace(self.s.workload, growth=0))
        self.assertEqual(analyze(no_growth)['threshold_policy_action'], 'reset_now')

        at_ready = replace(no_growth, current_context=no_growth.ready_context)
        self.assertEqual(analyze(at_ready)['threshold_policy_action'], 'continue')

        blocked = replace(
            no_growth,
            current_context=no_growth.limit,
            handoff_fresh_tokens=1,
        )
        result = analyze(blocked)
        self.assertEqual(result['threshold_policy_action'], 'continue')
        self.assertEqual(result['availability']['current_reset_cost_usd']['state'], 'unavailable')


if __name__=='__main__':
    unittest.main()
