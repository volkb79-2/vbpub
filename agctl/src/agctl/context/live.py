"""Read-only, provider-neutral phase telemetry and adaptive successor advice.

Prompt sizes are submitted input only. Events describe one canonical, finalized
request each, not streaming deltas. Tags are emitted by a trusted harness adapter.
No content or tool invocation is required by this module.
"""
from __future__ import annotations
from dataclasses import dataclass, field
import json
import math
from pathlib import Path
from statistics import mean
from .model import Pricing, M, number, OrientationStep, orientation_cost_for_steps

PHASES = ('orientation', 'productive', 'handoff')
MARKERS = ('orientation_read', 'ready', 'subtask_start', 'semantic_boundary',
           'preparing_handoff', 'handoff_complete', 'session_end', 'in_place_compaction')


def quantile(values, q):
    """Nearest-rank empirical quantile, not a confidence bound."""
    return sorted(values)[max(0, math.ceil(len(values)*q)-1)] if values else None


@dataclass
class Session:
    id: str
    role: str
    model: str
    parent: str | None = None
    seq: int = -1
    phase: str = 'orientation'
    rows: list = field(default_factory=list)
    markers: list = field(default_factory=list)
    ready_context: int | None = None
    invalidated: bool = False
    ended: bool = False
    handoff_complete: bool = False
    boundary: bool = False
    next_requests: int | None = None
    next_growth_tokens: int | None = None
    # Markers occur AFTER the request that emitted them, before next request.
    # The adapter may tag mixed final responses with attributed handoff output.

    @property
    def prompt(self):
        return self.rows[-1]['prompt_tokens'] if self.rows else None

    def productive(self):
        return [r for r in self.rows if r['phase'] == 'productive']

    def growths(self):
        if self.ready_context is None or self.invalidated:
            return []
        prior = self.ready_context
        result = []
        for r in self.productive():
            result.append(r['prompt_tokens']-prior)
            prior = r['prompt_tokens']
        return result

    def boundary_lengths(self):
        prior = 0
        result = []
        for m in self.markers:
            if m['tag'] == 'semantic_boundary':
                delta = m['productive_requests']-prior
                if delta > 0:
                    result.append(delta)
                prior = m['productive_requests']
        return result


