# Real-API validation experiment plan

Status: plan for review. No paid API calls have been made under this plan.

## 1. Purpose

The deterministic simulator experiments show that SIMT semantics can be
measured and identify where they might help. They do not prove that a real
agent harness becomes cheaper, faster, or more accurate.

This experiment asks a narrower question:

> Under the same model, tasks, concurrency limit, prompt-cache policy, tool
> budget, and retry policy, do harness-level SIMT semantics — active masks,
> tool-call coalescing, barrier/reconvergence, warp scheduling, and
> uniform/lane state separation — beat a strong concurrent baseline without
> reducing task quality?

Hosted APIs do not expose shared KV state, a shared program counter, or GPU
lockstep execution. This plan therefore validates **harness-level SIMT
semantics**, not physical SIMT inference. A later local-inference phase can
test continuous batching and prefix/KV reuse directly.

## 2. Hypotheses

- **H1 cost:** SIMT-full lowers cost per successful item versus the strongest
  baseline.
- **H2 latency:** SIMT-full lowers batch p95 latency or improves throughput at
  equal latency.
- **H3 quality non-inferiority:** accuracy/F1 does not fall beyond a preset
  tolerance.
- **H4 mechanism attribution:** benefit increases with exact tool-call
  duplication and shared-context ratio, decreases with divergence, and shrinks
  under mechanism ablations.
- **H0 falsification:** SIMT beats only weak baselines, or its benefit is
  explained by ordinary concurrency, prompt caching, tool-result caching, or
  packed prompting rather than SIMT mechanisms.

## 3. Workloads

### 3.1 Primary workload: CI test-failure triage

One warp processes 32 failing tests from frozen repository snapshots. Each
lane receives a test id, failure output/stack trace, module, recent commit
summary, and test-history summary.

Structured output:

```json
{
  "category": "regression|api_misuse|fixture_env|flaky_order|timeout|dependency",
  "culprit_file": "...",
  "culprit_symbol": "...",
  "confidence": 0.0,
  "evidence": ["..."],
  "next_action": "..."
}
```

This workload naturally contains:

- shared repository structure, taxonomy, tool schema, and output schema;
- repeated reads/searches when failures share a root cause;
- divergence when only some lanes need source, history, diff, or test reruns;
- a reduction step grouping lanes by root cause;
- verifiable category, culprit file/symbol, and evidence quality.

Dataset construction:

- Use 3–5 permissively licensed Python repositories with runnable tests.
- Prefer historical fix commits with pre-fix failing tests; controlled
  mutations on real code are acceptable when labeled as such.
- Freeze code snapshots, failure outputs, fix diffs, and ground truth.
- Reserve one repository as holdout; do not tune prompts or kernels on it.
- Include adversarial cases: similar symptoms with different root causes, to
  detect incorrect coalescing/grouping.
- Keep a naturalistic slice sampled in CI order. Controlled duplicate-rate
  and divergence-rate slices are reported separately and never mixed into a
  single headline average.

Ground truth per case: category, culprit file/symbol, evidence location,
difficulty, and whether source/history/rerun evidence is needed. Tool-need
labels should be checked by ablation where practical, not only by intuition.

### 3.2 Pressure workload: fact-claim verification

Each lane verifies one claim against a frozen local document corpus using
`search_docs`, `fetch_doc`, and `lookup_entity`. Output is
`supported|refuted|not_enough_info`, evidence document ids, and confidence.

This workload is intentionally less favorable: lower tool duplication, longer
and more variable evidence paths, and greater barrier tail risk. Its purpose
is to find where SIMT stops helping.

### 3.3 Negative control

At least one slice must be unfavorable by construction:

- tool arguments almost all unique;
- short uniform context;
- branch paths long and split near 50%;
- little shared information between lanes.

If SIMT wins large here, treat the result as a fairness bug until proven
otherwise.

## 4. Kernel

Primary kernel:

1. `LOAD` failing-test cases.
2. `MODEL classify_initial`: category, culprit guess, confidence,
   `needs_evidence`.
3. `BRANCH needs_evidence`: `search_code` and/or `read_file`.
4. `MODEL revise`: update judgment using lane evidence.
5. `BRANCH suspected_regression_or_flaky`: `run_test`, `get_commit_diff`, or
   `get_test_history`.
6. `BARRIER`.
7. `REDUCE group_by_root_cause`.
8. Emit per-lane results and root-cause groups.

Tools are local and deterministic over frozen snapshots:

| Tool | Arguments | Main duplication source |
| --- | --- | --- |
| `read_file` | path, start, end | same culprit/fixture file |
| `search_code` | query | same symbol/error message |
| `get_commit_diff` | sha | same suspect commit |
| `get_test_history` | test_id | same flaky test |
| `run_test` | test_id, seed | same rerun request |

Only exact canonical arguments count as coalescing. Semantically similar but
different arguments are reported separately. Read-only tools may coalesce;
side-effecting tools do not coalesce by default.

## 5. Experiment arms

