# Step 53 — Real Book-evolution integration (development only)

Base: Step 52 commit `09126a8` on `milestone8-book-ontology-pilot`.
New isolated runner; no edits to historical M7.2/M7.3 or existing engine modules.
**This is development, not the freeze gate, not a preliminary statistical comparison,
not the final V1–V8 pilot.** Rule H still requires escalation of S3 before comparison.

## Install / execute

```bash
git branch --show-current
git rev-parse --short HEAD
unzip -n ~/Downloads/GenoLOM_STEP53_Integrated_Development_Overlay.zip -d .
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m8_step53_integrated_development.py' -v
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python scripts/M8_step53_integrated_development.py --project-root "$PWD"
```

The default executes four independent 500-attempt **development** runs (2,000 total)
on fold 0, seed 42, starting afresh from the same 298 G0 LOs. Five generations of
100 attempts each. No model download, content generation, training, or network use.
Output paths are unique by fold, seed and variant. Refuses overwrite; use a different
`--output` path to repeat. A single variant can be chosen with `--variant graph_off`,
`graph_on`, `cap_off`, `cap_on` or `raw_off`. Raw is a separate sensitivity
development mode only, not part of the default four. All three folds are supported.

## How it works

The same existing six operators are called through PriorityEvolutionSession, not
duplicated or patched. New candidate fitness is assigned before admission into the
next generation, and the unchanged fitness-proportionate selector consumes it:

| Development mode | Selection score | Keyword slot |
|---|---|---|
| graph_off | 0.5 Book Cohesion + 0.5 Book Dependence | No-op |
| graph_on | 0.5 Book Cohesion + 0.5 Book Dependence | Source-only KW mutation |
| cap_off | Capped per-LO F1 | No-op |
| cap_on | Capped per-LO F1 | Source-only KW mutation |

These correspond to the first four *types* of future variants, but are not the
frozen V1–V4 results. Both F1 metrics and the Book graph score are logged in
every mode independently of what drives selection.

- One pre-drawn 500-slot sequence uses 95% of the historical six-operator relative
  weights plus a 5% keyword slot. The off conditions consume that same slot as
  no-op, not an extra legacy attempt. This preserves identical absolute rates
  across experimental conditions. With seed 42 the realized sequence contains
  19 keyword slots, not exactly 25. Each attempt also has a deterministic event
  RNG derived from seed, generation, slot and attempt ID, independent of mode or
  fold. Parent outcomes can differ because populations and scores differ. This is
  a proposed matched scheduling policy, not approved final experimental settings.
- Parent selection retains maturity, eligibility and participation limits and
  original probabilistic selection. An all-zero eligible fitness group falls back
  to uniform, with a recorded flag. Old longevity/reproduction/perish lifecycle
  remains unchanged; this is **not** the future no-selection control.
- Before executing a selected operation, freeze a source-root/section/target plan
  using only provenance. Legacy crossover draws its base parent after the rate
  draw; replay those two draws on a cloned RNG to predeclare its source target.
  The actual result must match predeclared root/target. Structural combinations
  combine roots and splits recover the original component's roots and target.
  Unexpected lineage, missing target, invalid genome or content realization
  aborts the whole run before publishing outputs, rather than admitting it.
  Known unavailable / failed legacy operators consume their attempt and are logged.
- Every successful new keyword edit creates an actual unrealized child, preserves
  its parent's planned source roots and target, and records the chosen feasible
  action, pool origin and hash, before/after keywords and added/removed keyword.
  A keyword edit never receives the target, score or fold. A no-feasible-action
  attempt consumes its slot without creating a child. Every keyword's provenance
  is propagated through the six legacy operators. Evidence records point to
  the original source LOs that supplied the cached extracted keyword. A source
  tag is evidence of extraction origin, **not** verified educational relevance.
- Source/target/provenance checks are performed for staged children before the
  session admits them into the next generation. All descendants remain
  conservatively S3-flagged because source-linked genes do not exist. G0's
  original content stays valid and no new content is produced.
- Proposed composition representation: preserve the old first-component container
  and all component genomes in the legacy composition payload. The *effective*
  genome and target genome in this separate experiment use the ordered union
  of component keywords, so all source sections/keywords are represented.
  Decomposition still recovers each original component. No independent new
  content or new keyword is created by composition. This is a draft choice for
  validation, not a freeze of the composition rule.
- Keep Step 52's target fallback, held-out-neutral ID mapping, unmatched-item
  policy, effective-cap extension, generic-edge exclusion and proposed
  archived-row keyword-pool substitute unchanged.

## Tested in the supplied source snapshot

41 Step52/Step53 tests passed (28 + 13). The previously confirmed Mac full suite
count was 307; expected 320 with this overlay. pytest was not available in the
build environment, so full suite must be rerun on Mac. Supplied frozen loader can
emit ResourceWarnings about its original file-open style under unittest.

| Mode | Attempts | Children | KW children / KW attempts | Active LOs | Unique genomes | Mean raw F1 | Mean capped F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| graph_off | 500 | 174 | 0 / 0 | 226 | 136 | .1142 | .2025 |
| graph_on | 500 | 182 | 8 / 19 | 233 | 141 | .1111 | .2035 |
| cap_off | 500 | 173 | 0 / 0 | 227 | 162 | .1638 | .2976 |
| cap_on | 500 | 195 | 11 / 19 | 243 | 167 | .1616 | .2929 |

All children were S3-flagged. Graph-on made 4 REPLACE and 4 REMOVE; cap-on made
4 ADD, 3 REPLACE and 4 REMOVE. 11 and 8 keyword attempts respectively had no
feasible action. These numbers verify that the operators execute, that both
selection modes feed the scheduler and that offspring counts can be reconciled.
Do **not** interpret single-seed developmental deltas as empirical efficacy,
statistical significance, generalization, or improvement in actual LO quality.
Raw fitness-side F1 is not held-out F1. Unique genomes are active-genome signatures,
not unique content.

## Outputs (generated, not committed)

`outputs/m8_evaluation/step53_development/fold_0_seed_42_all/`:
- summary.json with all four summaries and exact matched sequence check.
- manifest.json includes six frozen reference hashes, G0 hash, Git HEAD (if known),
  and actual working Python-source hashes (including uncommitted code).
- each variant: config_resolved.yaml (actual effective variant/fold/seed/slot
  counts), summary.json, attempts.jsonl (one row per attempt, parent selection
  scores/probabilities, predeclared target plan, status, failure, child IDs),
  individuals.jsonl (one row per G0/child, target IDs, F1/graph scores, genome,
  roots, planned and realized sections, provenance and keyword evidence),
  checkpoints.json (G0 plus five checkpoints; active IDs, diversity, mean
  scores, fitness-side population coverage, and target-source group shares
  plus G0 cohort survival).
- Published only after all selected runs complete and pass invariants.

## Unresolved gates / next work

S3 escalation remains required; no gene-level source link was invented. The
project coordinator must accept or modify the source-unit policy before
comparative runs. Also confirm proposed section-pool construction,
chapter-review fallback, K_eff, composition union and matched slots.
Fitness Sharing, MAP-Elites, common final evaluators (including separately
run held-out and CS2023 scoring), no-selection control and proper multi-seed
comparison remain to be implemented/validated. No human or generated-content
validation has taken place. Continue development and preserve historical
M7.2/M7.3 results independently.
