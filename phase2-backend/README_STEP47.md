# M7.3 Step 47 — Blinded, source-family-separated semantic relevance validation

**Status:** Dataset preparation and validation harness only. NOT human validation, not a semantic classifier, not an active mutation gate.

## Why this step?

The Step 45 MiniLM shadow benchmark examined 306 direct-G0-parent keyword mutation events from M7.2 seeds 42–44. In 115 scoreable REPLACE events, the model generally assigned a higher similarity to the old than to the randomly proposed keyword. This is a useful diagnostic but does **not** establish semantic correctness. The Step 46 analysis has no independently validated reference labels.

Step 47 makes a blinded reviewer dataset from the **original G0 source text** and the **actual Step 45 recorded keyword mutations**, separates development and held-out examples by source text family, and adds a deliberately conservative analysis script. The scorer does **not** generate labels. The evolutionary code, frozen G0/reference, original runs, random streams, configs and mutation rates remain unchanged.

## Contents of the install ZIP

- `scripts/M73_step47_validation.py`: data preparation (`--project-root`) and label analysis (`--analyze`), Python standard library only.
- `tests/test_m73_step47_validation.py`: 10 unit tests, synthetic fixtures, no model dependency.
- `README_STEP47.md`: this guide.

## Exact data provenance

Requires the **already existing** Mac files:

- `reviews/m73_evidence/chapter1_source_evidence.csv` (298 original G0 rows, normalized source SHA256 `3b65bb0785d6c85023ce42501746948ff54cee317b84a583b6c2da9561d95953`).
- `outputs/m73_evaluation/step45_semantic_similarity_shadow/direct_g0_semantic_similarity_SHADOW.csv` (306 direct-G0 event records).
- `outputs/m73_evaluation/step45_semantic_similarity_shadow/benchmark_manifest.json` (model content SHA256 `f9283d89305d4e142fce36aa7e5eb89909568d77aee1dd2b58bdd2c0664f5127`).

The tool refuses unexpected record counts, source hashes, model fingerprints, event IDs and mutation decisions. It does **not** need the pretrained model or network access.

## Install and run on your Mac

From the `phase2-backend` directory, on branch `milestone7.3-semantic-shadow`:

```bash
conda activate genolom-p2
unzip -o ~/Downloads/M73_STEP47_Blinded_Validation_Overlay.zip -d .

PYTHONPATH=src python -m unittest discover \
  -s tests -p 'test_m73_step47_validation.py' -v
PYTHONPATH=src python -m pytest -q

PYTHONPATH=src python scripts/M73_step47_validation.py --project-root "$PWD"
```

Expected **10 new tests**, **250 total** if all previous 240 tests remain installed and no other tests changed, and:

```
STEP 47 VALIDATION DATASET PREPARATION: PASS
Source-distinct events: 90 | review rows: 120
Development: 80 | held-out: 40
No semantic labels generated; no evolution behavior changed.
```

Generated under `outputs/m73_evaluation/step47_semantic_validation/`:

- `REVIEW_BLIND_DEVELOPMENT.csv` — 80 unlabeled keyword/source judgments.
- `REVIEW_BLIND_HELDOUT.csv` — 40 unlabeled keyword/source judgments.
- `COORDINATOR_PRIVATE.csv` — case-to-event provenance, old/new role, lexical anchors and embedding scores. **Do not show this to blinded reviewers.**
- `validation_manifest.json` — frozen provenance and sample checksums.

**Do not run preparation again after filling labels:** rerunning rewrites the blank review CSVs. The separate `--analyze` mode does not rewrite review files.

## Sampling contract

