# Step 54 — Fitness Sharing and MAP-Elites (development only)

Install on the milestone8-book-ontology-pilot branch after Step 53 is committed.
This overlay adds six files and does not replace existing modules. All modes
remain genome-only. No model download, network use or content generation.
This is a technical development check, **not** the final pilot or design freeze.

## Install and execute

```bash
unzip -n ~/Downloads/GenoLOM_STEP54_Diversity_Development_Overlay.zip -d .
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m8_step54_diversity_development.py' -v
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python scripts/M8_step54_diversity_development.py --project-root "$PWD"
```

The default executes four new modes, each starting from the same 298 G0 LOs,
fold 0, seed 42, five generations of 100 attempts. To execute all eight
development modes, append `--variant all8` to the last command (4,000 attempts
total). Individual variants, folds 0/1/2, other seeds and alternative
`--output` paths are supported. Existing output directories are never overwritten.

## Selection modes

| Mode family | Selection | Keyword slot off / on |
|---|---|---|
| graph | Original Cohesion/Dependence formula on book ontology | Matched no-op / source-grounded mutation |
| cap | Capped per-LO F1 | Same |
| sharing | Fitness Sharing applied to capped F1 | Same |
| map | MAP-Elites with capped F1 as cell quality | Same |

All eight use the identical pre-drawn slot sequence for a given seed (19 keyword
slots out of 500 for seed 42). Historical operator relative rates are retained
in the other slots, and failed or unavailable attempts consume the budget.
These are development counterparts of V1–V8, not frozen experiment conditions.

### Fitness Sharing

At the start of each generation count active LOs in groups defined by
(planned source section, learning resource type). A multi-section LO belongs
once to each distinct group. Its selection weight is capped F1 divided by the
arithmetic mean of the sizes of its groups. Freeze the population snapshot
and weights for the generation, and use these weights in the actual legacy
fitness-proportionate parent selector. All-zero eligible weights fall back
to uniform. The original population lifecycle and eligibility are retained.
Log raw F1, capped F1 and sharing-adjusted selection weights separately.
The original Step 52/53 provenance and source-pool policies are unchanged.

### MAP-Elites

An archive cell is the pair (learning resource type, interactivity level).
The current validator admits 100 such combinations (20 by 5). This is
the descriptor-domain denominator, not proof all cells are reachable.
Initialize by offering all 298 G0 candidates in deterministic source order.
Empty cells accept valid candidates; occupied cells replace their incumbent
only if the candidate's capped F1 is strictly higher. Exact ties keep the
incumbent, irrespective of raw F1. Thus the conceptual acceptance sequence
A, B, B, B is verified by tests for improving, tied and inferior candidates.

Select uniformly from eligible occupied cells, without replacement where
multiple parents are required. Offer each valid child to its archive
immediately. Rejected candidates remain in historical records, not in the
active selection pool. Archive incumbency replaces legacy longevity-based
survival in these modes. Preserve the existing maturity and per-generation
participation restrictions, plus operator-specific eligibility. This last
choice is provisional: it can reduce throughput with small archives and
must be accepted before final comparisons. No source-gene attribution is
invented. Every descendant remains unrealized and S3-flagged.

## Validation with the supplied source snapshot

55 Step52–54 unit tests passed (28 + 13 + 14). Full Mac suite expected 334
tests after adding Step54 to the previously confirmed 320. Full pytest was
not available in the build environment. The original ontology loader may
emit ResourceWarnings when run under unittest.

| Mode | Attempts | Valid children | KW children / attempts | Final active | Unique genomes | Mean raw F1 | Mean capped F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| graph_off | 500 | 174 | 0 / 0 | 226 | 136 | .1142 | .2025 |
| graph_on | 500 | 182 | 8 / 19 | 233 | 141 | .1111 | .2035 |
| cap_off | 500 | 173 | 0 / 0 | 227 | 162 | .1638 | .2976 |
| cap_on | 500 | 195 | 11 / 19 | 243 | 167 | .1616 | .2929 |
| sharing_off | 500 | 173 | 0 / 0 | 210 | 140 | .1531 | .2714 |
| sharing_on | 500 | 204 | 17 / 19 | 240 | 162 | .1484 | .2600 |
| map_off | 500 | 67 | 0 / 0 | 21 | 21 | .2278 | .4723 |
| map_on | 500 | 83 | 15 / 19 | 18 | 18 | .2247 | .4462 |

MAP initial occupancy is nine cells in each mode; final occupancy is
21/100 and 18/100 respectively. Valid children are archive candidates, not
necessarily accepted elites. MAP-off had 245 unavailable slots, MAP-on
236; neither produced a successful fusion or defusion in this seed, and
only MAP-off produced decomposition children. All six operators are still
scheduled. The archive modes use a distinct active-population denominator;
their mean F1 or unique share must not be interpreted as directly comparable
to the other modes' active-population quality/diversity. Single seed, short
development runs demonstrate mechanics, not efficacy/generalization.
These F1 scores are fitness-side per-LO scores, not held-out or CS2023 scores.

## Output

Default: `outputs/m8_evaluation/step54_development/fold_0_seed_42_all/`.
All-eight mode uses suffix `all8`. Root summary and manifest report matched
slots, G0/reference hashes, code hashes and Git HEAD. Per-mode files:
summary.json, attempts.jsonl, individuals.jsonl, checkpoints.json,
config_resolved.yaml. Sharing modes also have sharing_snapshots.json.
MAP modes additionally have archive.csv (descriptor, incumbent ID, raw
and capped F1, creation attempt/generation, parent IDs),
archive_history.jsonl (all offers), archive_checkpoints.json,
full_g0_checkpoint.json, and eligible_cells.json. Outputs are published only
after successful completion, and should not be committed.

## Remaining gates

The S3 escalation remains unresolved (all descendants flagged). The proposed
archived-row pools, source mapping, fallback, effective cap, composition,
matched slots, sharing snapshot and MAP eligibility/survival policy require
confirmation before freezing experiments. Final held-out and CS2023
evaluators, common population/quality/diversity reporting, no-selection
control, raw-F1 sensitivity pilot, timings and multi-seed comparisons remain.
No generated content or independent human verification is claimed.
Keep historical M7.2/M7.3 results separate.
