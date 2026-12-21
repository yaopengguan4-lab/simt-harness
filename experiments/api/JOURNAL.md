# Real-API experiment journal

This file records the whole process, including negative results and design
changes, so the repository shows how conclusions were reached rather than
only the final numbers.

## 2026-12-20 — simulator experiments judged insufficient

Four deterministic simulator experiments (divergence, coalescing,
shared-prefix accounting, warp scheduling) were added first. Review verdict:
the data prove the cost model is self-consistent and identify benefit
ranges, but they do not prove real-model speed, cost, or quality effects.
Shared-prefix savings are assumption-sensitive and largely captured by
ordinary prompt caching; coalescing depends on unknown real duplication
rates; scheduling gains are also available to ordinary concurrency.

Decision: run a real-API experiment, but write the full plan first and
review it from four angles (experiment design/statistics, API systems,
workload design, red team). The plan is in
[`docs/api-experiment-plan.md`](../../docs/api-experiment-plan.md).

Key plan commitments:

- Primary comparison is SIMT-full vs a strong baseline (concurrent +
  prompt-cache-aware + tool dedup), never vs serial agents.
- Packed batching is a separate arm; its gains are not SIMT gains.
- Success bar fixed in advance: quality drop at most 2 percentage points,
  and cost per success down at least 15% or p95 latency down at least 20%.
- Falsification conditions fixed in advance, including "benefit only from
  packed batching" and "ablation does not remove the gain".
- Tier 0 mock before any paid call; hard budget cap in code.

## 2026-12-21 — DeepSeek pilot

Provider: DeepSeek `deepseek-flash`, budget cap RMB 10, conservative
peak-price accounting, concurrency 16. 64 templated CI-failure cases,
arms B/C/D/E, one repeat. Total accounted cost RMB 0.36.
Full table and traces: [`pilot_results.md`](pilot_results.md),
[`pilot_results.json`](pilot_results.json), runner
[`run_pilot.py`](run_pilot.py).

Findings:

- SIMT-full vs strong baseline: cost tied (-0.7%), cost/success -4.8%,
  makespan -17%, quality higher in this single run. Below the success bar.
- Packed batching dominated: roughly one third of the cost, fastest,
  no quality loss. It also skipped the evidence stage.
- SIMT mechanics triggered: 56 logical tool calls coalesced to 15
  physical; 8/64 lanes masked. Local tools are near-free, so coalescing
  saved little money.
- Pilot flaws: templated easy cases (accuracy saturated), one repeat,
  arm order not randomized (first arm ate cold-cache effects).

## 2026-12-21 — v2 improvements

Red-team review of the pilot produced these changes, implemented in
[`run_v2.py`](run_v2.py):

1. Harder cases: half include distractor log context and longer histories.
2. Physical tool calls carry a fixed 0.25s latency in every arm, so
   dedup/coalescing has a fair makespan effect instead of being free.
   This is a declared scenario parameter, not a claim about all tools.
3. Arm order randomized per repeat; 3 repeats; aggregate means reported.
4. Packed arm D now gets a packed evidence stage (D+evidence), so it no
   longer wins by skipping evidence.
5. New hybrid arm F: packed classify -> mask/coalesce evidence ->
   per-lane revise. Hypothesis: packed eats uniform-prefix cost, SIMT
   semantics handle divergence and duplicate evidence requests.
   Attribution rule: F must beat max(C, D+evidence), not only C.
6. SIMT arm E adds a cache primer and stage-2 lane compaction grouped
   by tool path.

Remaining known limitations for a confirmatory run: cases are still
template-derived rather than real repository failures; success is still
category-only; no confidence intervals yet; tool latency is a single
declared scenario. These are recorded here instead of being hidden.

## 2026-12-21 — v2 results

96 harder cases, 3 repeats, randomized arm order, total accounted cost
RMB 1.30. Pure SIMT (E) still did not beat the strong baseline (C):
cost RMB 0.157 vs 0.152, makespan 38.7s vs 35.5s, category accuracy
1.000 both, culprit-file accuracy 0.764 vs 0.740.

Hybrid F (packed classify -> SIMT evidence -> per-lane revise) was the
best compromise: cost RMB 0.061 (-60% vs C), makespan 22.3s (-37%),
culprit-file accuracy 1.000, category accuracy 0.920 (-8 points vs C,
fails the 2-point quality gate on that metric). Against packed+evidence
D, F was marginally cheaper per success and slightly better on category
accuracy, but slower. Full table: [`v2_results.md`](v2_results.md).

Updated claim boundary: packed classification plus a masked/coalesced
evidence stage is supported on this workload shape; pure per-lane SIMT
cost/latency superiority on hosted APIs is not.

## 2026-12-21 — experiment 3 (confirmatory-lite)

Pre-registered in `docs/experiment-3-preregistration.md` before data
collection; dataset `v3_dataset.json` SHA-256
`5a105adc2e9d0ee381bc7ece2a1e05ac2ac7b9cd2b561b806ad23a4e263e2021`.
Disclosed deviation: no real historical-failure layer; actual data is
192 executable code-mutation scenarios + 64 adversarial + 64 negative
control, evidence-needed share 60%.

320 cases, C/D/F, 3 repeats, randomized order, strict success
(category+file+symbol). Main cost RMB 3.62, wall 1050s; dev RMB 0.18.

