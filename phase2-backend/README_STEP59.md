# Step 59 — supervisor-approved M8 final genome-only comparison

**Scope:** the corrected book-ontology experiment, not content generation. The
supervisor's 20 December 2026 response accepts the design, with the corrections
below. Historical M7.2/M7.3 and Steps 52–58 remain intact.

## Decisions implemented

- Source-bearing unit = immutable archived G0 row ID and text hash, as approved
  after the Task 1.1 audit. Every child has a predeclared transfer and independently
  checked component identity. Mutation keeps units, Fusion/Composition union
  units, Defusion/Decomposition recover the original component, Crossover takes the
  base parent's keywords and description while using both parents' metadata.
  Both direct parent IDs remain logged. Current Crossover does **not** transfer
  concept-bearing genes from the other parent. The new guard fails closed if that
  changes (future operator needs a predeclared dual-source rule). S3 is no longer
  blanket-assigned to traceable children. Historical S3 remains separately logged.
  Missing/contradictory unit identity is an integrity error; no source is invented.
  No untraceable child was observed in the revised pilot. A future unsupported
  source-bearing operator requires a new explicit fallback/flag implementation and
  supervisor review; no unsupported transfer is silently treated as traceable.
- 122 chapter-review and 10 introduction G0 rows use **masked chapter targets**.
  The 166 other roots have section targets; source classification separately records
  section/chapter/mixed/untraceable. All evolved content remains unrealized.
- Capped F1 already used K_eff=max(7, |P|); new explicit TP=P=T=10 test confirms 1.
  Raw F1, keyword count, prediction count (mapped fitness IDs plus distinct unmatched
  strings, heldout-only neutral), target source, and provenance are logged at all
  checkpoints. Keywords may exceed seven after structural combination; no artificial
  truncation. Report raw and capped together.
- Source pools are frozen from the archived original extraction, including
  the five rows with >7 extracted hits. Per-bucket hashes and complete input hashes
  in Manifest. Section pools are not target lists and do not use folds or scores.
- Historical CS2023 anomaly independently reproduced from actual final active IDs,
  evolved genomes and keyword-only projection; all 16 variant/policy scores and
  topic-ID sets equal Step57. Empty keywords yield zero; perturbing LO targets does
  not change the projection. V6 loss in the broad lexical policy corresponds to
  the disappearance of computer hardware, mapped to 24 distinct target topics
  that were not otherwise supported. Multiword-only sensitivity unchanged.
  CS2023 is exploratory, not independent curricular validation or selection input.
- Book requires edges are labeled Definitional Dependency, not pedagogical
  prerequisite. A genuinely independent two-human review is outstanding. Review
  packet includes 100 distinct sampled requires relations, source evidence, two
  blinded files, a private stratification ledger, and agreement calculator.
  No AI-only labels are substituted for independent humans.
- 120 main runs (8 variants × 3 folds × 5 seeds) and 30 Uniform controls
  (KW off/on × 3 folds × 5 seeds). Option --design 80 reduces ONLY main on
  variants to fold 0, preserving all 30 controls. Every run has exactly 500
  attempts in five 100-attempt generations. Failed/no-op events consume budget.
  All six original operator rates are unchanged across methods, with matched
  5% keyword/no-op slots. Main variants use original formula on Book, capped F1,
  Fitness Sharing and MAP-Elites each off/on. Uniform retains legacy survival;
  MAP-Elites uses archive incumbency instead.
- MAP archive occupancy reported; 100 fixed-seed, equal-size subsamples per
  fold/seed/KW matched pair against graph/cap/sharing/uniform, within-block
  average (not 100 independent experiments). Full-population metrics retained.
- Both complete-fold and Chapter-1 masked held-out F1, plus direct-edge and
  no-direct-edge results. Known IDs outside a scoped evaluation are neutral,
  distinct wholly unmatched strings are false positives (same policy as Step55).
  Heldout measures near transfer, not hidden, unseen concept generalization.
- Raw-F1 selection sensitivity remains a separate single pilot.
  Posthoc metrics include per-method summary, paired differences, Uniform
  interaction and target-source/group metrics.

## Apply on Mac

