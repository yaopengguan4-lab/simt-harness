# Experiment 7: warp discipline vs free debate — PROBE FAIL, sealed


![Experiment 7 probe: prediction-regroup pair rate 0.1099 below 0.175 gate, sealed.](v7_chart.svg)
Preregistration: `docs/experiment-7-preregistration.md` (written before
any experiment-7 API data). Design v2 approved by user, endgame clause
accepted: if sealed, regrouping/discipline routes close, no principle
lottery; only known-related batches remain.

## Headline

The cheap-kill probe failed its frozen gate, so the full W/F/A3/R run
was **not executed**, per preregistration.

| Probe measure | Value |
| --- | ---: |
| Prediction-regroup same-truth pair rate | **0.1099** |
| Gate (must exceed input-clustering anchor) | > 0.175 |
| Oracle anchor (experiment 6) | 0.268 |
| Permutation baseline (200 label shuffles) | 0.0213 |
| Stage-1 strict (all / primary excl. negative) | 0.0176 / 0.0201 |
| Conservative spend (probe = shared stage-1) | RMB 0.4249 / 7.5 hard stop |
| Balance before / after | RMB 13.23 / 13.23 (actual charge not yet reflected) |

Dataset: fresh de-leaked 512 cases (adversarial 176, mutation 272,
negative control 64 excluded from primary), SHA-256
`f1c9731ba9dfa989b3934b4651703b2b69e131db468a2c5ddaacd17e0b359d02`.
Leak audit passed: candidate sets 17 groups, mean 4.06 truths/group,
mean majority share 0.476; error templates 70 groups, majority 0.380.
Mock run + unit tests (regroup packing, digest v2, carry-forward
validation) passed before API spend.

## Interpretation, honestly

Prediction regrouping carries real signal (0.1099 vs permutation
0.0213, ~5x), but it does not reach even the input-clustering level
(0.175) that experiment 6 already showed delivers zero shuffle gain.
Stage-1 strict is very low (0.02) because symbol identification
pre-evidence is near-guessing in this generator family, consistent
with experiment 4's active stage-1 strict ~0.005; the probe gate was
on pair rate, not stage-1 strict, and it failed on its own terms.

Per the frozen decision tree: **premise dead — sealed.** Warp
discipline vs free debate was not tested head-to-head because its
precondition (intermediate conclusions reveal relatedness at least as
well as surface features) did not hold. No top-up, no regroup-key
shopping, no rerun. Remaining route per endgame clause:
known-related batches only (experiment 5 scoped success).

## Files

`run_v7.py` (arms W/F/A3/R implemented, mock-verified, not run),
`v7_dataset.json`, `v7_results.json` (probe + traces), `v7_run.log`.
No GitHub upload (parent agent handles).
