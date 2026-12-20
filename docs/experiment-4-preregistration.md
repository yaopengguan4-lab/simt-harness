# Experiment 4 preregistration: confidence-gated selective escalation

Frozen before any experiment-4 data collection (probe included).
Design background: `experiment-4-design.md` including multi-agent review
and five-group synthesis. Model: DeepSeek `deepseek-flash`, temperature 0,
concurrency 16, tool latency 0.25s/physical call, conservative peak-price
accounting (cache hit RMB 0.04 / miss 2.0 / output 8.0 per 1M tokens).

## Last-round commitment

This is the **last hosted-API experiment round** for simt-harness.
Regardless of outcome — success, weak signal, or falsification — the
hosted-API line is sealed after experiment 4. No experiment 5 will be
run to chase significance, enlarge samples, or substitute a new
mechanism if the probe gate fails. Weak signals (5-10% effects, single
slice only, CI including 1.0) are recorded in the journal and do not
trigger further hosted-API runs. The only permitted next step after
sealing is local-inference validation of physical batching, or
repositioning the repository as semantics/observability.

## Conclusion wording cap

Experiment 4 tests **confidence-gated selective escalation**, a
threshold scheduling policy. Even if arm G wins, the conclusion may
only be stated as: "confidence-gated selective escalation reduced
strict cost/success in this batch-triage setting." It must not be
attributed to SIMT semantics (shared program counter, divergence,
reconvergence), and README claim boundaries must respect this cap.
Coalescing break-even analysis is an offline appendix; it is not a
success criterion and must not appear in headlines.

## Budget

Project cap RMB 10; about RMB 5.46 spent through experiment 3.
Experiment-4 hard stop: **RMB 4.2** cumulative (probe + main +
ablations), enforced in code. No budget increase or sample extension
for significance. Undetectable = no increment.

## Step 0a: coalescing break-even (offline, no gate)

Using experiment-3 D-arm counts (logical 192, physical about 62 per
repeat, delta about 130 saved physical calls/repeat; LLM cost about
RMB 0.262/repeat), report coalescing savings as a function of tool
unit price p: relative strict cost/success improvement =
delta*p / (LLM cost + logical*p). Report break-even prices for 5% and
10% improvement and reference anchors (local read_file = RMB 0,
GitHub API = RMB 0 rate-limited, web search approx RMB 0.035/call).
No binary success gate; curve only.

## Step 0b: confidence probe (gate for Q2)

Experiment-3 traces did not persist confidence, so step 0 is not
zero-cost. Probe: stage-1 packed classify only, on the frozen
experiment-3 320 cases, 2 repeats, persisting per-lane confidence,
needs_evidence, tool_path, and predictions. Estimated cost about
RMB 0.27. Tau is frozen from probe data (old cases = dev); the
holdout never tunes.

Probe pass criteria (both required, evaluated on active lanes =
needs_evidence true with a tool_path, pooled across 2 repeats):

1. AUC of confidence vs stage-1 strict correctness >= 0.60.
2. Exists tau such that skipped lanes (needs_evidence and
   confidence >= tau) are >= 25% of active lanes, and skipped lanes'
   stage-1 strict rate is not below the active-lane overall stage-1
   strict rate.

Tau selection: among tau values satisfying criterion 2, choose the one
maximizing skipped fraction; tie-break larger tau. Confidence missing
or non-numeric is treated as low confidence (lane stays active).

If the probe fails either criterion: Q2 is cancelled, no main
experiment, no substitute mechanism, hosted-API line sealed, report
written from probe + break-even only.

## Main experiment (only if probe passes)

- Fresh holdout: 480 cases (15 warps x 32), same executable-mutation
  generator, new seed, layers 60/20/20 (mutation/adversarial/negative
  control), evidence-needed share targeted at 40% (within 25-50%
  band) with actual value declared, dataset SHA-256 frozen before runs.
- Arms, single parameterized `arm_packed` implementation:
  - D: mask = needs_evidence (incumbent packed+evidence).
  - G: mask = needs_evidence AND confidence < tau (tau frozen).
  - Ablations on a paired 240-case subset, 1 repeat, same subset:
    G with mask disabled (all lanes revise) and G with warp-local
    coalescing disabled.
- D vs G: 3 repeats, paired cases, arm order randomized per repeat.
- Engineering: warp-local tool cache with layered reporting
  (logical / warp-local physical), tool reads unified via gather in
  all arms, warp-sequential execution declared, full-field traces
  (per-call arm/repeat/warp/stage/case_ids/latency/cost/usage;
  per-lane stage-1 and final records; per-tool-event records).
- Strict success = category + culprit file + culprit symbol all
  correct, as in experiment 3. No symbol candidate list.

## Decision rule (sole primary判定 Q2)

Success requires both:

1. G/D strict cost/success point estimate <= 0.90, and
2. warp-cluster bootstrap 95% CI upper bound < 1.0.

Quality guard: strict-rate difference (G-D) CI lower bound > -5pp, or
point estimate >= -2pp with cost-ratio CI entirely below 0.90
(pre-declared either/or). Slice results are exploratory. Anything
else — including weak signal — is recorded as no increment and the
hosted-API line is sealed per the last-round commitment.
