#!/usr/bin/env python3
"""M7.2 evaluation-only diagnostics for completed genome-evolution run snapshots.

Reads existing artifacts. Never changes engine/source data or the run directories.
Outputs are standalone analysis tables, not replacements for frozen metrics.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
import csv
import hashlib
import json
import math
import random
import statistics

RUN_IDS = {
    "A": "m72-pilot-a-g50-seed42-20261128-191807",
    "B": "m72-pilot-b-g50-seed42-20261128-193742",
    "C": "m72-pilot-c-g50-seed42-20261128-195627",
}
APPROVED_SHA256 = "06abf5a555e51fb56da316f2ecf457b83189f2f455b5655f33f1be3804186bbb"
SIGNATURE_FIELDS = (
    "interactivityType", "learningResourceType", "interactivityLevel",
    "semanticDensity", "intendedEndUserRole", "context", "typicalAgeRange",
    "difficulty", "typicalLearningTime", "language", "keywords",
)


def genome_signature(genome: dict) -> tuple:
    """Same fields, order and time rounding as GenoLOMGenome.signature().

    Description is intentionally NOT part of the frozen genome signature.
    Keyword order IS part of that signature.
    """
    return (
        str(genome.get("interactivityType", "")),
        str(genome.get("learningResourceType", "")),
        str(genome.get("interactivityLevel", "")),
        str(genome.get("semanticDensity", "")),
        str(genome.get("intendedEndUserRole", "")),
        str(genome.get("context", "")),
        str(genome.get("typicalAgeRange", "")),
        str(genome.get("difficulty", "")),
        round(float(genome.get("typicalLearningTime") or 0.0), 6),
        str(genome.get("language", "")),
        tuple(str(k) for k in genome.get("keywords", [])),
    )


def shannon(values) -> float:
    counts = Counter(values)
    total = sum(counts.values())
    return -sum((c / total) * math.log(c / total) for c in counts.values()) if total else 0.0


def summary_stats(values: list[float], prefix: str) -> dict:
    values = sorted(float(v) for v in values if v is not None and math.isfinite(float(v)))
    n = len(values)
    if not n:
        return {prefix + k: None for k in ("_n", "_mean", "_std", "_median", "_p10", "_p90") } | {prefix + "_n": 0}

    def quantile(q):
        position = (n - 1) * q
        lo = int(math.floor(position))
        hi = int(math.ceil(position))
        return values[lo] + (values[hi] - values[lo]) * (position - lo)

    return {
        prefix + "_n": n,
        prefix + "_mean": statistics.fmean(values),
        prefix + "_std": statistics.pstdev(values),
        prefix + "_median": quantile(0.5),
        prefix + "_p10": quantile(0.1),
        prefix + "_p90": quantile(0.9),
    }


def canonical_topics_for_LO(genome: dict, resolve_topic) -> tuple[set[str], int, int]:
    """Reproduce frozen LO-level direct-coverage normalization.

    First deduplicate raw strings case-insensitively, then resolve via CSO and
    deduplicate canonical nodes within the LO. No descendant expansion for Recall.
    """
    seen_raw = set()
    resolved_topics = set()
    unresolved = 0
    raw_count = 0
    for raw in genome.get("keywords") or []:
        keyword = str(raw).strip()
        if not keyword or keyword.casefold() in seen_raw:
            continue
        seen_raw.add(keyword.casefold())
        raw_count += 1
        resolved = resolve_topic(keyword)
        if resolved is None:
            unresolved += 1
        else:
            resolved_topics.add(str(resolved))
    return resolved_topics, unresolved, raw_count


def per_concept_diversity(population: list[dict], reference: set[str], domain: set[str],
                          resolve_topic=None) -> list[dict]:
    """LOM format entropy over DISTINCT genome signatures per canonical concept.

    Genome signature is the existing frozen definition, not a new variant rule.
    Canonicalization matches reference metrics; clones do not inflate format entropy.
    """
    if resolve_topic is None:
        resolve_topic = lambda keyword: keyword
    by_concept = defaultdict(dict)
    occurrence = Counter()
    for person in population:
        g = person["genome"]
        signature = genome_signature(g)
        format_pair = (str(g.get("learningResourceType", "")), str(g.get("interactivityType", "")))
        direct_topics, _, _ = canonical_topics_for_LO(g, resolve_topic)
        for topic in direct_topics:
            occurrence[topic] += 1
            by_concept[topic][signature] = format_pair

    rows = []
    for concept in sorted(reference | domain | set(by_concept)):
        pairs = list(by_concept.get(concept, {}).values())
        r = [p[0] for p in pairs]
        i = [p[1] for p in pairs]
        rows.append({
            "concept": concept,
            "in_frozen_reference": int(concept in reference),
            "in_approved_core": int(concept in domain),
            "occurrence_count": occurrence[concept],
            "distinct_genome_variants": len(pairs),
            "resource_type_count": len(set(r)),
            "interactivity_type_count": len(set(i)),
            "joint_format_count": len(set(pairs)),
            "resource_entropy_distinct_genomes": shannon(r),
            "interactivity_entropy_distinct_genomes": shannon(i),
            "joint_entropy_distinct_genomes": shannon(pairs),
        })
    return rows


def population_diagnostics(population: list[dict], reference: set[str], domain: set[str],
                           resolve_topic=None) -> tuple[dict, list[dict]]:
    if resolve_topic is None:
        resolve_topic = lambda keyword: keyword
    n = len(population)
    signatures = set()
    keyword_occurrences = Counter()
    raw_keyword_occurrences = 0
    unresolved_keyword_occurrences = 0
    fitness, cohesion, dependence = [], [], []
    n_keywords = []
    content_available = 0
    content_accepted = 0
    unrealized = 0
    keyword_mutation_created_active = 0
    resource_types, interactivity_types = [], []
    for person in population:
        g = person["genome"]
        signatures.add(genome_signature(g))
        if str(person.get("content") or "").strip():
            content_available += 1
            if person.get("content_status", "accepted") == "accepted":
                content_accepted += 1
        if person.get("content_status") == "unrealized":
            unrealized += 1
        if person.get("created_by") == "keyword_mutation":
            keyword_mutation_created_active += 1
        direct_topics, unresolved, n_raw = canonical_topics_for_LO(g, resolve_topic)
        unresolved_keyword_occurrences += unresolved
        raw_keyword_occurrences += n_raw
        keyword_occurrences.update(direct_topics)
        n_keywords.append(len(g.get("keywords") or []))
        resource_types.append(str(g.get("learningResourceType", "")))
        interactivity_types.append(str(g.get("interactivityType", "")))
        fitness.append(person.get("micro_fitness"))
        cohesion.append(person.get("cohesion"))
        dependence.append(person.get("dependence"))
    observed = set(keyword_occurrences)
    topics = per_concept_diversity(population, reference, domain, resolve_topic)
    topic_lookup = {x["concept"]: x for x in topics}

    def topic_entropy_mean(concepts, key):
        concepts = list(concepts)
        return statistics.fmean(topic_lookup[c][key] for c in concepts) if concepts else 0.0

    covered = reference & observed
    covered_core = domain & observed
    row = {
        "active_population_size": n,
        "LOs_with_nonempty_content": content_available,
        "LOs_with_accepted_content": content_accepted,
        "LOs_marked_unrealized": unrealized,
        "active_LOs_created_by_keyword_mutation": keyword_mutation_created_active,
        "active_unique_genome_count": len(signatures),
        "active_unique_genome_ratio": len(signatures) / n if n else 0.0,
        "active_unique_canonical_topic_count": len(observed),
        "observed_topics_outside_T_G0": len(observed - reference),
        "unresolved_raw_keyword_occurrences": unresolved_keyword_occurrences,
        "raw_keyword_occurrences": raw_keyword_occurrences,
        "reference_covered": len(covered),
        "reference_total": len(reference),
        "reference_recall_recomputed": len(covered) / len(reference) if reference else 0.0,
        "approved_core_covered": len(covered_core),
        "approved_core_total": len(domain),
        "approved_core_coverage": len(covered_core) / len(domain) if domain else 0.0,
        "noncore_reference_covered": len(covered - domain),
        "canonical_topic_LO_occurrences": sum(keyword_occurrences.values()),
        "mean_keywords_per_LO": statistics.fmean(n_keywords) if n else 0.0,
        "resource_type_entropy_individual_weighted": shannon(resource_types),
        "interactivity_type_entropy_individual_weighted": shannon(interactivity_types),
        # The following entropy averages include ZERO for uncovered concepts.
        "mean_joint_format_entropy_over_all_T_G0": topic_entropy_mean(reference, "joint_entropy_distinct_genomes"),
        "mean_joint_format_entropy_over_covered_T_G0": topic_entropy_mean(covered, "joint_entropy_distinct_genomes"),
        "mean_resource_entropy_over_all_T_G0": topic_entropy_mean(reference, "resource_entropy_distinct_genomes"),
        "mean_interactivity_entropy_over_all_T_G0": topic_entropy_mean(reference, "interactivity_entropy_distinct_genomes"),
        "mean_joint_format_entropy_over_approved_core": topic_entropy_mean(domain, "joint_entropy_distinct_genomes"),
        "canonical_topic_occurrence_entropy": shannon([keyword for keyword, count in keyword_occurrences.items() for _ in range(count)]),
    }
    row["effective_canonical_topic_count"] = math.exp(row["canonical_topic_occurrence_entropy"])
    for values, prefix in ((fitness, "micro_fitness"), (cohesion, "cohesion"), (dependence, "dependence")):
        row.update(summary_stats(values, prefix))
    return row, topics


def graph_audit(population: list[dict], adapter, condition: str, generation: int):
    """Undirected CSO shortest-path audit; NOT a prerequisite analysis."""
    pair_rows, lo_rows = [], []
    for person in population:
        keywords = list(dict.fromkeys(str(k) for k in person["genome"].get("keywords", []) if str(k)))
        distances = []
        disconnected, unresolved = 0, 0
        for a, b in combinations(sorted(keywords), 2):
            ra, rb = adapter.resolve_topic(a), adapter.resolve_topic(b)
            if ra is None or rb is None:
                status, distance = "unresolved_label", None
                unresolved += 1
            else:
                distance = adapter.undirected_distance(ra, rb)
                if distance is None:
                    status = "no_finite_path"
                    disconnected += 1
                else:
                    status = "connected"
                    distances.append(distance)
            pair_rows.append({
                "condition": condition, "generation": generation,
                "individual_id": person.get("individual_id", ""),
                "keyword_a": a, "keyword_b": b,
                "canonical_a": ra or "", "canonical_b": rb or "",
                "shortest_undirected_CSO_distance": distance,
                "status": status,
            })
        pair_total = len(keywords) * (len(keywords) - 1) // 2
        lo_rows.append({
            "condition": condition, "generation": generation,
            "individual_id": person.get("individual_id", ""),
            "keyword_count": len(keywords),
            "keyword_pair_count": pair_total,
            "connected_pairs": len(distances),
            "unresolved_label_pairs": unresolved,
            "no_finite_path_pairs": disconnected,
            "mean_distance_among_connected_pairs": statistics.fmean(distances) if distances else None,
            "max_distance_among_connected_pairs": max(distances) if distances else None,
        })
    return pair_rows, lo_rows


def load_approved_core(path: Path) -> set[str]:
    raw = path.read_bytes()
    actual = hashlib.sha256(raw).hexdigest()
    if actual != APPROVED_SHA256:
        raise ValueError(f"The approved core TXT checksum does not match: {actual}")
    words = [line.strip() for line in raw.decode("utf-8").splitlines() if line.strip()]
    if len(words) != 27 or len(set(words)) != 27:
        raise ValueError("Approved domain core must have 27 unique canonical labels")
    return set(words)


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        raise ValueError(f"No output rows for {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def sample_content_review(g50_by_condition: dict[str, list[dict]]) -> list[dict]:
    """Deterministic manual-review sample, no automatic semantic verdicts."""
    rng = random.Random(40572)
    rows = []
    for condition in ("A", "B", "C"):
        population = g50_by_condition[condition]
        if condition == "C":
            groups = {
                "keyword_mutation_created": [p for p in population if p.get("created_by") == "keyword_mutation"],
                "other": [p for p in population if p.get("created_by") != "keyword_mutation"],
            }
            take = {"keyword_mutation_created": 30, "other": 20}
        else:
            groups = {"all": population}
            take = {"all": 20}
        for cohort, members in groups.items():
            selected = rng.sample(members, min(take[cohort], len(members)))
            for person in selected:
                g = person["genome"]
                for keyword in g.get("keywords") or []:
                    rows.append({
                        "condition": condition, "cohort": cohort,
                        "individual_id": person.get("individual_id", ""),
                        "created_by": person.get("created_by", ""),
                        "parent_ids": ";".join(person.get("parent_ids") or []),
                        "keyword_to_review": keyword,
                        "all_keywords": ";".join(g.get("keywords") or []),
                        "learningResourceType": g.get("learningResourceType", ""),
                        "interactivityType": g.get("interactivityType", ""),
                        "source_type": person.get("source_type", ""),
                        "content_status": person.get("content_status", ""),
                        "can_score_text_keyword_relevance": "YES" if str(person.get("content") or "").strip() and person.get("content_status") == "accepted" else "NO",
                        "unscorable_reason": "" if str(person.get("content") or "").strip() and person.get("content_status") == "accepted" else "NO_REALIZED_ACCEPTED_CONTENT",
                        "source_page": person.get("source_page", ""),
                        "content_excerpt_300_chars": " ".join(str(person.get("content") or "").split())[:300],
                        "manual_relevance_0_1_2": "",
                        "reviewer_notes": "",
                    })
    return rows


def run_analysis(root: Path, run_ids: dict[str, str], approved_txt: Path, out: Path,
                 *, final_generation: int = 50, graph_generations: tuple[int, ...] = (0, 25, 50),
                 adapter=None) -> dict:
    approved = load_approved_core(approved_txt)
    run_paths = {condition: root / run_id for condition, run_id in run_ids.items()}
    manifests = {condition: json.loads((path / "run_manifest.json").read_text())
                 for condition, path in run_paths.items()}
    for key in ("dataset_sha256", "t_ref_sha256"):
        if len({manifest[key] for manifest in manifests.values()}) != 1:
            raise ValueError(f"Run manifests disagree about {key}")
    # The frozen T_G0 is obtained from pre-mutation G0 metrics, not C's later pool.
    g0_sets = []
    for condition, path in run_paths.items():
        m0 = json.loads((path / "metrics/generation_0000.json").read_text())
        g0_sets.append(set(m0["topic_resource_counts"]))
    if any(s != g0_sets[0] for s in g0_sets[1:]):
        raise ValueError("Frozen G0 concept sets differ across the three runs")
    reference = g0_sets[0]
    if not approved <= reference:
        raise ValueError("Approved pilot pool is not a subset of T_G0")
    graph_set = set(graph_generations)
    if adapter is None:
        from genolom_evolution.ontology.cso_adapter import CSOOntologyAdapter
        adapter = CSOOntologyAdapter()

    diagnostics, per_topic_g50, graph_pairs, graph_los = [], [], [], []
    g50_by_condition = {}
    run_meta = {}
    for condition, path in run_paths.items():
        summary = json.loads((path / "summary.json").read_text())
        if summary["completed_final_generation"] != final_generation:
            raise ValueError(f"{condition} did not complete the requested G{final_generation}")
        observed_generations = set()
        for generation in range(final_generation + 1):
            snapshot_path = path / f"generations/generation_{generation:04d}.json"
            with snapshot_path.open(encoding="utf-8") as handle:
                snapshot = json.load(handle)
            if snapshot["generation"] != generation:
                raise ValueError(f"Snapshot generation mismatch in {snapshot_path}")
            population = snapshot["active_population"]
            if snapshot["active_population_size"] != len(population):
                raise ValueError(f"Snapshot population count mismatch at {condition} G{generation}")
            base_row, topic_rows = population_diagnostics(population, reference, approved, adapter.resolve_topic)
            metric = json.loads((path / f"metrics/generation_{generation:04d}.json").read_text())
            if metric["population_size"] != len(population):
                raise ValueError(f"Metrics/snapshot population mismatch at {condition} G{generation}")
            if metric["covered_reference_topic_count"] != base_row["reference_covered"]:
                raise ValueError(f"Metrics/snapshot reference coverage mismatch at {condition} G{generation}")
            diagnostics.append({
                "condition": condition, "generation": generation,
                **base_row,
                "original_recall": metric.get("recall"),
                "original_precision": metric.get("precision"),
                "original_generation_f1": metric.get("generation_f1"),
            })
            if generation == final_generation:
                per_topic_g50.extend({"condition": condition, "generation": generation, **row} for row in topic_rows)
                g50_by_condition[condition] = population
            if generation in graph_set:
                pair_rows, lo_rows = graph_audit(population, adapter, condition, generation)
                graph_pairs.extend(pair_rows)
                graph_los.extend(lo_rows)
            observed_generations.add(generation)
            if generation % 10 == 0 or generation == final_generation:
                print(f"  {condition} generation {generation}/{final_generation} analyzed; active={len(population)}", flush=True)
        run_meta[condition] = {
            "run_id": run_ids[condition], "snapshots_analyzed": len(observed_generations),
            "g50_population": len(g50_by_condition[condition]),
            "summary_unique_genome_count_HISTORICAL": summary.get("unique_genome_count"),
        }

    out.mkdir(parents=True, exist_ok=True)
    write_csv(out / "generation_diagnostics.csv", diagnostics)
    write_csv(out / "per_concept_LOM_diversity_G50.csv", per_topic_g50)
    write_csv(out / "manual_keyword_relevance_sample_G50.csv", sample_content_review(g50_by_condition))
    if graph_pairs:
        write_csv(out / "graph_keyword_pairs_selected_generations.csv", graph_pairs)
    if graph_los:
        write_csv(out / "graph_LO_distances_selected_generations.csv", graph_los)
    g50 = [{k: v for k, v in x.items() if k in (
        "condition", "generation", "active_population_size", "active_unique_genome_count",
        "active_unique_genome_ratio", "reference_covered", "reference_recall_recomputed",
        "approved_core_covered", "noncore_reference_covered", "micro_fitness_mean",
        "cohesion_mean", "dependence_mean", "mean_joint_format_entropy_over_all_T_G0",
        "effective_keyword_count")}
           for x in diagnostics if x["generation"] == final_generation]
    write_csv(out / "G50_comparison.csv", g50)
    report = {
        "method": "M72-evaluation-only-active-snapshot-v1",
        "run_metadata": run_meta,
        "frozen_T_G0_count": len(reference),
        "approved_core_count": len(approved),
        "approved_core_txt_sha256": APPROVED_SHA256,
        "same_frozen_dataset_and_reference_across_runs": True,
        "graph_generations": list(graph_generations),
        "graph_semantics": "CSO undirected shortest paths; neither a pedagogical prerequisite nor semantic correctness label",
        "genome_signature_rule": "GenoLOMGenome.signature(): excludes description; preserves keyword order; rounds time to 6 decimal places",
        "format_diversity_rule": "Shannon entropy over LOM metadata formats of distinct genome signatures for each concept; uncovered reference concepts contribute zero to overall mean; metadata diversity is not realized resource quality",
        "manual_relevance_rule": "Stratified deterministic sample at G50; review fields blank; only accepted individuals with nonempty content may be text-scored; genome-only offspring normally have no content",
        "fitness_rule": "Reads stored individual micro_fitness, cohesion and dependence without recomputation",
        "original_metric_rule": "Copies frozen generation-level Recall, Precision and F1 alongside independently recomputed canonical direct-topic coverage",
        "canonicalization_rule": "CSOOntologyAdapter.resolve_topic, same case-insensitive raw keyword dedup as frozen macro metrics, then direct canonical topic coverage only",
        "no_evolution_artifacts_changed": True,
    }
    (out / "analysis_manifest.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("outputs/evolution"))
    p.add_argument("--approved-txt", type=Path, default=Path("reviews/m72_domain/GenoLOM_M72_AI_Draft_Core_27.txt"))
    p.add_argument("--output", type=Path, default=Path("outputs/m72_evaluation/seed42"))
    p.add_argument("--run-a", default=RUN_IDS["A"])
    p.add_argument("--run-b", default=RUN_IDS["B"])
    p.add_argument("--run-c", default=RUN_IDS["C"])
    p.add_argument("--final-generation", type=int, default=50)
    p.add_argument("--graph-generations", default="0,25,50", help="Comma-delimited saved generations, or empty string to skip the CSO audit")
    args = p.parse_args()
    graph_generations = tuple(sorted({int(x) for x in args.graph_generations.split(",") if x.strip()}))
    if any(g < 0 or g > args.final_generation for g in graph_generations):
        p.error("Graph generations must lie within 0..final-generation")
    print("M7.2 READ-ONLY SNAPSHOT DIAGNOSTICS", flush=True)
    report = run_analysis(
        args.root, {"A": args.run_a, "B": args.run_b, "C": args.run_c},
        args.approved_txt, args.output,
        final_generation=args.final_generation,
        graph_generations=graph_generations,
    )
    print("Complete:", args.output.resolve(), flush=True)
    print("Frozen G0 concepts:", report["frozen_T_G0_count"], flush=True)
    print("Approved domain concepts:", report["approved_core_count"], flush=True)
    print("Graph audit generations:", graph_generations, flush=True)
    print("STEP 24 SNAPSHOT DIAGNOSTICS: PASS", flush=True)


if __name__ == "__main__":
    main()
