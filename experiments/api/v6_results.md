# Experiment 6 results: de-oracle shuffle — preregistered SEALED


![Experiment 6: input-clustering shuffle delta -0.52pp, sealed.](v6_chart.svg)
Preregistration: `docs/experiment-6-preregistration.md`. New 480-case
holdout (adversarial 160 / mutation 240 / negative control 80),
SHA-256 `b47785b7c314356995e55590eedb9a1d6c4ddec209441b25c54198d9a8214755`.
DeepSeek deepseek-flash.

## Leak audit (passed after one generator fix)
First generator failed audit (candidate sets near-unique: mean truths/set
1.32, majority share 0.881) and was fixed before any API data
(fewer, larger candidate templates; no symptom appending).
Final: 18 candidate sets, mean 3.33 truths/set, majority share 0.481;
error templates majority share 0.404. Candidate sets do not uniquely
determine truth.

## Warp purity (post-hoc)
| Formation | Purity | Same-truth pair rate |
| --- | ---: | ---: |
| Input TF-IDF clustering | 0.315 | 0.175 |
| Random | 0.092 | 0.020 |
| Truth (oracle) | 0.352 | 0.268 |

Input clustering achieved near-oracle purity on paper — driven largely
by shared candidate-template path tokens.

## Primary result
| Arm | Strict rate | Cost/repeat RMB |
| --- | ---: | ---: |
| S-in (shuffle, 2 repeats) | 0.550 / 0.554 | 0.827 / 0.593 |
| NS-in (no digest, 2 repeats) | 0.567 / 0.548 | 0.704 / 0.531 |
| S-rand (1 repeat) | 0.533 | 0.826 |
| Copyable control subset (stage-1 grouping+vote, 256 cases) | 0.055 | 0.192 total |

**Delta_in = -0.52pp, warp-cluster bootstrap 95% CI [-3.33, +2.08]pp,
cost ratio 1.15.** All gates fail: gain < +5pp and cost ratio > 1.05.

Slices (S-in vs NS-in, pooled): adversarial ~0.675 vs ~0.672;
mutation ~0.654 vs ~0.667; negative control 0.000 both (unique
handler symbols unguessable in this generator — disclosed flaw,
equal across arms, depresses absolute rates).

NS-rand and S-truth were cut by the preregistered budget cut order
(conservative spend passed RMB 3.4 after S-rand).

## Verdict (preregistered three-way disposition)
**SEALED.** Despite near-oracle warp purity, input-clustered shuffle
gain is zero. Purity here measures shared candidate templates, not
root-cause relatedness: digest votes from template-mates do not name
the right file/symbol the way truth-clustered peers did in experiment 5
(+35.4pp). Shuffle value depends on oracle-grade relatedness that
input-feature clustering does not deliver in this workload. Claim
narrows to known-related batches; no clustering-algorithm swap rerun.

## Cost
Conservative peak-price accounting RMB 3.673 / 4.2 hard stop.
Balance was RMB 5.32 at start; a top-up during the run brought it to
RMB 13.68 at check time, so actual experiment spend cannot be isolated
from balance alone.
