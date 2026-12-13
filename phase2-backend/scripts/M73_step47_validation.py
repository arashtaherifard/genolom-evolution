#!/usr/bin/env python3
"""M7.3 Step 47: source-held-out, blinded relevance evaluation preparation.

Read-only with respect to frozen G0, M7.2 runs and Step 45 benchmarks.
No automatic semantic labels, no mutation decisions or similarity thresholds.
Only standard-library dependencies. Run under genolom-p2.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

SOURCE_SHA = "3b65bb0785d6c85023ce42501746948ff54cee317b84a583b6c2da9561d95953"
POOL_SHA = "06abf5a555e51fb56da316f2ecf457b83189f2f455b5655f33f1be3804186bbb"
EXPECTED_MODEL_SHA = "f9283d89305d4e142fce36aa7e5eb89909568d77aee1dd2b58bdd2c0664f5127"
ACTIONS = ("REMOVE", "ADD", "REPLACE")  # Scarce source families first
QUOTAS = {"REMOVE": 30, "ADD": 30, "REPLACE": 30}
REVIEW_FIELDS = ["case_id", "source_type", "source_excerpt", "candidate_keyword", "relevance_label", "confidence_1_to_3", "evidence_quote", "notes"]
COORD_FIELDS = ["case_id", "split", "source_family_sha256", "source_sha256", "parent_g0_id", "seed", "generation", "event_id", "action", "role", "keyword", "source_type", "source_page", "cosine_max", "lexical_anchor", "evidence_quality", "source_excerpt_sha256", "review_content_sha256"]
LABELS = {"SUPPORTED", "UNSUPPORTED", "AMBIGUOUS", "INSUFFICIENT_SOURCE"}
SALT = "genolom-m73-step47-source-group-v1"


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def safe_csv_cell(value: object) -> str:
    s = str(value)
    if s.lstrip().startswith(("=", "+", "-", "@")) and not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", s.strip()):
        return "'" + s
    return s


def csv_out(path: Path, fields: list[str], rows: list[dict]):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({f: safe_csv_cell(row.get(f, "")) for f in fields})


def csv_in(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def read_inputs(root: Path):
    source_path = root / "reviews/m73_evidence/chapter1_source_evidence.csv"
    benchmark_dir = root / "outputs/m73_evaluation/step45_semantic_similarity_shadow"
    benchmark_path = benchmark_dir / "direct_g0_semantic_similarity_SHADOW.csv"
    manifest_path = benchmark_dir / "benchmark_manifest.json"
    data = source_path.read_bytes()
    if b"\r" in data.replace(b"\r\n", b""):
        raise ValueError("Standalone carriage-return in source data")
    if digest(data.replace(b"\r\n", b"\n")) != SOURCE_SHA:
        raise ValueError("Frozen normalized G0 source checksum differs")
    source_rows = csv_in(source_path)
    if len(source_rows) != 298 or len({x["lo_id"] for x in source_rows}) != 298:
        raise ValueError("Expected 298 unique G0 source excerpts")
    sources = {x["lo_id"]: x for x in source_rows}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    checks = {
        "source_normalized_sha256": SOURCE_SHA,
        "approved_pool_sha256": POOL_SHA,
        "model_content_sha256": EXPECTED_MODEL_SHA,
        "event_count": 7161,
        "direct_g0_parent_events": 306,
        "rows_with_new_keyword_score": 197,
        "rows_with_old_keyword_score": 161,
    }
    for key, expected in checks.items():
        if manifest.get(key) != expected:
            raise ValueError(f"Step 45 manifest mismatch: {key}: {manifest.get(key)!r}")
    if manifest.get("status") != "EXPLORATORY_PROXY_ONLY_NOT_SEMANTIC_VALIDATION":
        raise ValueError("Not an uncalibrated shadow benchmark")
    rows = csv_in(benchmark_path)
    if len(rows) != 306 or len({r["event_id"] for r in rows}) != 306:
        raise ValueError("Step 45 record count/event ID mismatch")
    if Counter(r["action"] for r in rows) != Counter({"REPLACE": 141, "ADD": 117, "REMOVE": 48}):
        raise ValueError("Unexpected action counts")
    if sum(bool(r["new_cosine_max"]) for r in rows) != 197 or sum(bool(r["old_cosine_max"]) for r in rows) != 161:
        raise ValueError("Score coverage doesn't match the benchmark")
    for r in rows:
        if r["parent_g0_id"] not in sources:
            raise ValueError(f"No source text for {r['parent_g0_id']}")
        s = sources[r["parent_g0_id"]]
        if digest(s["raw_text"].encode("utf-8")) != r["source_text_sha256"]:
            raise ValueError("Original G0 excerpt does not match Step 45 hash")
        if r["model_sha256"] != EXPECTED_MODEL_SHA:
            raise ValueError("Per-event model ID mismatch")
        if r["semantic_verdict"] != "INSUFFICIENT_EVIDENCE" or r["mutation_decision"] != "UNCHANGED_SHADOW_ONLY":
            raise ValueError("A shadow experiment appears to have made decisions")
        if r["action"] == "ADD" and (not r["new_keyword"] or r["old_keyword"]):
            raise ValueError("ADD record malformed")
        if r["action"] == "REMOVE" and (not r["old_keyword"] or r["new_keyword"]):
            raise ValueError("REMOVE record malformed")
        if r["action"] == "REPLACE" and (not r["old_keyword"] or not r["new_keyword"]):
            raise ValueError("REPLACE record malformed")
    return sources, rows, manifest, benchmark_path


def source_family_ids(sources: dict[str, dict]) -> dict[str, str]:
    """Group exact and strong near duplicates before dev/heldout allocation.

    Deterministic union-find on original source passages, based on token-set
    Jaccard >= .85 for texts with >=8 distinct tokens. This is a conservative
    leakage barrier, not a guarantee of topic-level source independence.
    """
    texts = {digest(row["raw_text"].encode()): row["raw_text"] for row in sources.values()}
    ids = sorted(texts)
    parent = {key: key for key in ids}
    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    tokens = {h: set(re.findall(r"[a-z0-9]+", text.casefold())) for h, text in texts.items()}
    for i, a in enumerate(ids):
        sa = tokens[a]
        if len(sa) < 8:
            continue
        for b in ids[i+1:]:
            sb = tokens[b]
            if len(sb) < 8 or min(len(sa), len(sb)) / max(len(sa), len(sb)) < .80:
                continue
            if len(sa & sb) / len(sa | sb) >= .85:
                union(a, b)
    return {key: find(key) for key in ids}


def choose_events(rows: list[dict], family: dict[str, str]):
    """One event per source family, 30/action; no model-score selection."""
    selected, used_sources = [], set()
    for action in ACTIONS:
        eligible = sorted(
            (r for r in rows if r["action"] == action),
            key=lambda r: digest(f"{SALT}|selection|{action}|{r['event_id']}".encode()),
        )
        bucket = []
        for r in eligible:
            fam = family[r["source_text_sha256"]]
            if fam in used_sources:
                continue
            bucket.append(r)
            used_sources.add(fam)
            if len(bucket) == QUOTAS[action]:
                break
        if len(bucket) != QUOTAS[action]:
            raise ValueError(f"Not enough non-overlapping source texts for {action}")
        # Every action has 20 development and 10 evaluation source texts.
        bucket.sort(key=lambda r: digest(f"{SALT}|split|{family[r['source_text_sha256']]}".encode()))
        for j, r in enumerate(bucket):
            selected.append(("development" if j < 20 else "heldout", r))
    assert len(selected) == 90 and len({family[r["source_text_sha256"]] for _, r in selected}) == 90
    return selected


def row_review_hash(source_type: str, excerpt: str, keyword: str) -> str:
    return digest(json.dumps([source_type, excerpt, keyword], ensure_ascii=False, separators=(",", ":")).encode())


def prepare(root: Path, out: Path) -> dict:
    sources, rows, manifest, benchmark_path = read_inputs(root)
    family = source_family_ids(sources)
    selected = choose_events(rows, family)
    provisional = []
    for split, r in selected:
        source = sources[r["parent_g0_id"]]
        for role, side in (("NEW", "new"), ("OLD", "old")):
            keyword = r[f"{side}_keyword"]
            if not keyword:
                continue
            provisional.append({
                "split": split, "source_sha256": r["source_text_sha256"],
                "source_family_sha256": family[r["source_text_sha256"]],
                "parent_g0_id": r["parent_g0_id"], "seed": r["seed"],
                "generation": r["generation"], "event_id": r["event_id"],
                "action": r["action"], "role": role, "keyword": keyword,
                "source_type": source["type"], "source_page": source["page"],
                "source_excerpt": source["raw_text"],
                "cosine_max": r[f"{side}_cosine_max"],
                "lexical_anchor": r[f"{side}_source_anchor"],
                "evidence_quality": r[f"{side}_evidence_quality"],
            })
    # Separate shuffle per split, no model scores in reviewer-facing CSVs.
    provisional.sort(key=lambda r: (r["split"], digest(f"{SALT}|case|{r['event_id']}|{r['role']}".encode())))
    for j, r in enumerate(provisional, 1):
        r["case_id"] = f"S47-{j:04d}"
        r["source_excerpt_sha256"] = digest(r["source_excerpt"].encode())
        r["review_content_sha256"] = row_review_hash(r["source_type"], r["source_excerpt"], r["keyword"])
    out.mkdir(parents=True, exist_ok=True)
    reviewer_files = {}
    for split in ("development", "heldout"):
        review = [
            {"case_id": r["case_id"], "source_type": r["source_type"],
             "source_excerpt": r["source_excerpt"], "candidate_keyword": r["keyword"],
             "relevance_label": "", "confidence_1_to_3": "", "evidence_quote": "", "notes": ""}
            for r in provisional if r["split"] == split
        ]
        path = out / f"REVIEW_BLIND_{split.upper()}.csv"
        csv_out(path, REVIEW_FIELDS, review)
        reviewer_files[split] = path
    coord = out / "COORDINATOR_PRIVATE.csv"
    csv_out(coord, COORD_FIELDS, provisional)
    counts = Counter((r["split"], r["action"], r["role"]) for r in provisional)
    result = {
        "status": "BLINDED_UNLABELED_SOURCE_HELDOUT_PREPARATION_ONLY",
        "source_normalized_sha256": SOURCE_SHA,
        "benchmark_csv_sha256": digest(benchmark_path.read_bytes()),
        "model_content_sha256": EXPECTED_MODEL_SHA,
        "approved_pool_sha256": POOL_SHA,
        "sampling_salt": SALT,
        "sampling_policy": "30 source-unique events each REMOVE/ADD/REPLACE; 20 development and 10 heldout events per action; sample order independent of scores",
        "split_group": "Deterministic source-text family (exact duplicate or >=0.85 token Jaccard near duplicate, >=8 unique tokens); no family appears in both splits",
        "sampled_events": len(selected),
        "distinct_source_sha256": len({r["source_sha256"] for r in provisional}),
        "distinct_source_families": len({r["source_family_sha256"] for r in provisional}),
        "review_rows": len(provisional),
        "development_rows": sum(r["split"] == "development" for r in provisional),
        "heldout_rows": sum(r["split"] == "heldout" for r in provisional),
        "counts_by_split_action_role": {"/".join(k): v for k, v in sorted(counts.items())},
        "coordinator_csv_sha256": digest(coord.read_bytes()),
        "review_csv_sha256": {split: digest(p.read_bytes()) for split, p in reviewer_files.items()},
        "limitations": [
            "G0 passages are original source proxies and not verified offspring content.",
            "Cases are stratified challenge samples, not a population-prevalence estimate.",
            "All relevance labels are blank; neither lexical anchors nor embeddings are ground truth.",
            "AI-only labels are exploratory and cannot establish independent human validation.",
            "No mutation was changed, rejected or replayed.",
        ],
    }
    (out / "validation_manifest.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("STEP 47 VALIDATION DATASET PREPARATION: PASS")
    print(f"Source-distinct events: {len(selected)} | review rows: {len(provisional)}")
    print(f"Development: {result['development_rows']} | held-out: {result['heldout_rows']}")
    print(f"Output: {out.resolve()}")
    print("No semantic labels generated; no evolution behavior changed.")
    return result


def auc(y: list[int], scores: list[float]) -> float | None:
    positives = [s for lab, s in zip(y, scores) if lab == 1]
    negatives = [s for lab, s in zip(y, scores) if lab == 0]
    if not positives or not negatives:
        return None
    wins = sum((p > n) + .5 * (p == n) for p in positives for n in negatives)
    return wins / (len(positives) * len(negatives))


def balanced_accuracy(y: list[int], pred: list[int]) -> float | None:
    positives = [i for i, t in enumerate(y) if t == 1]
    negatives = [i for i, t in enumerate(y) if t == 0]
    if not positives or not negatives:
        return None
    return .5 * (sum(pred[i] == 1 for i in positives)/len(positives) + sum(pred[i] == 0 for i in negatives)/len(negatives))


def pick_threshold(y: list[int], values: list[float]) -> tuple[float, float]:
    """Dev-only balanced accuracy maximization; conservative high threshold on ties."""
    unique = sorted(set(values))
    eps = 1e-8
    candidates = [unique[0]-eps, *( (a+b)/2 for a,b in zip(unique, unique[1:])), unique[-1]+eps]
    choices = [(balanced_accuracy(y, [int(s >= t) for s in values]), t) for t in candidates]
    best = max(choices, key=lambda it: (it[0], it[1]))
    return best[1], best[0]


def analyze(out: Path, label_provenance: str) -> dict:
    manifest = json.loads((out / "validation_manifest.json").read_text())
    if manifest["status"] != "BLINDED_UNLABELED_SOURCE_HELDOUT_PREPARATION_ONLY":
        raise ValueError("Unexpected preparation manifest")
    coord_path = out / "COORDINATOR_PRIVATE.csv"
    if digest(coord_path.read_bytes()) != manifest["coordinator_csv_sha256"]:
        raise ValueError("Coordinator CSV has been changed")
    coord = csv_in(coord_path)
    if len(coord) != 120 or len({r["case_id"] for r in coord}) != 120:
        raise ValueError("Expected exactly 120 distinct coordinator cases")
    by_id = {r["case_id"]: r for r in coord}
    labels = {}
    for split in ("development", "heldout"):
        review_path = out / f"REVIEW_BLIND_{split.upper()}.csv"
        review = csv_in(review_path)
        expected_ids = {k for k, v in by_id.items() if v["split"] == split}
        if {r["case_id"] for r in review} != expected_ids or len(review) != len(expected_ids):
            raise ValueError(f"Review rows missing/duplicated in {split}")
        for r in review:
            c = by_id[r["case_id"]]
            if row_review_hash(r["source_type"], r["source_excerpt"], r["candidate_keyword"]) != c["review_content_sha256"]:
                raise ValueError(f"Review source or candidate was changed: {r['case_id']}")
            lab = r["relevance_label"].strip().upper()
            if lab and lab not in LABELS:
                raise ValueError(f"Invalid label {lab!r} in {r['case_id']}")
            conf = r["confidence_1_to_3"].strip()
            if conf and conf not in ("1", "2", "3"):
                raise ValueError(f"Invalid confidence in {r['case_id']}")
            labels[r["case_id"]] = lab
    counts = Counter(labels.values())
    result = {
        "status": "LABELS_INCOMPLETE_NO_THRESHOLD" if counts[""] else "LABELED_EXPLORATORY_EVALUATION",
        "label_provenance": label_provenance,
        "reviewed": len(labels) - counts[""], "total_cases": len(labels),
        "label_counts": dict(counts), "comparisons": {},
        "caution": "If labels are AI-only or sourced from existing screening, accuracy is not independent validation.",
    }
    if counts[""] or label_provenance == "UNSPECIFIED":
        if not counts[""]:
            result["status"] = "LABEL_PROVENANCE_UNSPECIFIED_NO_THRESHOLD"
        (out / "validation_analysis.json").write_text(json.dumps(result, indent=2)+"\n")
        print(f"STEP 47 ANALYZE: {result['status']} ({result['reviewed']}/{len(labels)} labeled). No threshold selected.")
        return result
    classified = {}
    for split in ("development", "heldout"):
        usable = [r for r in coord if r["split"] == split and labels[r["case_id"]] in ("SUPPORTED", "UNSUPPORTED")]
        scored = [r for r in usable if r["cosine_max"]]
        y = [int(labels[r["case_id"]] == "SUPPORTED") for r in scored]
        cosine = [float(r["cosine_max"]) for r in scored]
        lexical = [int(r["lexical_anchor"] == "1") for r in scored]
        stats = {
            "all_cases": sum(r["split"] == split for r in coord),
            "binary_labeled": len(usable), "numeric_scored": len(scored),
            "score_coverage_binary": len(scored)/len(usable) if usable else None,
            "cosine_auc": auc(y, cosine),
            "lexical_auc_on_same_scored_subset": auc(y, lexical),
            "lexical_balanced_accuracy_on_same_scored_subset": balanced_accuracy(y, lexical),
            "class_support_scored": sum(y), "class_unsupported_scored": len(y)-sum(y),
        }
        result["comparisons"][split] = stats
        classified[split] = (y, cosine)
    ydev, dev_values = classified["development"]
    ytest, test_values = classified["heldout"]
    if min(sum(ydev), len(ydev)-sum(ydev), sum(ytest), len(ytest)-sum(ytest)) < 3:
        result["status"] = "INSUFFICIENT_BINARY_CLASS_COUNTS_NO_THRESHOLD"
    else:
        threshold, dev_ba = pick_threshold(ydev, dev_values)
        result["dev_frozen_threshold"] = threshold
        result["comparisons"]["development"]["threshold_balanced_accuracy"] = dev_ba
        result["comparisons"]["heldout"]["threshold_balanced_accuracy"] = balanced_accuracy(
            ytest, [int(s >= threshold) for s in test_values])
    (out / "validation_analysis.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    print(f"STEP 47 ANALYZE: {result['status']}; {result['reviewed']} labels; provenance={label_provenance}")
    if "dev_frozen_threshold" in result:
        print("DEV-fitted threshold recorded; HELDOUT performance evaluated once. Not a mutation gate.")
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project-root", type=Path, default=Path.cwd())
    ap.add_argument("--output", type=Path, default=None)
    ap.add_argument("--analyze", action="store_true", help="Use review labels if completed; otherwise report incomplete")
    ap.add_argument("--label-provenance", choices=("AI_ONLY", "HUMAN_SINGLE", "HUMAN_ADJUDICATED", "UNSPECIFIED"), default="UNSPECIFIED")
    args = ap.parse_args(argv)
    root = args.project_root.resolve()
    out = args.output or root / "outputs/m73_evaluation/step47_semantic_validation"
    if args.analyze:
        analyze(out, args.label_provenance)
    else:
        prepare(root, out)


if __name__ == "__main__":
    main()