From phase2-backend on milestone8-book-ontology-pilot, after Steps 52–58:

```bash
unzip -n ~/Downloads/GenoLOM_STEP59_Frozen_Comparison_Overlay.zip -d .
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m8_step59_frozen.py' -v
PYTHONPATH=src python -m pytest -q
```

Commit only explicit Step58 and Step59 files if not already committed. The pure
historical implementations remain unchanged. Old untracked M72/M73 files are not
part of this commit.

```bash
git add README_STEP58.md scripts/M8_step58_source_unit_shadow.py \
  src/genolom_evolution/book_experiments/source_unit_shadow.py \
  tests/test_m8_step58_source_unit_shadow.py \
  README_STEP59.md configs/m8_step59_final.yaml \
  scripts/M8_step59_final.py scripts/M8_step59_cs_audit.py scripts/M8_step59_review.py \
  src/genolom_evolution/book_experiments/frozen_runner.py \
  src/genolom_evolution/book_experiments/frozen_evaluation.py tests/test_m8_step59_frozen.py
git --no-pager diff --cached --check &&
git commit -m "Freeze supervisor-approved M8 genome-only comparison protocol" &&
git push origin milestone8-book-ontology-pilot
```

Prepare the actual-machine freeze. This rechecks source hashes, target masks, pools,
Task 1.1, historical CS2023 anomaly and all eleven pilot variants (raw included).
For eight main variants, actual genome/parent/attempt identities and active
membership must reproduce the sealed Step54 historical pilot. It prints conservative
runtime estimates for 120+30 and 80+30, and writes the resolved Config and Manifest.
Do not change any source/config/data after freeze; use a fresh freeze directory if
a deliberate protocol correction is necessary. No results are overwritten.

```bash
PYTHONPATH=src python scripts/M8_step59_final.py prepare --project-root "$PWD"
```

If pilot PASS and time fits, the **same** frozen configuration runs all 150, then
scores held-out/CS2023 after every run output is sealed. This is approved genome-only
experimental scope, not an educational-quality claim.

```bash
PYTHONPATH=src python scripts/M8_step59_final.py execute --project-root "$PWD" &&
PYTHONPATH=src python scripts/M8_step59_final.py analyze --project-root "$PWD"
```

If deadline constraints require 80 main, prepare an explicitly new config/manifest:
`--design 80 --freeze outputs/m8_evaluation/step59_freeze_80` (and pass that same
--freeze to execute/analyze with fresh --runs/--analysis paths). Do not choose 80 or
120 based on observed held-out/CS2023 scores.

Outputs at outputs/m8_evaluation:
- step59_freeze/config_resolved.yaml, manifest.json, TASK11_FINAL_AUDIT.json,
  pilot_times.csv, cs_audit/, requires_review/, pilot/.
- step59_comparison_runs/: fold/seed/variant, actual individuals/attempts/active IDs,
  unit transfers/predeclared plans, per-run config and seal, MAP archive histories
  plus archive.csv and share weights. Root manifest seals full matrix.
- step59_analysis/: checkpoint_metrics.csv, final_metrics.csv, method_summary.csv,
  per_lo_checkpoint_sizes_and_scores.csv, target_groups.csv, source_bucket_metrics.csv,
  birth_provenance.csv, map_equal_size.csv, paired_differences.csv, paired_summary.csv,
  raw_f1_sensitivity_pilot.csv, uniform_interactions.csv, cs2023_exploratory.csv,
  analysis_manifest.json.

Run reviewer agreement ONLY when two genuine independent humans have completed their
files:
```bash
PYTHONPATH=src python scripts/M8_step59_review.py A_completed.csv B_completed.csv --out agreement.json
```
The tool records declared reviewer provenance; it cannot authenticate reviewers.
No content generation, MiniLM gate, educational prerequisite validation or human
CS2023 crosswalk validation is claimed here.

Note: older supplier loader emits harmless ResourceWarning about file handles in
unittest mode; the pinned, hashed loader was not modified.

The wrapper validates existing development engine adapter configs for compatibility,
while the separate outer resolved Config and Manifest define the formal protocol.
The wrapper fails closed on any frozen code/data/output hash mismatch.
