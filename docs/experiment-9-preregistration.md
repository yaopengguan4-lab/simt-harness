# Experiment 9 preregistration — kernel compilation

Written before formal data. Design: docs/experiment-9-design.md.

Claim: on repetitive batch judgment, SIMT kernel compilation (model
writes one program, code executes all lanes) beats packed judging on
strict cost/success, cost ~flat in N vs packed linear.

Workload: exp8 probe policy handbook (~25.9k tokens, 48 sections) and
claim generator extended to 1024 items, structured fields (level,
expense, amount, currency, prior_cny, note) + paraphrase text. Truth =
category+section. Dev64/test960 split (first 64 shuffled = dev),
dataset SHA-256
d31aaabe7e5faed4c5e7b6f5736d7abc1363715a89daa3d4e39cfe9a8a6ff97e
frozen before formal run. Kernel never sees test items or labels.

Arms:
- D packed32 zero-shot on test960 (exp8 probe arm, rerun: items differ).
- K kernel: compile prompt = doc + spec + 64 labeled dev; initial
  compile + <=3 debug rounds, feedback = dev strict + up to 20 dev
  mismatches only; stop early if dev strict >= 0.98. Generated judge()
  sandbox-executed on test (AST whitelist re/json/math, no
  open/eval/exec/dunder, subprocess -I, CPU/mem rlimits, timeout,
  no network/file access). None/invalid/error lanes -> packed32
  fallback (mask), cost counted. K-nofallback ablation from traces.

Accounting: shared serial primer warms prompt cache, reported
separately, excluded from both arms (as exp8 probe). Order: primer,
D, compile, fallback. Conservative peak pricing (hit 0.04 / miss 2.0 /
output 8.0 RMB per 1M). Hard stop RMB2.0 with preflight refusal.
DeepSeek deepseek-flash via custom.deepseek surrogate; key never in
files. Mock + sandbox unit tests before formal run.

Metrics/gates (frozen):
- strict rate K vs D on test960; quality gate K >= D - 5pp.
- cost/success ratio K/D at N=512 (test prefix; D cost from actual
  packed groups, K = compile + fallback prorated by prefix fallback
  count): <=0.5 SUCCESS, 0.5-1.0 WEAK, >1.0 or quality fail SEALED.
- N sweep 64/256/512/960 cost/success both arms; crossover N from
  compile fixed cost vs per-item saving at full-test rates.
- fallback rate reported; no post-hoc gate changes.

Known confound disclosed in advance: K compile sees 64 labeled dev
examples, D is zero-shot; dev labels can reveal generator patterns
the handbook text does not state (monthly cumulative pattern in
prior_cny). Claim scoped to repetitive rule-based batch judgment
where labeled dev examples exist; not general SIMT superiority.
Program synthesis prior art acknowledged; claim is kernel-as-warp
execution model + measured amortization. Single synthetic document.
