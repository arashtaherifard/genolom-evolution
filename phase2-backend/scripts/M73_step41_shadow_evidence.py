#!/usr/bin/env python3
"""M7.3 Step 41: read-only shadow evidence audit of existing M7.2 C logs.

Does not alter evolution code or prior runs. No new mutation is proposed.
Not a semantic relevance model and not a prospective M7.3 acceptance estimate.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys

# Supports invocation as `python scripts/M73_step41_shadow_evidence.py` from root.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))
from genolom_evolution.evolution.semantic_evidence import evaluate_shadow  # noqa: E402

RUNS = {
    42: "m72-pilot-c-g50-seed42-20261128-195627",
    43: "m72-repl-c-g50-seed43-20261201-113205",
    44: "m72-repl-c-g50-seed44-20261201-153100-334990",
}
EXPECTED_COUNTS = {42: 2317, 43: 2451, 44: 2393}
EXPECTED_DOMAIN_SHA = "06abf5a555e51fb56da316f2ecf457b83189f2f455b5655f33f1be3804186bbb"


def _read_run(root: Path, seed: int) -> tuple[dict, list[dict]]:
    run = root / "outputs" / "evolution" / RUNS[seed]
    manifest_path = run / "run_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("seed") != seed:
        raise ValueError(f"seed {seed}: run manifest seed mismatch")
    log = run / "logs/evolution_events.jsonl"
    if not log.is_file():
        log = run / "logs/keyword_mutation_events.jsonl"
    seen: set[str] = set()
    result: list[dict] = []
    for number, line in enumerate(log.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("event_type") != "keyword_mutation":
            continue
        payload = event.get("payload", {})
        if not payload.get("applied"):
            raise ValueError(f"seed {seed}, line {number}: unexpected unapplied keyword mutation event")
        if payload.get("domain_pool_sha256") != EXPECTED_DOMAIN_SHA:
            raise ValueError(f"seed {seed}, line {number}: domain checksum mismatch")
        eid = str(event.get("event_id", ""))
        if not eid or eid in seen:
            raise ValueError(f"seed {seed}: missing/duplicate event id {eid!r}")
        seen.add(eid)
        action = payload["action"]
        genome = payload["target_genome"]
        description = str(genome.get("description") or "")
        screen = evaluate_shadow(
            action=action,
            description=description,
            parent_id=str(payload.get("parent_id") or ""),
            added_keyword=payload.get("keyword_added"),
            removed_keyword=payload.get("keyword_removed"),
        )
        result.append({
            "seed": seed, "run_id": RUNS[seed], "event_id": eid,
            "generation": int(event["generation"]),
            "parent_id": str(payload.get("parent_id") or ""),
            "description_sha256": hashlib.sha256(description.encode("utf-8")).hexdigest(),
            "edited_keyword_added": str(payload.get("keyword_added") or ""),
            "edited_keyword_removed": str(payload.get("keyword_removed") or ""),
            **screen.to_dict(),
        })
    if len(result) != EXPECTED_COUNTS[seed]:
        raise ValueError(f"seed {seed}: expected {EXPECTED_COUNTS[seed]} events; found {len(result)}")
    return manifest, result


def _csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError("CSV requires rows")
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), extrasaction="raise")
        writer.writeheader()
        for row in rows:
            # Harden against spreadsheet formula interpretation.
            writer.writerow({k: ("'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v) for k, v in row.items()})


def audit(root: Path, output: Path, seeds: tuple[int, ...] = (42, 43, 44)) -> dict:
    root = root.resolve()
    core = root / "reviews/m72_domain/GenoLOM_M72_AI_Draft_Core_27.txt"
    if hashlib.sha256(core.read_bytes()).hexdigest() != EXPECTED_DOMAIN_SHA:
        raise ValueError("Frozen approved domain file checksum mismatch")
    if not seeds or any(s not in RUNS for s in seeds):
        raise ValueError("Unknown seed requested")
    all_rows: list[dict] = []
    manifests: dict[int, dict] = {}
    for seed in seeds:
        manifest, rows = _read_run(root, seed)
        all_rows.extend(rows)
        manifests[seed] = manifest
        print(f"Seed {seed}: {len(rows)} events, {sum(x['advisory']=='INSUFFICIENT_DESCRIPTION' for x in rows)} weak-description flags", flush=True)
    for key in ("dataset_sha256", "t_ref_sha256"):
        if len({m[key] for m in manifests.values()}) != 1:
            raise ValueError(f"Frozen reference mismatch across seeds: {key}")
    groups: dict[tuple[int,str,str,str], int] = defaultdict(int)
    for row in all_rows:
        groups[(row["seed"], row["action"], row["evidence_quality"], row["advisory"])] += 1
    summary = [dict(seed=s, action=a, evidence_quality=q, advisory=v, events=n)
               for (s,a,q,v),n in sorted(groups.items())]
    description_sets = {s: {row["description_sha256"] for row in all_rows if row["seed"] == s} for s in seeds}
    audit_manifest = {
        "study": "M7.3_STEP41_SHADOW_EVIDENCE_V1",
        "status": "READ_ONLY_NO_GATE_NO_SEMANTIC_CLAIMS",
        "source_runs": {str(s): RUNS[s] for s in seeds},
        "frozen_approved_pool_sha256": EXPECTED_DOMAIN_SHA,
        "frozen_dataset_sha256": next(iter(manifests.values()))["dataset_sha256"],
        "frozen_reference_sha256": next(iter(manifests.values()))["t_ref_sha256"],
        "total_events": len(all_rows),
        "distinct_descriptions_across_seeds": len({r["description_sha256"] for r in all_rows}),
        "per_seed_description_counts": {str(s): len(description_sets[s]) for s in seeds},
        "action_counts": dict(Counter(r["action"] for r in all_rows)),
        "advisory_counts": dict(Counter(r["advisory"] for r in all_rows)),
        "quality_counts": dict(Counter(r["evidence_quality"] for r in all_rows)),
        "limitations": [
            "Lexical anchors are not semantic relevance labels.",
            "Generic heuristics identify some, not all, weak descriptions.",
            "Direct G0 parent is not equivalent to verified educational content provenance.",
            "All outcomes are shadow annotations; no mutation acceptance/rejection changes.",
            "Historical accepted M7.2 events do not define prospective M7.3 proposal rates.",
        ],
    }
    # Output is created only after all inputs and frozen checks validate.
    output = output if output.is_absolute() else root / output
    output.mkdir(parents=True, exist_ok=True)
    _csv(output / "shadow_event_evidence.csv", all_rows)
    _csv(output / "shadow_evidence_summary.csv", summary)
    (output / "shadow_manifest.json").write_text(json.dumps(audit_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return audit_manifest


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, default=Path("outputs/m73_evaluation/step41_shadow_evidence"))
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    args = parser.parse_args(argv)
    manifest = audit(args.project_root, args.output, tuple(args.seeds))
    print("\nSTEP 41 SHADOW EVIDENCE AUDIT: PASS")
    print("Events:", manifest["total_events"])
    print("Quality flags:", manifest["quality_counts"])
    print("Advisories:", manifest["advisory_counts"])
    print("No mutations were changed or rejected.")


if __name__ == "__main__":
    main()
