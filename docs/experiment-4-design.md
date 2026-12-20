# Experiment 4 design: priced tools and the mask-only packed arm

Status: design for review. No experiment-4 data collected.
Budget context: RMB 10 total cap, about RMB 5.46 spent through
experiment 3, about RMB 4.54 remaining.

## What the first three experiments settled

1. Pilot: packed classification dominates on short same-schema items;
   pure per-lane SIMT ties the strong baseline.
2. V2: hybrid F is the best compromise on templated cases, but its
   increment over packed+evidence D is small and quality metrics
   disagreed.
3. Experiment 3 (320 cases, strict success): F vs D cost increment
   falsified. F success rate +1.25pp but strict cost/success about 12%
   higher and slower. Ablations: mask is a real lever; coalescing has
   no monetary value when tools are free; per-lane revise does not pay
   for itself. Packed classification remains the main cost lever.

## Goal of experiment 4

Answer the two questions experiment 3 left open, and no others:

> Q1. When tools are priced and rate-limited (the realistic regime for
> search/read APIs), does coalescing become a real cost/latency lever?
>
> Q2. Can we keep the mask lever without paying per-lane revise cost,
> i.e. does a mask-only packed arm G beat D?

If both answers are no, the concept's surviving claim is observability
and divergence accounting only, and the project should stop claiming
execution-cost value on hosted APIs. If either is yes, that mechanism
becomes the product-shaped core.

## New arm G: mask-only packed

```text
packed classify (1 request/warp)
  -> active mask: lanes needing evidence
  -> coalesce evidence reads (exact-argument merge)
  -> ONE packed revise request for active lanes only
  -> inactive lanes keep stage-1 answer
```

G differs from D by masking (D revises every lane that asked, packed,
but without explicit mask/compaction accounting and without skipping
confident lanes) and from F by never going per-lane. Hypothesis: G
captures most of F's quality gain at near-D cost.

## Arms

| Arm | Definition | Role |
| --- | --- | --- |
| D | Packed classify + packed evidence | incumbent champion |
| F | Packed classify -> mask/coalesce -> per-lane revise | experiment-3 treatment, reference |
| G | Packed classify -> mask/coalesce -> packed revise of active lanes | new treatment |
| G-coalescing | G with coalescing disabled | mechanism ablation |
| G-mask | G with mask disabled (revise all) | mechanism ablation |

Primary comparison: **G vs D**. Secondary: G vs F, ablations vs G.

## Tool regimes (pre-declared, all reported)

Experiment 3 used free tools, which made coalescing worthless by
construction. Experiment 4 declares three regimes in advance and
reports all of them; the primary conclusion uses regime B.

| Regime | Tool price | Latency | Rate limit |
| --- | ---: | ---: | --- |
| A free (exp-3 replica) | RMB 0 | 0.25s | none |
| B priced (primary) | RMB 0.002 / physical call | 0.5s | token bucket 20/s shared |
| C scarce | RMB 0.01 / physical call | 1.0s | token bucket 5/s shared |

Tool price enters strict cost/success directly. Rate-limit queueing
enters makespan. Prices are declared scenario parameters, justified as
typical search/read API pricing, not claimed as universal.

## Dataset

Reuse the frozen experiment-3 dataset (SHA-256 recorded in
preregistration) for direct comparability, plus one change: warp
composition is re-seeded so natural tool duplication varies across
warps, and duplication rate per warp is reported. No new tuning on the
dataset. Adversarial and negative-control slices reported separately,
as before. Symbol accuracy (about 0.44 in exp 3) is the quality
bottleneck; stage-1 prompt adds a symbol-candidate list extracted from
the trace to test whether the bottleneck is elicitation, applied to
all arms equally and disclosed as a change from exp 3.

## Sample size and budget

Remaining budget about RMB 4.54. Design to fit:

- 320 cases x arms D/F/G x 2 repeats (paired), regime B primary.
- Regimes A and C: reuse regime-B traces to recompute cost under
  different tool prices (accounting only, no new API calls); latency
  under rate limits simulated from recorded physical-call timestamps.
  This is declared in advance so it is not post-hoc price shopping.
- Ablations G-coalescing and G-mask: 160-case subset x 1 repeat.
- Estimated API cost: about RMB 2.6-3.2, leaving buffer. Hard stop at
  RMB 4.4 for this experiment.
- 2 repeats instead of 3 is a power downgrade, stated openly: paired
  320 cases still detect about 7-9pp success differences; cost ratios
  use warp-cluster bootstrap CIs as in experiment 3.

