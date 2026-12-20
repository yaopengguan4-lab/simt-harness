# Experiment 5 design: prove a SIMT architecture can be superior on hosted APIs

Date: 2026-12-21. Balance verified ¥9.38 (actual), spend-to-zero authorized by user.
Proposition (user-corrected): there exists a SIMT architecture superior under hosted-API mode.
Rounds 1-4 falsified naive forms only (pure per-lane, hybrid per-lane revise);
packed + selective escalation wins cost but is copyable and not attributable to SIMT.

## Two untested battlefields

### A. Shuffle/reduce quality (primary candidate)
- Stage-1 must be information-isolated or shuffle is fake (packed lanes already see each other).
  Design: chunked packed stage-1 (8 lanes/chunk, 4 chunks/warp) -> BARRIER ->
  deterministic code REDUCE digest (vote distributions, high-confidence conclusions, anonymized) ->
  SHUFFLE digest into packed stage-2 revise.
- Arms: S (shuffle), S-noshuffle (identical structure, no digest; attribution core),
  D anchor (exp4 packed+evidence), naive ensemble / self-consistency equal-budget control,
  placebo shuffle ablation subset.
- Primary: strict-rate difference at equal cost. Success >= +5pp, CI lower bound > 0,
  cost ratio <= 1.05. Adversarial slice safety gate. Weak signal = falsified, no sample top-up.
- Fresh 480 holdout, hard slices enriched ~50%, 2-3 repeats. Est. ¥3.3-4.8.

### B. Rate-limited warp scheduling throughput (secondary candidate)
- S = resident warps (W=6) + cross-warp compaction + global coalescing + token-bucket-aware admission.
- Must beat max(C strong baseline, D packed), ablations remove sched/coal/comp each >=5% drop.
- Real-tier anchored RPM/TPM, dual tiers monotonicity, loose tier no-worse check.
- Success: throughput >=1.20x, CI lower >1.0, quality non-inferior -2pp, p95 gate.
- Est. ¥4.6 minimal; wall clock 1.5-2.5h due to queueing.

## Red-team constraints (binding)
- Single primary endpoint; no either/or between quality and throughput.
- Equal-cost/equal-token comparisons; strict cost/success ledger continues.
- Beat copyable controls (naive ensemble; strong baseline + queue), not just C/D.
- Ablation must remove the gain; negative control must not anomalously win.
- Fresh holdout; anti-degeneration gates (shuffle trigger/change rates).
- Wording cap preregistered; losing disposition prewritten, no mechanism swap.
- Budget hard stop within ¥9.38 balance.

## Recommendation
Run A first (shuffle quality, ~¥3.5, faster wall clock). If A wins with attribution,
B becomes confirmatory second battlefield with remaining ~¥5. If A loses,
B is last battlefield; losing both narrows proposition honestly.
