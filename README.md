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

> Status: concept prototype plus nine real-API experiments
> (DeepSeek `deepseek-flash`), confirmatory rounds preregistered.
> No production harness yet. General hosted-API SIMT superiority is
> not established; surviving routes are known-related batches and
> kernel-compilation amortization at large batch size / with reuse.

## What we found (current conclusions, experiments 3-9)

- **Packed classification is the dominant cost lever** on short same-schema
  triage items. Supported in pilot, v2, and experiment 3.
- **Pure per-lane SIMT does not beat a strong concurrent baseline** on hosted
  APIs (concurrent + prompt-cache-aware + tool dedup). Falsified in pilot/v2.
- **Hybrid increment over packed+evidence is falsified**: experiment 3
  (n=320 cases, 3 repeats, strict success = category + file + symbol) found
  F/D strict cost/success ratio **1.12, 95% CI [1.07, 1.17]** against a
  preregistered success gate of 0.90.
- **Mask saves revise requests** (ablation signal); **coalescing has no
  monetary value when tools are free**.
- **Selective escalation lowers strict cost/success, but the probe
  degenerates to never-revise** (experiment 4): G/D ratio **0.760**
  passed its preregistered gate, yet the honest mechanism is that the
  packed evidence/revise stage costs more per strict success than it
  returns. Not attributed to SIMT.
- **Shuffle/reduce raises strict rate at equal cost on related-lane
  batches - scoped** (experiment 5A, n=480 hard-enriched holdout,
  2 repeats): S **0.628** vs identical no-shuffle **0.274**
  (**+35.4pp, 95% CI [+25.1, +45.3]pp**, cost ratio 1.003); placebo
  0.321 and equal-cost self-consistency 0.179 support attribution.
  Caveat: warps were clustered by truth file (purity 0.348);
  negative-control gain only +5.6pp.
- **Rate-limited warp scheduling superiority not established**
  (experiment 5B): S/D strict-throughput ratio **1.186**, below the
  preregistered 1.20 gate; quality gate also failed.
- **Input-feature clustering does not preserve the shuffle gain -
  sealed** (experiment 6, n=480 de-leaked holdout, 2 repeats):
  S-in **0.552** vs NS-in **0.557**, delta **-0.52pp,
  95% CI [-3.33, +2.08]pp**, cost ratio 1.15. Cluster purity 0.315
  came from shared candidate-template tokens, not root-cause
  relatedness. The shuffle claim narrows to known-related batches
  (e.g. failures from one build, alerts from one incident); no
  clustering-algorithm re-runs.

![Experiment 5: shuffle strict rate 0.628 vs no-shuffle 0.274 on related-lane batches; rate-limit throughput ratio 1.186 below gate.](experiments/api/v5_chart.svg)

![Experiment 6: input-clustering shuffle gain sealed, delta -0.52pp.](experiments/api/v6_chart.svg)

- **Prediction-based regrouping / warp discipline sealed at the probe**
  (experiment 7): stage-1 prediction-regroup same-truth pair rate
  **0.1099**, below the frozen gate **> 0.175** (oracle anchor 0.268,
  permutation baseline 0.0213). Main arms were not run, per
  preregistration; regrouping/discipline routes are closed.
- **Chunked isolation does not beat packed-32 quality** (experiment 8
  probe, uniform-heavy citation task, 256 claims): packed32 and
  chunked8 strict both **0.8047**, gap **0.0pp**, missing/crosstalk 0;
  packed was also cheapest (RMB 0.0554) and fastest (3.21s).
  No packed quality collapse; that route is dead.
- **Kernel compilation amortization is real but weak at single-batch
  scale** (experiment 9, test n=960): model-written judge program +
  3.2% packed fallback reached strict **0.8375** vs packed32
  **0.8438**; strict cost/success ratio K/D fell with batch size
  (7.95 at N=64, 1.89 at 256, **0.97 at 512**, 0.54 at 960),
  crossover **N ~ 491**. Ratio@512 sits in the preregistered weak
  band (success gate was <= 0.5): compile cost (4 rounds) pushes
  crossover to ~500 items. Scoped to repetitive rule-based batch
  judgment with labeled dev examples; single synthetic document.

![Experiment 7 probe: pair rate 0.1099 below 0.175 gate, sealed.](experiments/api/v7_chart.svg)

![Experiment 8 probe: packed32 and chunked8 strict both 0.8047, dead.](experiments/api/v8_probe_chart.svg)

