# Experiment 3 design: does the hybrid evidence stage add value?

Status: design for review. No experiment-3 data has been collected.
Budget context: RMB 10 total cap, about RMB 1.66 spent on pilot + v2,
about RMB 8.34 remaining. Provider: DeepSeek `deepseek-flash`.

## Why this experiment

Pilot and v2 already answered two questions:

1. Pure per-lane SIMT does not beat a strong concurrent baseline on
   hosted APIs (twice, consistent).
2. Packed classification is structurally cheaper; hybrid F (packed
   classify -> masked/coalesced evidence -> per-lane revise) is the best
   cost/quality compromise so far, but its increment over packed+evidence
   D is small, and quality metrics disagreed in v2.

Experiment 3 therefore does **not** re-test pure SIMT vs baseline. It
answers the one remaining question:

> On non-templated, harder cases, with a strict success definition, does
> hybrid F add attributable value over max(C, D+evidence)?

Either outcome is publishable: F wins and the concept narrows to
"divergence-scheduling semantics above batching" with data; F loses and
the concept narrows further to execution semantics and observability,
with no cost claim.

## Hypotheses (pre-registered)

- Primary comparison (only one): **F vs D+evidence**.
- Secondary: F vs C, D vs C.
- H1: F strict cost/success below D, strict success rate non-inferior.
- H2: F strict cost/success at least 30% below C.
- H3 mechanism: F advantage grows with evidence-need rate and tool
  duplication; disabling mask or coalescing removes over half of it.
- H0: F vs D difference under 5% with CI including zero, or F success
  rate below D beyond tolerance.

Pure SIMT arm E is demoted to an optional 1-repeat subset reference.

## Strict success definition

```text
strict_success = schema valid
             AND category correct
             AND culprit_file correct (normalized exact path)
             AND culprit_symbol correct (frozen equivalence whitelist)
```

Primary metric: strict cost/success including retries, repairs, tool
cost, and failed requests. The success rate itself is the quality gate,
which removes the v2 category-vs-file dispute. Secondary metrics:
per-field accuracy, warp makespan p50/p95, logical vs physical tool
calls, occupancy, masked ratio, schema failure rate, packed array
missing/cross-item contamination rate, confidence calibration.

## Dataset: leaving templates behind

| Layer | Source | Share | Purpose |
| --- | --- | ---: | --- |
| Real historical failures | 3-4 permissively licensed Python repos, fix commit + pre-fix failing output | ~40% | external validity |
| Controlled mutation | single-point mutations in real code, real test suite failures | ~40% | exact ground truth, controlled difficulty |
| Adversarial slice | similar symptoms, different causes; trace points at symptom file, root cause elsewhere | ~20% | wrong-coalescing and evidence value |

Requirements:

- At least 30% of cases must require evidence to answer correctly
  (verified by ablation on the dev set).
- Warps formed by CI run / time window so tool duplication is natural;
  controlled duplication slices (0/25/50%) reported separately.
- Negative-control slice: unique tool arguments, long branch tails,
  short shared context. A large F win there indicates a fairness bug.
- One holdout repository never used for prompt/kernel tuning.
- Dataset, snapshots, and ground truth frozen with SHA-256 hash;
  annotators do not see model outputs; tuning only on a 48-case dev set.
- Prefer recent commits and mutations to reduce training contamination.

Dev-set calibration targets: strict success rate 0.4-0.7, evidence-need
rate 25-50%, natural duplication distributed (not all zero or all high).

## Arms and ablations

| Arm | Definition | Role |
| --- | --- | --- |
| C | Strong baseline: concurrent + cache-aware prefix/primer + tool dedup | total-value control |
| D | Packed classify + packed evidence | attribution control (primary opponent) |
| F | Packed classify -> mask/coalesce evidence -> per-lane revise | treatment |
| E (optional) | Pure SIMT, 1 repeat subset | confirmation reference |

Ablations on a 50% subset, 1 repeat: F minus coalescing, F minus mask,
F minus per-lane revise.

Fairness: same model snapshot, temperature 0, max tokens, concurrency
16, retry policy, tool budget. Tool scenarios pre-declared in three
tiers (free / 0.25s latency / 1s latency + shared token-bucket rate
limit); primary conclusion uses the 0.25s tier, others are sensitivity
analyses. Arm order Latin-square per repeat; cache-prefix nonce
isolation; failures, timeouts, 429s, schema errors, and repairs all
charged.

## Sample size and power (honest version)

- Main set: 320 cases (10 warps x 32), arms C/D/F, 3 repeats, paired.
- Ablations: 160-case subset x 3 ablations x 1 repeat.
- Optional E reference: 160 cases x 1 repeat.
- Paired binary strict success at 320 cases detects roughly 7-9 point
  success-rate differences at 80% power. A 2-point non-inferiority gate
  is not measurable within budget, so the quality tolerance is
  pre-registered at 5 points and stated openly.
- If the true F-vs-D effect is as small as v2 suggested (~3%), this
  design will not reach significance. Pre-registered rule: undetectable
  counts as no increment. No sample-size extension to chase significance.
- Independent unit is the warp run; CIs by warp-cluster bootstrap.
  Lanes are never treated as independent samples.

## Success, weak signal, falsification

Success (F established), all required:

1. F strict success rate non-inferior to D (CI lower bound above -5pp).
2. F strict cost/success at least 10% below D, or warp p95 makespan at
   least 15% below D.
3. Direction consistent in at least two dataset layers.
4. Ablations explain the gain (mask/coalescing removal halves it).

Weak signal: 5-10% improvement, or only in high-evidence/high-duplication
slices. Conclusion narrows to those workload shapes.

Falsification, any one: F vs D improvement under 5% with CI including
zero; F success rate below D by over 5pp; gain survives ablation
(attribution failure); unexplained large F win on negative control;
natural duplication near zero so coalescing rarely triggers.

## Budget estimate (remaining RMB 8.34)

Extrapolated from v2 rates with a 1.8x factor for longer real cases:

| Item | Scale | Estimate |
| --- | --- | ---: |
| Dev calibration | 48 x 3 arms x 1 | RMB 0.25 |
| Main C/D/F | 320 x 3 arms x 3 repeats | RMB 3.90 |
| Ablations | 160 x 3 x 1 | RMB 0.80 |
| E reference (optional) | 160 x 1 | RMB 0.45 |
| Retry/failure reserve | ~15% | RMB 0.80 |
| Total | | about RMB 6.20 |

About RMB 2.1 buffer remains. Hard stop at RMB 8.34 cumulative for this
experiment; no mid-run budget increase. Cut order if dev-set unit cost
exceeds estimate: E reference first, ablation repeats second, never main
case count. Estimated API wall time: 25-35 minutes.

## Pre-registration checklist

Commit and hash before any experiment-3 data exists: primary comparison
and strict success definition with symbol whitelist; dataset composition,
hash, dev/main/holdout split, warp formation rules; arm and ablation
definitions, full prompts, kernel, tool tiers; model, parameters,
concurrency, cache/retry policy, Latin-square order; sample size and
power statement including the undetectable-equals-no-increment rule;
budget cap and cut order; statistical methods (paired comparison,
warp-cluster bootstrap 95% CI, Holm correction, per-slice reporting);
success/weak/falsification thresholds and stopping rules; raw trace
fields with failure records retained.

Any post-registration change is logged with time and reason; affected
analyses are labeled exploratory.
