#!/usr/bin/env python3
"""Read-only audit for a proposed GenoLOM M7.2 domain core.

This does NOT approve the pool or enable Condition C.
Run from the phase2-backend root with PYTHONPATH=src.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from genolom_evolution.dataio.generation0 import load_generation0
from genolom_evolution.evaluation.reference import build_reference_concept_set
from genolom_evolution.ontology.cso_adapter import CSOOntologyAdapter

def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("manifest",type=Path,
                   help="Path to the DRAFT AI domain JSON; NOT the approved-manifest path")
    args = p.parse_args()
    obj = json.loads(args.manifest.read_text(encoding="utf-8"))
    assert obj.get("approval_status") == "DRAFT_AI_REVIEW_ONLY", \
        "This read-only checker expects a DRAFT; never fake approval fields"
    labels = obj.get("topics")
    assert isinstance(labels,list) and labels, "No topics"
    assert all(isinstance(s,str) and s for s in labels)
    assert labels == sorted(set(labels)), "Topics must be unique and sorted"
    expected=hashlib.sha256(("\n".join(labels)+"\n").encode("utf-8")).hexdigest()
    assert obj.get("topics_sha256")==expected,"Draft topic checksum mismatch"
    assert obj.get("topic_count")==len(labels),"Draft topic count mismatch"
    ontology=CSOOntologyAdapter()
    invalid=[(s,ontology.resolve_topic(s)) for s in labels
             if ontology.resolve_topic(s)!=s]
    source=load_generation0("data/generation_0.xlsx")
    ref=build_reference_concept_set(source,ontology)
    g0=set(ref.topics)
    print("M7.2 AI DOMAIN DRAFT — READ-ONLY VERIFICATION")
    print("G0 LOs:",len(source))
    print("Frozen T_G0 concepts:",len(g0))
    print("Proposed draft concepts:",len(labels))
    print("Exact canonical CSO concepts:",len(labels)-len(invalid))
    print("CSO node failures:", invalid)
    print("Draft concepts absent from frozen T_G0:",len(set(labels)-g0))
    print("Draft checksum:",expected)
    print("Human approval: NOT PROVIDED; Condition C remains blocked")
    assert not invalid, "At least one draft label was not a strict canonical CSO node"
    print("READ-ONLY DRAFT INTEGRITY: PASS")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
