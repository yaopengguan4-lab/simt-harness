# Validation experiment results

These are deterministic simulator and cost-model experiments. They validate
execution semantics and identify where the abstraction can help or hurt; they
do not measure a real model, provider pricing, or end-to-end task accuracy.

Reproduce with:

```bash
python3 experiments/run_all.py
python3 -m unittest discover -s tests -v
```

## 1. Divergence sweep

Kernel: `LOAD -> MODEL -> conditional TOOL -> BARRIER -> REDUCE` on 32 lanes.

- All lanes enter the conditional path: occupancy
  1.000.
- Half the lanes enter it: occupancy 0.900 and
  16 masked lane-instructions.
- No lanes enter it: occupancy 0.800; the vector
  instruction is fully masked in this simulator.
- Interpretation: divergence does not fork agents, but masked lanes still
  occupy the warp. The runtime should expose occupancy so kernels with
  chronic low-active branches can be split, predicated, compacted, or routed
  to independent agents.

![Divergence chart](divergence.svg)

## 2. Coalescing sweep

With 32 lanes, physical tool calls equal the number of unique arguments in
this exact-match model: 32 unique arguments produce 32 physical calls, while
1 unique argument produces 1 physical call and a coalescing rate of
0.969.

- Interpretation: coalescing is a workload property, not a guaranteed saving.
  It matters when lanes repeatedly request the same files, schemas, tests, or
  API records; it does nothing for fully unique arguments.

![Coalescing chart](coalescing.svg)

## 3. Shared-prefix accounting

Assumptions: 4,000 uniform tokens and 250 lane tokens. The prompt-cache
baseline writes the uniform prefix once and reads it per lane at 10% of its
token count. These are accounting units, not provider prices.

At 32 lanes:

- Independent agents: 136,000 tokens.
- SIMT shared prefix: 12,000 tokens
  (91.2% fewer than independent).
- Prompt-cache baseline: 24,800 tokens.
- SIMT vs prompt-cache baseline:
  51.6% fewer accounting units.

- Interpretation: ordinary prompt caching captures much of the shared-prefix
  benefit. SIMT must justify itself through execution semantics, coalescing,
  scheduling, and traceability, not prefix sharing alone.

## 4. Warp scheduling

Discrete-event model: each warp runs compute 2, wait 10, compute 2, wait 10,
compute 2. One issue slot executes compute; waits overlap.

- 1 resident warp: makespan 26, issue-slot
  utilization 23.1%.
- 8 resident warps: makespan 48, utilization
  100.0%, speedup vs sequential warps
  4.33x.
- Interpretation: resident warps can hide tool latency until the issue slot
  saturates. This is a scheduler model, not evidence that a real tool runtime
  has unlimited parallel capacity.

![Scheduling chart](scheduling.svg)

## What this does not prove

- Real model latency, accuracy, or cost improvements.
- That batched model inference preserves per-lane quality.
- That tool providers permit or benefit from coalesced calls.
- That kernel authoring is easier than independent agent loops.

The next validation step is a real-model microbenchmark against independent
agents and naive batching on the same tasks, model, tools, and success
criteria.