class Observer:
    """Incremental in-memory accumulator. Caller owns durable cursor/deduplication.

    Strict per-session increasing seq detects duplicates/out-of-order ingestion.
    Independent sessions may be interleaved. In-place compaction invalidates the
    whole generation for cold-successor analysis rather than guessing a phase.
    """
    def __init__(self):
        self.sessions: dict[str, Session] = {}

    def ingest(self, event):
        if not isinstance(event, dict):
            raise ValueError('event must be an object')
        sid, kind, seq = event.get('session_id'), event.get('type'), event.get('seq')
        if not isinstance(sid,str) or not sid:
            raise ValueError('session_id required')
        number('seq',seq,integer=True)
        if kind == 'session_start':
            if sid in self.sessions:
                raise ValueError('duplicate session_start')
            role, model, parent = event.get('role'), event.get('model'), event.get('parent_session_id')
            if not all(isinstance(v,str) and v for v in (role,model)):
                raise ValueError('role and model required')
            if parent is not None and (not isinstance(parent,str) or not parent or parent==sid):
                raise ValueError('invalid parent_session_id')
            self.sessions[sid]=Session(sid,role,model,parent,seq)
            return
        if sid not in self.sessions:
            raise ValueError('session_start required before other events')
        s=self.sessions[sid]
        if seq<=s.seq or s.ended:
            raise ValueError('duplicate/out-of-order event or ended session')
        if kind=='request':
            self._request(s,event)
        elif kind=='marker':
            self._marker(s,event)
        else:
            raise ValueError('unknown event type')
        s.seq=seq

    def _request(self,s,e):
        phase=e.get('phase',s.phase)
        if phase not in PHASES or phase!=s.phase:
            raise ValueError('request phase disagrees with marker state')
        if s.handoff_complete:
            raise ValueError('request after completed handoff')
        keys=('fresh_input','cache_read','cache_write','output','prompt_tokens')
        r={k:number(k,e.get(k),integer=True) for k in keys}
        if r['prompt_tokens']<=0 or sum(r[k] for k in keys[:3])!=r['prompt_tokens']:
            raise ValueError('prompt must equal fresh + cache_read + cache_write, and be positive')
        if not s.rows and r['cache_read']:
            raise ValueError('first request violates cold-successor invariant')
        tail=e.get('new_tail_tokens')
        if tail is not None:
            number('new_tail_tokens',tail,integer=True)
            if tail>r['fresh_input']+r['cache_write'] or tail>r['prompt_tokens']:
                raise ValueError('new tail exceeds cold tokens')
        attributed=number('handoff_output_tokens',e.get('handoff_output_tokens',0),integer=True)
        if attributed>r['output'] or (attributed and phase!='productive'):
            raise ValueError('mixed handoff output attribution only on productive requests')
        if phase=='productive' and s.ready_context is None:
            raise ValueError('productive request before ready')
        if 'cost_usd' in e:
            number('cost_usd',e['cost_usd'])
        r.update(phase=phase,seq=e['seq'],new_tail_tokens=tail,handoff_output_tokens=attributed,
                 cost_usd=e.get('cost_usd'))
        previous=s.prompt
        s.rows.append(r)
        if phase=='productive':
            s.boundary=False
            if s.next_requests is not None:
                s.next_requests-=1
                if s.next_requests<=0:
                    s.next_requests=s.next_growth_tokens=None
            if s.next_growth_tokens is not None:
                s.next_growth_tokens=max(0,s.next_growth_tokens-max(0,r['prompt_tokens']-previous))

    def _marker(self,s,e):
        tag=e.get('tag')
        if tag not in MARKERS:
            raise ValueError('unknown marker')
        # Validate before mutating, including optional next-subtask estimates.
        nr=e.get('next_requests'); ng=e.get('next_growth_tokens')
        if nr is not None:
            number('next_requests',nr,integer=True,minimum=1)
        if ng is not None:
            number('next_growth_tokens',ng,integer=True)
        if (nr is not None or ng is not None) and tag not in ('ready','semantic_boundary','subtask_start'):
            raise ValueError('next-subtask estimates require a work marker')
        if tag=='ready':
            if s.phase!='orientation' or s.prompt is None:
                raise ValueError('ready requires completed orientation requests')
            s.ready_context=s.prompt; s.phase='productive'; s.boundary=True
        elif tag=='orientation_read':
            if s.phase!='orientation':
                raise ValueError('orientation_read outside orientation')
        elif tag in ('semantic_boundary','subtask_start'):
            if s.phase!='productive':
                raise ValueError('work marker outside productive phase')
            s.boundary=tag=='semantic_boundary'
        elif tag=='preparing_handoff':
            if s.phase!='productive':
                raise ValueError('preparing_handoff outside productive phase')
            s.phase='handoff'; s.boundary=False
        elif tag=='handoff_complete':
            if s.phase!='handoff' or s.handoff_complete:
                raise ValueError('handoff_complete requires preparation marker')
            s.handoff_complete=True
        elif tag=='session_end':
            s.ended=True
        elif tag=='in_place_compaction':
            s.invalidated=True
        if tag in ('ready','semantic_boundary','subtask_start'):
            s.next_requests=nr; s.next_growth_tokens=ng
        s.markers.append(dict(tag=tag,seq=e['seq'],productive_requests=len(s.productive())))

    def matching(self,s):
        return [x for x in self.sessions.values() if (x.role,x.model)==(s.role,s.model) and not x.invalidated]

    def report(self,sid,pricing):
        s=self.sessions[sid]
        growth=s.growths()
        phases={}
        for phase in PHASES:
            rows=[r for r in s.rows if r['phase']==phase]
            observed_cost_complete=bool(rows) and all(r['cost_usd'] is not None for r in rows)
            phases[phase]=dict(requests=len(rows),**{k:sum(r[k] for r in rows) for k in ('fresh_input','cache_read','cache_write','output')},
                               cost_usd=sum(row_cost(r,pricing) for r in rows),
                               attributed_handoff_output_tokens=sum(r['handoff_output_tokens'] for r in rows),
                               observed_cost_usd=sum(r['cost_usd'] for r in rows) if observed_cost_complete else None,
                               observed_cost_status=dict(state='available',reason=None) if observed_cost_complete else
                                   dict(state='unavailable',reason='one or more requests did not report observed cost'))
        return dict(session_id=sid,role=s.role,model=s.model,phase=s.phase,ready_context=s.ready_context,
                    current_prompt=s.prompt,
                    availability={
                        'ready_context': dict(state='available',reason=None) if s.ready_context is not None else
                            dict(state='unavailable',reason='ready marker has not been observed'),
                        'current_prompt': dict(state='available',reason=None) if s.prompt is not None else
                            dict(state='unavailable',reason='no request has been observed'),
                        'growth': dict(state='available',reason=None) if growth else
                            dict(state='unavailable',reason='no productive request has been observed'),
                    },
                    last_event_seq=s.seq,invalidated=s.invalidated,ended=s.ended,phases=phases,
                    markers=list(s.markers),
                    growth_samples=len(growth),mean_growth=mean(growth) if growth else None,
                    p90_growth=quantile(growth,.9),boundary_lengths=s.boundary_lengths())

    def reset_samples(self,s,pricing):
        """Paired completed handoff + actual successor orientation. Reprice both.
        Parent cost is not silently treated as output-only. A missing parent or
        incomplete handoff is not a zero-cost sample. Only one child per parent
        is accepted; ambiguous forks excluded.
        """
        peers=self.matching(s)
        counts={}
        for child in self.sessions.values():
            if child.parent:
                counts[child.parent]=counts.get(child.parent,0)+1
        samples=[]
        for child in peers:
            parent=self.sessions.get(child.parent)
            if (child.ready_context is None or parent is None or parent.invalidated or not parent.handoff_complete
                or not parent.ended or (parent.role,parent.model)!=(s.role,s.model) or counts[child.parent]!=1):
                continue
            if not any(r['phase']=='handoff' or r['handoff_output_tokens'] for r in parent.rows):
                continue  # no attributable handoff evidence; missing is not zero
            orientation=sum(row_cost(r,pricing) for r in child.rows if r['phase']=='orientation')
            handoff=sum(row_cost(r,pricing) for r in parent.rows if r['phase']=='handoff')
            handoff+=sum(r['handoff_output_tokens']*pricing.output/M for r in parent.productive())
            samples.append(dict(parent_session_id=parent.id,session_id=child.id,ready_context=child.ready_context,
                                orientation_cost_usd=orientation,handoff_cost_usd=handoff,reset_cost_usd=orientation+handoff))
        return samples