| Arm | Definition | Role |
| --- | --- | --- |
| A. Sequential independent | one independent agent loop per item, serial | reference only |
| B. Concurrent independent | independent loops, same concurrency cap as SIMT | ordinary concurrency baseline |
| C. Strong concurrent baseline | B + cache-aware uniform prefix/primer + ordinary tool-result dedup cache | primary comparator |
| D. Packed batching | one API request contains multiple items and returns a structured array | prompt-batching comparator |
| E. SIMT-full | warp kernel, active mask, exact coalescing, barrier/reconvergence, warp scheduling, uniform/lane separation | treatment |

Primary comparison, pre-registered:

> **E. SIMT-full vs C. Strong concurrent baseline**

Winning only against A or B proves concurrency/cache value, not SIMT value.
Packed batching is not SIMT; any packed-model gain is attributed to packed
transport.

### Ablations

- E − coalescing: identical tool requests execute separately.
- E − mask: branch work executes for all lanes or without mask skipping.
- E − scheduler: one resident warp only.
- Optional E + packed-model: SIMT semantics with packed MODEL transport,
  analyzed separately.

## 6. API implementation architecture

Phase 1 implements one OpenAI-compatible adapter because it covers hosted
endpoints and local servers. Anthropic/Gemini native adapters are phase 2 for
cache-mechanism differences.

Backend contract:

- Input: one vector instruction containing uniform prompt, lane inputs, active
  mask, generation config, cache policy, and budget.
- Output: per-lane structured result or lane-local error, usage, latency
  segments, provider request id, retry count, and cache-token fields.
- Capabilities are declared explicitly: strict structured output, tool
  calling, cache-usage reporting, batch API, streaming, seed support, and
  cache-breakpoint control. Missing provider telemetry is reported as a
  limitation, not silently treated as zero.

Physical MODEL implementations are kept distinct:

1. **Per-lane requests + barrier** — default SIMT-full on hosted APIs.
2. **Packed-lane request** — arm D only.
3. **Local inference server** — later phase for continuous batching and
   prefix/KV reuse measurement.

Structured output rules:

- Small schema: enums, booleans, numbers, short strings.
- Branch predicates come from structured fields, not free-text parsing.
- Schema failure is lane-local; at most one repair retry, fully charged.
- Packed-arm array corruption, missing items, duplicates, and cross-item
  contamination are first-class metrics.

Prompt-cache rules:

- Uniform prompt is byte-stable and placed before lane data.
- Cold-cache and warm-cache runs are separate conditions or balanced blocks.
- Primer-then-fanout is used where needed to avoid concurrent cache stampede.
- Baseline C receives the same cache policy as SIMT.
- Cache write/read tokens are recorded separately; cache pollution between
  arms is prevented by nonce prefixes or TTL separation and randomized order.

Batch APIs are a cost-floor reference only. Their asynchronous latency is not
compared directly with interactive kernel latency.

## 7. Phases and budget gates

### Tier 0: mock/replay, zero API cost

Run the full pipeline with recorded or synthetic responses. Validate kernel
execution, masks, coalescing, trace format, cost accounting, scoring, failure
handling, and report generation. No paid calls before Tier 0 passes.

### Tier 1: pilot

- 32–128 primary-workload cases.
- Arms A–E where feasible; at least 3 repeats for variance estimation.
- Purpose: pipeline correctness, schema failure rate, real branch rate, real
  duplicate rate, cost/latency variance, and per-run price.
- Pilot data are not mixed into confirmatory conclusions.
- Hard caps on requests, tokens, wall time, and money are set before running.
  The money cap requires explicit user approval.

### Tier 2: confirmatory experiment

Planning starting point, revised from pilot variance and power analysis:

- 512 primary cases = 16 warps of 32 lanes.
- 5 main arms, 3 repeats.
- Ablations on at least 256 cases × 3 repeats.
- Pressure workload: 128 claims.
- Naturalistic, controlled, adversarial, and negative-control slices reported
  separately.

Budget is fixed in pre-registration, including retry reserve. Exceeding the
budget stops the run and is reported as incomplete; budget is not increased
mid-run to chase significance.

### Tier 3: local inference, optional

Repeat the core comparison on a local server only if hosted-API results show a
mechanism worth isolating physically. Measure TTFT, TPOT, throughput, prefix
cache hit rate, GPU utilization, and memory. GPU quota use requires explicit
approval before starting instances.

## 8. Randomization and fairness controls

- Same cases run under every arm: paired comparison.
- Stratify by difficulty, input size, expected branch need, and duplication
  potential; randomize warp composition within strata.
- Randomize lane order and arm order within time blocks.
- Fix provider, model snapshot/version, temperature, max output tokens, tool
  versions, timeout, concurrency cap, connection pool, and retry policy.
- Record provider metadata and run timestamps; floating model aliases are
  avoided for confirmatory runs.
- Failures, timeouts, truncations, schema errors, 429s, retries, and repair
  rounds count toward cost and latency.
