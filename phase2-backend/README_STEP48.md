# M7.3 Step 48 — Source-disjoint hard semantic challenge (shadow only)

**Status:** exploratory challenge design. No AI-generated design intention is a verified relevance label; no semantic mutation gate is activated.

## Scientific objective

Step 47's held-out labels (AI-only) happened to favor lexical keyword matching over MiniLM in a small set. Step 48 addresses that limited challenge difficulty by choosing an **entirely new set of 48 original G0 source families**, disjoint from the 90 Step 47 selected families using the same exact / high-Jaccard source-text family grouping.

The 48 AI-authored candidate pairs are balanced across three *private selection intentions*:

* 16 `PARAPHRASE_POSITIVE_CANDIDATE`: possible concept support without an exact keyword phrase.
* 16 `HARD_NEGATIVE_CANDIDATE`: intentionally plausible, neighboring-topic but potentially incorrect keywords.
* 16 `AMBIGUOUS_CANDIDATE`: cases where evidence is broad or semantically uncertain.

**These are sampling design intentions, not gold-standard SUPPORTED / UNSUPPORTED / AMBIGUOUS labels.** A reviewer must independently judge the actual passage and keyword; classifications can and should disagree with the authors' expectations. This 48-case sample is not a prevalence estimate for M7.2 mutation events and represents original G0 excerpts, not evolved content.

## Installation

Use branch `milestone7.3-semantic-shadow`, based on commit `4859b2c` (or later). From `phase2-backend`:

```bash
conda activate genolom-p2
unzip -o ~/Downloads/M73_STEP48_Hard_Challenge_Overlay.zip -d .
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m73_step48_hard_challenge.py' -v
PYTHONPATH=src python -m pytest -q
```

Expected: **14 new tests**, **264 full-suite tests** if previous 250 remain installed. Tests use synthetic data and do not require downloaded models or existing experiment outputs.

## Preparation on actual frozen G0 source

```bash
PYTHONPATH=src python scripts/M73_step48_hard_challenge.py \
  --project-root "$PWD"
```

Expected: `STEP 48 HARD CHALLENGE PREPARATION: PASS`; 48 source-distinct pairs and no Step47 family overlap. The script refuses if the reviewer/coordinator files already exist to prevent overwriting filled reviews. It verifies the normalized G0 source SHA, the approved 27-concept pool and the original Step47 coordinator checksum before writing any output.

Output `outputs/m73_evaluation/step48_hard_challenge/`:

* `REVIEW_BLIND.csv` — 48 shuffled source/keyword pairs; blank labels, no model scores, no design intention, no seed/action/role.
* `COORDINATOR_PRIVATE.csv` — private AI design intentions, author notes, source provenance and immutable case hashes. **Do not share with blinded reviewers before they finish.**
* `challenge_manifest.json` — frozen inputs, no-overlap checks and file checksums.

Optional: view incomplete-label status without changing review cases:

```bash
PYTHONPATH=src python scripts/M73_step48_hard_challenge.py --project-root "$PWD" --analyze
```

## Optional local MiniLM scores

Use the separate environment **genolom-m73-emb** and the pretrained Step45 model already saved under `$HOME/models/genolom-m73-all-MiniLM-L6-v2`:

```bash
conda activate genolom-m73-emb
PYTHONPATH=src python scripts/M73_step48_hard_challenge.py \
  --project-root "$PWD" --score \
  --model-path "$HOME/models/genolom-m73-all-MiniLM-L6-v2" --device cpu
```

This confirms the actual model contents match the Step45 SHA-256, computes scores with the existing Step45 cosine/chunking code, and writes **private** `MODEL_SCORES_PRIVATE.csv` / `score_manifest.json`; it will never overwrite existing scores. It does not update the reviewer CSV. The model is loaded **locally**, with remote model fetch disabled. Model scoring must not be used by a reviewer when assigning labels.

## Labeling and later analysis

In `REVIEW_BLIND.csv`, reviewers assign one of:

* `SUPPORTED` — original passage substantively addresses the concept, explicitly or indirectly.
* `UNSUPPORTED` — passage clearly does not support the proposed concept; exact phrase absence alone is not enough.
* `AMBIGUOUS` — plausible topical connection without sufficient specificity.
* `INSUFFICIENT_SOURCE` — passage itself is too short, a heading, or lacks interpretable evidence.

Optional `confidence_1_to_3`, short evidence quote and notes. Do not edit `case_id`, `source_type`, `source_excerpt` or `candidate_keyword` (hash-checked).

After completing all 48 labels, run:

```bash
conda activate genolom-p2
PYTHONPATH=src python scripts/M73_step48_hard_challenge.py \
  --project-root "$PWD" --analyze --label-provenance AI_ONLY
```

Use the truthful provenance: `AI_ONLY`, `HUMAN_SINGLE`, or `HUMAN_ADJUDICATED`; the code cannot independently confirm a human reviewed cases. Incomplete cases do not generate performance metrics. If private model scores are present and labeled binary classes are sufficiently represented, the analyzer reports **ROC AUC** against exact matching on the same scoreable rows; it does not fit a threshold on this challenge set. Full results are exploratory unless independently adjudicated reference labels exist.

## Why this remains separate from M7.2 / M7.3 evolution

* No keyword is accepted, removed, replaced or rejected by this overlay.
* No scheduler, fitness, random-number sequence, CSO graph, frozen dataset or archived G50 experiment is touched.
* Original G0 source passages are *not* proof of evolved offspring content relevance.
* Family-held-out source passages can still share broader topics; evaluation is not guaranteed fully independent by ontology topic.
* AI-authored candidate cases and AI-only labels must not be represented as independent human ground truth.
* We should not choose or revise a similarity threshold on this set after inspecting its results.
