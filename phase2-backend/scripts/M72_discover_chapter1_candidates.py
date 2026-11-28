"""M7.2 Chapter 1 source-led candidate discovery (review only).

Extract explicitly evidenced textbook key terms and section headings from the
frozen G0 source texts (NOT from G0's keyword column), resolve candidates against
CSO, and preserve unresolvable terms for subsequent manual mapping.  Source
learning objectives are exported as contextual evidence, not automatically
converted to keywords. No candidate is automatically accepted into T_domain.

Run in phase2-backend:
  PYTHONPATH=src python scripts/M72_discover_chapter1_candidates.py

This is a source-led candidate discovery pass, not independent gold-standard
educational validation. CS2023/expert review is a later, separate reference.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from genolom_evolution.dataio.generation0 import load_generation0
from genolom_evolution.evaluation.reference import build_reference_concept_set
from genolom_evolution.ontology.cso_adapter import CSOOntologyAdapter


# Transcribed from the explicitly labeled "Key Terms" section of the frozen
# Chapter 1 G0 source. Each entry is verified against the original G0 text at
# runtime, so a shifted/edited source row cannot silently pass.
GLOSSARY = {
    164: "adversarial attack",
    165: "algorithm",
    166: "artificial intelligence (AI)",
    167: "big data",
    168: "computational science",
    169: "computer program",
    170: "computer science (CS)",
    171: "computing",
    172: "data science",
    173: "hardware",
    174: "human-computer interaction (HCI)",
    175: "image recognition",
    176: "information science",
    177: "memory",
    178: "network",
    179: "neural network",
    180: "processor",
    181: "programming language",
    182: "social determination of technology",
    183: "software",
    184: "software engineering",
    185: "spreadsheet",
    186: "storage",
    187: "technological fix",
    188: "theoretical computer science",
    189: "Turing-complete",
    190: "vacuum tube",
}

SKIP_HEADINGS = {
    "chapter outline", "chapter review", "key terms", "summary",
    "learning objectives", "review questions", "conceptual questions",
    "practice exercises", "problem set a", "problem set b",
    "thought provokers", "labs", "introduction",
}


def _make_row(lo, surface: str, evidence_type: str) -> dict:
    return {
        "candidate_surface": surface,
        "evidence_type": evidence_type,
        "lo_id": lo.individual_id,
        "page": lo.source_page,
        "source_text": str(lo.content).strip(),
    }


def _normal_form(value: str) -> str:
    return re.sub(r"\s+", " ", str(value).casefold()).strip()


def _lookup_forms(surface: str) -> tuple[str, ...]:
    """Do not invent a new concept: only strip explicit glossary abbreviations."""
    plain = re.sub(r"\s*\([A-Za-z]{2,8}\)$", "", surface).strip()
    return tuple(dict.fromkeys((plain, surface)))


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    source_file = root / "data" / "generation_0.xlsx"
    prior_file = (
        root / "outputs" / "m72_domain_candidates" / "cleanup_v2"
        / "corrected_candidates.csv"
    )
    out = root / "outputs" / "m72_domain_candidates" / "source_discovery_v1"
    out.mkdir(parents=True, exist_ok=True)

    generation0 = load_generation0(source_file)
    ontology = CSOOntologyAdapter()
    t_g0 = set(build_reference_concept_set(generation0, ontology).topics)
    by_id = {lo.individual_id: lo for lo in generation0}

    evidence_rows: list[dict] = []
    objective_rows: list[dict] = []

    for number, term in GLOSSARY.items():
        lo_id = f"G0_LO_{number:03d}"
        lo = by_id.get(lo_id)
        if lo is None:
            raise RuntimeError(f"Expected glossary row {lo_id} is missing")
        content = str(lo.content).strip()
        if not _normal_form(content).startswith(_normal_form(term) + " "):
            raise RuntimeError(
                f"Glossary source mismatch at {lo_id}; expected prefix {term!r}. "
                "Do not continue until the source is checked."
            )
        evidence_rows.append(_make_row(lo, term, "KEY_TERM"))

    for lo in generation0:
        text = str(lo.content).strip()
        if str(lo.source_type).casefold() == "headline":
            heading = re.sub(r"^\d+(?:\.\d+)*\s+", "", text).strip()
            if heading and heading.casefold() not in SKIP_HEADINGS:
                evidence_rows.append(_make_row(lo, heading, "HEADING"))
        if text.startswith("•") or text.startswith("●"):
            objective_rows.append({
                "lo_id": lo.individual_id,
                "page": lo.source_page,
                "source_text": text,
                "note": "Possible learning objective or item; review context manually",
            })

    prior_canonical = set()
    if prior_file.exists():
        with prior_file.open(newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                canonical = (row.get("CSO_Canonical_Concept") or "").strip()
                if canonical:
                    prior_canonical.add(canonical)

    grouped: dict[str, dict] = {}
    for item in evidence_rows:
        surface = item["candidate_surface"]
        canonical = None
        for phrase in _lookup_forms(surface):
            canonical = ontology.resolve_topic(phrase)
            if canonical is not None:
                break
        canonical = str(canonical).strip() if canonical is not None else ""
        key = ("CSO:" + canonical) if canonical else ("UNMAPPED:" + _normal_form(surface))
        if key not in grouped:
            grouped[key] = {
                "candidate_surface": surface,
                "canonical_cso_concept": canonical,
                "cso_resolution": "RESOLVED" if canonical else "UNMAPPED_REVIEW",
                "in_frozen_T_G0": (
                    "YES" if canonical in t_g0 else "NO"
                ) if canonical else "UNKNOWN_UNMAPPED",
                "seen_in_prior_121_by_canonical": (
                    "YES" if canonical in prior_canonical else "NO"
                ) if canonical else "UNKNOWN_UNMAPPED",
                "evidence_types": set(),
                "surfaces": set(),
                "evidence_lo_ids": set(),
                "evidence_pages": set(),
                "evidence_text": item["source_text"],
                "reviewer_status": "PENDING",
                "include_in_domain_core": "",
                "approved_cso_concept": "",
                "reviewer_notes": "",
            }
        d = grouped[key]
        d["evidence_types"].add(item["evidence_type"])
        d["surfaces"].add(surface)
        d["evidence_lo_ids"].add(item["lo_id"])
        d["evidence_pages"].add(str(item["page"]))

    candidates: list[dict] = []
    for item in grouped.values():
        row = dict(item)
        row["evidence_types"] = ";".join(sorted(row["evidence_types"]))
        row["surfaces"] = ";".join(sorted(row["surfaces"]))
        row["evidence_lo_ids"] = ";".join(sorted(row["evidence_lo_ids"]))
        row["evidence_pages"] = ";".join(sorted(row["evidence_pages"]))
        candidates.append(row)

    candidates.sort(key=lambda r: (
        0 if r["in_frozen_T_G0"] == "NO" else (1 if r["cso_resolution"] == "UNMAPPED_REVIEW" else 2),
        0 if "KEY_TERM" in r["evidence_types"] else 1,
        r["candidate_surface"].casefold(),
    ))

    fields = [
        "candidate_surface", "canonical_cso_concept", "cso_resolution",
        "in_frozen_T_G0", "seen_in_prior_121_by_canonical",
        "evidence_types", "surfaces", "evidence_lo_ids", "evidence_pages",
        "evidence_text", "reviewer_status", "include_in_domain_core",
        "approved_cso_concept", "reviewer_notes",
    ]
    _write_csv(out / "source_led_candidates.csv", fields, candidates)
    _write_csv(
        out / "resolved_not_in_T_G0.csv", fields,
        [r for r in candidates if r["in_frozen_T_G0"] == "NO"],
    )
    _write_csv(
        out / "unmapped_source_terms.csv", fields,
        [r for r in candidates if r["cso_resolution"] == "UNMAPPED_REVIEW"],
    )
    _write_csv(out / "source_evidence.csv", list(evidence_rows[0]), evidence_rows)
    _write_csv(out / "objective_or_bullet_evidence.csv", [
        "lo_id", "page", "source_text", "note"
    ], objective_rows)

    counts = {
        "method": "chapter1_key_terms_and_headings_source_led_v1",
        "g0_lo_count": len(generation0),
        "t_g0_count": len(t_g0),
        "key_term_rows": len(GLOSSARY),
        "source_heading_rows": sum(x["evidence_type"] == "HEADING" for x in evidence_rows),
        "source_evidence_rows": len(evidence_rows),
        "candidate_count_after_canonical_deduplication": len(candidates),
        "resolved_new_vs_T_G0": sum(x["in_frozen_T_G0"] == "NO" for x in candidates),
        "unmapped_candidates": sum(x["cso_resolution"] == "UNMAPPED_REVIEW" for x in candidates),
        "in_T_G0": sum(x["in_frozen_T_G0"] == "YES" for x in candidates),
        "objective_or_bullet_rows": len(objective_rows),
        "prior_121_file_found": prior_file.exists(),
        "source_sha256": hashlib.sha256(source_file.read_bytes()).hexdigest(),
        "approval_status": "NONE_AUTOMATED__ALL_PENDING_HUMAN_REVIEW",
        "note": "Unmapped terms must not enter the CSO-only mutation pool until validated. Source-led evidence is not an independent external evaluation reference.",
    }
    (out / "source_discovery_summary.json").write_text(
        json.dumps(counts, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print("M7.2 CHAPTER 1 SOURCE-LED DOMAIN DISCOVERY")
    for key, value in counts.items():
        print(f"{key}: {value}")
    print("\nNew resolved candidates (still pending review):")
    for row in candidates:
        if row["in_frozen_T_G0"] == "NO":
            print(f"  {row['candidate_surface']} => {row['canonical_cso_concept']} [{row['evidence_types']}]")
    print("\nOutputs:", out.resolve())


if __name__ == "__main__":
    main()
