#!/usr/bin/env python3
"""M7.2 Chapter 1 candidate integrity audit (not a T_domain approval step).

Run from phase2-backend:
    python scripts/M72_clean_domain_candidates.py

Inputs (unchanged):
    reviews/m72_domain/GenoLOM_M72_Chapter1_Candidate_Review.csv
    outputs/m72_domain_candidates/chapter1_source_evidence.csv
    data/generation_0.xlsx     (only for frozen T_G0 / CSO canonicalization)

Outputs (new files only):
    outputs/m72_domain_candidates/cleanup_v2/corrected_candidates.csv
    outputs/m72_domain_candidates/cleanup_v2/verified_evidence.csv
    outputs/m72_domain_candidates/cleanup_v2/cleanup_summary.json

This script intentionally does NOT decide educational relevance. It preserves all
original reviewer fields and all 121 rows. Matching is a lexical integrity check,
not an expert domain validation, and CSO canonicalization does not establish
synonymy when two labels resolve to different nodes.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


def _clean(text: str) -> str:
    """Unicode compatibility + case normalization; preserve punctuation (C++, C#, ...)."""
    return unicodedata.normalize("NFKC", str(text)).casefold()


def _pattern(label: str) -> re.Pattern[str] | None:
    """Match a whole literal label, allowing whitespace runs but NOT punctuation deletion.

    The old tokenization lost '++' in C++, allowing false matches to the letter C.
    Boundaries reject matches embedded in a larger word. This is exact-surface
    validation; a synonym or a differently hyphenated form is not an exact match.
    """
    normalized = _clean(label).strip()
    if not normalized:
        return None
    literal = re.escape(normalized)
    literal = re.sub(r"(?:\\\s)+", r"\\s+", literal)
    # A Unicode word character next to the candidate means it is part of a larger word.
    return re.compile(r"(?<!\w)" + literal + r"(?!\w)", flags=re.UNICODE)


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Required input not found: {path}")
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _evidence_snippet(text: str, match: re.Match[str], radius: int = 100) -> str:
    lo = max(0, match.start() - radius)
    hi = min(len(text), match.end() + radius)
    return text[lo:hi].replace("\n", " ").replace("\r", " ")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="phase2-backend root (defaults to parent of this script's scripts/ folder)")
    parser.add_argument("--skip-cso", action="store_true",
                        help="Check lexical matches only; mark CSO validation NOT_CHECKED")
    args = parser.parse_args()
    root = args.root.resolve()
    review_path = root / "reviews/m72_domain/GenoLOM_M72_Chapter1_Candidate_Review.csv"
    evidence_path = root / "outputs/m72_domain_candidates/chapter1_source_evidence.csv"
    output_dir = root / "outputs/m72_domain_candidates/cleanup_v2"

    review = _read_csv(review_path)
    sources = _read_csv(evidence_path)
    if not review or not sources:
        raise ValueError("Input review or evidence CSV is empty. No outputs written.")
    if not {"Concept", "Suggested_Alias", "Reviewer_Status", "Include_Core"}.issubset(review[0]):
        raise ValueError("Review CSV does not have the expected columns; refusing to overwrite anything.")
    if not {"lo_id", "raw_text"}.issubset(sources[0]):
        raise ValueError("Source evidence CSV does not have the expected columns.")
    if len({r["lo_id"] for r in sources}) != len(sources):
        raise ValueError("Duplicate lo_id in evidence input; review manually before continuing.")

    ontology = None
    g0_reference: set[str] | None = None
    if not args.skip_cso:
        sys.path.insert(0, str(root / "src"))
        from genolom_evolution.dataio.generation0 import load_generation0
        from genolom_evolution.evaluation.reference import build_reference_concept_set
        from genolom_evolution.ontology.cso_adapter import CSOOntologyAdapter
        ontology = CSOOntologyAdapter()
        generation0 = load_generation0(root / "data/generation_0.xlsx")
        frozen_reference = build_reference_concept_set(generation0, ontology)
        g0_reference = set(frozen_reference.topics)
        if len(generation0) != len(sources):
            raise ValueError("Source evidence row count differs from frozen G0: stop for inspection.")
        if len(g0_reference) != 118:
            raise ValueError(f"Expected 118 frozen G0 concepts, found {len(g0_reference)}; stop.")

    # The matching audit works on exact unmodified source text. Normalize only for
    # case/Unicode and keep punctuation. Preserve source row metadata and excerpts.
    normalized_sources = [(row, _clean(row["raw_text"])) for row in sources]
    corrected: list[dict] = []
    evidence_rows: list[dict] = []
    seen_concepts: set[str] = set()
    for row in review:
        name = row["Concept"].strip()
        if not name:
            raise ValueError("Blank candidate concept in original review.")
        if name in seen_concepts:
            raise ValueError(f"Duplicate original candidate row: {name}")
        seen_concepts.add(name)
        alias = row.get("Suggested_Alias", "").strip()
        concept_pattern = _pattern(name)
        alias_pattern = _pattern(alias) if alias else None

        direct_matches = []
        alias_matches = []
        for source, normalized_text in normalized_sources:
            match = concept_pattern.search(normalized_text) if concept_pattern else None
            if match:
                direct_matches.append(source["lo_id"])
                evidence_rows.append({
                    "concept": name, "match_kind": "EXACT_SURFACE",
                    "matched_surface": source["raw_text"][match.start():match.end()],
                    "lo_id": source["lo_id"], "page": source.get("page", ""),
                    "source_type": source.get("type", ""),
                    "excerpt": _evidence_snippet(source["raw_text"], match),
                })
            alias_match = alias_pattern.search(normalized_text) if alias_pattern else None
            if alias_match:
                alias_matches.append(source["lo_id"])
                if not match:
                    evidence_rows.append({
                        "concept": name, "match_kind": "SUGGESTED_ALIAS_SURFACE_ONLY",
                        "matched_surface": source["raw_text"][alias_match.start():alias_match.end()],
                        "lo_id": source["lo_id"], "page": source.get("page", ""),
                        "source_type": source.get("type", ""),
                        "excerpt": _evidence_snippet(source["raw_text"], alias_match),
                    })

        canonical = "NOT_CHECKED"
        canonical_alias = "NOT_CHECKED" if alias else ""
        alias_relation = "NO_SUGGESTED_ALIAS" if not alias else "NOT_CHECKED"
        g0_membership = "NOT_CHECKED"
        if ontology is not None:
            canonical = ontology.resolve_topic(name) or "UNRESOLVED"
            canonical_alias = (ontology.resolve_topic(alias) or "UNRESOLVED") if alias else ""
            if alias:
                if "UNRESOLVED" in (canonical, canonical_alias):
                    alias_relation = "UNRESOLVED_REQUIRES_REVIEW"
                elif canonical == canonical_alias:
                    alias_relation = "SAME_CSO_NODE"
                else:
                    alias_relation = "DIFFERENT_CSO_NODES_REQUIRES_REVIEW"
            g0_membership = "YES" if canonical in g0_reference else "NO"

        if direct_matches:
            surface_result = "EXACT_MATCH_CONFIRMED"
        elif alias_matches:
            surface_result = "ONLY_SUGGESTED_ALIAS_FOUND"
        else:
            surface_result = "NO_VERIFIED_SURFACE"

        result = dict(row)
        result.update({
            "Corrected_Exact_LO_Count": len(direct_matches),
            "Corrected_Exact_LO_IDs": ";".join(direct_matches),
            "Suggested_Alias_Surface_LO_Count": len(alias_matches),
            "Suggested_Alias_Surface_LO_IDs": ";".join(alias_matches),
            "Surface_Match_Result": surface_result,
            "CSO_Canonical_Concept": canonical,
            "CSO_Canonical_Suggested_Alias": canonical_alias,
            "CSO_Alias_Relation": alias_relation,
            "Canonical_In_T_G0": g0_membership,
            "Needs_Human_Review": "YES",
            "M72_Automated_Approval": "NONE__ALL_ROWS_STILL_PENDING",
        })
        corrected.append(result)

    output_dir.mkdir(parents=True, exist_ok=True)
    appended_cols = [
        "Corrected_Exact_LO_Count", "Corrected_Exact_LO_IDs",
        "Suggested_Alias_Surface_LO_Count", "Suggested_Alias_Surface_LO_IDs",
        "Surface_Match_Result", "CSO_Canonical_Concept", "CSO_Canonical_Suggested_Alias",
        "CSO_Alias_Relation", "Canonical_In_T_G0", "Needs_Human_Review",
        "M72_Automated_Approval",
    ]
    _write_csv(output_dir / "corrected_candidates.csv", list(review[0]) + appended_cols, corrected)
    _write_csv(output_dir / "verified_evidence.csv",
               ["concept", "match_kind", "matched_surface", "lo_id", "page", "source_type", "excerpt"],
               evidence_rows)
    summary = {
        "script": "M72_clean_domain_candidates.py",
        "version": "1.0",
        "method": "punctuation-preserving casefolded exact-label recheck plus independent suggested alias surface recheck",
        "notes": [
            "No educational relevance decision was automated.",
            "Suggested aliases cannot be merged unless manually verified; different CSO nodes stay different.",
            "CSO canonicalization is graph-label resolution, not proof of pedagogical equivalence.",
            "This cleanup rechecks the previous 121 labels; it does not discover new concepts or freeze T_domain.",
        ],
        "total_original_candidates": len(review),
        "source_los": len(sources),
        "exact_match_confirmed": sum(x["Corrected_Exact_LO_Count"] > 0 for x in corrected),
        "only_alias_surface_found": sum(x["Surface_Match_Result"] == "ONLY_SUGGESTED_ALIAS_FOUND" for x in corrected),
        "no_verified_surface": sum(x["Surface_Match_Result"] == "NO_VERIFIED_SURFACE" for x in corrected),
        "cso_checked": ontology is not None,
        "alias_relation_counts": dict(Counter(x["CSO_Alias_Relation"] for x in corrected)),
        "initial_review_decisions_preserved": True,
    }
    (output_dir / "cleanup_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("M7.2 CANDIDATE INTEGRITY RECHECK")
    print("Original candidates:", len(review))
    print("Source LOs:", len(sources))
    print("Exact surface matches:", summary["exact_match_confirmed"])
    print("Alias-only surface matches:", summary["only_alias_surface_found"])
    print("No verified surface:", summary["no_verified_surface"])
    print("CSO canonicalization:", "CHECKED" if ontology else "SKIPPED")
    print("Human approvals: NONE (every concept still needs review)")
    print("Outputs:", output_dir)
    print("\nCritical examples:")
    for key in ["c++", "machine-learning", "human-computer interaction", "neural network", "hardware", "grasp", "saw"]:
        found = next((r for r in corrected if r["Concept"].casefold() == key), None)
        if found:
            print(f"- {key}: exact={found['Corrected_Exact_LO_Count']}, alias={found['Suggested_Alias_Surface_LO_Count']}, "
                  f"canonical={found['CSO_Canonical_Concept']}, alias_relation={found['CSO_Alias_Relation']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
