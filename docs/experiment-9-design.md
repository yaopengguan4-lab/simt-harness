# Experiment 9 — kernel compilation

Claim: on repetitive batch judgment, SIMT kernel compilation (model
writes one program, code executes all lanes) beats packed judging on
strict cost/success, with cost ~flat in batch size vs packed linear.
This is the GPU amortization logic: instruction paid once.

Workload: reuse exp8 probe policy doc (~25.9k tokens, 48 sections)
and claim generator; extend items to 1024, structured fields +
paraphrase text. Ground truth category+section. Dev 64 items for
kernel compile/debug loop; test 960 held out, kernel never sees test.

Arms:
- K kernel: model reads doc + dev examples, writes Python judge
  function; up to 3 debug rounds on dev only (errors/dev accuracy
  feedback); code executes test lanes free. Fallback: lanes where
  kernel returns None/escalate go packed model (mask), counted.
- D packed32: same doc/items packed judging (exp8 probe arm).
- K-nofallback ablation reported from K traces free.

Metrics: strict rate, total cost (compile+debug+fallback), cost/
success at N=64/256/512/1024 (subsample test), crossover N,
fallback rate, makespan. Quality gate: K strict >= D strict -5pp
(probe scale) and cost/success ratio <=0.5 at N=512 for success;
ratio 0.5-1.0 weak; >1.0 or quality collapse sealed.
Budget hard stop RMB 2.0 conservative. DeepSeek flash.
Wording cap: repetitive rule-based batch judgment only; not general
SIMT superiority; program synthesis prior art acknowledged, claim is
kernel-as-warp execution model + measured amortization.