## Success, weak signal, falsification

Success (either question answered yes):

- Q2: G strict cost/success at least 10% below D in regime B with
  success rate non-inferior (CI lower bound above -5pp), or
- Q1: coalescing ablation shows G-coalescing strict cost/success at
  least 10% above G in regime B or C, with the effect growing from
  A to C.

Weak signal: 5-10% effects, or effects only in regime C / high-
duplication warps. Conclusion narrows to priced/scarce-tool workloads.

Falsification: G within 5% of D in all regimes and coalescing ablation
under 5% even in regime C. Then mask/coalescing execution value on
hosted APIs is closed; remaining value is semantics/observability, and
the next step, if any, is local inference where physical batching
exists, not another hosted-API round.

## Pre-registration

Same discipline as experiment 3: freeze arms, prompts, tool regimes,
dataset hash, thresholds, budget cap, and analysis before data.
Uploads and execution run on the assistant VM; GitHub upload via cloud
browser, not the user's Chrome.

## Multi-agent review (2026-12-21) and revised scheme

Four independent reviews (statistics, systems/fairness, workload/external
validity, red team) converged: **do not run as written.** Findings:

1. **G as defined equals D.** Experiment 3's D already masks inactive
   lanes, coalesces evidence reads, and packed-revises only active
   lanes. The only real candidate difference is a confidence-gated
   stricter mask (`needs_evidence AND confidence < tau`).
2. **Q1 priced-tool success is arithmetic, not measurement.** At
   RMB 0.002/call, coalescing savings roughly equal D's entire API
   cost; the 10% gate passes by construction. Read-file tools are
   realistically free; priced search is a different workload.
3. **Trace-recomputed latency is invalid** (no timestamps/tool events;
   rate limits change scheduling). Cost recomputation is fine.
4. **Symbol candidate list** changes the task, may leak the answer, and
   breaks comparability. Remove from main experiment.
5. **Same-dataset post-hoc design** is exploratory, not confirmatory.
   Generate fresh holdout cases with the same mutation pipeline.
6. Cut arm F (already falsified) to fund 3 repeats and paired ablations.
7. Cache scope must be warp-local or layered; coalescing ablation must
   state which layer it disables. Tool-read parallelism equalized.
8. Commit in advance: **last hosted-API round**, weak signal does not
   trigger experiment 5.

Revised scheme:

- Step 0 (zero API cost): offline analysis of experiment-3 traces.
  Check confidence discrimination and theoretical cost ceiling of
  confidence-gated mask vs D; compute coalescing break-even tool-price
  curve. If confidence has no discrimination, Q2 is cancelled.
- Q1 becomes offline break-even analysis, no API budget.
- Q2 (only if step 0 passes): D vs G-confidence-gated, fresh holdout
  cases, 3 repeats, paired ablations, primary判定 Q2 only, cost gate
  requires CI excluding 1.0, last-round commitment pre-registered.

## Five-group discussion synthesis (2026-12-21)

Groups: statistics, systems, red team, visual, workload/product.

Key corrections:
- Step 0 is NOT zero-cost for confidence: experiment-3 traces did not
  persist confidence. A stage-1-only probe on the old 320 cases costs
  about RMB 0.27 (2 repeats) and freezes tau; holdout never tunes.
- Break-even coalescing curve is truly offline (delta = 130 physical
  calls/repeat saved). Report curve, no binary gate, not in headline.
- Q2 tests selective escalation, not SIMT semantics. Conclusion wording
  pre-registered accordingly; no SIMT attribution for a threshold win.
- Last hosted-API round commitment with four hard mechanisms:
  preregistration hash, wording cap, budget hard stop, step-0 gate
  with pre-written pass criteria and no substitute mechanism.
- Holdout: fresh 480 cases (15 warps) x D/G x 3 repeats, paired
  ablations, total about RMB 3.3, hard stop RMB 4.2.
- Engineering: single parameterized arm_packed, warp-local cache with
  layered reporting, unified gather parallelism, full-field traces.
- Repository repositioning: SIMT execution semantics + cost accounting
  + falsification lab; claim ledger instead of success story.
- Visual P0: warp execution hero diagram, claim evolution chart,
  experiment-3 effect-size forest plot; retire stale design_flow and
  hybrid result numbers; README three-layer structure (30s/3min/deep);
  unified chart generation script, fixed arm colors, dark-mode aware,
  every figure labeled with n/repeats/metric definition.
