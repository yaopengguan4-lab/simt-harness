# Real-API pilot results (DeepSeek)

> Historical figure note: pilot-era charts; D here is packed without evidence stage. Current conclusions are in v3_results.md.


![Pilot chart](pilot_chart.svg)

![Design flow](design_flow.svg)

Date: 2026-12-21 (Asia/Shanghai, off-peak). Model: `deepseek-flash`.
64 templated CI-failure cases (2 warps of 32), one repeat, concurrency 16.
Budget cap RMB 10; conservative peak-price accounting total: **RMB 0.36**.
Raw traces: `pilot_results.json`. Runner: `run_pilot.py` (mock mode = Tier 0).

| Arm | Makespan | Requests | Input tok | Cache-hit tok | Output tok | Cost RMB | Cost/success | Category acc | File acc |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B concurrent independent | 83.4s | 127 | 48,214 | 13,696 | 6,540 | 0.122 | 0.00190 | 1.000 | 0.813 |
| C strong baseline (cache-aware + tool dedup) | 22.7s | 121 | 45,730 | 22,784 | 6,756 | 0.101 | 0.00165 | 0.953 | 0.859 |
| D packed batching | 13.9s | 2 | 5,186 | 128 | 3,127 | 0.035 | 0.00055 | 1.000 | 1.000 |
| E SIMT-full (mask + coalescing + barrier) | 18.8s | 120 | 45,388 | 22,528 | 6,694 | 0.100 | 0.00157 | 1.000 | 0.953 |

SIMT mechanics observed: 56 logical tool calls coalesced to 15 physical
(73% reduction); 8 of 64 lanes masked out of the evidence branch.

## Interpretation

- **E vs C (primary comparison):** cost essentially tied (-0.7%),
  cost per success -4.8%, makespan -17%, quality higher in this single run.
  This does **not** meet the pre-registered success bar (cost -15% or
  p95 latency -20% with quality non-inferiority across slices).
- **D packed batching dominates** on this workload: about one third of the
  cost and the fastest makespan, with no quality loss. On easy, short,
  same-schema items, packing is very hard to beat.
- B's poor makespan is partly an order/cache-warmup artifact (it ran first);
  do not cite B vs others as a mechanism effect.

## Limitations (why this is a pilot, not a conclusion)

- Cases are templated from 8 root-cause patterns; category accuracy is
  saturated (0.95–1.00), so quality differences are mostly noise.
- One repeat; no confidence intervals; arm order not randomized.
- Tool execution is local and near-free, so coalescing saves little money
  here; it would matter more with expensive/rate-limited tools.
- Packed arm had no evidence stage; harder cases may need tool rounds that
  packing handles poorly (cross-item contamination, truncation).

## Next step

Confirmatory run needs harder, non-templated cases (real repository
failures, adversarial similar-symptom/different-cause slices), randomized
arm order, at least 3 repeats, and a packed-with-evidence arm. Estimated
cost at pilot rates: 512 cases x 4 arms x 3 repeats is roughly RMB 9 at
peak accounting, within a RMB 10 cap only if output length stays similar;
re-estimate after dataset freeze.