# Step 56 — Uniform parent control and raw-F1 sensitivity (development only)

Install after Step55 is committed. This overlay adds five files only. It
runs entirely locally from fixed inputs and compares one development seed.
S3 still exceeds the Task Guide threshold. No final comparison, CS2023,
content generation, or human validation is claimed.

```bash
unzip -n ~/Downloads/GenoLOM_STEP56_Controls_Development_Overlay.zip -d .
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m8_step56_controls_development.py' -v
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python scripts/M8_step56_controls_development.py --project-root "$PWD"
```

By default uses the completed Step54 input under
outputs/m8_evaluation/step54_development/fold_0_seed_42_all8. Each of the two
cap variants is rerun and checked against the exact attempt, individual and
checkpoint ledgers. This confirms the same operators/schedule/targets and
legacy lifecycle remain in effect. Output:
outputs/m8_evaluation/step56_development/fold_0_seed_42_controls.
Options --seed, --reference-run, --output support additional development
runs; a matching Step54 reference is required on the CLI. Never overwrite.

## Protocol

All five modes start with the same 298 G0 individuals on fold 0, with 5
generations of 100 attempts, a common pre-drawn schedule and independent
event seeds. The seed 42 schedule has 19 keyword slots; off variants
consume these slots as no-op. Use the same six historical operators with
the same operator settings, predeclared targets, validation and
source-grounded keyword rules as Step53.

| Mode | Parent selection | Keyword mutation |
|---|---|---|
| cap_off | Capped F1 | Off |
| cap_on | Capped F1 | On |
| raw_off | Raw F1 | Off |
| uniform_off | Uniform eligible IDs | Off |
| uniform_on | Uniform eligible IDs | On |

Uniform control implements Task Guide v4.2 rule G without a score-derived
ranking or weighting. Eligible IDs are sorted by ID (not by fitness);
successive draws are uniform without replacement within multi-parent
attempts. Every eligible individual, including zero-quality individuals,
has unit weight. Eligibility retains the same age, operator-specific,
structural and participation constraints, and consumes unavailable or
failed attempts. Parent draws record unit weights and conditional
probabilities; the measured capped F1 is separately logged. All valid
offspring are admitted at the generation boundary regardless of measured
fitness. Invalid/failed offspring are not admitted. No quality-dependent
pruning or archive is applied.

**Proposed interpretation:** retain legacy longevity/perish and age rules
exactly, as these are not directly fitness-based and removing them would
change an additional factor. Survival may still depend on successful
participation, including indirectly on operator success; this is a
uniform-parent control, not a population that accumulates all offspring
forever. If the coordinator intends no mortality, specify and implement
that separately before freeze. The legacy configuration's
selection.strategy is retained for base-runner validation; effective
uniform policy is explicitly recorded in m8_step56.effective_run and
actual ledger. No call to the fitness-proportionate selector occurs in
uniform variants.

Raw sensitivity changes only the selection score from capped to raw F1
relative to cap_off. Both use KW-off. All modes compute both raw and
capped F1, graph and other Step55 metrics. The post-run evaluation is
separate and all five ledgers are sealed before any held-out scoring.
The same shared Step55 metric functions are called on reloaded records;
no changes to Step55, previous selection modes, or fitness formulas.

## Engineering check (fold 0, seed 42)

| Mode | Valid children | KW children / attempts | Final active | Unique genomes | Mean raw F1 | Mean capped F1 | Covered concepts | Population held-out F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| cap_off | 173 | 0 / 0 | 227 | 162 | .1638 | .2976 | 21 | .03965 |
| cap_on | 195 | 11 / 19 | 243 | 167 | .1616 | .2929 | 21 | .03991 |
| raw_off | 172 | 0 / 0 | 215 | 157 | .2041 | .3001 | 27 | .04846 |
| uniform_off | 165 | 0 / 0 | 221 | 168 | .0591 | .0989 | 22 | .02991 |
| uniform_on | 174 | 10 / 19 | 235 | 192 | .0642 | .1015 | 25 | .04211 |

Both cap variants exactly reproduce Step54 in the supplied test source.
All descendants remain S3-flagged. G0 mean raw/capped F1 are .0488/.0817.
G0 is 55.7% section targets and 44.3% chapter fallback. Final cap_off is
41.9% section / 48.9% chapter / 9.3% mixed, versus raw_off 65.6% section /
24.7% chapter / 9.8% mixed. This demonstrates that target-size selection
behavior must be inspected; not evidence to choose a final method or
tune on held-out outcomes. Single seed, differences are descriptive
only and retain legacy survival. The full guide calls for five seeds for
the paired no-selection control (10 runs); defer those until protocol
freeze and comparison authorization. Raw sensitivity here is preliminary.

## Outputs

* summary.json, manifest.json: status, reference/code hashes, exact matched
  cap reproduction, input run hashes and sealed pre-evaluation ledgers.
* For each mode: summary.json, attempts.jsonl, individuals.jsonl,
  checkpoints.json, config_resolved.yaml.
* checkpoint_metrics.csv, final_metrics.csv: shared Book metrics at
  checkpoints, including mean per-LO F1, coverage, population F1, entropy
  and Hamming.
* section_and_target_source_metrics.csv: section memberships (not mutually
  exclusive), section/chapter/mixed target source groups, initial count and
  proportions, final/current counts, raw F1, survival of original G0 cohort.
* paired_development_differences.csv: A minus B, descriptive contrasts
  for uniform-on vs uniform-off, cap-off vs uniform-off, cap-on vs
  uniform-on, raw-off vs cap-off.
* posthoc_metrics.json: complete nested Step55 population measures.

No files inside the reference-run output are changed. Only fresh output
paths are accepted; data are atomically published after all checks.
The supplied ontology loader may emit unchanged ResourceWarnings under
unittest. This is not a failure.

## Remaining

Need correct October 2026 CS2023 ontology/crosswalk, independently frozen
topic scope and mapping decisions; S3 escalation with coordinator;
approval for source pool, cap, composition, archive and other draft
policies; final run configuration and actual pilot/freeze; then multi-seed
runs and independent evaluation. Genome-only labels cannot validate
educational content.
