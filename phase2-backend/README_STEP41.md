# M7.3 — Step 41: shadow evidence evaluator (not an active gate)

## Provenance and scientific scope

This package is an **additive** overlay on verified M7.2 checkpoint `0af7099` (branch `milestone7.2-domain-keyword-mutation`). It adds one isolated module, one read-only audit script and tests. It **does not change** the evolutionary scheduler, selection, keywords, domain pool, G0, T_G0, fitness, proposal/rejection rates, source snapshots or original experiment outputs.

The evaluator exposes limited **lexical anchors** and coarse description-quality flags. Its semantic verdict is always `UNDETERMINED` and mutation decision always `UNCHANGED_SHADOW_ONLY`. Phrase absence is not evidence that a keyword is irrelevant. Phrase presence is not proof of semantic relevance.

`direct_g0_parent` means only that the immediate parent ID has the expected G0 prefix, NOT that the object's current content is an approved source. Placeholder and generic heading flags are incomplete heuristics; some unusable descriptions will not be flagged. The `shadow_event_evidence.csv` file includes hashed descriptions and event IDs but not the original description text.

## Install on your Mac

From `phase2-backend` on the confirmed M7.2 code checkout:

```bash
# Verify before branching:
git rev-parse --short HEAD            # expected: 0af7099
git branch --show-current              # expected: milestone7.2-domain-keyword-mutation
# New branch (avoid altering M7.2):
git switch -c milestone7.3-semantic-shadow
# Extract the ZIP from project root, e.g.
unzip -o ~/Downloads/M73_STEP41_Shadow_Evidence_Overlay.zip -d .
# Test only new module:
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m73_semantic_evidence.py' -v
# Regression tests:
PYTHONPATH=src python -m pytest -q
# Read-only audit of all three C logs:
PYTHONPATH=src python scripts/M73_step41_shadow_evidence.py --project-root "$PWD"
```

Expected: all ten new unit tests pass; the full regression suite remains green; the audit processes exactly 2,317 + 2,451 + 2,393 = 7,161 events, and writes under `outputs/m73_evaluation/step41_shadow_evidence/`:

- `shadow_event_evidence.csv` — event-level *advisory* observations;
- `shadow_evidence_summary.csv` — seed/action/description-quality/advisory counts;
- `shadow_manifest.json` — frozen reference identities and limitations.

The script fails closed on input seed mismatches, event ID duplicates, pool hash mismatches and input counts. The event logs are **not modified**. If tests fail due to different model/source structure, do not overwrite existing production modules; report the error.

The next design gate **after** this diagnostic run is choosing independent, available relevance evidence at generation-time. A true `SUPPORTED`/`UNSUPPORTED` decision is **not implemented** yet, and we must not describe this shadow evaluator as a semantic model or infer prospective acceptance rates from historical M7.2 edits.
