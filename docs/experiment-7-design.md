# Experiment 7 design v2 — warp discipline vs free debate

Status: approved by user 2026-12-21. Landing accepted: prove SIMT
execution discipline itself is the advantage, not generic talking.
Supersedes v1 (iterative regrouping as EM/debate), which user rejected.

## Plain-language logic

Experiment 5: talking helps when group members truly share answers.
Experiment 6: grouping by surface appearance fails; undisciplined
talking is useless. Hypothesis: SIMT's advantage is discipline —
fixed warp width 32, one shared instruction stream, barrier
synchronization, shuffle only inside the warp, lane compaction
(regroup by divergence path / intermediate conclusion) at barriers.
Free-form multi-agent debate has none of this discipline.

Analogy: reading club (free discussion) vs drill formation (same
people, same budget, strict step discipline).

## Claim under test

At equal cost, warp-disciplined execution (fixed width, shared step,
barrier shuffle, lane compaction) beats free-form debate (variable
group size, free peer visibility, same rounds/token budget) on strict
success in batch triage. Win = SIMT architecture superiority evidence
(scoped, semi-synthetic). Loss = discipline is a constraint; hosted-API
SIMT superiority proposition sealed, only known-related batches remain.

Endgame clause: experiment 7 seals -> regrouping/discipline routes
close, no principle lottery afterwards.

## Probe first (cheap kill, ~RMB 0.4-0.9 conservative)

Stage-1 predictions once on fresh de-leaked dataset; offline simulate
prediction-regrouping same-truth pair rate vs input clustering 0.175
and oracle 0.268. If <= 0.175, premise dead: stop, report, do not run
full experiment. Probe freezes regroup key (file-only preferred).

## Arms (fresh de-leaked dataset, generator fixes: negative-control
dead weight repaired or excluded from primary; difficulty toward
baseline 0.35-0.45; strata by truth-group size; leak audit first;
hash frozen; independent sub-batches for regrouping; two independent
case batches instead of same-case repeats where feasible)

- W (main): warp discipline. Fixed 32-lane warps, chunked stage-1
  isolation (8/chunk), barrier, code-reduce anonymized digest v2
  (symbol votes, minority conclusions, leave-chunk-out), lane
  compaction regroup by predicted file at barrier, 3 rounds total,
  chunked revise, mask: confident/stable lanes may exit early only
  if preregistered identically in F.
- F (free debate control): same stage-1 predictions shared, groups =
  all lanes sharing predicted file (variable size, no width cap),
  peer conclusions fully visible (not anonymized digest), same number
  of rounds, token budget capped equal to W per round.
- A3 (equal-rounds no-talk control): same rounds revise without any
  peer information. Primary equal-cost anchor.
- R (random regroup): warp discipline but regroup randomly each round.
  Isolates fresh-peer effect. Cut only if budget forces, disclosed.
- E vote-only: derived free from W traces, no API cost.

Shared stage-1 across arms. Evidence injected once. Deterministic
regroup packing spec frozen; single-key lane fraction reported.

## Preregistered判定

- Primary: W - F strict gain > 0, CI lower > 0 (stable round-0
  cluster bootstrap), cost ratio W/F <= 1.05 (CI upper).
- Secondary: W - A3 >= +10pp for product relevance; strict
  cost/success and makespan reported with gates.
- Mechanism: pair-rate rise exceeds permutation baseline by frozen
  margin; conditional gain for lanes with same-truth peers; flip
  matrix + minority survival per round; adversarial safety by flip
  rates.
- Decision tree for combinations preregistered; CI crossing 0 on
  W-F = undecided, not "discipline useless", but no top-up.
- W <= F point estimate = sealed per endgame clause.

## Budget

Balance ~RMB 13.68 (unconfirmed top-up). Conservative hard stop
RMB 7.5 including probe; pre-flight budget reservation; cut order
R first, never W/F/A3 repeats. Mock + unit tests before API spend.
Per-round checkpoint/trace; parse validation with carry-forward.

## Wording cap if it passes

"Warp-disciplined execution beat free-form debate at equal cost in
semi-synthetic batch triage." Scoped; real-queue relatedness next.