![Experiment 9: kernel/packed cost-per-success ratio vs N, crossover ~491, weak.](experiments/api/v9_chart.svg)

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
| Selective escalation reduces strict cost/success | Supported (exp 4), mechanism = revise stage not worth its cost; not SIMT-attributed |
| Shuffle/reduce raises strict rate at equal cost on related-lane batches | Supported, scoped (exp 5A); oracle-clustered warps |
| Shuffle gain survives input-feature clustering without oracle | Sealed / not established (exp 6) |
| Warp scheduling wins under rate limits | Not established (exp 5B, 1.186 < 1.20 gate) |
| Warp discipline / prediction regrouping beats free debate | Sealed at probe (exp 7); main arms not run |
| Chunked isolation beats packed-32 quality on uniform-heavy tasks | Dead (exp 8 probe, gap 0.0pp) |
| Kernel compilation beats packed on strict cost/success at N=512 | Weak / not established (exp 9, ratio 0.97; crossover ~491, 0.54 at N=960) |
| SIMT semantics add value under local-inference physical batching | Untested |

## How the claim narrowed

![Claim evolution across nine experiments, with falsified, supported, sealed, and weak claims.](experiments/api/claim_evolution_v2.svg)

*Figure: claim evolution through experiment 9. Datasets and metrics differ
across rounds; do not read as a progress curve. The original
`claim_evolution.svg` (through experiment 3) is superseded.*

- **Pilot** (64 cases): packed dominated; pure SIMT tied the strong baseline.
- **V2** (96 cases, 3 repeats): hybrid F looked like the best compromise, but
  category and culprit-file metrics disagreed.
- **Experiment 3** (320 cases, 3 repeats, preregistered, strict success):
  hybrid cost increment over packed+evidence falsified; packed remains the
  cost lever; mask is a real lever; coalescing needs priced tools.
- **Experiment 4**: selective escalation passed its cost gate by
  degenerating to never-revise; hosted-API cost line closed without
  SIMT attribution.
- **Experiment 5**: shuffle/reduce quality success scoped to
  related-lane, oracle-clustered warps; rate-limit scheduling failure.
- **Experiment 6**: de-oracle input clustering sealed the general
  shuffle claim. Blocker: grouping truly related tasks in advance.
- **Experiment 7**: prediction-regrouping probe failed its frozen gate
  (0.1099 < 0.175); warp-discipline main arms not run, route sealed.
- **Experiment 8 probe**: packed-32 quality does not collapse on a
  uniform-heavy citation task (gap 0.0pp); chunked isolation dead.
  Diagnosis: packed batching is the instruction broadcast and prompt
  cache is the shared memory of hosted APIs.
- **Experiment 9**: kernel compilation (model writes one judge program,
  code executes all lanes) shows a real amortization curve vs packed,
  crossover N ~ 491, but ratio@512 = 0.97 is preregistered WEAK.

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
- Experiment 4: [`experiments/api/v4_results.md`](experiments/api/v4_results.md)
- Experiment 5: [`experiments/api/v5_results.md`](experiments/api/v5_results.md)
- Experiment 6: [`experiments/api/v6_results.md`](experiments/api/v6_results.md)
- Experiment 7: [`experiments/api/v7_results.md`](experiments/api/v7_results.md)
  (probe sealed; design/preregistration in `docs/experiment-7-*.md`)
- Experiment 8 probe: [`experiments/api/v8_probe_results.md`](experiments/api/v8_probe_results.md)
  (design in [`docs/experiment-8-design.md`](docs/experiment-8-design.md))
- Experiment 9: [`experiments/api/v9_results.md`](experiments/api/v9_results.md)
  (preregistration in [`docs/experiment-9-preregistration.md`](docs/experiment-9-preregistration.md))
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
- [`docs/`](docs/) — designs and preregistrations for experiments 3-9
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
Nine hosted-API experiments now answer part of that: the semantics make
divergence, duplication, and scheduling measurable, but hosted-API cost
value comes mainly from packed batching and masking, not lockstep execution.

## Roadmap

1. Known-related batches (same-build CI failures, same-incident alerts):
   the one scoped shuffle win; validate on real queues.
2. Kernel reuse: compile once, run many batches — amortization over
   time, not single-batch size; cheaper compile (fewer debug rounds).
3. Real-workload validation: relatedness and repetition distributions
   in real queues before any product claim.
4. Trace/analyzer tooling for masks, divergence, coalescing, occupancy.
5. No default production-runtime build; each step has a decision gate.

## License

MIT
