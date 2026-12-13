# M7.3 — Step 43: source-grounded evidence audit + semantic adjudication contract

**Status: tested additive shadow-only checkpoint, not a deployed semantic classifier or a mutation gate.**

Base checkpoint: `527b5cb` on `milestone7.3-semantic-shadow`. Earlier M7.2 scientific checkpoint: `0af7099`.

## Why this step?

Step 41 showed that inherited description proxies are insufficient for a true relevance decision. Step 43 separates **available evidence** from **a semantic verdict**. Both files and tests are additive. No scheduler, fitness, mutation behavior, approved 27-concept pool, original G0/T_G0, source experiments, or RNG stream is altered.

### New files

- `src/genolom_evolution/evolution/semantic_relevance.py`: versioned tri-state **adjudication interface**, not a trained model. A final `SUPPORTED`/`UNSUPPORTED` verdict requires exactly two concordant self-reported human reviews on evidence separately verified to represent **current realized content**. AI-only reviews, generic inherited descriptions and G0 source alone always return `INSUFFICIENT_EVIDENCE`. All cases report `UNCHANGED_SHADOW_ONLY`.
- `scripts/M73_step43_direct_g0_source_audit.py`: read-only audit of events whose *immediate parent* is a G0 LO. Compares full-phrase anchors in the original G0 source excerpt against anchors in inherited target descriptions. Both are **lexical observations only**, never relevance judgments.
- `reviews/m73_evidence/chapter1_source_evidence.csv`: a copy of the user's provided 298-row G0 chapter-1 source crosswalk, SHA-256 `4443cb3b07c0ff1af175654b9a5395b0d2f11c58bd266302e3b110c2c67176ea`. Bundled to avoid assuming an uncommitted local file exists. It is not a newly created source of truth or a modification of `data/generation_0.xlsx`.
- Two unit-test modules testing the abstention contract, evidence hashing, source integrity, and lexical handling.

## Installation and tests

From the `phase2-backend` root on the existing M7.3 branch:

```bash
git branch --show-current
git rev-parse --short HEAD
# Expected milestone7.3-semantic-shadow / 527b5cb (before installation)
unzip -o ~/Downloads/M73_STEP43_Evidence_and_Adjudication_Overlay.zip -d .
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m73_semantic_relevance.py' -v
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m73_direct_g0_source_audit.py' -v
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python scripts/M73_step43_direct_g0_source_audit.py --project-root "$PWD"
```

Expected new tests: **21**; full suite should now contain **221 tests**, assuming the previously verified 200 remain unchanged. The full suite must be checked on the actual Mac checkout (the distributed overlay does not include that complete checkout).

Expected audit: **7,161** mutation events processed, **306** direct G0 parent events (98 + 109 + 99). Reports are under `outputs/m73_evaluation/step43_direct_g0_source/`:

- `direct_g0_anchor_events.csv` — hashes and lexical anchors only, no raw source excerpts;
- `direct_g0_anchor_summary.csv` — summary by seed and action;
- `audit_manifest.json` — frozen inputs, counters, limitations.

No existing experiment output is modified. The source CSV hash and approved pool hash are checked; the run ID, seed and G50 completion are checked. The auditor refuses unexpected event and parent counts. `git status --short` should show only the expected new files plus the previously present untracked materials; do not stage old installers.

## Important interpretation

Direct `G0_LO_...` parentage is NOT proof that the G0 excerpt is identical to the offspring's realized content. A phrase match is not semantic entailment; phrase absence is not semantic irrelevance. Even an expert label against a description proxy is not automatically a label about generated educational content. Current M7.2 runs are overwhelmingly genome-only and lack realized content.

The tri-state interface deliberately does not convert an AI-only Step-37 score into human truth. Its provisional comparisons can guide later study design but cannot validate semantic accuracy. `provenance_verified=True` and `reviewer_kind='HUMAN'` are caller assertions and must be enforced/audited by a separate study process; the function cannot independently verify reviewer identity or source provenance.

## Next checkpoint

Review the cross-seed direct-source anchors and sample *realized content* with stable provenance. Specify an independently evaluated semantic model (e.g. pinned local embedding/NLI model with a separate calibration set) and abstention policy. Test it on independently reviewed cases; only then consider a semantic mutation gate and matched rejection/no-op controls. Never fit thresholds and claim validation on the same 81 provisional AI-reviewed cases.
