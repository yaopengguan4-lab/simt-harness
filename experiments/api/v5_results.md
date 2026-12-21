# Experiment 5 results: shuffle quality (A) + rate-limited scheduling (B)


![Experiment 5: shuffle strict 0.628 vs no-shuffle 0.274 scoped success; rate-limit ratio 1.186 below gate.](v5_chart.svg)
Preregistration: `docs/experiment-5-preregistration.md`. Fresh 480-case
hard-enriched holdout (adversarial 160 / mutation 240 / negative control 80,
evidence-needed 75%), SHA-256
`8e3d5a61db37b7edc3d548fab08d4fb6d9b5401e250db314aa79671782166e80`.
Warp composition clustered by truth file (mean warp truth-file purity 0.348),
declared workload assumption. DeepSeek deepseek-flash.

## A. Shuffle/reduce quality — preregistered SUCCESS (scoped)

Chunked stage-1 (8/chunk) -> barrier -> code-reduce anonymized digest ->
shuffle into packed stage-2. 2 repeats, pooled:

| Arm | Strict rate | Cost/repeat RMB |
| --- | ---: | ---: |
| S shuffle | 0.628 | 0.520 |
| S-noshuffle (identical, no digest) | 0.274 | 0.519 |
| D packed+evidence anchor | 0.210 | 0.501 |
| Placebo shuffle (240 subset) | 0.321 | 0.216 |
| Self-consistency x3 (240 subset) | 0.179 | 0.335 |

Primary: S - S-noshuffle = **+35.4pp, warp-cluster bootstrap 95% CI
[+25.1, +45.3]pp**, cost ratio 1.003. Gates (≥+5pp, CI lower >0, cost
≤1.05) all pass. Adversarial slice 0.666 vs 0.159 (safety gate pass);
mutation 0.677 vs 0.325; negative control 0.406 vs 0.350. Placebo digest
falls back near no-shuffle (0.321 on subset), SC copyable control far
below. S changed 656 lane answers across repeats, fixing 427, breaking 0.

**Caveat that caps the claim**: warps are clustered by truth file, so peer
conclusions in the digest frequently name the correct file/symbol for
related lanes. This is the declared workload (related failures arriving
in one batch), but effect size will shrink as warp relatedness drops —
negative-control gain is only +5.6pp. Wording cap: structured cross-lane
shuffle/reduce raised strict rate at equal cost on hard-enriched,
related-lane batch triage. Not a general SIMT-superiority proof.

## B. Rate-limited warp scheduling — preregistered FAILURE

Local token-bucket gateway RPM 120 / TPM 60K (simulated 429s not forwarded).
D/S 2 repeats, C 1 repeat.

| Arm | Strict | Makespan s | Strict/min | Requests | 429s |
| --- | ---: | ---: | ---: | ---: | ---: |
| S scheduler | 0.223 | 105.0 | 61.1 | 27 | 0 |
| D packed serial | 0.221 | 123.4 | 51.5 | 29 | 0 |
| C per-lane strong | 0.310 | 683.2 | 13.1 | 863 | 11002 |

Throughput ratio S/D = **1.186 (approx. CI [1.00, 1.47])**, below the 1.20
gate; quality gate also fails vs max(C,D) (S strict 0.223 vs C 0.310,
-8.7pp > 2pp tolerance). p95 completion S 100s vs D 119s passes.
Ablations (240 subset): S-nosched makespan 71.7s, S-nocomp 31.9s —
subset makespans not comparable to full runs; Dpar/S-nocoal/C+ cut by
budget. Note D/S never hit 429 at this tier (TPM queueing only), so the
tier mainly punished per-lane C. Verdict: rate-limited scheduling
superiority **not established** at this tier.

## Cost & incidents

Conservative peak-price accounting ≈ **RMB 8.31-8.55 / 8.6 hard stop**
(includes crashed/partial reruns; A section RMB 3.32). Actual balance
¥9.38 -> **¥5.32** (actual spend ¥4.06, off-peak pricing). Incidents:
run 1 crashed in B (IncompleteRead) after A checkpoint; resume 1 lost to
runtime restart before checkpoint (controls rerun, placebo/SC consistent
across runs); retry added. Controls ran in resume within total cap after
first-run cut gate proved miscalibrated — disclosed deviation, arms and
subset were preregistered.
