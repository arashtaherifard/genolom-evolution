#!/usr/bin/env python3
"""Read-only audit of M7.2 exploratory Condition C G2 smoke run.

Checks run artifact integrity, approval provenance, scheduler accounting, exact
keyword edit semantics, and archived offspring provenance. Outputs no files.
No ontology import is needed; use the exact canonical pool already live-verified.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sys

EXPECTED_POOL_HASH = "06abf5a555e51fb56da316f2ecf457b83189f2f455b5655f33f1be3804186bbb"
DEFAULT_RUN = "m72-smoke-c-g2-seed42-20261128-191022"
BASELINE_RUN = "m72-smoke-a-g2-seed42-20261128-185059"
CONTROL_RUN = "m72-smoke-b-g2-seed42-20261128-184853"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def read_json(path: Path):
    if not path.is_file():
        raise AssertionError(f"Required file missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def read_jsonl(path: Path):
    if not path.is_file():
        raise AssertionError(f"Required file missing: {path}")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def check(condition: bool, message: str):
    if not condition:
        raise AssertionError(message)


def validate_keyword_edit(event, archive, allowed_topics, pool_hash):
    payload = event.get("payload") or {}
    action = payload.get("action")
    old = payload.get("old_keywords")
    new = payload.get("new_keywords")
    added = payload.get("keyword_added")
    removed = payload.get("keyword_removed")
    parent_ids = event.get("parent_ids") or []
    child_ids = event.get("individual_ids") or []
    check(payload.get("applied") is True, "Applied keyword event marked unapplied")
    check(action in ("ADD", "REMOVE", "REPLACE"), f"Unexpected action {action!r}")
    check(isinstance(old, list) and isinstance(new, list), "Missing old/new keyword lists")
    check(len(parent_ids) == 1 and len(child_ids) == 1, "Keyword event must have one parent and one offspring")
    parent_id, child_id = parent_ids[0], child_ids[0]
    check(parent_id in archive and child_id in archive, f"Event references missing archive IDs: {parent_id}, {child_id}")
    check(payload.get("parent_id") == parent_id, "Payload parent mismatch")
    check(payload.get("offspring_id") == child_id, "Payload offspring mismatch")
    check(payload.get("domain_pool_sha256") == pool_hash, "Wrong pool checksum in keyword event")
    check(archive[parent_id]["genome"]["keywords"] == old, "Old keywords do not match archived parent")
    child = archive[child_id]
    check(child["genome"]["keywords"] == new, "New keywords do not match archived child")
    check(child.get("created_by") == "keyword_mutation", "Archived child's creator is incorrect")
    check(child.get("parent_ids") == [parent_id], "Archived child's parent IDs do not match")
    check(child.get("generation_created") == event.get("generation") == payload.get("generation"), "Generation mismatch")
    check(child.get("content_status") == "unrealized", "Keyword child incorrectly marked realized")
    check(child.get("extra", {}).get("keyword_mutation") == payload, "Child provenance disagrees with lineage event")
    check(child.get("extra", {}).get("genetic_operator") == "keyword_mutation", "Child's genetic operator missing")
    check(child.get("extra", {}).get("source_parent_id") == parent_id, "Child source parent mismatch")
    check(len(set(new)) == len(new), "Exact duplicate keywords in offspring")
    eligible = payload.get("eligible_actions")
    check(isinstance(eligible, list) and action in eligible, "Action not marked feasible")
    if action == "ADD":
        check(added in allowed_topics and removed is None, "Invalid ADD target")
        check(new == old + [added], "ADD must append exactly one allowed keyword")
        check(added not in old, "ADD reused existing exact keyword")
        check(len(old) < 7, "ADD exceeded configured maximum")
    elif action == "REMOVE":
        check(added is None and removed in old, "Invalid REMOVE target")
        check(len(old) >= 2, "REMOVE violated minimum-one-keyword rule")
        check(any(new == old[:i] + old[i+1:] for i, x in enumerate(old) if x == removed), "REMOVE did not remove exactly one keyword")
    else:
        check(added in allowed_topics and removed in old, "Invalid REPLACE labels")
        check(added not in old, "REPLACE reused existing exact keyword")
        check(any(new == old[:i] + [added] + old[i+1:] for i, x in enumerate(old) if x == removed), "REPLACE did not replace exactly one keyword")
    return action


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-id", default=DEFAULT_RUN)
    p.add_argument("--root", default=".", help="phase2-backend directory")
    args = p.parse_args()
    root = Path(args.root).resolve()
    run = root / "outputs" / "evolution" / args.run_id
    check(run.is_dir(), f"Run directory missing: {run}")
    summary = read_json(run / "summary.json")
    manifest = read_json(run / "run_manifest.json")
    checksums = read_json(run / "checksums.json")
    check(isinstance(checksums, dict) and checksums, "No checksum manifest")
    actual_files = {str(f.relative_to(run)) for f in run.rglob("*") if f.is_file() and f.name != "checksums.json"}
    check(set(checksums) == actual_files, f"Checksum file list mismatch (missing {sorted(actual_files - set(checksums))[:5]}, stale {sorted(set(checksums) - actual_files)[:5]})")
    failures = [name for name, digest in checksums.items() if sha256(run / name) != digest]
    check(not failures, f"Artifact checksum mismatch: {failures[:8]}")
    check(summary.get("completed_final_generation") == 2, "Run did not complete two generations")
    check(summary.get("stop_reason") == "max_generations_reached", "Unexpected stop reason")
    check(manifest.get("seed") == 42, "Wrong seed")
    check(manifest.get("genome_only") is True and manifest.get("content_generation_called") is False, "Not a genome-only run")

    pool = read_json(root / "reviews/m72_domain/domain_core_approved.json")
    topics = pool.get("topics")
    check(isinstance(topics, list) and len(topics) == 27 and len(set(topics)) == 27, "Approved pool must contain 27 distinct labels")
    digest = hashlib.sha256(("\n".join(sorted(topics)) + "\n").encode("utf-8")).hexdigest()
    check(digest == pool.get("topics_sha256") == EXPECTED_POOL_HASH, "Local pool content/checksum mismatch")
    check(pool.get("approval_status") == "APPROVED", "Local manifest not approved")
    pool_meta = manifest.get("approved_keyword_domain_pool")
    check(isinstance(pool_meta, dict), "Run manifest lacks approved_keyword_domain_pool")
    check(pool_meta.get("topics_sha256") == EXPECTED_POOL_HASH, "Run's approved pool checksum differs")
    check(pool_meta.get("topic_count") == 27, "Wrong run approved-pool size")
    check(pool_meta.get("manifest_file_sha256") == sha256(root / "reviews/m72_domain/domain_core_approved.json"), "Local approval manifest changed since run")
    cfg = read_json(run / "config.json")
    weights = cfg.get("genome_evolution", {}).get("operator_weights", {})
    check(abs(float(weights.get("keyword_mutation", 0)) - .05) < 1e-12, "C configuration does not schedule 5% keyword mutation")
    check(float(weights.get("noop", 0)) == 0, "No-op should not be active in C")
    check(abs(sum(map(float, weights.values())) - 1) < 1e-9, "Operator weights do not sum to 1")

    policies = read_jsonl(run / "logs/generation_policy.jsonl")
    events = read_jsonl(run / "logs/evolution_events.jsonl")
    archive_records = read_jsonl(run / "archive/genome_archive.jsonl")
    archive = {i["individual_id"]: i for i in archive_records}
    check(len(archive) == len(archive_records) == summary.get("archive_size"), "Archive size or individual IDs mismatch")
    check(len(policies) == 2 and {x["generation"] for x in policies} == {1, 2}, "Unexpected generation policy records")
    attempts = sum(row.get("attempted_by_operator", {}).get("keyword_mutation", 0) for row in policies)
    successes = sum(row.get("successful_by_operator", {}).get("keyword_mutation", 0) for row in policies)
    offspring = sum(row.get("offspring_by_operator", {}).get("keyword_mutation", 0) for row in policies)
    skips = sum(row.get("skipped_by_operator", {}).get("keyword_mutation", 0) for row in policies)
    noop = sum(row.get("attempted_by_operator", {}).get("noop", 0) for row in policies)
    check(noop == 0, "Unexpected no-op attempts in C")
    check(attempts > 0, "Condition C did not select keyword mutation")
    check(successes == offspring, "Successful keyword attempts and offspring count differ")

    action_counts = Counter()
    applied_events = [e for e in events if e.get("event_type") == "keyword_mutation"]
    not_applied = [e for e in events if e.get("event_type") == "keyword_mutation_not_applied"]
    schedule_attempts = [e for e in events if e.get("event_type") == "operator_schedule_attempt" and (e.get("payload") or {}).get("operator") == "keyword_mutation"]
    schedule_skips = [e for e in events if e.get("event_type") == "operator_schedule_skipped" and (e.get("payload") or {}).get("operator") == "keyword_mutation"]
    check(len(applied_events) == offspring, "Applied keyword event count differs from offspring count")
    check(len(schedule_skips) == skips, "Scheduled keyword skips differ from policy")
    check(len(schedule_attempts) + len(schedule_skips) == attempts, "Keyword schedule accounting is inconsistent")
    check(len(not_applied) == len(schedule_attempts) - successes, "Keyword not-applied events count inconsistent")
    for event in applied_events:
        action_counts[validate_keyword_edit(event, archive, set(topics), EXPECTED_POOL_HASH)] += 1
    for event in not_applied:
        payload = event.get("payload") or {}
        check(payload.get("applied") is False, "not-applied event marked applied")
        check(payload.get("domain_pool_sha256") == EXPECTED_POOL_HASH, "Wrong pool in not-applied event")
    for event in schedule_attempts:
        count = (event.get("payload") or {}).get("offspring_count")
        check(count in (0, 1), "Invalid keyword offspring count in scheduling event")
    for row in policies:
        g = row["generation"]
        g_attempts = sum(1 for x in schedule_attempts + schedule_skips if x.get("generation") == g)
        check(g_attempts == row.get("attempted_by_operator", {}).get("keyword_mutation", 0), f"Generation {g} keyword attempt mismatch")

    for comparator, name in ((BASELINE_RUN, "A"), (CONTROL_RUN, "B")):
        other = root / "outputs/evolution" / comparator / "run_manifest.json"
        check(other.is_file(), f"Condition {name} manifest missing: {other}")
        m = read_json(other)
        check(m.get("dataset_sha256") == manifest.get("dataset_sha256"), f"G0 differs from {name}")
        check(m.get("t_ref_sha256") == manifest.get("t_ref_sha256"), f"T_ref differs from {name}")

    print("M7.2 STEP 18 — CONDITION C ARTIFACT AUDIT")
    print("Run:", args.run_id)
    print("Artifact checksums:", len(checksums), "PASS")
    print("Frozen G0 and T_ref:", "IDENTICAL across A/B/C")
    print("Approved domain pool:", len(topics), "canonical labels; SHA-256", EXPECTED_POOL_HASH)
    print("Final population:", summary.get("final_population_size"))
    print("Unique genome variants:", summary.get("unique_genome_count"))
    print("Keyword attempts:", attempts)
    print("Keyword successes:", successes)
    print("Keyword offspring:", offspring)
    print("Keyword skipped:", skips)
    print("Keyword not applied:", len(not_applied))
    print("ADD:", action_counts["ADD"], "REMOVE:", action_counts["REMOVE"], "REPLACE:", action_counts["REPLACE"])
    print("Archived offspring provenance: PASS")
    print("STEP 18 AUDIT: PASS")
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except (AssertionError, ValueError, KeyError, OSError, TypeError) as exc:
        print("STEP 18 AUDIT: FAIL —", exc, file=sys.stderr)
        sys.exit(1)
