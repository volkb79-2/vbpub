import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from agctl.context import Observer, Pricing, advise, read_events
from agctl.context.live import SuccessorEstimate, delay_excess, renewal_reference, successor_from_dict

ROOT=Path(__file__).resolve().parents[2] / 'examples/context'


def _start(observer, sid='s', *, role='reviewer', model='m', parent=None, seq=0):
    event = dict(session_id=sid, seq=seq, type='session_start', role=role, model=model)
    if parent is not None:
        event['parent_session_id'] = parent
    observer.ingest(event)


def _request(observer, sid, seq, prompt, *, fresh_input=None, cache_read=0, cache_write=0, output=0, **extra):
    fresh = prompt - cache_read - cache_write if fresh_input is None else fresh_input
    observer.ingest(dict(session_id=sid, seq=seq, type='request', fresh_input=fresh,
                         cache_read=cache_read, cache_write=cache_write, output=output,
                         prompt_tokens=prompt, **extra))


def _marker(observer, sid, seq, tag, **extra):
    observer.ingest(dict(session_id=sid, seq=seq, type='marker', tag=tag, **extra))


def _active_observer(prompts, *, ready=100, marker=None, role='reviewer', model='m', sid='s'):
    observer = Observer()
    _start(observer, sid, role=role, model=model)
    _request(observer, sid, 1, ready)
    _marker(observer, sid, 2, 'ready')
    seq = 3
    for prompt in prompts:
        _request(observer, sid, seq, prompt)
        seq += 1
    if marker is not None:
        tag, fields = marker
        _marker(observer, sid, seq, tag, **fields)
    return observer


