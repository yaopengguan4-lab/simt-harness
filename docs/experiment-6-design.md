# Experiment 6 design: de-oracle shuffle (input-feature clustering)

Status: design only (2026-12-21). Not run. Balance RMB 5.32.

## Question
Experiment 5 A gained +35.4pp with warps clustered by truth file
(oracle, purity 0.348). Experiment 6 asks: with warps formed only
from input features, how much shuffle gain remains?

## Critical finding: v5 dataset leaks through input features
Offline audit of v5 480 cases:
- `candidates` has exactly 112 pairs, 1:1 with 112 truth_files.
  Grouping by candidates = oracle in disguise (purity ~0.346).
- `error` has only 7 normalized templates; grouping by it gives
  purity 0.371, above oracle. Template fingerprint.
- Random warps: purity 0.087, same-truth pair rate 0.017.
- Truth warps: purity 0.348, pair rate 0.265.

Therefore experiment 6 needs a NEW dataset with anti-leak generation:
1. Candidates include random decoys; same truth maps to many
   candidate sets; same candidate set maps to multiple truths;
   candidate count varies (not always 2).
2. Error text perturbed/paraphrased to break template fingerprints.
3. History/trace must not systematically name the truth file.
4. Clustering feature whitelist preregistered; candidates only via
   path-token similarity, exact tuple matching banned.
5. Leak audit before formal run: predict truth from clustering
   features only; if near-unique determination remains, abort/redesign.

## Clustering (zero API cost)
- Features: TF-IDF (unigram+bigram, digits normalized) over
  error+trace+history, plus candidate path tokens.
  Never reads truth_*, evidence, layer.
- Balanced greedy seeding: pick seed case, fill 32 lanes by cosine
  nearest neighbors, repeat 15 warps. Deterministic seed.
- Algorithm + hyperparameters frozen before formal data; tuning only
  on independent dev set. Purity measured post-hoc, mediation only.

## Arms (new 480 holdout, same layer mix, hash frozen)
| Arm | Warp formation | Digest | Repeats |
| --- | --- | --- | ---: |
| S-in | input clustering | yes | 2 |
| NS-in | input clustering | no | 2 |
| S-rand | random | yes | 1 |
| NS-rand | random | no | 1 |
| S-truth | truth clustering | yes | 1 |
Each formation gets its own noshuffle control (chunk visibility
differs by formation). Architecture otherwise identical to exp 5.

Copyable control (red-team requirement): stage-1 prediction grouping
+ majority vote / equal-cost ensemble, subset if budget tight.
Beating only NS-in is not enough for product wording.

## Primary gate (preregistered, three-way disposition)
Delta_in = strict(S-in) - strict(NS-in), pooled 480x2,
warp-cluster bootstrap 95% CI; cost ratio <=1.05; adversarial
slice S-in >= NS-in - 2pp.
- >= +10pp and CI lower > 0: SUCCESS (scoped wording below)
- < +5pp: SEALED. Shuffle depends on oracle relatedness; claim
  narrows to known-related batches; no re-run with other clustering
  (at most one preregistered embedding alternative, once).
- +5..10pp or CI crosses 0: WEAK = NOT ESTABLISHED. No sample
  top-up, no algorithm swap.

## Decay / mediation analysis (secondary)
- x: measured warp relatedness (same-truth pair rate / purity)
- y: S - NS strict gain with CI; random/input/truth anchors
- Anchors from exp 5: pair rate 0.265 -> +35.4pp; ~0.017 -> +5.6pp.
  Linear guess: gain ~ 5.6 + 120*(p-0.017) pp.
- Expected input clustering p ~0.05-0.12 -> gain +10..18pp.
- Report absolute strict rates and slices, not gain only.
- If S-rand ~= S-in, clustering contributed nothing; rewrite attribution.

## Budget
7 arm-repeats x ~RMB 0.52 conservative = ~RMB 3.64 conservative,
expected actual ~RMB 1.7-1.9. Hard stop RMB 4.2 conservative.
Cut order: S-truth first, then NS-rand; main arms never cut.

## Wording cap
Even if all gates pass, only: "In semi-synthetic batch triage where
candidate sets do not uniquely determine root cause, preregistered
input-feature clustering + shuffle/reduce raised strict rate at
equal cost." Not general SIMT superiority, not real-CI proof.
Real workload relatedness distribution remains the next gate.
