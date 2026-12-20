# Experiment 3 pre-registration

Registered before any experiment-3 formal data was collected.
Design source: `docs/experiment-3-design.md` (user-approved 2026-12-21).

## Dataset (frozen)

- File: `experiments/api/v3_dataset.json`, 320 cases, 10 warps x 32 lanes.
- SHA-256: `5a105adc2e9d0ee381bc7ece2a1e05ac2ac7b9cd2b561b806ad23a4e263e2021`
- Generator: `experiments/api/run_v3.py --mode gen`, seed 20261221.

### Actual composition and disclosed deviations from design

The design called for ~40% real historical failures, ~40% controlled
mutation, ~20% adversarial. The real historical layer was not feasible
in this session (no repository mining / fix-commit extraction pipeline),
so it is **absent** and not simulated or relabeled. Actual composition:

| Layer | Cases | Share |
| --- | ---: | ---: |
| Executable code-mutation scenarios | 192 | 60% |
| Adversarial (trace points at symptom file, root cause elsewhere) | 64 | 20% |
| Negative control (unique files/symbols, no duplication) | 64 | 20% |

Mutation scenarios: 32 root-cause scenarios across billing, search,
scheduler, cache, api, fixtures, importer, worker, auth, orders, users,
reports, geo, text, queue, config, db, notify, files. The mutated code
and assertion are actually executed at generation time and the real
failure message is recorded. Parameters vary per case. This is
semi-synthetic: real executed failures, authored scenarios. It is not
real repository history, and external validity is correspondingly weaker
than the design target. No holdout repository exists for the same reason.

- Evidence-needed cases (log ambiguous between two candidate files,
  evidence decisive): 192/320 = 60%. This exceeds the design's 25-50%
  calibration band; disclosed, not adjusted after the fact.
- Ground truth includes culprit_symbol for every case.
- Warp grouping clusters shared culprit files partially (natural
  duplication); negative-control cases have unique files (96 unique
  truth files overall).

## Arms and execution

- C: strong baseline (concurrent per-lane, cache-aware prefix + primer,
  tool-result dedup cache).
- D: packed classify + packed evidence revise.
- F: packed classify -> active mask -> coalesced evidence -> per-lane revise.
- Primary comparison: F vs D. Secondary: F vs C.
- 3 repeats, paired on the same 320 cases, arm order randomized per
  repeat (seed 4242).
- Ablations on 160-case subset (every second case), 1 repeat:
  F_nomask (all lanes enter evidence stage), F_nocoalesce (physical tool
  call per active lane).
- Pure SIMT arm E: cut (already falsified twice; budget priority).
- Model: DeepSeek `deepseek-flash`, temperature 0, thinking disabled,
  JSON-object responses, concurrency 16.
- Tool: local read_file, fixed 0.25s latency per physical call in every
  arm (declared scenario, same as v2). No monetary tool cost invented.
- Budget: hard stop RMB 8.0 conservative peak-price accounting for this
  experiment (total project cap RMB 10, ~RMB 1.66 spent previously).
  Dev calibration spend counts against the same cap tracking in report.
- Mock full-pipeline run and a 48-case dev calibration precede the main
  run; dev cases are a strided subset of the frozen dataset used only
  for cost calibration, not tuning (deviation from design's separate
  dev set, disclosed).

## Metrics and判定 thresholds (from design, unchanged)

- Strict success = schema valid AND category AND culprit_file AND
  culprit_symbol (last dotted component) all correct.
- Primary metric: strict cost/success, all requests charged.
- Success: F strict rate non-inferior to D (CI lower bound > -5pp) AND
  (F strict cost/success >=10% below D OR makespan >=15% below D) AND
  direction consistent in >=2 layers AND ablations explain gain.
- Weak signal: 5-10% improvement or slice-limited.
- Falsification: F vs D improvement <5% with CI including zero; or F
  strict rate below D by >5pp; or gain survives ablation; or unexplained
  large F win on negative control; or coalescing rarely triggers.
- Statistics: warp-cluster bootstrap 95% CIs (2000 resamples) for strict
  rate difference and cost/success ratio, pooled across repeats with
  repeat-warp clusters. Undetectable effect counts as no increment.
- Raw traces retained in `v3_results.json`; failures not deleted.
