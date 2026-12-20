# Real-API experiment v2 results (DeepSeek)

> Historical: v2 claim boundary superseded by experiment 3 (strict success). Hybrid architecture figure shows v2 numbers.


![V2 chart](v2_chart.svg)

![Hybrid architecture](hybrid_architecture.svg)

Date: 2026-12-21 (Asia/Shanghai). Model: `deepseek-flash`.
96 harder CI-failure cases (half with distractor context), 3 repeats,
arm order randomized per repeat, concurrency 16, physical tool latency
0.25s in every arm. Conservative peak-price accounting total: **RMB 1.30**
(pilot + v2 combined: about RMB 1.66 of the RMB 10 cap).
Raw data: [`v2_results.json`](v2_results.json). Runner: [`run_v2.py`](run_v2.py).
Process record: [`JOURNAL.md`](JOURNAL.md).

Arms: C strong baseline (concurrent + cache-aware + tool dedup),
D packed classify + packed evidence, E SIMT-full (primer, mask,
coalescing, lane compaction), F hybrid (packed classify -> mask/coalesce
evidence -> per-lane revise).

Means over 3 repeats:

| Arm | Makespan | Requests | Cost RMB | Cost/success | Category acc | Culprit-file acc |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| C strong baseline | 35.5s | 184 | 0.152 | 0.00159 | 1.000 | 0.740 |
| D packed + evidence | 16.7s | 5 | 0.061 | 0.00071 | 0.906 | 1.000 |
| E SIMT-full | 38.7s | 183 | 0.157 | 0.00164 | 1.000 | 0.764 |
| F hybrid | 22.3s | 29 | 0.061 | 0.00069 | 0.920 | 1.000 |

## Interpretation

- **Pure SIMT (E) does not beat the strong baseline (C)** on hosted API:
  slightly higher cost, slower makespan, same category accuracy, modestly
  better culprit-file accuracy. This confirms the pilot direction with
  repeats and randomized order.
- **Hybrid F is the best cost/quality compromise found so far.** Versus C:
  cost -60%, makespan -37%, culprit-file accuracy +26 points, but category
  accuracy -8 points, which fails the pre-registered 2-point quality gate
  if category is the quality metric.
- **F vs D (the attribution test):** F is marginally cheaper per success
  (0.00069 vs 0.00071) and slightly better on category accuracy
  (0.920 vs 0.906), with equal culprit-file accuracy, but slower
  (22.3s vs 16.7s). The SIMT evidence stage adds a small quality/cost
  increment over packed alone, not a decisive one.
- Quality metrics disagree: per-lane arms win category, packed/hybrid win
  culprit file. A strict success definition (category AND file correct)
  would favor D/F in this dataset. The next run must pre-register one
  strict success definition before collecting data.

## What improved, what did not

Improved versus pilot: harder cases, evidence stage for packed,
randomized arm order, 3 repeats, fair tool-latency scenario, hybrid arm.
Not yet confirmatory: template-derived cases, no confidence intervals,
single tool-latency scenario, category-only success definition.

## Current claim boundary

Supported: on short same-schema triage items, packed classification is
structurally cheaper; adding a masked/coalesced per-lane evidence stage
(hybrid) recovers some quality at similar cost. Not supported: pure
per-lane SIMT execution beats a strong concurrent baseline on hosted APIs.