def row_cost(row,p):
    if row['cache_write'] and p.cache_write is None:
        raise ValueError('cache_write price required to reprice measured cache writes')
    return (row['fresh_input']*p.fresh+row['cache_read']*p.cache_read+row['cache_write']*(p.cache_write or 0)+row['output']*p.output)/M


def read_events(path):
    """Snapshot reader for CLI; incomplete trailing line is ignored, not malformed complete lines."""
    observer=Observer()
    with Path(path).expanduser().open('rb') as f:
        for i,line in enumerate(f,1):
            if not line.endswith(b'\n'):
                break
            if not line.strip():
                continue
            try:
                observer.ingest(json.loads(line))
            except (ValueError,TypeError) as e:
                raise ValueError(f'line {i}: {e}') from e
    return observer


@dataclass(frozen=True)
class SuccessorEstimate:
    ready_context: int
    orientation_cost_usd: float
    # 'embedded' means only extra output, no additional model request.
    # 'separate' adds one warm-history read even if there are no tool calls.
    handoff_mode: str = 'embedded'
    handoff_output_tokens: int = 0
    handoff_fresh_tokens: int = 0
    extra_cost_usd: float = 0.0

    def __post_init__(self):
        number('ready_context',self.ready_context,integer=True,minimum=1)
        for k in ('handoff_output_tokens','handoff_fresh_tokens'):
            number(k,getattr(self,k),integer=True)
        for k in ('orientation_cost_usd','extra_cost_usd'):
            number(k,getattr(self,k))
        if self.handoff_mode not in ('embedded','separate') or (self.handoff_mode=='embedded' and self.handoff_fresh_tokens):
            raise ValueError('invalid handoff mode or embedded fresh input')


