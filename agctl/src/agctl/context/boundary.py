"""Finite semantic-boundary replay, including an offline hindsight optimum.
All work is specified up front for scoring. Adaptive policy sees only forecasts
for its next unit and past completed growth; the oracle sees realized work.
No productivity/quality effect is assumed. No terminal reset is charged.
"""
from __future__ import annotations
from dataclasses import dataclass
from .model import Pricing, M, number
from .live import successor_from_dict, renewal_reference, delay_excess, quantile
from statistics import mean


@dataclass(frozen=True)
class Step:
    growth: int
    output: int
    replaced_tail: int = 0

    def __post_init__(self):
        for k in ('growth','output','replaced_tail'):
            number(k,getattr(self,k),integer=True)


def replay(config):
    """Compare fixed, adaptive, never-reset and clairvoyant policies on equal work.

    At every boundary the candidate successor may differ; orientation charge
    includes all its requests, and is never assumed to equal B*fresh price.
    O(U^2) oracle state space, capped to 500 work units for this reference tool.
    """
    if not isinstance(config,dict) or set(config)-{'pricing','context_window','output_reserve','current_context','history_miss_fraction','initial_growth','fixed_threshold','units'}:
        raise ValueError('unknown replay config keys or non-object')
    try:
        p=Pricing(**config['pricing']); window=number('context_window',config['context_window'],integer=True,minimum=1)
        reserve=number('output_reserve',config['output_reserve'],integer=True)
        start=number('current_context',config['current_context'],integer=True)
        initial_g=number('initial_growth',config['initial_growth'])
        fixed=number('fixed_threshold',config['fixed_threshold'],integer=True,minimum=1)
        miss=number('history_miss_fraction',config['history_miss_fraction'])
        if miss>1 or reserve>=window or start>window-reserve:
            raise ValueError('invalid context, reserve or miss fraction')
        units=[]
        raw_units=config['units']
        if not isinstance(raw_units,list) or not 1<=len(raw_units)<=500:
            raise ValueError('replay requires 1..500 work units')
        for raw in raw_units:
            if set(raw)-{'name','steps','successor','estimated_requests','estimated_growth_tokens'}:
                raise ValueError('unknown work unit keys')
            steps=[Step(**r) for r in raw['steps']]
            if not steps:
                raise ValueError('unit must have productive requests')
            candidate=successor_from_dict(raw['successor'],p)
            nr=number('estimated_requests',raw['estimated_requests'],integer=True,minimum=1)
            ng=number('estimated_growth_tokens',raw['estimated_growth_tokens'],integer=True)
            units.append((raw.get('name',str(len(units)+1)),steps,candidate,nr,ng))
    except (TypeError,KeyError) as e:
        raise ValueError(f'invalid replay config: {e}') from e
    rate=p.history_rate(miss); limit=window-reserve
    # Precompute each unit's variable and affine costs, and minimum start size.
    compiled=[]
    for name,steps,c,nr,ng in units:
        growth=0; fixed_cost=0.; min_start=0
        for step in steps:
            min_start=max(min_start,step.replaced_tail-growth)
            fixed_cost+=rate*(growth-step.replaced_tail)+p.cold_rate*(step.growth+step.replaced_tail)+p.output/M*step.output
            growth+=step.growth
        compiled.append((name,steps,c,nr,ng,growth,fixed_cost,min_start))

    def transition(n,u,reset):
        name,steps,c,nr,ng,growth,constant,min_start=u
        cost=0.; prior=n
        if reset:
            if n+c.handoff_fresh_tokens>limit or c.handoff_output_tokens>reserve:
                return None
            cost=c.orientation_cost_usd+c.extra_cost_usd+c.handoff_output_tokens*p.output/M+c.handoff_fresh_tokens*p.cold_rate
            if c.handoff_mode=='separate':
                cost+=rate*n
            n=c.ready_context
        end=n+growth
        if end>limit or n<min_start:
            return None
        cost+=len(steps)*rate*n+constant
        return end,cost,dict(unit=name,action='reset' if reset else 'continue',before_context=prior,work_start_context=n,
                             after_context=end,cost_usd=cost,productive_requests=len(steps))

    def result(rows,reason=None):
        return dict(feasible=reason is None,cost_usd=sum(r['cost_usd'] for r in rows) if reason is None else None,
                    resets=sum(r['action']=='reset' for r in rows),completed_units=len(rows),trace=rows,reason=reason)

    def online(policy):
        n=start; rows=[]; seen=[]
        for u in compiled:
            name,steps,c,nr,ng,*_=u
            # No realized next-unit information is read by the decision itself.
            g=mean(seen[-30:]) if seen else initial_g
            safe_limit=limit-c.handoff_fresh_tokens
            predicted_growth=max(ng,nr*(quantile(seen[-30:],.9) if seen else g))
            reset=False
            if policy!='never':
                if n+predicted_growth>safe_limit:
                    reset=True
                elif policy=='fixed':
                    reset=n+ng>fixed
                else:
                    k0=c.orientation_cost_usd+c.extra_cost_usd+c.handoff_output_tokens*p.output/M+c.handoff_fresh_tokens*p.cold_rate
                    slope=rate if c.handoff_mode=='separate' else 0.
                    try:
                        reference=renewal_reference(c.ready_context,k0,slope,rate,g,safe_limit)
                        reset=delay_excess(n,nr,ng,rate,slope,reference['average_history_and_reset_cost_usd'])>1e-12
                    except ValueError:
                        reset=False
                # Avoid economically pointless reset to larger context. If unsafe,
                # report actual feasibility rather than secretly splitting work.
                if c.ready_context>=n or n+c.handoff_fresh_tokens>limit or c.handoff_output_tokens>reserve:
                    reset=False
            outcome=transition(n,u,reset)
            if outcome is None:
                return result(rows,f'unit {name}: selected action infeasible; no mid-unit reset allowed')
            n,_,row=outcome; rows.append(row)
            seen.extend(step.growth for step in steps)
        return result(rows)

    # Dynamic programming over reachable prompt sizes; for same size and same
    # boundary future costs are identical under this deterministic model.
    layers=[{start:(0.,None,None)}]
    for u in compiled:
        next_layer={}
        for n,(total,_,_) in layers[-1].items():
            for reset in (False,True):
                outcome=transition(n,u,reset)
                if outcome is None:
                    continue
                end,cost,row=outcome
                value=total+cost
                if end not in next_layer or value<next_layer[end][0]:
                    next_layer[end]=(value,n,row)
        layers.append(next_layer)
        if not next_layer:
            break
    if len(layers)!=len(compiled)+1 or not layers[-1]:
        oracle=result([], 'no feasible full boundary-only policy')
    else:
        n=min(layers[-1],key=lambda k:layers[-1][k][0]); trace=[]
        for layer in reversed(layers[1:]):
            _,n,row=layer[n]; trace.append(row)
        oracle=result(list(reversed(trace)))
    return dict(schema='compaction-boundary-replay/1',units=len(compiled),productive_requests=sum(len(u[1]) for u in compiled),
                policies=dict(never=online('never'),fixed=online('fixed'),adaptive=online('adaptive'),hindsight_oracle=oracle),
                assumptions=['equal realized productive steps under all policies','candidate successor and its cost specified independently at each boundary',
                             'online policies use only past growth and supplied next-unit forecast','oracle knows all realized future growth and costs; lower bound, not deployable policy',
                             'append-only productive growth; warm-prefix expected miss rate','no automatic split or mid-unit reset; no terminal handoff charge'])
