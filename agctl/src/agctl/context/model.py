"""Deterministic expected-cost model. Dollars, tokens, and productive API requests.
No I/O, provider calls, or dependency on cli-extended.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import math
from typing import Any

M = 1_000_000


def number(name, x, *, integer=False, minimum=0):
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < minimum or (integer and not isinstance(x, int)):
        raise ValueError(f'{name} must be a finite {"integer" if integer else "number"} >= {minimum}')
    return x


@dataclass(frozen=True)
class Pricing:
    fresh: float
    cache_read: float
    output: float
    cache_write: float | None = None  # total price, NOT a surcharge
    write_fraction: float | None = None

    def __post_init__(self):
        for name in ('fresh', 'cache_read', 'output'):
            number(name, getattr(self, name))
        if self.cache_write is not None:
            number('cache_write', self.cache_write)
            if self.write_fraction is None:
                raise ValueError('write_fraction is required when cache_write is priced')
        if self.write_fraction is not None:
            number('write_fraction', self.write_fraction)
            if self.write_fraction > 1 or (self.write_fraction and self.cache_write is None):
                raise ValueError('write_fraction must be <= 1 and requires cache_write when positive')

    @property
    def cold_rate(self):
        fraction = self.write_fraction or 0.0
        return (self.fresh * (1-fraction) + (self.cache_write or 0)*fraction)/M

    def history_rate(self, miss_fraction):
        return (1-miss_fraction)*self.cache_read/M + miss_fraction*self.cold_rate


@dataclass(frozen=True)
class OrientationStep:
    fresh_tokens: int
    output_tokens: int

    def __post_init__(self):
        number('fresh_tokens', self.fresh_tokens, integer=True)
        number('output_tokens', self.output_tokens, integer=True)


@dataclass(frozen=True)
class Workload:
    growth: int
    output_tokens: int
    miss_probability: float
    miss_fraction: float
    extra_fresh_tokens: int = 0  # non-growing replaced tail, on top of growth

    def __post_init__(self):
        for name in ('growth', 'output_tokens', 'extra_fresh_tokens'):
            number(name, getattr(self, name), integer=True)
        for name in ('miss_probability', 'miss_fraction'):
            if number(name, getattr(self, name)) > 1:
                raise ValueError(f'{name} must be <= 1')


@dataclass(frozen=True)
class Scenario:
    name: str
    pricing: Pricing
    orientation: tuple[OrientationStep, ...]
    workload: Workload
    context_window: int
    output_reserve: int
    current_context: int
    horizon: int
    orientation_miss_fraction: float
    extra_reset_cost: float = 0.0
    handoff_output_tokens: int = 0
    handoff_fresh_tokens: int = 0

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('name must be a nonempty string')
        if not self.orientation or self.orientation[0].fresh_tokens == 0:
            raise ValueError('orientation requires a positive first cold prompt')
        for name in ('context_window','output_reserve','current_context','horizon','handoff_output_tokens','handoff_fresh_tokens'):
            number(name, getattr(self,name), integer=True, minimum=1 if name in ('context_window','horizon') else 0)
        number('extra_reset_cost',self.extra_reset_cost)
        if self.handoff_output_tokens > self.output_reserve:
            raise ValueError('handoff output exceeds output reserve (conservative budget)')
        if number('orientation_miss_fraction',self.orientation_miss_fraction)>1:
            raise ValueError('orientation_miss_fraction must be <= 1')
        if self.ready_context > self.limit or self.current_context > self.limit:
            raise ValueError('ready/current context exceeds context_window - output_reserve')
        if self.workload.extra_fresh_tokens > self.ready_context or self.workload.extra_fresh_tokens > self.current_context:
            raise ValueError('extra_fresh_tokens cannot exceed ready or current context')
        if self.ready_context + self.workload.growth > self.limit:
            raise ValueError('one productive request cannot fit after orientation')
        if self.handoff and self.ready_context + self.workload.growth + self.handoff_fresh_tokens > self.limit:
            raise ValueError('one productive request plus handoff cannot fit after orientation')

    @property
    def ready_context(self):
        return sum(s.fresh_tokens for s in self.orientation)

    @property
    def limit(self):
        return self.context_window-self.output_reserve

    @property
    def handoff(self):
        return bool(self.handoff_output_tokens or self.handoff_fresh_tokens)

    @property
    def history_rate(self):
        return self.pricing.history_rate(self.workload.miss_probability*self.workload.miss_fraction)


def scenario_from_dict(data: dict[str, Any]) -> Scenario:
    """Strict schema: unknown keys rejected by dataclass constructors."""
    if not isinstance(data, dict):
        raise ValueError('scenario must be an object')
    try:
        d = dict(data)
        d['pricing'] = Pricing(**d['pricing'])
        d['workload'] = Workload(**d['workload'])
        d['orientation'] = tuple(OrientationStep(**s) for s in d['orientation'])
        return Scenario(**d)
    except (TypeError, KeyError) as e:
        raise ValueError(f'invalid scenario: {e}') from e


def orientation_cost_for_steps(p: Pricing, steps: tuple[OrientationStep, ...], miss_fraction: float) -> dict:
    """Append-only orientation ledger, shared by static and planned successor models."""
    if not steps or steps[0].fresh_tokens == 0:
        raise ValueError('orientation requires a positive first cold prompt')
    if number('orientation_miss_fraction',miss_fraction)>1:
        raise ValueError('orientation_miss_fraction must be <= 1')
    n = 0
    rows = []
    for i, step in enumerate(steps, 1):
        miss = n*miss_fraction
        cold = step.fresh_tokens + miss
        cached = n-miss
        n += step.fresh_tokens
        cost = cold*p.cold_rate + cached*p.cache_read/M + step.output_tokens*p.output/M
        rows.append(dict(request=i, prompt_tokens=n, new_cold_tokens=step.fresh_tokens,
                         expected_cold_tokens=cold, expected_cached_tokens=cached,
                         output_tokens=step.output_tokens, cost_usd=cost))
    return dict(ready_context=n, requests=len(rows), cost_usd=sum(r['cost_usd'] for r in rows), rows=rows)


def orientation_ledger(s: Scenario) -> dict:
    return orientation_cost_for_steps(s.pricing,s.orientation,s.orientation_miss_fraction)


def reset_cost(s: Scenario, old_context: int) -> float:
    if s.handoff and old_context+s.handoff_fresh_tokens>s.limit:
        raise ValueError('handoff request would exceed usable context')
    cost = orientation_ledger(s)['cost_usd'] + s.extra_reset_cost
    if s.handoff:
        cost += old_context*s.history_rate + s.handoff_fresh_tokens*s.pricing.cold_rate + s.handoff_output_tokens*s.pricing.output/M
    return cost


def productive_cost(s: Scenario, start: int, calls: int) -> float:
    """Request i reads start+i*g; fresh tail = growth + replaced suffix.
    Remaining prefix may miss. Output billed separately, independent of retention.
    """
    number('calls', calls, integer=True)
    number('start', start, integer=True)
    w = s.workload
    if start < w.extra_fresh_tokens:
        raise ValueError('start context smaller than replaced tail')
    if start+calls*w.growth > s.limit:
        raise ValueError('productive requests would exceed usable context')
    prefix_sum = calls*(start-w.extra_fresh_tokens) + w.growth*calls*(calls-1)/2
    return prefix_sum*s.history_rate + calls*((w.growth+w.extra_fresh_tokens)*s.pricing.cold_rate+w.output_tokens*s.pricing.output/M)


def cycle(s: Scenario, interval: int) -> dict:
    number('interval', interval, integer=True, minimum=1)
    end = s.ready_context+interval*s.workload.growth
    run = productive_cost(s,s.ready_context,interval)
    reset = reset_cost(s,end)
    return dict(interval=interval, threshold_tokens=end, productive_cost_usd=run,
                reset_cost_usd=reset, cycle_cost_usd=run+reset,
                cost_per_productive_request_usd=(run+reset)/interval)


def optimize(s: Scenario) -> dict:
    """Exact integer optimum of the affine-cost renewal model, bounded by window.
    Cycle mean = const + a*L + K0/L; optional handoff adds a constant to the mean.
    """
    g = s.workload.growth
    a = s.history_rate*g/2
    k0 = reset_cost(s,s.ready_context)
    if g==0:
        return dict(policy='never_reset', interval=None, threshold_tokens=None,
                    cost_per_productive_request_usd=productive_cost(s,s.ready_context,1),
                    reason='no context growth; reset cannot lower recurring cost from ready state')
    max_interval = (s.limit-s.ready_context-(s.handoff_fresh_tokens if s.handoff else 0))//g
    if a==0 and k0==0:
        raw = None
        candidates = [1]  # all feasible intervals tie
    elif a==0:
        raw = None
        candidates = [max_interval]
    else:
        raw = math.sqrt(k0/a)
        candidates = sorted({max(1,min(max_interval,i)) for i in (math.floor(raw),math.ceil(raw))})
    best = min((cycle(s,i) for i in candidates),key=lambda c:(c['cost_per_productive_request_usd'],c['interval']))
    return dict(policy='threshold', **best, unconstrained_interval=raw, max_interval=max_interval,
                window_limited=(a==0 and k0>0) or (raw is not None and raw>max_interval))


def forecast(s: Scenario, interval: int | None, *, reset_now: bool = False) -> dict:
    """Finite cost under a fixed threshold, no unnecessary reset after last request.
    Starting prompt history is warm in expectation, not charged retroactively.
    interval=None means never reset after optional initial reset.
    """
    g = s.workload.growth
    remaining = s.horizon
    current = s.current_context
    total = 0.0
    resets = 0
    try:
        if interval is not None:
            threshold = cycle(s,interval)['threshold_tokens']
        else:
            threshold = s.limit
        if reset_now:
            total += reset_cost(s,current)
            current=s.ready_context
            resets+=1
        if interval is None or g==0:
            total += productive_cost(s,current,remaining)
            return dict(feasible=True,cost_usd=total,resets=resets,end_context=current+remaining*g)
        first = max(0,min(remaining,(threshold-current)//g))
        total += productive_cost(s,current,first)
        current += first*g
        remaining -= first
        if remaining:
            total += reset_cost(s,current)
            resets += 1
            current = s.ready_context
            # Complete cycles excluding a terminal reset, then last partial cycle.
            full = (remaining-1)//interval
            total += full*cycle(s,interval)['cycle_cost_usd']
            resets += full
            remaining -= full*interval
            total += productive_cost(s,current,remaining)
            current += remaining*g
        return dict(feasible=True,cost_usd=total,resets=resets,end_context=current)
    except ValueError as e:
        return dict(feasible=False,cost_usd=None,resets=None,end_context=None,reason=str(e))


def analyze(s: Scenario) -> dict:
    optimal=optimize(s)
    interval=optimal['interval']
    threshold=optimal['threshold_tokens']
    # One-reset, finite comparison; growth and recurring new input cancel.
    marginal=(s.current_context-s.ready_context)*s.history_rate
    reset_reason=None
    try:
        k=reset_cost(s,s.current_context)
    except ValueError as error:
        k=None
        reset_reason=str(error)
    be=k/marginal if k is not None and marginal>0 else None
    break_even_reason=(reset_reason if k is None else
                       'current context does not exceed the ready successor context' if marginal<=0 else None)
    if threshold is None:
        # If starting above ready state, one reset can still pay over an indefinite horizon.
        action='reset_now' if marginal>0 and k is not None else 'continue'
    elif s.current_context+s.workload.growth>threshold:
        action='reset_now' if k is not None else 'handoff_infeasible'
    else:
        action='continue'
    recurring_reset_now = interval is None and be is not None and s.horizon > be
    return dict(schema='compaction-simulation/1',scenario=asdict(s),orientation=orientation_ledger(s),
                availability={
                    'current_reset_cost_usd': dict(state='available',reason=None) if k is not None else
                        dict(state='unavailable',reason=reset_reason),
                    'one_reset_break_even_requests': dict(state='available',reason=None) if be is not None else
                        dict(state='unavailable',reason=break_even_reason),
                    'recurring_interval': dict(state='available',reason=None) if interval is not None else
                        dict(state='unavailable',reason=optimal.get('reason','no recurring interval is defined')),
                },
                current_reset_cost_usd=k,one_reset_break_even_requests=be,
                first_strictly_profitable_request=math.floor(be)+1 if be is not None else None,
                recurring_optimum=optimal,threshold_policy_action=action,
                forecasts=dict(continue_without_reset=forecast(s,None),reset_now_then_continue=forecast(s,None,reset_now=True),
                               recurring_threshold=forecast(s,interval,reset_now=recurring_reset_now),reset_now_then_recurring=forecast(s,interval,reset_now=True)),
                assumptions=['new logical session starts fully cold','fixed capped ready context; append-only orientation',
                             'deterministic growth and expected cache misses','equal productive workload across policies',
                             'current_context is last submitted prompt; next growth includes pending retained output',
                             'threshold is end-of-request prompt size; output reserve is separate'])
