# Experiment 3 results: hybrid increment falsified on strict metric

![Experiment 3 chart](v3_chart.svg)

![Experiment 3 effect sizes: F/D cost per strict success 1.12 [1.07, 1.17], hybrid increment falsified.](v3_effects.svg)

*Figure: preregistered effect sizes. n=320, 3 repeats, strict success = category + file + symbol.*

![Experiment 3 slices: packed arms collapse on adversarial cases.](v3_slices.svg)

*Figure: slice strict rates, fixed color scale 0-0.50.*

![Mechanism ablations: mask removal raises cost per success; coalescing removal does not hurt with free tools.](mechanism_funnel.svg)

*Figure: ablations, 160-case subset, 1 repeat, mechanism signal.*

![Dataset composition and budget: RMB 5.46 of RMB 10 spent.](exp3_dataset_budget.svg)

*Figure: dataset composition and budget, deviations disclosed below.*


Pre-registration: [`../../docs/experiment-3-preregistration.md`](../../docs/experiment-3-preregistration.md)
Dataset: `v3_dataset.json` (320 cases), SHA-256
`5a105adc2e9d0ee381bc7ece2a1e05ac2ac7b9cd2b561b806ad23a4e263e2021`
Runner: `run_v3.py`; raw traces: `v3_results.json`.
Model DeepSeek `deepseek-flash`, temperature 0, concurrency 16,
tool latency 0.25s/physical call, conservative peak-price accounting.
Main run cost RMB 3.62, wall 1050s; dev calibration RMB 0.18.
Experiment-3 total accounted: RMB 3.80 of the RMB 8.0 hard cap
(project total about RMB 5.46 of RMB 10 including pilot+v2).

## Dataset actual composition (deviations disclosed)

No real historical-failure layer (not feasible this session; not
relabeled). Actual: 192 executable code-mutation scenarios (60%),
64 adversarial (20%), 64 negative control (20%). Mutated code and
assertions were executed at generation; failure messages are real.
Scenarios are authored, so this is semi-synthetic with weaker external
validity than the design target. Evidence-needed share 60%, above the
design's 25-50% band. No holdout repository. Dev calibration used a
strided subset of the frozen dataset for cost only, no tuning.

## Aggregate (320 cases, 3 repeats, randomized arm order)

| Arm | Makespan | Cost RMB | Strict rate | Strict cost/success | Cat acc | File acc | Symbol acc |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| C strong baseline | 94.6s | 0.511 | 0.360 | 0.00443 | 0.765 | 0.914 | 0.442 |
| D packed+evidence | 102.6s | 0.262 | 0.324 | 0.00253 | 0.709 | 0.897 | 0.436 |
| F hybrid | 108.8s | 0.305 | 0.336 | 0.00283 | 0.711 | 0.939 | 0.449 |

Strict success = category + culprit file + culprit symbol all correct.
Symbol accuracy (~0.44) is the binding constraint for every arm;
evidence-needed slice strict rates are low for all arms
(C 0.146, D 0.052, F 0.071, means across repeats).

## Primary comparison F vs D

- Strict rate difference: +1.25pp, warp-cluster bootstrap 95% CI
  [-0.10pp, +3.02pp]. Non-inferior within the 5pp tolerance.
- Strict cost/success ratio F/D: 1.12, 95% CI [1.07, 1.17].
  F is about 12% **more expensive** per strict success.
- Makespan: F slower (108.8s vs 102.6s).

Verdict against pre-registered thresholds: **falsification**.
The success bar required F strict cost/success at least 10% below D
(or makespan 15% below); F is worse on both. The hybrid evidence stage
adds a small strict-rate gain (+1.25pp) that does not pay for its
per-lane revise requests at this evidence-need rate and symbol
difficulty. Per the pre-registered rule, this counts as no attributable
cost increment over packed+evidence.

## Secondary F vs C

- Strict rate difference: -2.40pp, 95% CI [-6.15pp, +1.25pp].
- Strict cost/success ratio F/C: 0.64, 95% CI [0.58, 0.72]:
  about 36% cheaper per strict success than the strong baseline.
- Packed classification remains the main cost lever; D vs C is cheaper
  still (ratio about 0.57).

## Slices (strict rate, mean across repeats)

| Slice | C | D | F |
| --- | ---: | ---: | ---: |
| mutation | 0.467 | 0.410 | 0.425 |
| adversarial | 0.245 | 0.047 | 0.063 |
| negative_control | 0.156 | 0.344 | 0.344 |
| evidence_needed | 0.146 | 0.052 | 0.071 |

No unexplained F win on negative control (F = D there). Adversarial
cases hurt packed arms most; per-lane C is far better there, suggesting
packed cross-item contamination or symptom-file anchoring.

## Ablations (160-case subset, 1 repeat)

F on the same subset (from main repeats): strict rate 0.394.

| Ablation | Strict rate | Cost RMB | Strict cost/success | Makespan |
| --- | ---: | ---: | ---: | ---: |
| F_nomask | 0.388 | 0.248 | 0.00400 | 81.7s |
| F_nocoalesce | 0.369 | 0.144 | 0.00244 | 43.7s |

Mask removal raises cost per success (mask is a real cost lever).
Coalescing removal does not hurt cost/success here because tool calls
carry latency but no monetary cost, and uncoalesced calls parallelize;
coalescing's value would need priced or rate-limited tools. Ablation
subset is a single repeat; treat as mechanism signal, not confirmatory.

## Updated claim boundary

Supported: packed classification is the dominant cost lever on
same-schema triage; mask saves revise requests; hybrid beats the strong
per-lane baseline on strict cost/success (-36%).
Not supported: hybrid F beats packed+evidence D on strict
cost/success or latency. The SIMT evidence stage's remaining value is
execution semantics, observability (mask/occupancy/coalescing metrics),
and settings with priced/rate-limited tools or local inference, none of
which this experiment priced.