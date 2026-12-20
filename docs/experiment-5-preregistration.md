# Experiment 5 preregistration: SIMT superiority on hosted APIs (A+B)

Date: 2026-12-21. Balance verified ¥9.38 actual. User: spend to zero but frugally.
**Total hard stop ¥8.6 conservative peak-price accounting** (A ≤¥3.6, B ≤¥4.2,
reserve ≥¥0.8 unspent buffer vs balance). Model deepseek-flash, temperature 0
except self-consistency control (0.7). Proposition: a SIMT architecture can be
superior under hosted-API mode. Rounds 1-4 falsified naive forms only.

## Dataset (shared A+B)
Fresh 480 holdout, new seed, hard-enriched: adversarial 160, mutation
evidence-needed 160, mutation easy 80, negative_control 80. Warp composition
clustered by truth file (declared workload assumption: shuffle value requires
related lanes in a warp). Hash frozen before any API data. Semi-synthetic,
no real historical failures (disclosed, as before). Strict = category +
culprit file + culprit symbol all correct.

## A. Shuffle/reduce quality (primary endpoint of A)
Architecture S: chunked packed stage-1 (8 lanes/chunk, 4 chunks/warp,
information-isolated between chunks) -> BARRIER -> deterministic code REDUCE
(anonymized digest: category/file vote distributions, high-confidence
file/symbol conclusions, needs-evidence count; no peer case text) ->
SHUFFLE digest into packed stage-2 revise of active (needs_evidence) lanes,
with evidence reads coalesced warp-locally.
Arms: S; S-noshuffle (identical structure/requests, no digest — attribution
core); D anchor (exp4 packed+evidence); SC self-consistency control
(3 packed samples temp 0.7, majority vote, 240-case subset);
placebo shuffle (digest rotated from another warp, 240 subset).
2 repeats S/S-noshuffle/D; conditional 3rd repeat of S/S-noshuffle only if
A spend after 2 repeats + controls ≤ ¥2.7 (prewritten, not outcome-based).
Probe first: S on 5 warps, verify digest/parse; probe data excluded.
**Primary判定**: S vs S-noshuffle strict-rate difference (pooled repeats,
warp-cluster bootstrap). Success: point ≥ +5pp AND 95% CI lower bound > 0
AND cost ratio S/S-noshuffle ≤ 1.05. Weak signal (+2..5pp or CI crosses 0)
= falsified, no sample top-up. Safety gate: adversarial slice S not below
S-noshuffle by >2pp. Attribution: placebo should fall back toward
S-noshuffle; SC reported as copyable-control reference (its cost/case is
higher; S beating SC is supporting, not required). Anti-degeneration:
report digest size, changed-after-shuffle counts (fixed/broken).
Wording cap: success = "structured cross-lane shuffle/reduce raised strict
rate at equal cost on hard-enriched batch triage", not "SIMT superior" in
general. Failure = shuffle quality superiority not established.

## B. Rate-limited warp-scheduling throughput (primary endpoint of B)
Local token-bucket gateway in front of real API: simulated 429s are not
forwarded and cost nothing. Main tier RPM 120 / TPM 60K, burst cap = 1 min
of rate. Anchoring: mainstream entry tiers ~500 RPM/200K TPM scaled down
~4x so a 480-case batch queues within minutes; scaling disclosed, advantage
claims scoped to this tier. Tool latency 0.25s declared scenario.
Arms: C strong per-lane baseline (cache-aware, dedup, naive 429 backoff);
D packed+evidence serial warps (exp4 definition, naive backoff);
S SIMT scheduler (6 resident warps, packed stage-1, mask, cross-warp
compaction of active lanes into 32-lane packed revise, global tool
coalescing, shadow-bucket admission); ablations on 240 subset:
S-nosched (serial warps), S-nocoal (per-lane tool reads), S-nocomp
(per-warp revise); C+ sensitivity (C + shadow admission, 240 subset);
Dpar sensitivity (D with parallel warps, 240 subset) to separate
parallelism from SIMT semantics. D/S 2 repeats, C 1 repeat (wall clock),
ablations/sensitivities 1 repeat subset. Arm order randomized per repeat
block; bucket reset per arm run.
**Primary判定**: strict-success throughput (strict successes / makespan
minute) S vs max(C,D). Success: ratio ≥1.20 AND warp-cluster bootstrap
95% CI lower bound >1.0 (per-case completion times resampled by warp,
approximation disclosed) AND strict rate non-inferior to max(C,D) within
2pp AND p95 per-case latency ≤ best baseline +10%. Ablation drops reported;
each ≥5% expected for full attribution, shortfalls disclosed and wording
capped accordingly. If Dpar matches S, conclusion downgraded to
"parallelism, not SIMT semantics". Failure = rate-limited superiority
not established at this tier.
Wording cap as in A: scoped claim only.

## Budget & cut order
Hard stop ¥8.6 total conservative accounting in code (Budget class).
Cut order if approaching cap: placebo/SC subsets, B ablations/sensitivities,
B second repeat, A conditional third repeat. Main comparisons never cut.
A overspend shrinks B subsets first. Balance rechecked at end.
Losing disposition: both A and B failing narrows the proposition honestly;
no mechanism swap within this experiment.