- Take 30 distinct original-source families per operation: ADD, REMOVE, REPLACE (90 events); no single source family is selected twice.
- Each action contributes 20 events to development and 10 to held-out evaluation.
- A REPLACE event yields *two* blinded judgments (new keyword and displaced old keyword); ADD and REMOVE yield one each, giving **120 reviewer rows**.
- Source family is determined by exact source SHA-256 plus a conservative token-set Jaccard >=0.85 near-duplicate grouping for passages with >=8 distinct tokens. There are **no source families shared across splits**. This does not guarantee separation of similar topics across passages.
- Selection and split allocation are deterministic, use SHA-256 ordering, and **do not depend on embedding scores or reviewer labels**.
- Reviewer-facing files hide original mutation action, seed, old/new status and model cosine scores; `source_type` remains visible to support *insufficient evidence* judgments.
- This is a **stratified challenge sample**, not a prevalence sample and not an independent sample of evolutionary trials. The 120 judgments are not 120 independent data points (REPLACE pairs share one source).

## Review labels and rubric

For each candidate, review **how well the ORIGINAL G0 passage supports that particular keyword**, not how well an evolved offspring's missing content supports it.

- `SUPPORTED`: The passage clearly addresses the candidate concept, explicitly or with unmistakable semantic support. Literal wording is not required.
- `UNSUPPORTED`: The candidate concept is unrelated or incompatible with the passage. Mere absence of the exact words is not sufficient.
- `AMBIGUOUS`: Plausible thematic connection but not enough specificity to decide.
- `INSUFFICIENT_SOURCE`: The excerpt is missing, a generic heading, too short, or otherwise inadequate for a topical judgment.

Optional: `confidence_1_to_3` = 1 (low), 2 (moderate), 3 (high); `evidence_quote` and `notes` should justify decisions. **Do not consult the coordinator CSV or model scores before labeling.** Independent human reviews are preferred for publication-quality validity; an AI-only review can be done for exploratory development but MUST be marked `AI_ONLY` and cannot be called independent human validation.

## After filling both reviewer CSVs

```bash
PYTHONPATH=src python scripts/M73_step47_validation.py \
  --project-root "$PWD" --analyze --label-provenance AI_ONLY
```

Choose `AI_ONLY`, `HUMAN_SINGLE`, or `HUMAN_ADJUDICATED` truthfully according to how labels were produced. The latter is not automatically verified by the script. `UNSPECIFIED` deliberately blocks threshold selection. If labels are incomplete, the script returns an incomplete status **without choosing a threshold**.

With complete labels and sufficient scoreable SUPPORTED and UNSUPPORTED examples in BOTH splits, the evaluator writes `validation_analysis.json` containing:

- Embedding AUC vs exact lexical-anchor AUC on the *same scoreable cases*, separately by split.
- Model coverage/abstention.
- A **development-only** balanced-accuracy threshold, frozen before applying it ONCE to held-out cases.
- Held-out balanced accuracy, if label diversity is sufficient.

This produces an **exploratory** association between keyword–G0 passage judgments and model scores. It is not validation of evolved LO content, prerequisites, educational quality or the real M7.3 semantic mutation gate. Don't promote a selected threshold to production without independent human review and a separately preregistered intervention experiment.

## Limitations

1. The source passage belongs to the **original G0 learning object**, not independently verified current offspring content.
2. Only a *selected* subset of 306 direct-G0 events is eligible; most of the original 7,161 mutations involved evolved parents.
3. Original keywords and random new keywords have different selection mechanisms; old/new score asymmetry is expected even with no mutation defects.
4. Near-duplicate text clustering is conservative; broader common topic or section context may still be shared across splits.
5. A single model-generated review is a useful *provisional screening*, but is not independent reference truth.
6. Accuracy statistics on scoreable cases omit headings/weak evidence and must report coverage alongside score quality.
7. No program changes any prior run, source evidence, model, RNG, keyword pool, scheduler, micro-fitness, mutation outcome or graph.

## Reproducibility

This package was built against original user-provided G0 source and the actual Step 45 benchmark archive. It has been executed end-to-end to create the supplied sample review package, and the 10 tests pass with synthetic fixtures. On your Mac, regenerating with the same source and benchmark should yield byte-identical review inputs and coordinator data (manifest included).
