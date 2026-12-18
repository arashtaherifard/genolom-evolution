# Step 55 — Common Book post-run metrics (development only)

Install after Step54 is committed. This additive overlay adds a post-processing
CLI, metrics module and 13 tests; it does not patch selection/evolution. It
runs entirely locally from existing Step54 files. No new generations, model
downloads, content generation, or independent human assessment.

```bash
unzip -n ~/Downloads/GenoLOM_STEP55_Book_Evaluation_Overlay.zip -d .
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m8_step55_book_evaluation.py' -v
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python scripts/M8_step55_book_evaluation.py --project-root "$PWD"
```

By default input is outputs/m8_evaluation/step54_development/fold_0_seed_42_all8.
Output is outputs/m8_evaluation/step55_book_evaluation/fold_0_seed_42_all8.
Use --input and --output for other completed Step54 runs. Refuses overwrite
or output inside the input. All input files are hashed before evaluation and
rechecked before atomic publication. This is a retrospective snapshot of
the files supplied, not proof of authenticity before evaluation. Verification
includes pinned reference and G0 hashes, G0 genome/source mapping, fold/seed,
matched slot order, attempt counts, offspring ledger, checkpoint IDs,
recorded per-LO target and F1, graph scores, checkpoint uniqueness and
coverage. It does not independently replay the historical operators.

## Metrics and definitions

* Each valid LO ID counts once in each active checkpoint. All candidate
  history is checked but failed/rejected/nonactive candidates are not counted
  in checkpoint metrics. All 298 G0 LOs are separately reported; MAP's
  generation-0 archive is not the full initial population.
* Per-LO raw and capped F1 and original Book graph fitness are recomputed
  using the same pinned loader and target rule. These are selection-side
  metrics. Macro means are over LO IDs, including repeated genome signatures.
* Whole-fold population F1 uses union of unique matched concept IDs and
  union of distinct fully unmatched raw keyword strings (one FP each) from
  active LOs. On each partition, matches solely to the other partition are
  neutral. A keyword with both kinds of match contributes the appropriate IDs
  in each score. Since the entire fold partition is the target, its recall
  is also coverage; precision includes unmatched keywords, is undefined
  when there are no predictions, and F1 is zero for no predictions. Report
  TP/FP/FN for each calculation. This is not a mean of per-LO F1. The
  symmetric mask and unknown-item policy for held-out F1 are explicit
  proposed interpretation of the common matching rule.
* Held-out direct-edge strata use corrected mask-mode ontology edges of all
  types/confidences, disregarding direction for incidence. Each stratum
  scores its matched IDs against its own targets; other mapped IDs are
  neutral; use the same fully unknown keyword penalty. These are separate
  scores, not additive. This is score-masked near transfer, not transfer
  to a graph-inaccessible, hidden, or independently validated reference.
* Per-concept entropy is normalized by log of fixed descriptor domain size
  (20 resource types, 5 interactivity levels). Count each LO ID once per
  matched concept, separately for both descriptors, using the same LO set.
  Uncovered concepts have blank entropy; single-category scores are zero.
  Means are unweighted across covered concepts only; report coverage too.
* Hamming uses the engine's aligned 11 signature loci, including the
  ordered keyword tuple as one atomic locus, excluding description, and
  rounding learning time as the engine does. Pairwise mean raw and
  normalized Hamming are computed exactly by category counts, not by
  aligning unequal-length keyword lists. Null for fewer than two LOs.
* Proposed Conceptual Connectivity diagnostic: largest weakly connected
  component / number of matched Book IDs in the induced subgraph of each
  LO (all corrected ontology edge types and confidences, includes held-out
  matches; no intermediate outside nodes). One matched ID gives 1; no
  matched IDs gives undefined; report mean over scoreable LOs and count.
  This is a diagnostic only, distinct from Cohesion/Dependence.
* Section counts are memberships, so multi-section counts can sum to more
  than active count. Target-source groups are mutually exclusive, with
  G0 cohort survival in metrics.json. Record S3 and unrealized counts.

## Actual development check (fold 0, seed 42, 500 attempts)

| Mode | Fitness hits / 819 | Held-out hits / 419 | Fitness union F1 | Held-out union F1 | Mean resource entropy (covered) |
|---|---:|---:|---:|---:|---:|
| Full G0 | 20 | 15 | .0440 | .0594 | .1245 |
| graph_off | 12 | 9 | .0286 | .0414 | .1147 |
| graph_on | 12 | 9 | .0286 | .0413 | .1273 |
| cap_off | 12 | 9 | .0280 | .0396 | .1965 |
| cap_on | 12 | 9 | .0281 | .0399 | .2245 |
| sharing_off | 15 | 11 | .0350 | .0485 | .2854 |
| sharing_on | 14 | 10 | .0325 | .0437 | .3001 |
| map_off | 6 | 4 | .0145 | .0188 | .4770 |
| map_on | 8 | 5 | .0193 | .0235 | .2372 |

All eight variants have lower whole-fold F1 than G0 in this development
run. The source population is only chapter 1 whereas the denominator is
the whole book fold; absolute coverage is necessarily scope-sensitive.
MAP populations are smaller than legacy populations; metrics are
descriptive only. No causal claim or superiority conclusion. Exact same
input and metrics are used across modes, but this is not a fully approved
comparison. There are 309 held-out targets directly linked to the fitness
partition and 110 without a direct edge. Graph connectivity can still occur
via indirect paths.

## Output files

* baseline_population.csv: 1,238 corrected target concept rows for whole G0.
* per_concept_metrics.csv: same concept rows by variant and checkpoint.
* checkpoint_metrics.csv and final_metrics.csv: common aggregate metrics.
* metrics.json: complete nested metrics, including target-source survival
  and section memberships.
* evaluation_manifest.json: input hashes, reference/evaluator hashes,
  explicit held-out strata and evaluation limitations.

The CSV writer protects strings with spreadsheet formula prefixes.
No CS2023 metrics are calculated or guessed. The correct October 2026
GenoLOM_CS2023_ontology and GenoLOM_crosswalk files are required, particularly
cs2023_ontology.json, topics.csv and book_concept_to_cs2023_topic.csv. Freeze
chapter scope, target Topic IDs and mapping approval policy independently
before studying CS2023 outcomes; keep them out of the runner. No human
review or actual descendant content is present. S3 still requires escalation
before real comparisons. No-selection control, raw sensitivity,
final pilot/freeze and multi-seed experiments remain.
