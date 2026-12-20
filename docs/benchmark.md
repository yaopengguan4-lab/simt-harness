# Benchmark plan

The concept is only useful if SIMT semantics beat simpler baselines on real
agent workloads. This document defines the comparison before implementation
claims are made.

## Baselines

1. **Independent agents** — one agent loop per item.
2. **Naive batching** — independent requests submitted concurrently.
3. **SIMT warp** — one kernel, active masks, coalescing, warp scheduling.

All three must use the same model, tools, inputs, output schema, and success
criteria.

## Workloads

- Classify and verify a batch of factual claims.
- Review a batch of code diffs and run tests only for high-risk lanes.
- Triage failing tests and group identical root causes.
- Evaluate prompt variants over a fixed input set.
- Inspect log shards and reduce them into incident candidates.

Each workload must contain both uniform work and lane-varying branches;
otherwise it cannot measure divergence.

## Measurements

- task success rate;
- wall-clock latency;
- input/output tokens;
- shared-prefix tokens materialized once vs per lane;
- logical vs physical tool calls;
- occupancy and divergence ratio;
- cost per successful item;
- trace size and replay determinism.

## Falsification criteria

Reject or narrow the concept if, across representative workloads:

- occupancy is routinely too low for lockstep execution to help;
- coalescing rarely triggers outside synthetic examples;
- shared-context savings are already captured by ordinary prompt caching;
- kernel authoring is harder than writing independent agents with no offsetting
  reliability or cost benefit;
- divergence serialization makes latency worse than naive batching.

## Reporting rule

Report negative results with the same prominence as positive results. A
concept repository earns trust by showing where the abstraction breaks.
