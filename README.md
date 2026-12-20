# simt-harness

**32 agents. One instruction stream.**

A SIMT execution-semantics, cost-accounting, and falsification lab for batch
agent workloads: a group of agent lanes executes the same program in lockstep
over different data, with explicit active masks, branch divergence,
reconvergence, barriers, and coalesced tool calls. This borrows SIMT semantics
to describe batch workloads; it does not claim hosted APIs have physical
lockstep.

![Warp execution: lanes share one instruction stream, branch masks disable lanes, identical tool requests coalesce, barrier reconverges. Illustrative diagram.](docs/assets/warp_execution.svg)

*Figure: warp execution semantics. Illustrative, 8 of 32 lanes shown; not measured data.*

> Status: concept prototype plus three real-API falsification experiments
> (DeepSeek `deepseek-flash`). No production harness yet.

## What we found (current conclusions, experiment-3 metric)

- **Packed classification is the dominant cost lever** on short same-schema
  triage items. Supported in pilot, v2, and experiment 3.
- **Pure per-lane SIMT does not beat a strong concurrent baseline** on hosted
  APIs (concurrent + prompt-cache-aware + tool dedup). Falsified in pilot/v2.
- **Hybrid increment over packed+evidence is falsified**: experiment 3
  (n=320 cases, 3 repeats, strict success = category + file + symbol) found
  F/D strict cost/success ratio **1.12, 95% CI [1.07, 1.17]** against a
  preregistered success gate of 0.90.
- **Mask saves revise requests** (ablation signal); **coalescing has no
  monetary value when tools are free** and remains untested with priced or
  rate-limited tools.

![Experiment 3 effect sizes: F/D cost per strict success 1.12 [1.07, 1.17], hybrid increment falsified; F/C 0.64 [0.58, 0.72].](experiments/api/v3_effects.svg)

*Figure: experiment-3 preregistered effect sizes. n=320, 3 repeats, strict
success = category + culprit file + culprit symbol, conservative peak-price
accounting in RMB. D/C ratio has no reported CI.*

## Claim ledger

| Claim | Status |
| --- | --- |
| Pure per-lane SIMT beats strong concurrent baseline on hosted APIs | Falsified |
| Packed classification is structurally cheaper on short same-schema items | Supported |
| Hybrid per-lane revise adds cost value over packed+evidence | Falsified (exp 3) |
| Mask / selective escalation saves revise requests | Supported (mechanism signal) |
| Coalescing has monetary value with free tools | Not supported |
| Coalescing value with priced/rate-limited tools | Untested |
| SIMT semantics add value under local-inference physical batching | Untested |

## How the claim narrowed

![Claim evolution from simulator to pilot to v2 to experiment 3, with falsified, supported, and untested claims.](experiments/api/claim_evolution.svg)

*Figure: claim evolution. Pilot n=64, 1 repeat; v2 n=96, 3 repeats,
category/file scored separately; experiment 3 n=320, 3 repeats, strict
success. Datasets and metrics differ across rounds; do not read as a progress
curve.*

- **Pilot** (64 cases): packed dominated; pure SIMT tied the strong baseline.
- **V2** (96 cases, 3 repeats): hybrid F looked like the best compromise, but
  category and culprit-file metrics disagreed.
- **Experiment 3** (320 cases, 3 repeats, preregistered, strict success):
  hybrid cost increment over packed+evidence falsified; packed remains the
  cost lever; mask is a real lever; coalescing needs priced tools.

Full process, including negative results and design changes:
[`experiments/api/JOURNAL.md`](experiments/api/JOURNAL.md).

## Kernel sketch

```python
from simt_harness import Warp

warp = Warp(lanes=8)
diffs = warp.load([...])                 # one value per lane
risk = warp.model("classify_risk", diffs)

with warp.branch([score > 0.8 for score in risk]):
    warp.tool("run_tests", [diff.files for diff in diffs])

warp.barrier()
summary = warp.reduce(risk, op="collect")
print(warp.metrics())
```

The simulator accepts Python callables as fake model/tool backends so the
semantics can be tested without network access or API keys.

## Run the example

```bash
python3 examples/review_kernel.py
python3 experiments/run_all.py
python3 -m unittest discover -s tests -v
```

## Simulator experiments (cost model only)

Four deterministic simulator/cost-model experiments. They do not call a real
model; they identify benefit ranges and what a real benchmark must falsify.

