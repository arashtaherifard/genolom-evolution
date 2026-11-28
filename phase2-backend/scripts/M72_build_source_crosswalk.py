"""M7.2 source-led CSO crosswalk for HUMAN REVIEW only.

Inputs: outputs/m72_domain_candidates/source_discovery_v1/{source_led_candidates.csv,
        source_discovery_summary.json}, and frozen data/generation_0.xlsx.

Outputs: outputs/m72_domain_candidates/source_crosswalk_v1/*.

A lexical CSO suggestion is NOT a verified synonym, educational prerequisite,
approved domain concept, or evidence of genuinely new knowledge.  This script
never changes G0, reference topics, genome mutation, selection, or fitness.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from difflib import SequenceMatcher
import hashlib
import json
import re
from pathlib import Path


def strip_explicit_acronym(value: str) -> str:
    return re.sub(r"\s*\([A-Za-z]{2,8}\)$", "", value.strip()).strip()


def normalized_label(value: str) -> str:
    """Lexical grouping only; not proof of ontological equivalence."""
    return " ".join(re.findall(r"[a-z0-9]+", str(value).casefold()))


def index_terms(names: list[str]) -> dict[str, set[str]]:
    index: dict[str, set[str]] = defaultdict(set)
    for name in names:
        for token in set(re.findall(r"[a-z0-9]+", name.casefold())):
            if len(token) >= 3:
                index[token].add(name)
    return index


def suggest_labels(surface: str, index: dict[str, set[str]], *, limit: int = 5) -> list[tuple[str, float]]:
    """Suggest lexical candidates from exact CSO graph node names, not semantic aliases.

    Only tokens overlapping the source string are considered.  This deliberately
    misses some synonyms rather than inventing unsupported equivalences.
    """
    source = normalized_label(strip_explicit_acronym(surface))
    tokens = {t for t in source.split() if len(t) >= 3}
    choices: set[str] = set()
    for token in tokens:
        choices.update(index.get(token, ()))
    if not choices:
        return []
    scored: list[tuple[str, float]] = []
    for candidate in choices:
        form = normalized_label(candidate)
        ctokens = set(form.split())
        union = tokens | ctokens
        overlap = len(tokens & ctokens) / len(union) if union else 0
        spelling = SequenceMatcher(None, source, form).ratio()
        score = round(0.72 * spelling + 0.28 * overlap, 4)
        # This is a search convenience threshold, not a synonym confidence.
        if score >= 0.50:
            scored.append((candidate, score))
    return sorted(scored, key=lambda v: (-v[1], v[0]))[:limit]


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh))


def write_csv(path: Path, rows: list[dict[str, str]], fields: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


FIELDS = [
    "candidate_surface", "evidence_type", "evidence_lo_ids", "evidence_pages",
    "evidence_excerpt", "existing_cso_canonical", "initial_cso_status",
    "in_frozen_T_G0", "review_priority", "lexical_cso_suggestions",
    "lexical_suggestion_scores", "mapping_warning", "reviewer_decision",
    "accepted_cso_concept", "include_in_T_domain_core", "reviewer_notes",
]


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    source_dir = root / "outputs/m72_domain_candidates/source_discovery_v1"
    source_path = source_dir / "source_led_candidates.csv"
    summary_path = source_dir / "source_discovery_summary.json"
    g0 = root / "data/generation_0.xlsx"
    out = root / "outputs/m72_domain_candidates/source_crosswalk_v1"
    if not (source_path.is_file() and summary_path.is_file() and g0.is_file()):
        missing = [str(x) for x in (source_path, summary_path, g0) if not x.is_file()]
        raise FileNotFoundError("Required M7.2 inputs missing:\n" + "\n".join(missing))

    source = read_csv(source_path)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if not source or len(source) != int(summary["candidate_count_after_canonical_deduplication"]):
        raise ValueError("Source-led CSV/summary disagreement. Check inputs before continuing.")
    actual_sha = hashlib.sha256(g0.read_bytes()).hexdigest()
    if actual_sha != summary["source_sha256"]:
        raise ValueError("Frozen G0 checksum differs from the source-discovery run.")

    from genolom_evolution.ontology.cso_adapter import CSOOntologyAdapter
    ontology = CSOOntologyAdapter()
    labels = sorted({str(v["name"]).strip() for v in ontology.graph.vs if str(v["name"]).strip()})
    inverted = index_terms(labels)
    result = []
    for r in source:
        types = {s.strip() for s in r["evidence_types"].split(";") if s.strip()}
        is_key = "KEY_TERM" in types
        is_unmapped = r["cso_resolution"] == "UNMAPPED_REVIEW"
        proposals = suggest_labels(r["candidate_surface"], inverted) if is_unmapped and is_key else []
        priority = (
            "GLOSSARY_UNMAPPED_REVIEW_FIRST" if is_unmapped and is_key else
            "HEADING_UNMAPPED_SCOPE_REVIEW" if is_unmapped else
            "MAPPED_GLOSSARY_SCOPE_REVIEW" if is_key else
            "MAPPED_HEADING_SCOPE_REVIEW"
        )
        warning = (
            "Lexical CSO suggestions are NOT verified semantic or pedagogical matches; human review required"
            if proposals else
            "No proposed CSO mapping; do not automatically put source term in CSO-only mutation pool"
            if is_unmapped else
            "Existing CSO mapping is not proof of educational suitability; human review required"
        )
        result.append({
            "candidate_surface": r["candidate_surface"],
            "evidence_type": r["evidence_types"],
            "evidence_lo_ids": r["evidence_lo_ids"],
            "evidence_pages": r["evidence_pages"],
            "evidence_excerpt": r["evidence_text"][:420],
            "existing_cso_canonical": r["canonical_cso_concept"],
            "initial_cso_status": r["cso_resolution"],
            "in_frozen_T_G0": r["in_frozen_T_G0"],
            "review_priority": priority,
            "lexical_cso_suggestions": "; ".join(name for name, _ in proposals),
            "lexical_suggestion_scores": "; ".join(f"{score:.3f}" for _, score in proposals),
            "mapping_warning": warning,
            "reviewer_decision": "PENDING",
            "accepted_cso_concept": "",
            "include_in_T_domain_core": "",
            "reviewer_notes": "",
        })

    # Rows and original CSO resolution are preserved; sorting only prioritizes human work.
    result.sort(key=lambda r: (
        {"GLOSSARY_UNMAPPED_REVIEW_FIRST": 0,
         "HEADING_UNMAPPED_SCOPE_REVIEW": 1,
         "MAPPED_GLOSSARY_SCOPE_REVIEW": 2,
         "MAPPED_HEADING_SCOPE_REVIEW": 3}[r["review_priority"]],
        r["candidate_surface"].casefold(),
    ))
    out.mkdir(parents=True, exist_ok=True)
    unmapped_glossary = [r for r in result if r["review_priority"] == "GLOSSARY_UNMAPPED_REVIEW_FIRST"]
    unmapped_headings = [r for r in result if r["review_priority"] == "HEADING_UNMAPPED_SCOPE_REVIEW"]
    write_csv(out / "all_source_terms_crosswalk.csv", result, FIELDS)
    write_csv(out / "unmapped_glossary_review.csv", unmapped_glossary, FIELDS)
    write_csv(out / "unmapped_headings_review.csv", unmapped_headings, FIELDS)

    unmapped_count = sum(r["initial_cso_status"] == "UNMAPPED_REVIEW" for r in result)
    if unmapped_count != int(summary["unmapped_candidates"]):
        raise ValueError("Unmapped candidate count inconsistent with frozen source-led summary")
    report = {
        "method": "source_led_CSO_lexical_suggestions_HUMAN_REVIEW_ONLY_v1",
        "source_candidate_count": len(result),
        "unmapped_total": unmapped_count,
        "unmapped_glossary_concepts": len(unmapped_glossary),
        "unmapped_heading_only_phrases": len(unmapped_headings),
        "unmapped_glossary_with_lexical_suggestions": sum(bool(x["lexical_cso_suggestions"]) for x in unmapped_glossary),
        "source_G0_sha256": actual_sha,
        "automated_approvals": 0,
        "can_freeze_domain_now": False,
        "notes": [
            "Suggestions are labels of actual CSO graph nodes, ranked by lexical similarity only.",
            "No proposal is a verified ontology synonym, Chapter 1 domain-core decision, or independent evaluation reference.",
            "Only reviewer-validated, CSO-resolved concepts may enter the current CSO-only mutation pool.",
            "Chapter headings are contextual evidence, not automatically atomic concepts.",
            "Frozen G0, fitness, existing genetic operators, and T_G0 are unchanged.",
        ],
    }
    (out / "crosswalk_summary.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("M7.2 SOURCE-LED CROSSWALK — HUMAN REVIEW ONLY")
    for k, v in report.items():
        if k != "notes": print(f"{k}: {v}")
    print("Outputs:", out.resolve())


if __name__ == "__main__":
    main()
