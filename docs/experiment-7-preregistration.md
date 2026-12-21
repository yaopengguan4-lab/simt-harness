# Experiment 7 preregistration — warp discipline vs free debate

Written before any experiment-7 API data. Design: experiment-7-design.md v2.
User approved 2026-12-21, including endgame clause and landing:
prove SIMT execution discipline itself is the advantage.

## Dataset

Fresh de-leaked semi-synthetic set, 512 cases, new seed, generator
family of experiment 6 with fixes: candidate templates 6-8 files,
misleading symptom-forward history (difficulty toward baseline
0.35-0.45), layers adversarial 176 / mutation 272 / negative_control
64. Negative control excluded from primary判定 (dead-weight fix),
reported separately. Leak audit before API data: candidate-set
mean truths/group >= 2 and mean majority share <= 0.8, else abort.
SHA-256 frozen in results. Cases split into 4 independent
128-case sub-batches; all regrouping only inside a sub-batch.
Round-0 warps: input-feature TF-IDF clustering inside sub-batch,
fixed width 32 (16 warps), stable cluster id for bootstrap.

## Probe (cheap kill, runs first, stage-1 shared with main run)

Stage-1 chunked (8/chunk) predictions once for all 512 cases.
Offline: regroup inside sub-batches by predicted culprit_file using
frozen packing spec; same-truth pair rate vs input clustering 0.175
and oracle 0.268 (experiment 6 anchors). If pair rate <= 0.175:
premise dead, STOP, no full run, report. Regroup key frozen
file-only regardless; file+category reported descriptively.

## Arms (3 rounds total: shared stage-1 + 2 revise rounds, all lanes
revise every round, chunked 8, evidence injected once in round 1
for lanes whose stage-1 requested it)

- W warp discipline: fixed 32 warps; barrier code-reduce anonymized
  digest v2 (category/file/symbol votes with counts, minority
  conclusions preserved, leave-chunk-out, char cap 900); lane
  compaction regroup by predicted file at barrier before round 2
  (frozen packing: keys by size desc, tie key string; chunk keys
  into <=32; remainders <8 packed best-fit into <=32 warps).
- F free debate: groups = all lanes in sub-batch sharing predicted
  file (variable size, no width cap), regrouped each round; peer
  conclusions raw-visible (list of peer category/file/symbol/
  confidence, truncated to same 900-char cap); same rounds/chunks.
- A3 equal-rounds no-talk: revise rounds with own prior guess +
  evidence only, no peer information.
- R random regroup: identical to W except round-2 regroup random
  inside sub-batch (seed frozen). Cut first if budget forces.
- E vote-only: derived free from W final-warp predictions.

Parse validation: missing/invalid prediction carries forward prior
round prediction; counts logged per arm/round.

##判定 (frozen)

Primary population: adversarial + mutation (448 cases).
- Primary: W-F strict gain, stable round-0 warp-cluster bootstrap
  95% CI lower > 0 AND cost ratio W/F <= 1.05 (point; CI reported).
- Secondary: W-A3 >= +10pp product relevance; W-R reported
  (fresh-peer isolation); strict cost/success, makespan reported.
- Mechanism: pair-rate trajectory vs permutation baseline (200
  label shuffles); conditional gain lanes with/without same-truth
  peers; flip matrix + minority survival per round; adversarial
  correct->wrong flip rate W vs F/A3.
- Decision tree:
  - W-F CI>0 and cost ok: discipline superiority supported (scoped).
  - W-F point >0, CI crosses 0: undecided, no top-up, no rerun.
  - W-F point <=0: SEALED per endgame clause; discipline is a
    constraint; hosted-API SIMT superiority proposition sealed;
    only known-related batches remain; no principle lottery.
  - Probe fail: premise dead, same sealing for regrouping route.

## Budget

Conservative peak-price accounting, hard stop RMB 7.5 total
including probe (probe stage-1 reused as shared stage-1).
Pre-flight reservation: refuse a round whose estimated cost
(prompt chars/3.5 at miss price + output allowance) exceeds
remaining budget. Cut order: R first; never W/F/A3.
Balance ~RMB 13.68 before run (unconfirmed top-up).

## Wording cap

Win: "Warp-disciplined execution beat free-form debate at equal
cost in semi-synthetic batch triage." Scoped; not general SIMT
superiority, not real-CI proof. Loss/undecided worded as above.