- **Divergence:** at 16/32 lanes entering a conditional tool path, occupancy
  is 0.900 with 16 masked lane-instructions.
- **Coalescing:** physical tool calls equal unique arguments; 32 lanes
  requesting one unique argument collapse to 1 physical call.
- **Shared prefix:** 4,000 uniform + 250 lane tokens at 32 lanes: SIMT
  accounting 12,000 tokens vs 136,000 independent and 24,800 prompt-cache
  baseline. Prompt caching captures much of this benefit.
- **Warp scheduling:** issue-slot utilization rises from 23.1% with 1
  resident warp to 100% by 6 resident warps.

See [`experiments/results.md`](experiments/results.md) and
[`experiments/results.csv`](experiments/results.csv).

## Experiment reports and reproduction

- Pilot: [`experiments/api/pilot_results.md`](experiments/api/pilot_results.md)
  (n=64, 1 repeat; D was packed without evidence stage)
- V2: [`experiments/api/v2_results.md`](experiments/api/v2_results.md)
  (n=96, 3 repeats; historical claim boundary, superseded by experiment 3)
- Experiment 3: [`experiments/api/v3_results.md`](experiments/api/v3_results.md)
  (n=320, 3 repeats, strict success; preregistration in
  [`docs/experiment-3-preregistration.md`](docs/experiment-3-preregistration.md))
- Plan and journal: [`docs/api-experiment-plan.md`](docs/api-experiment-plan.md),
  [`experiments/api/JOURNAL.md`](experiments/api/JOURNAL.md)
- Raw traces and datasets are alongside each report in
  [`experiments/api/`](experiments/api/).

![Experiment 3 slices: packed arms collapse on adversarial cases (D 0.047, F 0.063 vs C 0.245 strict rate).](experiments/api/v3_slices.svg)

*Figure: experiment-3 slice strict rates. n=320, 3 repeats, fixed color scale
0-0.50.*

![Mechanism ablations: removing mask raises strict cost per success to RMB 0.00400; removing coalescing does not hurt with free tools.](experiments/api/mechanism_funnel.svg)

*Figure: experiment-3 ablations. 160-case subset, 1 repeat; mechanism signal,
not confirmatory. Tools carried 0.25s latency and no monetary price.*

![Experiment 3 dataset composition and budget: 192 mutation, 64 adversarial, 64 negative control; RMB 5.46 of RMB 10 spent.](experiments/api/exp3_dataset_budget.svg)

*Figure: dataset composition and budget. Semi-synthetic dataset, deviations
disclosed in the report; conservative peak-price accounting.*

Historical figures: `experiments/api/design_flow.svg` and
`experiments/api/hybrid_architecture.svg` show the pre-experiment-3 state
(v2 numbers) and are superseded by the claim-evolution and effect-size
figures above.

## Repository map

- [`docs/spec.md`](docs/spec.md) — execution model and instruction semantics
- [`docs/benchmark.md`](docs/benchmark.md) — how to falsify the concept
- [`docs/experiment-4-design.md`](docs/experiment-4-design.md) — next-round
  design and multi-agent review (not yet run)
- [`experiments/`](experiments/) — validation experiments, data, and charts
- [`simt_harness/`](simt_harness/) — deterministic simulator
- [`examples/review_kernel.py`](examples/review_kernel.py) — end-to-end example
- [`tests/`](tests/) — semantics and experiment tests

## Related work and distinction

SIMD-style concurrent agent workflows already exist; for example, C3Flow
describes transforming Claude Code into a SIMD-style concurrent compute engine
where each agent instance is an isolated, schedulable unit. This project asks
a narrower systems question: what happens if the harness adopts SIMT execution
semantics — shared program counter, active masks, divergence stacks,
reconvergence points, and coalescing — instead of independent agent loops?
Three hosted-API experiments now answer part of that: the semantics make
divergence, duplication, and scheduling measurable, but hosted-API cost
value comes mainly from packed batching and masking, not lockstep execution.

## Roadmap

1. Step-0 probe: confidence discrimination for selective escalation
   (experiment-4 design; last hosted-API round if it runs).
2. Trace/analyzer tooling for masks, divergence, coalescing, occupancy.
3. Local-inference physical batching (shared KV, continuous batching) —
   the untested physical claim.
4. No default production-runtime build; each step has a decision gate.

## License

MIT
