#!/usr/bin/env python3
"""M7.3 Step 43: read-only lexical evidence audit of direct-G0 keyword mutations.

This never judges semantics, changes a keyword, or writes into experiment runs.
A direct G0 parent ID does not guarantee current realized offspring content.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys

from genolom_evolution.evolution.semantic_evidence import has_full_phrase

RUNS = {
    42: "m72-pilot-c-g50-seed42-20261128-195627",
    43: "m72-repl-c-g50-seed43-20261201-113205",
    44: "m72-repl-c-g50-seed44-20261201-153100-334990",
}
EXPECTED_EVENTS = {42: 2317, 43: 2451, 44: 2393}
EXPECTED_DIRECT = {42: 98, 43: 109, 44: 99}
SOURCE_SHA = "3b65bb0785d6c85023ce42501746948ff54cee317b84a583b6c2da9561d95953"
POOL_SHA = "06abf5a555e51fb56da316f2ecf457b83189f2f455b5655f33f1be3804186bbb"


def load_source(path: Path) -> dict[str, dict]:
    data = path.read_bytes()
    if b"\r" in data.replace(b"\r\n", b""):
        raise ValueError(f"Unexpected standalone CR: {path}")
    if sha256(data.replace(b"\r\n", b"\n")).hexdigest() != SOURCE_SHA:
        raise ValueError(f"G0 evidence source hash mismatch: {path}")
    by_id = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if set(reader.fieldnames or []) != {"lo_id", "source_row", "page", "type", "raw_text"}:
            raise ValueError("Unexpected source evidence columns")
        for row in reader:
            key = row["lo_id"]
            if key in by_id or not key.startswith("G0_LO_"):
                raise ValueError(f"Duplicate/invalid G0 source ID: {key}")
            by_id[key] = row
    if len(by_id) != 298:
        raise ValueError(f"Expected 298 frozen G0 source rows, got {len(by_id)}")
    return by_id


def audit_run(*, seed: int, path: Path, source: dict[str, dict]):
    if seed not in RUNS:
        raise ValueError("Seed outside frozen study")
    if path.name != RUNS[seed]:
        raise ValueError("Run ID mismatch")
    manifest = json.loads((path / "run_manifest.json").read_text())
    if int(manifest.get("seed", -1)) != seed:
        raise ValueError("Run manifest seed mismatch")
    if manifest.get("approved_keyword_domain_pool", {}).get("topics_sha256") != POOL_SHA:
        raise ValueError("Approved mutation pool mismatch")
    if manifest.get("requested_final_generation") != 50:
        raise ValueError("Expected G50 experiment")
    summary = json.loads((path / "summary.json").read_text())
    if summary.get("stop_reason") != "max_generations_reached":
        raise ValueError("Experiment did not complete as expected")

    log = path / "logs/evolution_events.jsonl"
    if not log.exists():
        raise FileNotFoundError(f"Original consolidated event log missing: {log}")
    records, count, ids = [], 0, set()
    with log.open(encoding="utf-8") as handle:
        for ln, line in enumerate(handle, 1):
            if not line.strip():
                continue
            event = json.loads(line)
            if event.get("event_type") != "keyword_mutation":
                continue
            count += 1
            eid = event.get("event_id")
            if not isinstance(eid, str) or not eid or eid in ids:
                raise ValueError(f"Missing/duplicated mutation event ID at line {ln}")
            ids.add(eid)
            p = event.get("payload", {})
            if p.get("applied") is not True or p.get("domain_pool_sha256") != POOL_SHA:
                raise ValueError(f"Invalid applied/pool fields at line {ln}")
            parent = str(p.get("parent_id") or "")
            if not parent.startswith("G0_LO_"):
                continue
            if parent not in source:
                raise ValueError(f"Direct G0 parent absent from frozen source: {parent}")
            action = p.get("action")
            if action not in ("ADD", "REMOVE", "REPLACE"):
                raise ValueError(f"Unexpected action at line {ln}")
            new = p.get("keyword_added") or ""
            old = p.get("keyword_removed") or ""
            if action == "ADD" and (not new or old):
                raise ValueError("Inconsistent ADD keywords")
            if action == "REMOVE" and (not old or new):
                raise ValueError("Inconsistent REMOVE keywords")
            if action == "REPLACE" and (not old or not new):
                raise ValueError("Inconsistent REPLACE keywords")
            text = source[parent]["raw_text"]
            description = str(p.get("target_genome", {}).get("description") or "")
            records.append({
                "seed": seed,
                "generation": int(event.get("generation", -1)),
                "event_id": eid,
                "parent_g0_id": parent,
                "source_page": source[parent]["page"],
                "source_type": source[parent]["type"],
                "source_text_sha256": sha256(text.encode("utf-8")).hexdigest(),
                "description_proxy_sha256": sha256(description.encode("utf-8")).hexdigest(),
                "action": action,
                "new_keyword": new,
                "old_keyword": old,
                "new_source_anchor": int(bool(new) and has_full_phrase(text, new)),
                "old_source_anchor": int(bool(old) and has_full_phrase(text, old)),
                "new_description_anchor": int(bool(new) and has_full_phrase(description, new)),
                "old_description_anchor": int(bool(old) and has_full_phrase(description, old)),
                "semantic_verdict": "UNDETERMINED",
                "mutation_decision": "UNCHANGED_SHADOW_ONLY",
            })
    if count != EXPECTED_EVENTS[seed]:
        raise ValueError(f"Seed {seed} expected {EXPECTED_EVENTS[seed]} events, got {count}")
    if len(records) != EXPECTED_DIRECT[seed]:
        raise ValueError(f"Seed {seed} expected {EXPECTED_DIRECT[seed]} direct G0 parents, got {len(records)}")
    return records, count


def safe_csv(value):
    text = str(value)
    if text.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + text
    return text


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path.cwd())
    parser.add_argument("--source-csv", type=Path, default=None)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--seeds", type=int, nargs="+", default=[42, 43, 44])
    args = parser.parse_args(argv)
    root = args.project_root.resolve()
    source_csv = args.source_csv or root / "reviews/m73_evidence/chapter1_source_evidence.csv"
    output = args.output or root / "outputs/m73_evaluation/step43_direct_g0_source"
    seeds = sorted(set(args.seeds))
    if not seeds or not set(seeds).issubset(RUNS):
        parser.error("--seeds must be one or more of 42 43 44")

    source = load_source(source_csv)
    records, totals = [], {}
    for seed in seeds:
        result, total = audit_run(seed=seed, path=root / "outputs/evolution" / RUNS[seed], source=source)
        records += result
        totals[str(seed)] = {"all_keyword_mutation_events": total,
                             "direct_G0_parent_events": len(result)}
        print(f"Seed {seed}: {total} events; {len(result)} direct-G0 parent events", flush=True)
    buckets = defaultdict(Counter)
    for row in records:
        key = (row["seed"], row["action"])
        buckets[key]["events"] += 1
        for k in ("new_source_anchor", "old_source_anchor", "new_description_anchor", "old_description_anchor"):
            buckets[key][k] += row[k]
    output.mkdir(parents=True, exist_ok=True)
    fields = ["seed", "generation", "event_id", "parent_g0_id", "source_page", "source_type",
              "source_text_sha256", "description_proxy_sha256", "action", "new_keyword",
              "old_keyword", "new_source_anchor", "old_source_anchor",
              "new_description_anchor", "old_description_anchor",
              "semantic_verdict", "mutation_decision"]
    with (output / "direct_g0_anchor_events.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows([{k: safe_csv(v) for k, v in row.items()} for row in records])
    by_fields = ["seed", "action", "events", "new_source_anchor", "old_source_anchor",
                 "new_description_anchor", "old_description_anchor"]
    with (output / "direct_g0_anchor_summary.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=by_fields)
        w.writeheader()
        for (seed, action), counts in sorted(buckets.items()):
            w.writerow({"seed": seed, "action": action, **counts})
    info = {
        "study": "M7.3_STEP43_DIRECT_G0_LEXICAL_SOURCE_AUDIT_SHADOW_ONLY",
        "source_csv_sha256": SOURCE_SHA,
        "approved_pool_sha256": POOL_SHA,
        "seed_counts": totals,
        "total_keyword_mutation_events": sum(t["all_keyword_mutation_events"] for t in totals.values()),
        "direct_G0_parent_events": len(records),
        "limitations": [
            "Source text is original G0 raw excerpt, not necessarily realized offspring content.",
            "Phrase anchors are lexical evidence and not semantic relevance judgments.",
            "No G0 source is assigned to evolved-parent events; no unsupported verdict inferred.",
            "Original evolutionary runs are read-only and no mutations are changed.",
        ],
    }
    (output / "audit_manifest.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    print("\nSTEP 43 DIRECT G0 SOURCE AUDIT: PASS")
    print(f"Direct-G0 events: {len(records)} / {info['total_keyword_mutation_events']}")
    print(f"Output: {output}")
    return info


if __name__ == "__main__":
    main()