- Prompt semantic content is equivalent across arms. Packed-arm delimiters and
  array schema tokens count as packed-arm cost.
- Tool budget and tool cache policy are equal except for the mechanism under
  test, which is isolated by ablation.
- Ground-truth scoring is fixed before runs; any human scoring is blinded to
  arm.

## 9. Metrics

### Primary endpoints

1. **Cost per successful item**: all model, cache, output, retry, repair, and
   tool costs divided by schema-valid items meeting the success criterion.
2. **Batch p95 latency**: submission to all items reaching a legal result.
3. **Quality gate**: category macro-F1 and culprit-file top-1 accuracy must
   pass non-inferiority before cost/latency wins count.

### Secondary metrics

- uncached input, cached read/write, output, and reasoning tokens;
- physical API requests, retries, 429/5xx, timeouts;
- logical vs physical tool calls and exact coalescing rate;
- occupancy, masked lane-instructions, divergent branch ratio;
- barrier wait time and slowest-lane tail effect;
- schema validity, truncation, cross-item contamination;
- evidence precision, grouping pairwise F1, confidence calibration;
- throughput and per-lane cost distribution.

Report absolute values and relative effects with 95% confidence intervals.
Do not report only percentages or only means.

## 10. Statistical analysis

- Independent unit for latency/cost is the batch/warp run, not the lane.
- Cost and latency: mixed-effects models on log scale with arm, workload
  slice, and interactions as fixed effects; case, warp/batch, and time block
  as random effects where identifiable.
- Quality: paired/cluster bootstrap or logistic mixed model.
- p95 latency: bootstrap over batch runs.
- Multiple secondary comparisons: Holm correction.
- Quality: non-inferiority interval against preset tolerance.
- Mechanism analysis: effect modification by duplicate rate, divergence rate,
  and shared-context ratio; ablation deltas must match the claimed mechanism.

## 11. Success, weak signal, and falsification

### Success

All must hold against arm C:

- quality drop no more than 2 percentage points, with non-inferiority interval
  passing;
- schema failure increase no more than 1 percentage point;
- cost per successful item down at least 15%, or batch p95 latency down at
  least 20%;
- direction consistent in at least two workload slices, not only the extreme
  high-duplication slice;
- ablations explain the main gain.

### Weak signal

- 5–15% cost/latency improvement with quality preserved; or
- benefit only in high-duplication/high-shared-context slices.

Conclusion must be narrowed to those workload shapes.

### Falsification or narrowing

Any of:

- improvement versus arm C below 5% with interval including zero;
- quality drop above 3 percentage points;
- p95 latency worsens by more than 10% from barrier/tail effects;
- gain comes only from packed batching;
- ablation does not remove the claimed mechanism's gain;
- natural duplicate rate is near zero and coalescing rarely triggers;
- negative control shows an unexplained large SIMT win, indicating unfairness.

## 12. Pre-registration and trace publication

Before confirmatory data collection, commit and hash:

1. hypotheses, primary comparison, endpoints, and quality tolerance;
2. workload slices, dataset hash, dev/test/holdout split;
3. arms, ablations, prompts, kernel, and tool versions;
4. provider/model version, parameters, concurrency, cache and retry policy;
5. sample-size rationale, budget cap, and stopping rules;
6. statistical model and failure accounting;
7. success, weak-signal, and falsification thresholds.

Each request trace records timestamp, arm, batch/warp/lane ids, instruction
index, active mask, model version, parameters, token usage by type, cache
tokens, latency segments, status/error class, retries, logical/physical tool
calls, branch path, and final success. Secrets and private data are removed;
failure records are not.

Post-registration changes are logged with time and reason; affected analyses
are labeled exploratory.

## 13. Stopping rules

Stop and report when any occurs:

- request, token, time, or money cap reached;
- error/timeout rate above preset threshold;
- quality below the non-inferiority floor at interim check;
- futility: even completing the plan cannot reach the preset effect threshold;
- rate limiting makes arms incomparable;
- cache pollution, data leakage, or accounting error is discovered. Fix it,
  discard affected data publicly, and rerun only under a revised registration.

No optional stopping because results look favorable, and no sample-size
extension because results are almost significant.

## 14. Deliverables

1. `experiments/api/` runner with mock mode, preflight cost estimate, budget
   hard stops, and provider adapter.
2. Frozen dataset manifest and scoring script.
3. Pre-registration document committed before confirmatory runs.
4. Raw traces, cost ledger, and analysis notebook/script.
5. Results report with per-slice outcomes, including slices SIMT loses.
6. README update only after results are verified; headline claims limited to
   measured scenarios.

## 15. Decisions required before implementation

- Provider and model snapshot.
- Money cap for pilot and confirmatory phases.
- Whether phase 1 uses hosted API only or also a local OpenAI-compatible
  server.
- Primary dataset repositories and holdout repository.
- Exact quality success criterion for cost-per-successful-item.

No API key is committed to the repository. Keys come from environment or a
secret manager, with provider-side spend limits where available.
