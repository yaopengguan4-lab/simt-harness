# Experiment 4 results: selective escalation gate degenerates to no-revise

Preregistration: [`../../docs/experiment-4-preregistration.md`](../../docs/experiment-4-preregistration.md)
(frozen before probe data). Runner `run_v4.py`; probe raw data
`v4_probe.json`; main raw traces `v4_results.json`; holdout dataset
`v4_dataset.json` SHA-256
`ca1a06969c3835df0e7e60ea387c49c8be3c9e0837dd2f99a48ae0422c6b5e3f`.
Model DeepSeek `deepseek-flash`, temperature 0, concurrency 16,
tool latency 0.25s/physical call, conservative peak-price accounting.
Total experiment-4 cost **RMB 2.4334** of the RMB 4.2 hard cap
(probe 0.2707 + main/ablations 2.1627); project total about RMB 7.89
of RMB 10. This was the last hosted-API round per preregistration;
the hosted-API line is now sealed regardless of outcome.

## Probe gate: passed literally, degenerate in substance

Stage-1-only probe on the frozen experiment-3 320 cases, 2 repeats,
cost RMB 0.2707. Active lanes (needs_evidence with tool_path):
386/640. AUC of confidence vs stage-1 strict correctness on active
lanes = **1.0**, but active stage-1 strict rate was only **0.0052**
(2 positives, both at confidence 0.75), so the AUC is near-meaningless.
Active confidence distribution was concentrated at 0.45-0.60.
The pre-registered tau-selection rule (maximize skipped fraction
subject to skipped strict rate >= active overall) selected
**tau = 0.45, skipping 100% of active lanes**. The gate passed by its
literal criteria, and rules were not changed post hoc; but the
resulting G arm is effectively **never revise**, not a discriminating
confidence gate. All conclusions below must be read with that
degeneracy in front.

## Main experiment (480 fresh holdout cases, 3 repeats, paired)

Holdout: same executable-mutation generator, new seed; layers
288 mutation / 96 adversarial / 96 negative control (60/20/20);
evidence-needed share 40% (within the 25-50% design band). D and G
share one parameterized `arm_packed`; warp-local tool cache; unified
gather tool reads; full-field traces persisted.

| Arm | Makespan | Cost RMB | Strict rate | Strict cost/success | Logical | Physical (warp-local) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| D packed+evidence | 119.0s | 0.323 | 0.449 | 0.00150 | 183 | 112 |
| G gated (tau=0.45) | 73.4s | 0.240 | 0.439 | 0.00114 | 0 | 0 |

Primary判定 (sole): G/D strict cost/success ratio **0.760**,
warp-cluster bootstrap 95% CI **[0.750, 0.769]**; point estimate
<= 0.90 and CI upper bound < 1.0 both hold. Strict-rate difference
-0.97pp, CI [-1.60, -0.49]pp; quality guard passes. By the
pre-registered rule this is a **success**, with the wording cap:
confidence-gated selective escalation reduced strict cost/success in
this batch-triage setting. It is **not** evidence for SIMT semantics,
and given tau degeneracy the honest mechanism statement is stronger
and narrower: **in this workload, the packed evidence/revise stage
costs about 26% more per strict success than it returns** — skipping
it entirely loses under 1pp strict rate. Evidence-needed slice
strict rates remain near zero for both arms (D about 0.03, G about
0.01); adversarial slice likewise (D about 0.02, G about 0.00).
Symbol accuracy remains a bottleneck (D 0.612, G 0.602); note G file
accuracy (0.610) is far below D (0.938) yet strict rate barely moves,
because symbol/category errors dominate strict failures.

## Ablations (paired 240-case subset, 1 repeat, exploratory)

| Arm | Strict rate | Cost RMB | Strict cost/success |
| --- | ---: | ---: | ---: |
| G no-mask (revise all) | 0.554 | 0.369 | 0.00277 |
| G no-coalesce | 0.421 | 0.107 | 0.00106 |

Revising every lane raises strict rate substantially on this subset
but at much higher cost per success. No-coalesce is not comparable as
a coalescing test here because G's gate left almost no active lanes
(logical 6 on the re-warped subset); coalescing value remains an
offline break-even question only.

## Appendix: coalescing break-even (offline, no gate)

From experiment-3 D counts (logical 192, physical about 62, delta 130
saved calls/repeat, LLM cost RMB 0.262/repeat): relative strict
cost/success improvement = 130p / (0.262 + 192p) for tool unit price p.
Break-even prices: 5% improvement at p = RMB 0.000109/call, 10% at
p = RMB 0.000236/call. Anchors: local read_file and GitHub API are
RMB 0 (rate-limited), web search approx RMB 0.035/call (different
workload). Curve points are in `v4_results.json` under `breakeven`.
This is arithmetic, not a measured success.

## Sealing statement

Per preregistration, the hosted-API line is sealed after this round.
Surviving claims: packed classification is the dominant cost lever on
short same-schema batch triage; the evidence/revise stage as
implemented does not pay for itself on strict cost/success; mask/
selective-escalation value is workload- and signal-dependent and was
not cleanly isolated here due to probe degeneracy. Pure per-lane SIMT
and hybrid per-lane revise cost claims remain falsified. Next step, if
any, is local-inference physical batching — not experiment 5.
