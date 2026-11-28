#!/usr/bin/env python3
"""Read-only M7.2 pilot approval audit against the current backend and live CSO.

Run from phase2-backend: PYTHONPATH=src python reviews/m72_domain/M72_verify_approved_pool.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from genolom_evolution.config import load_config
from genolom_evolution.dataio.generation0 import load_generation0
from genolom_evolution.evaluation.reference import build_reference_concept_set
from genolom_evolution.evolution.domain_pool import load_approved_domain_pool
from genolom_evolution.ontology.cso_adapter import CSOOntologyAdapter

ROOT = Path(__file__).resolve().parents[2]
POOL_PATH = ROOT / "reviews/m72_domain/domain_core_approved.json"
DRAFT_PATH = ROOT / "reviews/m72_domain/GenoLOM_M72_AI_Domain_Draft_v1.json"
TXT_PATH = ROOT / "reviews/m72_domain/GenoLOM_M72_AI_Draft_Core_27.txt"
EXPECTED_SHA256 = "06abf5a555e51fb56da316f2ecf457b83189f2f455b5655f33f1be3804186bbb"


def main() -> int:
    manifest = json.loads(POOL_PATH.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "m72-domain-core-approved-v1"
    assert manifest["approval_status"] == "APPROVED"
    assert manifest["topic_count"] == 27
    assert manifest["topics_sha256"] == EXPECTED_SHA256
    assert manifest["approved_by"] == "Project owner (explicit user approval in Team 405 conversation)"
    assert manifest["approved_at"] == "2026-11-28"
    assert manifest["approval_scope"].startswith("Exploratory Condition C pilot only")

    labels = manifest["topics"]
    assert labels == sorted(set(labels)) and len(labels) == 27
    assert hashlib.sha256(("\n".join(labels) + "\n").encode("utf-8")).hexdigest() == EXPECTED_SHA256
    assert TXT_PATH.read_bytes() == ("\n".join(labels) + "\n").encode("utf-8")
    draft = json.loads(DRAFT_PATH.read_text(encoding="utf-8"))
    assert draft["approval_status"] == "DRAFT_AI_REVIEW_ONLY"
    assert draft["topics"] == labels
    assert draft["topics_sha256"] == EXPECTED_SHA256

    record_path = ROOT / manifest["review_record"]
    assert record_path.is_file(), f"Owner approval record missing: {record_path}"
    record = record_path.read_text(encoding="utf-8")
    assert "as project owner" in record and EXPECTED_SHA256 in record
    assert "not independent" in record.casefold() or "no supervisor" in record.casefold()

    ontology = CSOOntologyAdapter()
    pool = load_approved_domain_pool(POOL_PATH, ontology)
    assert pool.topics == tuple(labels)
    assert pool.topics_sha256 == EXPECTED_SHA256
    assert pool.approved_at == "2026-11-28"

    generation0 = load_generation0(ROOT / "data/generation_0.xlsx")
    frozen_ref = build_reference_concept_set(generation0, ontology)
    outside_reference = sorted(set(pool.topics) - set(frozen_ref.topics))
    assert not outside_reference, outside_reference

    cfg = load_config(ROOT / "configs/genome_evolution_m72_keyword_pilot.yaml")
    base = load_config(ROOT / "configs/genome_evolution_development.yaml")
    wc = cfg["genome_evolution"]["operator_weights"]
    wa = base["genome_evolution"]["operator_weights"]
    assert set(wc) == set(wa) | {"keyword_mutation"}
    for key, original_weight in wa.items():
        assert abs(float(wc[key]) - .95 * float(original_weight)) < 1e-9, key
    assert abs(float(wc["keyword_mutation"]) - .05) < 1e-9
    assert abs(sum(map(float, wc.values())) - 1) < 1e-9
    assert cfg["genome_evolution"]["keyword_mutation"]["domain_pool_manifest"] == "reviews/m72_domain/domain_core_approved.json"
    assert cfg["content"]["enabled"] is False
    assert cfg["evolution"]["convergence"]["enabled"] is False
    print("M7.2 STEP 16 — APPROVED DOMAIN PILOT VERIFICATION")
    print("Owner approval: PRESENT — exploratory pilot only")
    print("Independent supervisor validation: NOT CLAIMED")
    print("G0 LOs:", len(generation0))
    print("Frozen T_G0 concepts:", len(frozen_ref.topics))
    print("Approved exact canonical CSO concepts:", len(pool.topics))
    print("Approved pool SHA-256:", pool.topics_sha256)
    print("Approved concepts absent from frozen T_G0:", len(outside_reference))
    print("Condition C operator weight:", wc["keyword_mutation"])
    print("Condition C pool manifest:", pool.manifest_path)
    print("Condition C manifest file SHA-256:", pool.manifest_file_sha256)
    print("VERIFY APPROVED POOL: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
