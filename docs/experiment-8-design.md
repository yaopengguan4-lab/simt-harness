# Experiment 8 design — put SIMT on GPU-shaped workload

Status: design, user asked to continue after exp7 probe sealed.
Endgame clause of exp7 covered regrouping/discipline routes; this is a
different claim: workload-shape matching. User decision overrides.

## Diagnosis: why GPU advantage did not transfer in experiments 1-7

GPU SIMT wins when ALL of these hold:
1. One instruction drives 32 cores physically (instruction cost ~1/32).
2. Per-lane data is tiny; uniform/shared data dominates.
3. Memory access coalesces (lanes touch same/adjacent addresses).
4. Output is often a reduction (one aggregate), not 32 big outputs.
5. Divergence is rare or masked cheaply in hardware.

Our workload violated nearly all:
1. Hosted API: each lane = separate request; instruction (prompt)
   paid per lane unless packed — and packed already captures that.
2. Per-lane case text was large; uniform context small.
3. Tools were free local reads; coalescing saved nothing.
4. Output was 32 independent strict answers; no reduction value.
5. Answers were independent; shuffle needed oracle relatedness.

Conclusion: we tested SIMT semantics on a CPU-shaped workload.
Experiment 8 tests a GPU-shaped workload under hosted API pricing.

## GPU-shaped workload translation

- Uniform-heavy: one large shared document/policy/codebase context
  (e.g. 20-40k tokens) + 512 tiny items (one-line claims/tickets).
- Coalesced access: many items need the same evidence sections /
  same external lookup; physical retrievals << logical requests.
  Tool is priced or rate-limited in reality (search/retrieval), so
  coalescing has monetary value; report break-even + one real anchor.
- Mask: most items decidable from uniform context; only a minority
  branch into evidence retrieval (divergence path).
- Reduce: final output includes batch aggregate (counts by category,
  dominant root cause) — reduction is part of the product output.
- Divergence measured: occupancy of evidence branch.

Example instantiation: 512 short support tickets / claims checked
against one long policy document; classify + cite section; aggregate
violation counts. Ground truth by construction (mutations of policy
rules), leak-audited.

## Arms

- C strong per-lane concurrent (prompt-cache aware, tool dedup cache):
  the honest strong baseline; cache already helps uniform prefix.
- D packed: items packed 32/prompt with uniform context; context
  repeated per pack (or truncated if exceeds limits — disclose).
- W warp: uniform context materialized once per warp via cache-primed
  prefix, chunked lanes, mask to evidence branch, coalesced retrieval
  (logical vs physical counted, priced scenario + break-even),
  barrier reduce aggregate.
- W-nocoal ablation: same, retrieval not coalesced.
- W-nomask ablation: all lanes retrieve.

## Preregistered判定

Primary: strict cost/success W vs min(C,D), ratio <= 0.85, CI upper
< 1.0, quality non-inferior -2pp, aggregate accuracy reported.
Attribution: W-nocoal and W-nomask each degrade cost/success >= 5%
or coalescing/mask attribution fails. Break-even tool price reported;
success wording scoped to uniform-heavy coalesced workload.
Sealed if W not cheaper than both baselines: then hosted-API SIMT
superiority has no remaining workload-shape refuge in this program.

## Budget

Probe first: measure logical/physical retrieval ratio offline from
stage-1 on 128 items; if duplication < 30%, coalescing premise weak,
stop cheap. Full run conservative estimate RMB 4-7, hard stop set in
preregistration after probe. Balance ~RMB 13.23.

## Revision after 4-agent review (2026-12-21): do not run as written

Consensus: diagnosis right, design rigged in W's favor and still likely
loses. Key findings:
- Packed is the uniform-amortization optimum under prompt-cache pricing;
  W chunk-8 uniform cost ~4x D. Cache transfers advantage to packed.
- W = D+ (packed+mask+dedup+cache+reduce, exp3/4 already measured);
  current D is a strawman. Main comparison must be W vs D+.
- Priced tool is invented value: evidence is in own document, real
  retrieval price ~0; scenario price can dial the gate. Break-even
  appendix only, never判定.
- Duplication/mask rates are generator knobs without real anchor
  (exp5 oracle pattern again). Need real anchor or strata scan +
  unique-section negative control.
- Stats: min(C,D) invalid, -2pp non-inferiority power ~30% at n=512,
  ablation gates circular via tool price, single document n=1.
- Only surviving possible W advantage: chunked isolation quality
  (citation accuracy) vs packed-32 crosstalk/missing items.
Revised path: zero-cost arithmetic sweep first; then cheap probe of
packed-32 quality ceiling (crosstalk/missing/citation error) vs
chunked 8. If packed quality does not collapse, stop - no experiment.
If it collapses, redesign exp8 as quality claim vs D+, user confirms
landing shift first.
