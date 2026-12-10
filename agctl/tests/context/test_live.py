import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from agctl.context import Observer, Pricing, advise, read_events
from agctl.context.live import delay_excess, renewal_reference

ROOT=Path(__file__).resolve().parents[2] / 'examples/context'

class LiveTests(unittest.TestCase):
    def setUp(self):
        self.observer=read_events(ROOT/'events.jsonl')
        self.conf=json.loads((ROOT/'advice.json').read_text())
        self.p=Pricing(**self.conf['pricing'])

    def test_explicit_and_historical_variable_orientation(self):
        a=advise(self.observer,'impl-live',self.conf)
        self.assertEqual(a['urgency'],'yield_at_boundary')
        self.assertEqual(a['growth']['mean'],2640)
        self.assertEqual(a['growth']['p90'],4200)
        self.assertEqual(a['successor']['ready_context'],45000)
        self.assertAlmostEqual(a['successor']['reset_cost_at_current_usd'],.01788)
        self.assertEqual(a['renewal']['threshold_tokens'],171720)
        self.assertGreater(a['next_boundary']['renewal_delay_excess_usd'],0)
        self.conf.pop('successor')
        a=advise(self.observer,'impl-live',self.conf)
        self.assertEqual(a['successor']['source'],'paired_historical_mean')
        self.assertAlmostEqual(a['successor']['ready_context'],(49000+41000+53000)/3)
        self.assertEqual(len(a['reset_samples']),3)
        self.assertAlmostEqual(a['successor']['reset_cost_at_current_usd'],.01846)

    def test_no_fabricated_missing_reset_cost(self):
        self.conf.pop('successor'); self.conf['min_reset_samples']=4
        a=advise(self.observer,'impl-live',self.conf)
        self.assertEqual(a['urgency'],'unavailable')
        self.assertIn('insufficient paired',a['reason'])
        self.assertIn('window',a)

    def test_safety_independent_of_calibration(self):
        self.conf.pop('successor'); self.conf['min_growth_samples']=10000
        self.conf['context_window']=200000
        a=advise(self.observer,'impl-live',self.conf)
        self.assertEqual(a['urgency'],'urgent')
        self.assertIn('headroom',a['reason'])

    def test_pending_context_safety(self):
        self.conf['pending_prompt_tokens']=130000
        a=advise(self.observer,'impl-live',self.conf)
        self.assertEqual(a['urgency'],'urgent')
        self.assertLess(a['window']['remaining_tokens'],0)

    def test_embedded_vs_separate(self):
        a=advise(self.observer,'impl-live',self.conf)
        self.conf['successor']['handoff_mode']='separate'
        b=advise(self.observer,'impl-live',self.conf)
        self.assertAlmostEqual(b['successor']['reset_cost_at_current_usd']-a['successor']['reset_cost_at_current_usd'],185000*.006/1e6)
        self.assertGreaterEqual(b['renewal']['threshold_tokens'],a['renewal']['threshold_tokens'])
        self.assertGreater(b['renewal']['average_history_and_reset_cost_usd'],a['renewal']['average_history_and_reset_cost_usd'])

    def test_planned_orientation(self):
        self.conf['successor'].pop('ready_context'); self.conf['successor'].pop('orientation_cost_usd')
        self.conf['successor']['orientation']=[dict(fresh_tokens=15000,output_tokens=x) for x in (350,350,325)]
        self.conf['successor']['orientation_miss_fraction']=0
        a=advise(self.observer,'impl-live',self.conf)
        self.assertEqual(a['successor']['ready_context'],45000)
        self.assertAlmostEqual(a['successor']['reset_cost_at_current_usd'],.01788)
        self.conf['successor']['ready_context']=45000
        with self.assertRaises(ValueError):advise(self.observer,'impl-live',self.conf)

    def test_ready_boundary_estimate_consumption(self):
        s=self.observer.sessions['impl-live']; seq=s.seq
        self.observer.ingest(dict(session_id=s.id,seq=seq+1,type='request',fresh_input=3000,cache_read=s.prompt,cache_write=0,output=100,prompt_tokens=s.prompt+3000,new_tail_tokens=3000))
        self.assertEqual(s.next_requests,19)
        self.assertEqual(s.next_growth_tokens,57000)
        self.assertFalse(s.boundary)
        self.assertEqual(advise(self.observer,s.id,self.conf)['urgency'],'seek_boundary')
        self.observer.ingest(dict(session_id=s.id,seq=seq+2,type='marker',tag='in_place_compaction'))
        self.assertEqual(advise(self.observer,s.id,self.conf)['urgency'],'unavailable')

    def test_strict_cold_and_dedup(self):
        o=Observer(); o.ingest(dict(session_id='s',seq=0,type='session_start',role='reviewer',model='m'))
        r=dict(session_id='s',seq=1,type='request',fresh_input=5,cache_read=2,cache_write=0,output=1,prompt_tokens=7)
        with self.assertRaises(ValueError):o.ingest(r)
        r.update(fresh_input=7,cache_read=0);o.ingest(r)
        with self.assertRaises(ValueError):o.ingest(r)
        self.assertEqual(len(o.sessions['s'].rows),1)
        with self.assertRaises(ValueError):o.ingest(dict(session_id='s',seq=2,type='request',fresh_input=0,cache_read=7,cache_write=0,output=1,prompt_tokens=8))

    def test_missing_cache_write_count_is_not_assumed_zero(self):
        o=Observer(); o.ingest(dict(session_id='s',seq=0,type='session_start',role='reviewer',model='m'))
        with self.assertRaisesRegex(ValueError,'cache_write'):
            o.ingest(dict(session_id='s',seq=1,type='request',fresh_input=5,cache_read=0,output=1,prompt_tokens=5))

    def test_missing_cache_write_price_is_not_assumed_zero(self):
        o=Observer(); o.ingest(dict(session_id='s',seq=0,type='session_start',role='reviewer',model='m'))
        o.ingest(dict(session_id='s',seq=1,type='request',fresh_input=4,cache_read=0,cache_write=1,output=1,prompt_tokens=5))
        with self.assertRaisesRegex(ValueError,'cache_write price required'):
            o.report('s',Pricing(.3,.006,1.2))

    def test_unknown_prefix_loss_not_inferred_from_aggregate(self):
        for s in self.observer.sessions.values():
            for r in s.rows:r['new_tail_tokens']=None
        self.conf['history_miss_fraction']=.02
        a=advise(self.observer,'impl-live',self.conf)
        self.assertEqual(a['cache']['source'],'configured_assumption')
        self.assertEqual(a['cache']['history_miss_fraction'],.02)

    def test_partial_live_line_and_malformed_complete_line(self):
        with TemporaryDirectory() as d:
            p=Path(d)/'events.jsonl';p.write_bytes((ROOT/'events.jsonl').read_bytes()+b'{"partial":')
            self.assertEqual(len(read_events(p).sessions),4)
            with p.open('ab') as f:f.write(b'\n')
            with self.assertRaisesRegex(ValueError,'line '):read_events(p)

    def test_renewal_reference_vs_brute_force(self):
        b,k,slope,p,g,limit=45000,.01788,6e-9,6e-9,2640,312000
        r=renewal_reference(b,k,slope,p,g,limit)
        costs={l:p*(b+g*(l-1)/2)+(k+slope*(b+g*l))/l for l in range(1,(limit-b)//g+1)}
        self.assertEqual(r['interval_requests'],min(costs,key=costs.get))
        self.assertAlmostEqual(r['average_history_and_reset_cost_usd'],min(costs.values()))
        self.assertAlmostEqual(delay_excess(185000,20,60000,p,slope,min(costs.values())),sum(p*(185000+i*3000) for i in range(20))+slope*60000-20*min(costs.values()))

    def test_missing_miss_rate_and_pending_input_are_explicitly_unavailable(self):
        for session in self.observer.sessions.values():
            for row in session.rows:
                row['new_tail_tokens']=None
        self.conf.pop('history_miss_fraction')

        report=advise(self.observer,'impl-live',self.conf)

        self.assertEqual(report['urgency'],'unavailable')
        self.assertIn('prefix miss rate is unidentifiable',report['reason'])
        self.assertEqual(report['cache']['state'],'unavailable')
        self.assertIsNone(report['cache']['value'])
        self.assertTrue(report['cache']['reason'])
        self.assertEqual(report['window']['pending_prompt_status']['state'],'unavailable')

    def test_missing_sample_settings_are_not_replaced_by_library_defaults(self):
        config=dict(self.conf)
        config.pop('min_growth_samples')
        with self.assertRaisesRegex(ValueError,'min_growth_samples'):
            advise(self.observer,'impl-live',config)

    def test_unavailable_session_observations_have_reasons(self):
        o=Observer()
        o.ingest(dict(session_id='empty',seq=0,type='session_start',role='reviewer',model='m'))
        report=o.report('empty',self.p)

        self.assertIsNone(report['ready_context'])
        self.assertIn('reason',report['availability']['ready_context'])
        self.assertIsNone(report['current_prompt'])
        self.assertIn('reason',report['availability']['current_prompt'])
        self.assertIsNone(report['p90_growth'])
        self.assertEqual(report['availability']['growth']['state'],'unavailable')
        self.assertEqual(report['phases']['orientation']['observed_cost_status']['state'],'unavailable')

    def test_planned_orientation_without_miss_input_is_refused(self):
        successor={'orientation':[dict(fresh_tokens=100,output_tokens=1)]}
        with self.assertRaisesRegex(ValueError,'orientation_miss_fraction'):
            advise(self.observer,'impl-live',{**self.conf,'successor':successor})

if __name__=='__main__':unittest.main()
