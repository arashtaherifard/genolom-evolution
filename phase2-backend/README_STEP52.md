# Step 52 — Corrected Book-ontology foundations (Task Guide v4.2)

**Status:** DEVELOPMENT FOUNDATION / SHADOW ONLY. Not the Task 1.1 design freeze, not a
V1–V8 comparison, and not an implementation of content generation. The original M7.2
operator, M7.3 semantic audits, CSO fitness and old selection scheduler are unchanged.

## Install and test

Start from the reviewed Step 51 source (snapshot HEAD `33085c2`, plus existing Step 50 files).
Create a separate development branch, extract the overlay with no overwrite, and run from
`phase2-backend` in the `genolom-p2` environment:

```bash
git switch -c milestone8-book-ontology-pilot
unzip -n ~/Downloads/GenoLOM_STEP52_Book_Foundation_Overlay.zip -d .
PYTHONPATH=src python -m unittest discover -s tests -p 'test_m8_step52_foundation.py' -v
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python scripts/M8_step52_foundation_smoke.py --project-root "$PWD"
```

The smoke refuses an existing output directory. For a repeat, pass a new `--output` PATH.
No repository input is modified by the script. It does not import the embedding model,
download anything, train a model, or use CS2023. Only the pre-existing Python environment
and actual frozen G0 workbook are needed.

## Implemented primitives

- Exact original October book ontology, split, label fixes and corrected v1.1 loader,
  checked against the prior audit SHA-256 values before use. The generated G0 source
  map is copied with LF line endings and pinned to the normalized byte hash. The
  six-file reference directory uses `-text` so checkout does not alter frozen bytes.
- G0 workbook SHA-256 and per-LO text SHA-256 verified; 298 archived keyword lists and
  all 894 audited per-LO/fold targets reproduced. Fold fitness/held-out counts are
  **819/419**, **836/402**, **832/406** after duplicate merging and exclusion.
- Per-LO target set is the union of fitness concepts introduced in each planned section;
  empty section targets fall back to their own chapter. The explicit chapter-review
  bucket is not falsely identified as a book section. Empty final targets are rejected.
  T never comes from keywords. Target source: section/chapter/mixed.
- Corrected matcher used separately for each keyword against both fold parts. Retain all
  distinct fitness IDs, count distinct unmatched literal keywords as FP, and log held-out
  matched IDs as neutral. A keyword matching both sides retains its fitness IDs and
  neutralizes its held-out IDs. No held-out reward. Raw F1 and capped F1 are both recorded.
- Capped F1: `2*TP / (|P| + min(|T|, K_eff))`. Proposed safe extension:
  `K_eff=max(7, |P|)` because the actual engine sometimes produces more than seven raw
  keywords and the matcher can map one keyword to multiple IDs. This keeps F1 bounded by 1
  rather than silently discarding IDs. With |P| <= 7 it is exactly rule F1c.
- Book graph score: original *formula* 0.5 Cohesion + 0.5 Dependence, using inverse
  shortest distances. Cohesion uses undirected broader, partOf, related. Dependence uses
  directed requires (dependent -> prerequisite), medium/high only, excludes the source
  generic-target flag and supplied builder's generic label list. Full graph traversal
  may pass held-out nodes, but held-out endpoints are neutral. Unmatched endpoints are
  isolated, including a singleton unknown (score zero; explicit change from old CSO
  singleton convention). Direct and transitive prerequisites can be queried; the edges
  are silver-standard hypotheses, not validated pedagogical prerequisites.
- Source-unit sidecar: base parent for mutation/crossover, union for fusion/composition,
  original component for defusion/decomposition. Reject unresolved IDs, wrong recovered
  parent, empty source or non-genome-only child. G0 has realized sections, children do not.
  No original source-linked gene exists: derived traces are all conservatively S3-flagged.
  This is proposed source-unit reconstruction, not the final per-gene mechanism.
- New target-blind K3 proposal: uniformly choose a feasible action and then uniformly
  choose an eligible keyword (ADD/REPLACE) and removable existing keyword as applicable.
  ADD requires fewer than 7 keywords; REMOVE requires more than 1, regardless of pool.
  If no feasible action, fail. Empty pool can still permit REMOVE per the later v4.2
  rule C, overriding conflicting earlier generic empty-pool language.
