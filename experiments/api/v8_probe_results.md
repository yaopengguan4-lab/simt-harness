# Experiment 8 probe — packed32 vs chunked8 quality (uniform-heavy citation)


![Experiment 8 probe: packed32 and chunked8 strict both 0.8047, gap 0.0pp, dead.](v8_probe_chart.svg)
Synthetic policy handbook ~25927 tokens, 48 sections
(similar pairs as distractors), 256 tiny claims, truth = category+section.
Same uniform prefix first, serial primer, DeepSeek deepseek-flash,
conservative peak pricing. Hard stop RMB1.5.

| arm | n | strict | cat | section | missing | crosstalk | cost RMB | makespan s | cache hit |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| packed32 | 256 | 0.8047 | 0.8047 | 1.0 | 0 | 0 | 0.0554 | 3.21 | 0.9287 |
| chunked8 | 256 | 0.8047 | 0.8047 | 1.0 | 0 | 0 | 0.0759 | 6.7 | 0.9773 |
| perlane | 64 | 0.7188 | 0.7188 | 1.0 | 0 | 0 | 0.0828 | 18.11 | 0.9845 |

Gap chunked8 - packed32 strict: **0.0pp**. Verdict: **DEAD**
(gap >=8pp collapse worth exp8 quality redesign; <3pp dead).
Total conservative cost RMB 0.2463 (primer 0.0321).
Crosstalk = wrong section that equals a pack-mate's truth section.
Single synthetic document; probe only, not confirmatory.

Calibration history (same probe, difficulty raised until strict ~0.80):
run1 simple per-claim cap: packed32 0.9922 vs chunked8 0.9883 (gap -0.39pp);
run2 +monthly cumulative cap: 0.8867 vs 0.8867 (gap 0);
run3 +grade aliases +USD conversion (reported above): 0.8047 vs 0.8047 (gap 0).
Section accuracy 1.000 in all arms/runs; missing 0; crosstalk 0.
Per-lane subset strict lower (0.7188) at highest cost/makespan.
Total conservative spend across 3 calibration runs ~RMB 0.69 < 1.5 cap.
Verdict DEAD: no packed-32 quality collapse; packed32 cheapest and fastest.
