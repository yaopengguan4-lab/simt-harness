# Experiment 6 preregistration: de-oracle shuffle

Frozen before any experiment-6 API data. Design: docs/experiment-6-design.md.

## Dataset
New 480 holdout, layers adversarial 160 / mutation 240 /
negative_control 80, evidence-needed mix as exp5. Anti-leak generation:
- Candidate sets drawn from fixed pool of templates (4-6 files each);
  case assigned randomly to a template containing its truth file.
  Same candidate set maps to multiple truths; same truth appears in
  multiple candidate sets; candidate count varies.
- Error text perturbed with random wrappers/numbers.
- History/trace do not name the truth file.
- SHA-256 frozen in results meta before formal arms.

## Leak audit (gate before formal arms)
- Candidate-set -> truth: report #sets, mean truths per set, max share.
  Abort if a candidate set near-uniquely determines truth
  (mean truths/set < 2 or majority-truth share > 0.8).
- Error-template -> truth majority share reported; abort if > 0.8.

## Clustering (frozen)
Whitelist features only: error + trace + history text (TF-IDF
unigram+bigram, digits normalized) + candidate path tokens.
Never truth_*, evidence, layer, evidence_needed. Exact candidate-tuple
matching banned. Greedy balanced seeding: deterministic seed, fill
32 lanes by cosine nearest neighbors, 15 warps. No tuning on holdout;
purity post-hoc mediation only.

## Arms (architecture identical to exp5 A)
S-in / NS-in 2 repeats each (primary), S-rand / NS-rand / S-truth
1 repeat each. Arm order randomized per repeat block.
Copyable control subset (240 cases) only if conservative spend
< RMB 3.5 after main arms: stage-1 prediction grouping + majority
symbol vote. Exploratory, not part of primary gate.

## Primary gate (three-way, written in advance)
Delta_in = strict(S-in) - strict(NS-in), pooled 480x2,
warp-cluster bootstrap 95% CI; cost ratio <= 1.05; adversarial
slice S-in >= NS-in - 2pp.
- >= +10pp and CI lower > 0: SUCCESS (scoped)
- < +5pp: SEALED, claim narrows to known-related batches
- +5..10pp or CI crosses 0: WEAK = NOT ESTABLISHED, no top-up,
  no clustering-algorithm swap

## Budget
Conservative peak-price accounting hard stop RMB 4.2 (balance 5.32).
Cut order: S-truth first, then NS-rand, then copyable control;
main arms never cut. Checkpoint after each arm.

## Wording cap
Success only: "In semi-synthetic batch triage where candidate sets
do not uniquely determine root cause, preregistered input-feature
clustering + shuffle/reduce raised strict rate at equal cost."
Not general SIMT superiority, not real-CI proof.
