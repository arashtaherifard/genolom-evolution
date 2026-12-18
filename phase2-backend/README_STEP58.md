# M8 Step58 — explicit source-unit lineage shadow and S3 escalation

The current engine carries metadata and keywords, not individual source-content
genes. Task Guide v4.2 requires an S3 report before comparative runs if more than
20% of children need inherited provenance. Steps52–57 showed 100% flagged births.

This **development-only** overlay makes a proposed source-bearing unit
representation explicit without changing the existing experiment. It extends
the development runners only in a shadow mixin. No existing files are replaced.
The actual Genome dataclass, selection, target computation, keyword operator,
legacy S3 marker, scoring, and prior results remain unchanged.

## Proposed representation (not approved)

A source unit is an immutable archived G0 row: stable ID `book-row:G0_LO_...`,
source page/row/type, SHA-256 of archived text, and proposed source bucket
from Step51/52. There are 298 such units. 176 have a proposed section or
chapter-introduction bucket, 122 have chapter-review-only provenance.
The chapter-review bucket is not a real ontology section and needs explicit
approval. The 10 introduction LOs also use chapter fallback but have a
known introduction section. Do not equate fallback with missing lineage.

The proposed sidecar is attached to each live LO (not a legacy genome field).
An independent immutable source-unit registry and per-LO transfer ledger
resolve the source unit IDs. Existing target plans still drive fitness.
Before generation, unit plans are frozen and checked against the existing
source/target plan; after generation the actual operator's source pointers
are checked. Exact source unit identity, not keyword or description matching,
determines transfers.

| Operator | Proposed transfer |
|---|---|
| mutation / keyword_mutation | keep the source parent's units |
| crossover | keep actual selected base parent's units (other parent contributes metadata) |
| fusion / composition | union of both/all parents, preserve component-to-unit snapshots |
| defusion / decomposition | selected original component's units only |

Unsupported source-replacement operations fail closed; this engine does not
have one. No descendant content is generated or realized. Successful
source-unit tracking does **not** establish content relevance or resolve S3
under the task guide without team acceptance of the representation.

## Usage

From phase2-backend in genolom-p2, after Step57 successfully evaluated the
sealed Step54 all8 and Step56 control outputs:

```bash
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m8_step58_source_unit_shadow.py' -v
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python scripts/M8_step58_source_unit_shadow.py --project-root "$PWD"
```

Defaults to the exact Step54 and Step56 inputs whose hashes are in the Step57
evaluation manifest. Custom prior paths: --all8-input, --controls-input,
--step57-manifest. Output must be a fresh directory outside inputs; default:
`outputs/m8_evaluation/step58_source_unit_shadow/fold_0_seed_42`.

Replays eight development variants plus three extra controls (raw_off,
uniform_off, uniform_on), excluding duplicate cap arms in the control suite.
Each uses the same fixed 500-attempt schedule, fold 0, seed 42. Every replay
compares full individuals, attempts, checkpoints and summaries with the
sealed past outputs. MAP-Elites archive histories/checkpoints and full G0
and Fitness Sharing snapshots are compared as well. Discrete outputs must
match exactly; floats may differ only by 1e-12 absolute/relative tolerance.
Inputs are hashed before/after. Output is sealed and written atomically.

## Outputs

* `source_units_PROPOSED.jsonl`: 298 source unit records.
* `<variant>/source_unit_transfers.jsonl` and
  `<variant>/predeclared_source_unit_plans.jsonl`: live evidence and exact
  pre-generation unit IDs, not inferred retrospectively.
* `provenance_by_variant.csv`: full-G0, emitted-child, final-active cohorts.
* `provenance_by_operator.csv`: emitted children by operator.
* `S3_ESCALATION_REPORT_EN.md`: decision request for Narges and Team 405.
* `manifest.json`: hashes, explicitly false comparison authorization and
  unchanged S3 classification.

## Decision gate

In the reference development replay all 1,762 emitted children (including
200 split children) have proposed source units with consistent transfer
evidence. All 1,762 are still legacy S3 flagged. This demonstrates feasibility,
not approval. A second non-equivalent diagnostic counts children with any
chapter-review root. Report both instead of relabeling these cases.

Send the escalation report to Narges before formal comparisons. The team
must approve/revise explicit source-unit representation and chapter-review
scope/section exception, and confirm the remaining Step51 choices in the
executable design freeze. The CS2023 crosswalk remains unreviewed and its
current results exploratory. Do not use any of these development results to
pick winners or tune the final protocol. This overlay neither authorizes
comparisons nor automatically communicates with the team.