Result: F strict rate 0.336 vs D 0.324 (+1.25pp, CI [-0.10,+3.02]pp)
but strict cost/success ratio F/D 1.12 (CI [1.07,1.17]) and F slower.
Pre-registered verdict: falsification of the hybrid cost increment over
packed+evidence. F vs C strict cost/success ratio 0.64 (CI [0.58,0.72]).
Mask ablation confirms mask saves cost; coalescing shows no monetary
value with unpriced tools. Full report: `v3_results.md`.

## 2026-12-21 — experiment 4 (last hosted-API round)

Pre-registered in `docs/experiment-4-preregistration.md` before probe
data, including last-round commitment and conclusion wording cap
(selective escalation, no SIMT attribution). Multi-agent review had
found the original G arm equal to D and priced-tool Q1 arithmetic;
revised scheme: offline coalescing break-even (5% at RMB 0.000109/call,
10% at RMB 0.000236/call; appendix only) plus confidence-gated G.

Probe (stage-1 only, old 320 cases, 2 repeats, RMB 0.2707) passed the
literal dual gate (AUC 1.0, tau=0.45) but degenerately: active
stage-1 strict rate was 0.0052 (2 positives) and tau skipped 100% of
active lanes, so G effectively never revises. Rules were not changed
post hoc; degeneracy disclosed in `v4_results.md`.

Main: fresh 480-case holdout (60/20/20, evidence-needed 40%, SHA-256
`ca1a06969c3835df0e7e60ea387c49c8be3c9e0837dd2f99a48ae0422c6b5e3f`),
D vs G, 3 repeats. G/D strict cost/success ratio 0.760
(CI [0.750,0.769]), strict-rate diff -0.97pp; pre-registered success
under the wording cap, mechanism honestly stated as: the packed
evidence/revise stage costs more per strict success than it returns
in this workload. Total experiment-4 cost RMB 2.4334 of RMB 4.2 cap.
Hosted-API line sealed; next step if any is local inference.

## Experiment 5 (A+B): shuffle quality wins scoped, scheduling fails

Proposition corrected by user: prove a SIMT architecture can be superior
under hosted APIs; rounds 1-4 falsified naive forms only. A: chunked
stage-1 -> barrier -> code-reduce digest -> shuffle into stage-2.
S strict 0.628 vs S-noshuffle 0.274 (+35.4pp, CI [+25.1,+45.3]pp, cost
ratio 1.003), placebo 0.321, self-consistency 0.179. Preregistered
success, scoped: warps clustered by truth file (purity 0.348), negative
control gain only +5.6pp; effect depends on lane relatedness.
B: RPM120/TPM60K gateway, S throughput 61.1/min vs D 51.5 (ratio 1.186
< 1.20 gate) and quality gate vs C (0.310) failed; scheduling superiority
not established. Conservative spend ~RMB 8.3-8.6 cap; actual balance
9.38 -> 5.32. Details v5_results.md.

## Experiment 6: de-oracle shuffle sealed
Input-feature TF-IDF clustering reached purity 0.315 (pair rate 0.175,
near oracle 0.352/0.268) on a new anti-leak 480 holdout (audit passed
after one generator fix), yet S-in vs NS-in delta was -0.52pp
(CI [-3.33,+2.08]pp, cost ratio 1.15). Preregistered verdict: SEALED.
Purity from shared candidate templates is not root-cause relatedness;
shuffle gain depends on oracle-grade relatedness. Conservative spend
RMB 3.673/4.2. Details v6_results.md.

## Experiment 7: warp discipline vs free debate — probe fail, sealed
Design v2 (user-approved landing: SIMT discipline itself as advantage;
endgame clause accepted). Cheap-kill probe on fresh de-leaked 512-case
set (audit passed, hash f1c9731b...): prediction-regroup same-truth
pair rate 0.1099, below frozen gate >0.175 (input-clustering anchor;
oracle 0.268; permutation baseline 0.0213). Stage-1 strict 0.0176.
Per preregistration the full W/F/A3/R run was not executed.
Conservative spend RMB 0.4249/7.5; balance 13.23 before/after.
Verdict: premise dead, sealed; only known-related batches remain.
Details v7_results.md.

## Experiment 8 probe + Experiment 9 kernel compilation (WEAK)
Exp8 probe: packed32 vs chunked8 strict both 0.8047, gap 0.0pp,
missing/crosstalk 0; no packed quality collapse, chunked isolation
dead on uniform-heavy citation. Exp9: kernel compilation (model
writes judge() from doc+64 labeled dev, <=3 debug rounds, sandbox
exec, None->packed fallback) vs packed32 on test960. K strict 0.8375
vs D 0.8438 (quality gate pass), fallback 3.2%, compile RMB0.0721.
Cost/success ratio K/D: N=64 7.95, 256 1.89, 512 0.97, 960 0.54;
crossover N~491. Ratio@512 in 0.5-1.0 => preregistered WEAK, not
success. Amortization curve real (flat vs linear) but compile cost
(4 rounds, dev strict stuck ~0.80-0.83, monthly-cap pattern not
fully learned) pushes crossover to ~500 items. First attempt lost
to sandbox __import__ bug, disclosed in v9_results.md. Cumulative
conservative spend under RMB2.0 hard stop. Details v9_results.md.
