# Experiment 9 — kernel compilation vs packed32


![Experiment 9: kernel/packed cost-per-success ratio vs N, crossover ~491, weak verdict.](v9_chart.svg)
Policy handbook ~25927 tokens, 48 sections, 1024 claims
(exp8 probe generator extended; structured fields added), dev64/test960
split, hash `d31aaabe7e5faed4...`. K: model writes judge() from doc + 64 labeled
dev (<=3 debug rounds, dev only), sandbox-executes test lanes, None ->
packed fallback. D: packed32 zero-shot, same test items. Shared serial
primer excluded from both arms (RMB 0.001). DeepSeek
deepseek-flash, conservative peak pricing, hard stop RMB2.0.

| arm | n | strict | cost RMB | cost/success | makespan |
|---|---:|---:|---:|---:|---:|
| D packed32 | 960 | 0.8438 | 0.1476 | 0.000182 | 11.3s |
| K kernel+fallback | 960 | 0.8375 | 0.0786 | 0.000098 | exec 0.07s + fb 2.8s |
| K no-fallback (ablation) | 960 | 0.8094 | 0.0721 | - | - |

Compile rounds: [{"round": 0, "dev_strict": 0.8281, "dev_escalated": 0, "code_chars": 5663}, {"round": 1, "dev_strict": 0.8281, "dev_escalated": 0, "code_chars": 5845}, {"round": 2, "dev_strict": 0.7969, "dev_escalated": 2, "code_chars": 5614}, {"round": 3, "dev_strict": 0.7969, "dev_escalated": 2, "code_chars": 5762}]; dev strict 0.7969;
fallback 31/960 (3.2%).

## N sweep (test prefix; K fallback cost prorated)

| N | D strict | D cost/success | K strict | K cost/success | ratio K/D |
|---:|---:|---:|---:|---:|---:|
| 64 | 0.8594 | 0.000178 | 0.7969 | 0.001418 | 7.946 |
| 256 | 0.832 | 0.000184 | 0.8242 | 0.000348 | 1.8913 |
| 512 | 0.8359 | 0.000183 | 0.834 | 0.000178 | 0.9717 |
| 960 | 0.8438 | 0.000182 | 0.8375 | 9.8e-05 | 0.5366 |

Crossover N (compile fixed vs per-item saving, full-test rates): **491**.
Gates: quality K >= D-5pp (True); ratio@512 <=0.5 success,
0.5-1.0 weak, >1.0 or quality collapse sealed. Ratio@512 = 0.9717.
Verdict: **WEAK**. Total conservative spend RMB 0.2272.

Caveats: single synthetic document; K compile sees 64 labeled dev
examples (D zero-shot) — dev labels can reveal generator patterns the
handbook text does not state (e.g. monthly cumulative pattern in
prior_cny); claim scoped to repetitive rule-based batch judgment with
labeled dev examples available. Program synthesis prior art acknowledged.

Incident disclosure: first formal attempt failed on a sandbox bug
(restricted builtins lacked __import__, so allowed imports failed;
D strict 0.8385 cost RMB0.2078 in that attempt, 4 compile attempts
wasted). Infrastructure fixed (limited __import__ whitelist, robust
code extraction, only runnable code kept), unit+mock rerun, formal
rerun with cap RMB1.2 so cumulative conservative spend stays under
the RMB2.0 hard stop (rerun RMB0.2272; failed attempt estimated
~RMB0.45 from D+compile traces, exact total not persisted).
Final kernel is the last debug round (dev 0.7969), not best-dev
selection (round0/1 dev 0.8281) — procedure as preregistered.