def _advice_config(*, successor=50, cost=.001, context_window=1000, output_reserve=100,
                   min_growth_samples=1, **successor_fields):
    candidate = dict(ready_context=successor, orientation_cost_usd=cost, **successor_fields)
    return {
        'pricing': {'fresh': .30, 'cache_read': .006, 'output': 1.2},
        'context_window': context_window,
        'output_reserve': output_reserve,
        'min_growth_samples': min_growth_samples,
        'recent_requests': 30,
        'min_reset_samples': 1,
        'history_miss_fraction': 0,
        'successor': candidate,
    }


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

    def test_observer_rejects_bad_envelopes_and_session_lifecycle(self):
        observer = Observer()
        with self.assertRaisesRegex(ValueError, 'event must be an object'):
            observer.ingest(None)
        with self.assertRaisesRegex(ValueError, 'session_id required'):
            observer.ingest(dict(seq=0, type='session_start'))
        with self.assertRaisesRegex(ValueError, 'seq'):
            observer.ingest(dict(session_id='s', seq=True, type='session_start', role='r', model='m'))
        with self.assertRaisesRegex(ValueError, 'role and model required'):
            observer.ingest(dict(session_id='bad-role', seq=0, type='session_start', role='', model='m'))
        with self.assertRaisesRegex(ValueError, 'invalid parent_session_id'):
            observer.ingest(dict(session_id='self-parent', seq=0, type='session_start',
                                 role='r', model='m', parent_session_id='self-parent'))

        _start(observer)
        with self.assertRaisesRegex(ValueError, 'duplicate session_start'):
            _start(observer)
        with self.assertRaisesRegex(ValueError, 'session_start required'):
            observer.ingest(dict(session_id='absent', seq=1, type='request'))
        with self.assertRaisesRegex(ValueError, 'unknown event type'):
            observer.ingest(dict(session_id='s', seq=1, type='unknown'))
        _marker(observer, 's', 1, 'session_end')
        with self.assertRaisesRegex(ValueError, 'ended session'):
            observer.ingest(dict(session_id='s', seq=2, type='unknown'))

    def test_request_validation_and_productive_estimate_consumption(self):
        observer = Observer()
        _start(observer)
        with self.assertRaisesRegex(ValueError, 'phase disagrees'):
            _request(observer, 's', 1, 1, phase='productive')
        with self.assertRaisesRegex(ValueError, 'cold-successor invariant'):
            _request(observer, 's', 1, 2, fresh_input=1, cache_read=1)
        with self.assertRaisesRegex(ValueError, 'prompt must equal'):
            _request(observer, 's', 1, 2, fresh_input=1)
        with self.assertRaisesRegex(ValueError, 'new tail exceeds cold tokens'):
            _request(observer, 's', 1, 1, new_tail_tokens=2)
        with self.assertRaisesRegex(ValueError, 'mixed handoff output attribution'):
            _request(observer, 's', 1, 1, output=1, handoff_output_tokens=1)
        with self.assertRaisesRegex(ValueError, 'cost_usd'):
            _request(observer, 's', 1, 1, cost_usd=-1)

        # A well-formed stream reaches the productive-only and estimate accounting paths.
        _request(observer, 's', 1, 100, cost_usd=.01)
        _marker(observer, 's', 2, 'ready', next_requests=2, next_growth_tokens=10)
        _request(observer, 's', 3, 104, cost_usd=.02)
        self.assertEqual(observer.sessions['s'].next_requests, 1)
        self.assertEqual(observer.sessions['s'].next_growth_tokens, 6)
        _request(observer, 's', 4, 110, cost_usd=.03)
        self.assertIsNone(observer.sessions['s'].next_requests)
        self.assertIsNone(observer.sessions['s'].next_growth_tokens)

        complete = observer.report('s', self.p)
        self.assertEqual(complete['phases']['orientation']['observed_cost_status']['state'], 'available')
        self.assertAlmostEqual(complete['phases']['productive']['observed_cost_usd'], .05)

    def test_request_after_completed_handoff_and_productive_without_ready_refuse(self):
        observer = Observer()
        _start(observer)
        _request(observer, 's', 1, 10)
        _marker(observer, 's', 2, 'ready')
        _marker(observer, 's', 3, 'preparing_handoff')
        _marker(observer, 's', 4, 'handoff_complete')
        with self.assertRaisesRegex(ValueError, 'after completed handoff'):
            _request(observer, 's', 5, 10, phase='handoff')

        inconsistent = Observer()
        _start(inconsistent)
        inconsistent.sessions['s'].phase = 'productive'
        with self.assertRaisesRegex(ValueError, 'before ready'):
            _request(inconsistent, 's', 1, 10, phase='productive')

    def test_marker_state_machine_validates_and_records_each_lifecycle_marker(self):
        observer = Observer()
        _start(observer)
        with self.assertRaisesRegex(ValueError, 'unknown marker'):
            _marker(observer, 's', 1, 'unknown')
        with self.assertRaisesRegex(ValueError, 'next_requests'):
            _marker(observer, 's', 1, 'ready', next_requests=0)
        with self.assertRaisesRegex(ValueError, 'require a work marker'):
            _marker(observer, 's', 1, 'preparing_handoff', next_growth_tokens=1)
        with self.assertRaisesRegex(ValueError, 'ready requires completed orientation'):
            _marker(observer, 's', 1, 'ready')
        _marker(observer, 's', 1, 'orientation_read')
        with self.assertRaisesRegex(ValueError, 'work marker outside productive phase'):
            _marker(observer, 's', 2, 'semantic_boundary')
        with self.assertRaisesRegex(ValueError, 'preparing_handoff outside productive phase'):
            _marker(observer, 's', 2, 'preparing_handoff')
        with self.assertRaisesRegex(ValueError, 'handoff_complete requires preparation'):
            _marker(observer, 's', 2, 'handoff_complete')
        _request(observer, 's', 2, 100)
        _marker(observer, 's', 3, 'orientation_read')
        _marker(observer, 's', 4, 'ready')
        with self.assertRaisesRegex(ValueError, 'orientation_read outside orientation'):
            _marker(observer, 's', 5, 'orientation_read')
        _marker(observer, 's', 5, 'subtask_start', next_requests=2)
        _request(observer, 's', 6, 110)
        _marker(observer, 's', 7, 'semantic_boundary')
        self.assertEqual(observer.sessions['s'].boundary_lengths(), [1])
        _marker(observer, 's', 8, 'semantic_boundary')
        self.assertEqual(observer.sessions['s'].boundary_lengths(), [1])
        with self.assertRaisesRegex(ValueError, 'handoff_complete requires preparation'):
            _marker(observer, 's', 9, 'handoff_complete')
        _marker(observer, 's', 9, 'preparing_handoff')
        with self.assertRaisesRegex(ValueError, 'preparing_handoff outside productive phase'):
            _marker(observer, 's', 10, 'preparing_handoff')
        _marker(observer, 's', 10, 'handoff_complete')
        with self.assertRaisesRegex(ValueError, 'handoff_complete requires preparation'):
            _marker(observer, 's', 11, 'handoff_complete')
        _marker(observer, 's', 11, 'session_end')
        self.assertTrue(observer.sessions['s'].ended)

        compacted = Observer()
        _start(compacted)
        _request(compacted, 's', 1, 100)
        _marker(compacted, 's', 2, 'ready')
        _marker(compacted, 's', 3, 'in_place_compaction')
        self.assertTrue(compacted.sessions['s'].invalidated)

    def test_event_snapshot_skips_trailing_blank_lines(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / 'events.jsonl'
            path.write_bytes((ROOT/'events.jsonl').read_bytes() + b'\n\n')
            observer = read_events(path)
        self.assertEqual(len(observer.sessions), 4)

    def test_non_work_marker_preserves_subtask_estimates(self):
        observer = Observer()
        _start(observer)
        _request(observer, 's', 1, 100)
        _marker(observer, 's', 2, 'ready')
        _marker(observer, 's', 3, 'subtask_start', next_requests=3, next_growth_tokens=25)

        _marker(observer, 's', 4, 'session_end')

        session = observer.sessions['s']
        self.assertEqual(session.next_requests, 3)
        self.assertEqual(session.next_growth_tokens, 25)

    def test_reset_samples_require_one_completed_attributable_parent_child_pair(self):
        observer = Observer()

        def parent(pid, *, role='reviewer', invalidated=False, complete=True, ended=True, evidence=True):
            _start(observer, pid, role=role)
            if invalidated:
                _marker(observer, pid, 1, 'in_place_compaction')
                return
            _request(observer, pid, 1, 100)
            _marker(observer, pid, 2, 'ready')
            if evidence:
                _request(observer, pid, 3, 110, output=1, handoff_output_tokens=1)
            _marker(observer, pid, 4 if evidence else 3, 'preparing_handoff')
            if complete:
                _marker(observer, pid, 5 if evidence else 4, 'handoff_complete')
            if ended:
                _marker(observer, pid, 6 if evidence else 5, 'session_end')

        def child(cid, pid, *, ready=True):
            _start(observer, cid, parent=pid)
            if ready:
                _request(observer, cid, 1, 50)
                _marker(observer, cid, 2, 'ready')

        _start(observer, 'target')
        _request(observer, 'target', 1, 50)
        _marker(observer, 'target', 2, 'ready')

        child('unready-child', 'missing-for-unready', ready=False)
        child('missing-parent-child', 'missing-parent')

        parent('invalid-parent', invalidated=True)
        child('invalid-parent-child', 'invalid-parent')
        parent('unfinished-parent', complete=False)
        child('unfinished-parent-child', 'unfinished-parent')
        parent('running-parent', ended=False)
        child('running-parent-child', 'running-parent')
        parent('wrong-role-parent', role='writer')
        child('wrong-role-child', 'wrong-role-parent')
        parent('ambiguous-parent')
        child('ambiguous-child-one', 'ambiguous-parent')
        child('ambiguous-child-two', 'ambiguous-parent')
        parent('no-evidence-parent', evidence=False)
        child('no-evidence-child', 'no-evidence-parent')
        parent('valid-parent')
        child('valid-child', 'valid-parent')

        samples = observer.reset_samples(observer.sessions['target'], self.p)
        self.assertEqual([sample['parent_session_id'] for sample in samples], ['valid-parent'])
        self.assertEqual(samples[0]['ready_context'], 50)
        self.assertGreater(samples[0]['reset_cost_usd'], 0)

    def test_successor_estimates_and_renewal_reference_cover_invalid_and_zero_rate_cases(self):
        with self.assertRaisesRegex(ValueError, 'object'):
            successor_from_dict(None, self.p)
        with self.assertRaisesRegex(ValueError, 'choose orientation schedule'):
            successor_from_dict({'orientation': [], 'ready_context': 10, 'orientation_cost_usd': 0,
                                 'orientation_miss_fraction': 0}, self.p)
        with self.assertRaisesRegex(ValueError, 'invalid planned orientation'):
            successor_from_dict({'orientation': [{'fresh_tokens': 10}],
                                 'orientation_miss_fraction': 0}, self.p)
        with self.assertRaisesRegex(ValueError, 'invalid successor estimate'):
            successor_from_dict({'ready_context': 10, 'orientation_cost_usd': 0, 'extra': 1}, self.p)
        with self.assertRaisesRegex(ValueError, 'invalid handoff mode'):
            SuccessorEstimate(10, 0, handoff_mode='unknown')
        with self.assertRaisesRegex(ValueError, 'invalid handoff mode'):
            SuccessorEstimate(10, 0, handoff_fresh_tokens=1)
        with self.assertRaisesRegex(ValueError, 'insufficient productive headroom'):
            renewal_reference(100, .1, 0, .001, 10, 105)
        with self.assertRaisesRegex(ValueError, 'insufficient productive headroom'):
            renewal_reference(106, .1, 0, .001, -2, 105)

        no_growth = renewal_reference(100, .1, 0, .001, 0, 900)
        self.assertIsNone(no_growth['interval_requests'])
        zero_rate = renewal_reference(100, .1, 0, 0, 10, 900)
        self.assertEqual(zero_rate['interval_requests'], 80)

    def test_advice_rejects_bad_inputs_and_stops_when_session_is_not_advisable(self):
        observer = _active_observer([])
        config = _advice_config()
        with self.assertRaisesRegex(ValueError, 'unknown session'):
            advise(observer, 'absent', config)
        with self.assertRaisesRegex(ValueError, 'unknown advice configuration'):
            advise(observer, 's', [config])
        with self.assertRaisesRegex(ValueError, 'unknown advice configuration'):
            advise(observer, 's', {**config, 'unexpected': True})
        with self.assertRaisesRegex(ValueError, 'invalid advice config'):
            advise(observer, 's', {})
        with self.assertRaisesRegex(ValueError, 'invalid reserve or history miss fraction'):
            advise(observer, 's', {**config, 'history_miss_fraction': 1.1})
        with self.assertRaisesRegex(ValueError, 'invalid reserve or history miss fraction'):
            advise(observer, 's', {**config, 'context_window': 100, 'output_reserve': 100})
        self.assertEqual(advise(observer, 's', config)['reason'], 'insufficient productive growth samples')

        orientation_only = Observer()
        _start(orientation_only)
        _request(orientation_only, 's', 1, 100)
        self.assertIn('not an active', advise(orientation_only, 's', config)['reason'])

        ended = _active_observer([110])
        _marker(ended, 's', ended.sessions['s'].seq + 1, 'session_end')
        self.assertIn('not an active', advise(ended, 's', config)['reason'])
        compacted = _active_observer([110])
        _marker(compacted, 's', compacted.sessions['s'].seq + 1, 'in_place_compaction')
        self.assertIn('not an active', advise(compacted, 's', config)['reason'])

    def test_advice_reports_early_headroom_and_split_warnings(self):
        pending = _active_observer([150])
        pending_report = advise(
            pending, 's', {**_advice_config(context_window=250, output_reserve=50),
                            'pending_prompt_tokens': 50}
        )
        self.assertEqual(pending_report['urgency'], 'urgent')
        self.assertIn('headroom exhausted', pending_report['reason'])

        estimated = _active_observer([], marker=('subtask_start', {'next_growth_tokens': 151}))
        split_report = advise(
            estimated, 's', _advice_config(successor=150, context_window=250, output_reserve=50)
        )
        self.assertEqual(split_report['urgency'], 'urgent')
        self.assertIn('even a fresh successor', split_report['reason'])

        handoff_fits = _active_observer([180], marker=('subtask_start', {'next_growth_tokens': 30}))
        handoff_report = advise(
            handoff_fits, 's', _advice_config(context_window=250, output_reserve=50)
        )
        self.assertIn('next growth exceeds reserved headroom', handoff_report['reason'])
        self.assertNotIn('split next unit', handoff_report['reason'])

        output = _active_observer([])
        output_report = advise(
            output, 's', _advice_config(context_window=250, output_reserve=50,
                                         handoff_output_tokens=51)
        )
        self.assertEqual(output_report['urgency'], 'urgent')

    def test_advice_infers_agent_growth_and_historical_boundary_request_counts(self):
        inferred = _active_observer([110], marker=('subtask_start', {'next_growth_tokens': 25}))
        inferred_report = advise(inferred, 's', _advice_config())
        self.assertEqual(inferred_report['next_boundary']['source'], 'agent_growth_inferred_requests')
        self.assertEqual(inferred_report['next_boundary']['estimated_requests'], 3)

        historical = _active_observer([110], marker=('semantic_boundary', {}))
        historical_report = advise(historical, 's', _advice_config())
        self.assertEqual(historical_report['next_boundary']['source'], 'historical_boundary_p90')
        self.assertEqual(historical_report['next_boundary']['estimated_requests'], 1)

        without_retained_lengths = _active_observer([110])
        without_retained_lengths.sessions['s'].boundary = True
        empty_history_report = advise(without_retained_lengths, 's', _advice_config())
        self.assertIsNone(empty_history_report['next_boundary']['source'])
        self.assertIsNone(empty_history_report['next_boundary']['estimated_requests'])

    def test_advice_covers_nonurgent_boundary_only_and_zero_growth_recommendations(self):
        negative = _active_observer([90])
        negative_report = advise(negative, 's', _advice_config())
        self.assertEqual(negative_report['growth']['mean'], 0)
        self.assertEqual(negative_report['urgency'], 'plan_yield')
        self.assertTrue(any('negative prompt deltas' in warning for warning in negative_report['warnings']))
        self.assertTrue(any('nonpositive estimated net growth' in warning for warning in negative_report['warnings']))

        zero_benefit = _active_observer([90])
        zero_report = advise(zero_benefit, 's', _advice_config(successor=100, cost=.001))
        self.assertEqual(zero_report['urgency'], 'continue')

        threshold_only = _active_observer([500])
        threshold_report = advise(threshold_only, 's', _advice_config(successor=50, cost=0))
        self.assertEqual(threshold_report['urgency'], 'seek_boundary')
        self.assertIsNone(threshold_report['next_boundary']['estimated_requests'])

        continuing = _active_observer([110])
        continue_report = advise(continuing, 's', _advice_config(successor=500, cost=.1))
        self.assertEqual(continue_report['urgency'], 'continue')

    def test_advice_distinguishes_fresh_successor_fit_and_headroom_urgency(self):
        prompts = list(range(350, 801, 50))
        marker = ('subtask_start', {'next_requests': 3})
        fits = _active_observer(prompts, ready=300, marker=marker)
        fit_report = advise(
            fits, 's', _advice_config(successor=500, context_window=1000, output_reserve=100)
        )
        self.assertEqual(fit_report['urgency'], 'urgent')
        self.assertIn('reserved handoff headroom', fit_report['reason'])
        self.assertTrue(fit_report['next_boundary']['estimated_fresh_successor_can_fit'])

        cannot_fit = _active_observer(prompts, ready=300, marker=marker)
        split_report = advise(
            cannot_fit, 's', _advice_config(successor=760, context_window=1000, output_reserve=100)
        )
        self.assertEqual(split_report['urgency'], 'urgent')
        self.assertIn('even in a fresh successor', split_report['reason'])
        self.assertFalse(split_report['next_boundary']['estimated_fresh_successor_can_fit'])

    def test_advice_can_recommend_a_boundary_yield_without_a_boundary_marker(self):
        observer = _active_observer([5000], marker=('subtask_start', {'next_requests': 10}))
        report = advise(
            observer,
            's',
            _advice_config(successor=50, cost=.0001, context_window=1_000_000, output_reserve=100),
        )
        self.assertEqual(report['urgency'], 'seek_boundary')
        self.assertGreater(report['next_boundary']['renewal_delay_excess_usd'], 0)

    def test_advice_requires_successor_fit_and_can_pool_matching_growth(self):
        no_fit = _active_observer([110])
        config = _advice_config(successor=195, context_window=250, output_reserve=50)
        report = advise(no_fit, 's', config)
        self.assertIn('successor cannot fit', report['reason'])

        no_history = _active_observer([110])
        config = _advice_config()
        del config['successor']
        report = advise(no_history, 's', config)
        self.assertIn('insufficient paired successor samples', report['reason'])

        pooled = _active_observer([110], sid='target')
        peer = _active_observer([120], sid='peer')
        pooled.sessions.update(peer.sessions)
        report = advise(pooled, 'target', _advice_config(min_growth_samples=2))
        self.assertEqual(report['growth']['source'], 'role_model_pool')
        self.assertEqual(report['growth']['samples'], 2)

    def test_advice_can_plan_a_future_boundary_yield(self):
        observer = _active_observer([110], marker=('subtask_start', {'next_requests': 20}))
        report = advise(observer, 's', _advice_config(successor=200, cost=0))
        self.assertEqual(report['urgency'], 'plan_yield')
        self.assertEqual(report['reason'], 'next unit may cross estimated recurring optimum')

if __name__=='__main__':unittest.main()