- Pool comes from unchanged G0 content's cached extraction (content_verified), or from
  planned source buckets (source_grounded). These tags are extraction provenance, not
  independent semantic verification. Pools are byte-pinned, identical over folds and
  variants, not built from T, score or ontology label targets. The archived full
  strict-syntactic row hits are unioned per bucket; this is a proposed substitute for a
  freshly extracted full section and requires design acceptance.
  The pure proposal returns one edit and provenance; no legacy behavior is activated.

## Verified smoke on the supplied snapshot

28 new unittest cases passed; Python pytest was unavailable in the build environment,
so rerun the full suite on the Mac (previously 279 tests, expected 307 if unchanged).
The exact vendor loader emits ResourceWarning under unittest for its original file-open
style; bytes deliberately preserved rather than patching its behavior.

| Item | Observed |
|---|---:|
| G0 | 298 |
| Original scheduler attempts (uniform, dummy score) | 500 |
| Children | 190 |
| Nonempty planned sections | 190/190 |
| Nonempty realized sections in children | 0/190 |
| S3 conservative flag | 190/190 (100%) |
| Missing legacy source-row field | 45/190 (23.7%) |
| Fold-scored rows, G0 + offspring | 1,464 |
| Hypothetical proposals | 488 |
| G0 section-target / chapter-target | 166 / 132, each fold |
| Undirected cohesion graph edges | 756 |
| Eligible directed requires edges | 1,482 |

G0 feasibility: 215 no action, 78 REMOVE only, 5 REPLACE/REMOVE.
All 190 unrealized children had at least one feasible source-pool edit in this smoke.
These are **proposal availability**, not accepted mutations or improvements in fitness.
The old weights were mutation .35, crossover .35, fusion .10, defusion .05,
composition .10, decomposition .05. All six operators occurred in this smoke.
Each child was only inspected after the old scheduler created it; scores and proposed
edits were never fed back to the scheduler. The smoke is not the new no-selection control.

## Outputs (local, do not commit generated outputs)

`outputs/m8_evaluation/step52_foundation/`:
- `foundation_summary.json`: hashes, counts, flags, operator attempts, notes.
- `provenance.csv`: roots, planned/realized sections, S3 and old source-row flag.
- `shadow_scores.csv`: targets, raw/capped F1, TP/FP/FN, neutral/unmatched counts,
  effective cap, cohesion/dependence, original-formula-on-Book score, hypothetical
  proposal scores. Not held-out performance and not educational quality.
- `shadow_keyword_proposals.csv`: one fold-independent shadow action per LO,
  feasibility, origin, before/after keywords and failure reason.

## Freeze blockers and next integration

1. **Report S3 to the project coordinator before comparative runs**, as required by
   rule H (>20%). 100% is the conservative no-native-gene-link flag; 23.7% is the
   distinct missing legacy row statistic, not the S3 rate. Proposed source-unit tracking
   succeeds on all children but cannot be used to claim exact gene-level provenance.
   Freeze requires acceptance of this representation or an explicit source-gene model.
2. Agree on the archived-row pool substitute, chapter review/intro fallback and the
   K_eff extension, plus the composition envelope (currently first component's
   genome only; proposed child-level union requires integration without breaking
   original component snapshots). Source-gene replacement is not available in the
   existing engine; it must recompute target if introduced later.
3. Integrate the new source-aware keyword proposal and provenance/target validation
   *before accepting* offspring in a separate runner, persist every keyword's
   origin, and implement paired selection on Book scores, fixed-snapshot Fitness
   Sharing and MAP-Elites. For matched six-operator frequencies, proposed 5% keyword
   slot versus 5% no-op slot (same scaled six rates, confirm before main runs).
4. Implement common metrics, the raw-F1 sensitivity, uniform/no-selection control,
   complete attempt logs, and CS2023 evaluator (exact October reference and
   crosswalk needed). Pilot all variants before 120/80/48 comparison runs.
5. The experiment is genome-only. No claim about actual new educational content
   or independent human-reviewed semantics is justified.

The historical M7.2/M7.3 results remain separate.
