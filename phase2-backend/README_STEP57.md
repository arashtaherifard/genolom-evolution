# M8 Step 57 — CS2023 topic projection (development only)

This overlay adds a post-run evaluator to the Step 56 checkpoint
(`6973919`). It does **not** import into selection, modify the six operators,
change keyword mutation, generate content, or authorize comparison runs.
S3 source-provenance escalation remains unresolved. The original CSO-based
M7.2/M7.3 results remain separate.

## Reference audit

The supplied October 23 book-to-CS2023 crosswalk and CS2023 ontology were
checked against the existing repaired Book reference. The shipped
`data/m8_cs2023_reference/` files are copies of the user's inputs, with CRLF
normalized to LF only; original and normalized SHA-256 values are recorded in
`source_hashes.json` and the evaluator pins the normalized reference files.
The original supplied crosswalk report is included.

* CS2023: 17 knowledge areas, 166 units, 2,631 topics, 1,347 outcomes.
* Crosswalk: 2,452 candidate pairs, 1,902 single-word and 550 multi-word.
  All 2,452 expert review fields are blank. All 2,631 topic review fields
  are blank. This is not an expert-validated semantic crosswalk.
* Scope: existing Chapter 1 G0, all tiers and topic levels of PDC, OS,
  SF, AL, SDF, SEC, AR, FPL (the eight previously specified well-covered
  areas in the supplied report). Canonicalize duplicate Book IDs using
  the existing v1.1 fixes; exclude non-target artifacts.
* In scope across all Book chapters: 1,372 distinct canonical pairs.
  Chapter 1 candidate targets: 114 pairs, 8 canonical Book concepts,
  105 unique CS2023 topic IDs. Only 11 of those IDs have a multi-word
  Chapter 1 mapping. This is a candidate target list, **not** a reviewed
  curriculum scope.

The scope is prepared using reference data only, before reading any run
outputs in this evaluator. Because the historical developmental runs already
exist, this is a pre-scoring freeze, not a prospective pre-run preregistration.

## Run locally

From the phase2-backend root, in `genolom-p2`:

```bash
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m8_step57_cs2023_evaluation.py' -v
PYTHONPATH=src python -m pytest -q

PYTHONPATH=src python scripts/M8_step57_cs2023_evaluation.py \
  --project-root "$PWD" --prepare

PYTHONPATH=src python scripts/M8_step57_cs2023_evaluation.py \
  --project-root "$PWD" --evaluate
```

Preparation is deliberately separate from scoring. The output directories
must be fresh; use `--scope` and `--output` to create a different named
scope/run if needed, rather than overwriting old evidence.

Defaults:
* scope: `outputs/m8_evaluation/step57_cs2023_scope`
* all-eight input: `outputs/m8_evaluation/step54_development/fold_0_seed_42_all8`
* Step55 manifest: `outputs/m8_evaluation/step55_book_evaluation/fold_0_seed_42_all8/evaluation_manifest.json`
* control input: `outputs/m8_evaluation/step56_development/fold_0_seed_42_controls`
* output: `outputs/m8_evaluation/step57_cs2023_evaluation/fold_0_seed_42`

If the Step55 manifest has not been produced, first run
`PYTHONPATH=src python scripts/M8_step55_book_evaluation.py --project-root "$PWD"`
(with a fresh output if necessary). Custom prior locations can be supplied
with `--all8-input`, `--step55-manifest`, and `--controls-input`.

## Metric and checks

For each checkpoint (and full G0), form the union of distinct raw keyword
strings across the active population. Match each phrase to canonical Book
IDs using the corrected full-reference matching rule, independent of fold,
then project through the fixed crosswalk into unique CS2023 topic IDs P.
The same fixed target set T of 105 candidate topic IDs is used for both
lexical policies:
* `all_candidates`: all lexical candidate pairs in the eight areas.
* `multiword_only`: restrict prediction mapping to multi-word pairs, keep
  the denominator/target IDs fixed as a sensitivity check. Its attainable
  recall may be lower because the target set includes single-word mappings.

Topic-level TP = |P intersect T|; FP = |P minus T|; FN = |T minus P|.
Report precision, recall and F1. Empty predictions give undefined precision,
zero recall and F1 (nonempty T required). Unmapped keywords are **not**
additional topic IDs/FP; report them separately with distinct keyword/
concept mapping rates, unmatched Book keywords, out-of-area-only keywords,
multi-destination keywords, and the actual predicted topic IDs. Multiple
destinations are a diagnostic, not a semantic adjudication. There is no
direct keyword-to-CS2023 topic matcher bypassing the crosswalk.

The Step55 run-file seal and Step56 pre-heldout seal are verified. Each
genome and its stored Book scoring are rechecked with the Step55 evaluator.
G0, budgets, slot schedules, creation ledger, checkpoint identities,
repeated cap arms and reference hashes are checked. Full G0 is distinct
from the MAP initial archive. Duplicate cap arms in the control suite
remain labelled as repetitions, not independent samples. Inputs are
fingerprinted before/after, and no existing output is overwritten.

Outputs:
* scope manifest, proposed target list, candidate audit, review templates;
* checkpoint and final metrics CSVs, per-policy topic/keyword diagnostics;
* evaluation manifest with reference, scope, code and run-file hashes.

This is `LEXICAL_EXPLORATORY_ONLY`: the same crosswalk defines both targets
and mapping, so the resulting F1 is not independent validation. No primary
CS2023 semantic score is authorized. It is not a measurement of educational
content or learning outcomes, and no metric from these outputs may select
or tune a variant for the final experiment.

## Reviewed-development pathway (optional, not executed)

The future reviewed pathway requires BOTH an explicitly approved independent
Chapter 1 target ID list within the eight areas and a complete review of
the frozen in-area candidate pair list. Copy the templates out of the
frozen scope; do not edit the sealed files. Every pair must have a
relationship (exact/equivalent/broader/narrower/ambiguous), a decision
(APPROVED/REJECTED), nonempty evidence, reviewer identity and provenance
(AI_ONLY, OWNER_APPROVED, HUMAN_EXPERT). Rejected/broader/narrower/ambiguous
pairs do not contribute to the reviewed exact/equivalent score; the review
audit reports the counts separately. An empty approved exact/equivalent
mapping or empty approved target set is rejected.

```bash
PYTHONPATH=src python scripts/M8_step57_cs2023_evaluation.py \
  --project-root "$PWD" --prepare \
  --scope outputs/m8_evaluation/step57_reviewed_scope \
  --reviewed-mapping /path/to/complete_review.csv \
  --reviewed-scope /path/to/approved_target_scope.json
PYTHONPATH=src python scripts/M8_step57_cs2023_evaluation.py \
  --project-root "$PWD" --evaluate \
  --scope outputs/m8_evaluation/step57_reviewed_scope \
  --output outputs/m8_evaluation/step57_reviewed_development
```

The evaluator records declared approval provenance, does not independently
authenticate reviewers, and never treats AI-only review as independent
human validation. It cannot certify that a reviewed scope was constructed
without access to prior results. Even a reviewed output is developmental;
final comparison requires the provenance escalation, approved protocol,
relevant input review, and a prospective freeze on untouched evaluation
data if these results inform design changes.