def successor_from_dict(raw, pricing):
    """Either a direct B/K estimate or a planned cold orientation ledger.
    Planned chunks include handoff, baseline prompt, state/read-list input and
    retained previous output. Never count them again as a separate flat charge.
    """
    if not isinstance(raw,dict):
        raise ValueError('successor estimate must be an object')
    d=dict(raw)
    if 'orientation' in d:
        if 'ready_context' in d or 'orientation_cost_usd' in d:
            raise ValueError('choose orientation schedule OR direct ready context and cost')
        try:
            steps=tuple(OrientationStep(**r) for r in d.pop('orientation'))
            ledger=orientation_cost_for_steps(pricing,steps,d.pop('orientation_miss_fraction'))
        except (TypeError,KeyError) as e:
            raise ValueError(f'invalid planned orientation: {e}') from e
        d.update(ready_context=ledger['ready_context'],orientation_cost_usd=ledger['cost_usd'])
    try:
        return SuccessorEstimate(**d)
    except TypeError as e:
        raise ValueError(f'invalid successor estimate: {e}') from e


def renewal_reference(b, k0, slope, rate, g, limit):
    """Local stationary reference; K(N)=k0+slope*N. Common work costs omitted."""
    if b+g>limit or b>limit:
        raise ValueError('successor has insufficient productive headroom')
    if g<=0:
        return dict(interval_requests=None,threshold_tokens=None,unconstrained_interval=None,
                    average_history_and_reset_cost_usd=rate*b)
    max_l=max(1,math.floor((limit-b)/g))
    a=rate*g/2
    kb=k0+slope*b
    if a:
        raw=math.sqrt(kb/a)
        candidates={max(1,min(max_l,math.floor(raw))),max(1,min(max_l,math.ceil(raw)))}
    else:
        raw=None; candidates={max_l}
    def avg(l):
        return rate*(b+g*(l-1)/2)+kb/l+slope*g
    l=min(candidates,key=lambda v:(avg(v),v))
    return dict(interval_requests=l,threshold_tokens=b+l*g,unconstrained_interval=raw,
                average_history_and_reset_cost_usd=avg(l))


def delay_excess(n, requests, total_growth, rate, slope, lam):
    """Uniform within-unit growth approximation; positive favors earlier reset
    in the local stationary average-cost comparison, not a finite savings claim."""
    return rate*(requests*n+total_growth*(requests-1)/2)+slope*total_growth-requests*lam


def advise(observer,sid,config):
    """Advisory only. Never interrupts, writes state, or calls an agent.

    Renewal opportunity-cost comparison against the best long-run average.
    Historical reset cost is local fixed-cost approximation, not a universal cap.
    """
    if sid not in observer.sessions:
        raise ValueError('unknown session')
    s=observer.sessions[sid]
    if not isinstance(config,dict) or set(config)-{'pricing','context_window','output_reserve','min_growth_samples','recent_requests','min_reset_samples','history_miss_fraction','successor','pending_prompt_tokens'}:
        raise ValueError('unknown advice configuration keys or non-object config')
    try:
        p=Pricing(**config['pricing'])
        window=number('context_window',config['context_window'],integer=True,minimum=1)
        reserve=number('output_reserve',config['output_reserve'],integer=True)
        min_samples=number('min_growth_samples',config['min_growth_samples'],integer=True,minimum=1)
        recent=number('recent_requests',config['recent_requests'],integer=True,minimum=1)
        pending=config.get('pending_prompt_tokens')
        if pending is not None:
            number('pending_prompt_tokens',pending,integer=True)
        min_pairs=number('min_reset_samples',config['min_reset_samples'],integer=True,minimum=1)
        configured_miss=config.get('history_miss_fraction')
        if configured_miss is not None:
            configured_miss=number('history_miss_fraction',configured_miss)
        if (configured_miss is not None and configured_miss>1) or reserve>=window:
            raise ValueError('invalid reserve or history miss fraction')
        explicit=successor_from_dict(config['successor'],p) if config.get('successor') is not None else None
    except (TypeError,KeyError) as e:
        raise ValueError(f'invalid advice config: {e}') from e
    base=dict(schema='compaction-advice/1',session=observer.report(sid,p),advisory_only=True,
              at_semantic_boundary=s.boundary,warnings=[])
    def stop(reason):
        return dict(base,urgency='unavailable',reason=reason)
    if s.invalidated or s.ended or s.phase!='productive':
        return stop('not an active, un-compacted productive generation')
    # Safety telemetry is useful even before enough samples exist.
    preliminary_limit=window-reserve-(explicit.handoff_fresh_tokens if explicit else 0)
    base['window']=dict(current_prompt=s.prompt,pending_prompt_tokens=pending,
                        pending_prompt_status=dict(state='available',reason=None) if pending is not None else
                            dict(state='unavailable',reason='pending retained output/tool results were not supplied'),
                        usable_prompt_limit=preliminary_limit,remaining_tokens=preliminary_limit-s.prompt-(pending or 0))
    if pending is None:
        base['warnings'].append('pending retained output/tool results unknown; headroom is a last-submitted-prompt upper bound')
    if s.prompt+(pending or 0)>=preliminary_limit or (explicit and explicit.handoff_output_tokens>reserve):
        return dict(base,urgency='urgent',reason='handoff headroom exhausted or estimated output exceeds reserve')
    if s.next_growth_tokens is not None and s.prompt+s.next_growth_tokens>preliminary_limit:
        reason='agent-estimated next growth exceeds reserved headroom'
        if explicit and explicit.ready_context+s.next_growth_tokens>preliminary_limit:
            reason+='; split next unit because even a fresh successor may not fit'
        return dict(base,urgency='urgent',reason=reason)
    peers=observer.matching(s)
    own=s.growths()[-recent:]
    pooled=[g for x in peers if x.id!=sid for g in x.growths()[-recent:]]
    growth=own if len(own)>=min_samples else pooled+own
    if len(growth)<min_samples:
        return stop('insufficient productive growth samples')
    g=max(0.0,mean(growth)); g90=max(0,quantile(growth,.9))
    if any(v<0 for v in growth):
        base['warnings'].append('negative prompt deltas present; net growth is an approximation, not append-only replay')
    base['growth']=dict(source='live' if growth is own else 'role_model_pool',samples=len(growth),mean=g,p90=g90)
    rows=[r for x in ([s] if growth is own else peers) for r in x.productive()[-recent:]]
    base['productive_usage']=dict(requests=len(rows),mean_output_tokens=mean(r['output']-r['handoff_output_tokens'] for r in rows),
                                 mean_fresh_input_tokens=mean(r['fresh_input']+r['cache_write'] for r in rows))
    # Infer prefix loss only with independently measured new-tail count.
    eligible=[r for r in rows if r['new_tail_tokens'] is not None and r['prompt_tokens']>r['new_tail_tokens']]
    if eligible:
        missed=sum(r['fresh_input']+r['cache_write']-r['new_tail_tokens'] for r in eligible)
        prefix=sum(r['prompt_tokens']-r['new_tail_tokens'] for r in eligible)
        miss=missed/prefix
        miss_source='measured_tail_subset'
    else:
        if configured_miss is None:
            base['cache']=dict(state='unavailable',value=None,
                               reason='prefix miss rate is unidentifiable without new_tail_tokens or an explicit history_miss_fraction',
                               source='unavailable',eligible_requests=0)
            return stop('prefix miss rate is unidentifiable; provide new_tail_tokens or history_miss_fraction')
        miss=configured_miss
        miss_source='configured_assumption'
        base['warnings'].append('prefix misses unidentifiable without new_tail_tokens; using configured history_miss_fraction')
    rate=p.history_rate(miss)
    base['cache']=dict(history_miss_fraction=miss,source=miss_source,eligible_requests=len(eligible))
    pairs=observer.reset_samples(s,p)
    base['reset_samples']=pairs
    if explicit:
        b=explicit.ready_context
        k0=explicit.orientation_cost_usd+explicit.extra_cost_usd+explicit.handoff_output_tokens*p.output/M+explicit.handoff_fresh_tokens*p.cold_rate
        slope=rate if explicit.handoff_mode=='separate' else 0.0
        hf=explicit.handoff_fresh_tokens
        source='explicit_successor_estimate'
    elif len(pairs)>=min_pairs:
        b=mean(x['ready_context'] for x in pairs); k0=mean(x['reset_cost_usd'] for x in pairs)
        slope=0.0; hf=0; source='paired_historical_mean'
        base['warnings'].append('historical reset cost is held locally constant; handoff context dependence not fitted')
    else:
        return stop('insufficient paired successor samples; supply explicit variable successor estimate')
    limit=window-reserve-hf
    n=s.prompt
    base['successor']=dict(source=source,ready_context=b,reset_cost_at_current_usd=k0+slope*n,
                           reset_cost_at_ready_usd=k0+slope*b,paired_samples=len(pairs),
                           observed_ready_context_range=[min(x['ready_context'] for x in pairs),max(x['ready_context'] for x in pairs)] if pairs else None,
                           observed_reset_cost_range_usd=[min(x['reset_cost_usd'] for x in pairs),max(x['reset_cost_usd'] for x in pairs)] if pairs else None)
    base['window']=dict(current_prompt=n,pending_prompt_tokens=pending,
                        pending_prompt_status=dict(state='available',reason=None) if pending is not None else
                            dict(state='unavailable',reason='pending retained output/tool results were not supplied'),
                        usable_prompt_limit=limit,remaining_tokens=limit-n-(pending or 0))
    if explicit and explicit.handoff_output_tokens>reserve:
        base['warnings'].append('estimated handoff output exceeds configured output reserve')
        return dict(base,urgency='urgent',reason='handoff output reserve insufficient')
    if n>limit:
        return dict(base,urgency='urgent',reason='handoff headroom already exhausted')
    if b+g>limit:
        return stop('estimated successor cannot fit a productive request and handoff')
    marginal=rate*(n-b)
    base['one_reset_break_even_requests']=(k0+slope*n)/marginal if marginal>0 else None
    base['renewal']=renewal_reference(b,k0,slope,rate,g,limit)
    threshold=base['renewal']['threshold_tokens']
    lam=base['renewal']['average_history_and_reset_cost_usd']
    # Next-unit estimates are explicitly supplied by agent or empirical *completed*
    # boundary lengths, never remaining length inferred from total task count.
    nr=s.next_requests
    ng=s.next_growth_tokens
    estimate_source='agent' if nr is not None or ng is not None else None
    if nr is None and ng is not None and g>0:
        nr=max(1,math.ceil(ng/g)); estimate_source='agent_growth_inferred_requests'
    if nr is None and s.boundary:
        lengths=[v for x in peers for v in x.boundary_lengths()]
        if lengths:
            nr=quantile(lengths,.9); estimate_source='historical_boundary_p90'
    # A safety check may use a token budget without a request count (e.g. zero growth).
    predicted_growth=max(ng or 0,nr*g90 if nr is not None else 0,pending or 0) if nr is not None or ng is not None else None
    delta=None
    if nr is not None:
        expected_growth=ng if ng is not None else nr*g
        # Cost of continuing k calls then resetting minus resetting now and
        # doing k calls at steady-state average: same long-run work accounting.
        delta=delay_excess(n,nr,expected_growth,rate,slope,lam)
    base['next_boundary']=dict(source=estimate_source,estimated_requests=nr,agent_growth_tokens=ng,
                               conservative_growth_tokens=predicted_growth,renewal_delay_excess_usd=delta)
    fresh_can_fit = predicted_growth is None or b+predicted_growth<=limit
    base['next_boundary']['estimated_fresh_successor_can_fit']=fresh_can_fit if predicted_growth is not None else None
    if predicted_growth is not None and n+predicted_growth>limit:
        urgency='urgent'; reason='next unit may consume reserved handoff headroom' if fresh_can_fit else 'next unit may not fit even in a fresh successor; split it'
    elif delta is not None and delta>1e-12 and b<n:
        urgency='yield_at_boundary' if s.boundary else 'seek_boundary'; reason='waiting has positive estimated renewal excess cost'
    elif delta is None and threshold is not None and n>=threshold and b<n:
        urgency='yield_at_boundary' if s.boundary else 'seek_boundary'; reason='at or above estimated recurring optimum'
    elif g==0 and marginal>0 and delta is None:
        urgency='plan_yield'; reason='a one-time smaller successor may pay over continuing operation'
    elif threshold is not None and predicted_growth is not None and n+predicted_growth>=threshold:
        urgency='plan_yield'; reason='next unit may cross estimated recurring optimum'
    else:
        urgency='continue'; reason='no current economic signal to yield'
    if nr is None:
        base['warnings'].append('no next-unit request estimate; economic timing is threshold-only')
    if g==0:
        base['warnings'].append('nonpositive estimated net growth; no recurring reset interval')
    return dict(base,urgency=urgency,reason=reason)
