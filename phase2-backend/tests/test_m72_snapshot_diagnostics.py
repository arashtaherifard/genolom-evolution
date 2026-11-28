"""Tests for Step 24's evaluation-only calculations (no CSO installation required)."""
import csv
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "scripts" / "M72_snapshot_diagnostics.py"
SPEC = importlib.util.spec_from_file_location("m72_diag", SOURCE)
M = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = M
SPEC.loader.exec_module(M)


class FakeAdapter:
    def resolve_topic(self, name):
        return name if name in {"computer science", "software", "internet"} else None

    def undirected_distance(self, a, b):
        if {a, b} == {"computer science", "software"}:
            return 2
        return None


def person(identifier, topics=("computer science",), *, resource="Question", interaction="Active", fitness=0.7, origin="initial_population"):
    return {
        "individual_id": identifier,
        "genome": {
            "interactivityType": interaction,
            "learningResourceType": resource,
            "interactivityLevel": "Medium",
            "semanticDensity": "Low",
            "intendedEndUserRole": "Learner",
            "context": "Higher Education",
            "typicalAgeRange": "18+",
            "difficulty": "Easy",
            "typicalLearningTime": 1.0,
            "description": "Example question",
            "language": "English (en)",
            "keywords": list(topics),
        },
        "micro_fitness": fitness,
        "cohesion": 0.6,
        "dependence": 0.8,
        "created_by": origin,
        "content_status": "accepted" if origin == "initial_population" else "unrealized",
        "content": "This question introduces computer science and its use in education.",
        "parent_ids": ["G0-1"],
        "source_type": "Question",
        "source_page": "3",
    }


class SnapshotDiagnosticsTests(unittest.TestCase):
    def test_signature_matches_genolom_frozen_field_selection(self):
        one = person("x")
        two = person("y")
        two["genome"]["description"] = "Different description is excluded"
        self.assertEqual(M.genome_signature(one["genome"]), M.genome_signature(two["genome"]))
        two["genome"]["keywords"] = ["internet"]
        self.assertNotEqual(M.genome_signature(one["genome"]), M.genome_signature(two["genome"]))

    def test_keyword_order_remains_part_of_signature(self):
        a = person("x", ("computer science", "software"))["genome"]
        b = person("y", ("software", "computer science"))["genome"]
        self.assertNotEqual(M.genome_signature(a), M.genome_signature(b))

    def test_clones_do_not_inflate_format_entropy(self):
        pop = [person(str(x), ("computer science",)) for x in range(25)]
        rows = M.per_concept_diversity(pop, {"computer science", "software"}, set())
        d = {r["concept"]: r for r in rows}
        self.assertEqual(d["computer science"]["distinct_genome_variants"], 1)
        self.assertEqual(d["computer science"]["joint_entropy_distinct_genomes"], 0.0)
        self.assertEqual(d["software"]["occurrence_count"], 0)
        self.assertEqual(d["software"]["joint_entropy_distinct_genomes"], 0.0)

    def test_format_diversity_positive_for_multiple_distinct_genomes(self):
        pop = [person("x", resource="Question"), person("y", resource="Video")]
        rows = M.per_concept_diversity(pop, {"computer science"}, set())
        self.assertEqual(rows[0]["distinct_genome_variants"], 2)
        self.assertAlmostEqual(rows[0]["resource_entropy_distinct_genomes"], 0.69314718056)
        self.assertEqual(rows[0]["interactivity_entropy_distinct_genomes"], 0.0)

    def test_population_active_uniqueness_and_reference_coverage(self):
        pop = [person("x", ("computer science",)), person("y", ("computer science",)),
               person("z", ("software",), resource="Video")]
        metrics, _ = M.population_diagnostics(pop, {"computer science", "software", "internet"},
                                               {"computer science", "software"})
        self.assertEqual(metrics["active_unique_genome_count"], 2)
        self.assertAlmostEqual(metrics["active_unique_genome_ratio"], 2 / 3)
        self.assertEqual(metrics["reference_covered"], 2)
        self.assertAlmostEqual(metrics["reference_recall_recomputed"], 2 / 3)
        self.assertEqual(metrics["approved_core_covered"], 2)

    def test_canonical_keyword_aliases_match_original_reference_recall(self):
        def resolve(keyword):
            return {"hardware": "computer hardware", "computer hardware": "computer hardware",
                    "software": "software"}.get(keyword)
        pop = [person("x", ("hardware",)), person("y", ("computer hardware", "software"))]
        base, rows = M.population_diagnostics(pop, {"computer hardware", "software"},
                                              {"computer hardware"}, resolve)
        self.assertEqual(base["reference_covered"], 2)
        self.assertEqual(base["approved_core_covered"], 1)
        self.assertEqual(base["unresolved_raw_keyword_occurrences"], 0)
        by_topic = {r["concept"]: r for r in rows}
        self.assertEqual(by_topic["computer hardware"]["occurrence_count"], 2)

    def test_missing_fitness_values_are_not_treated_as_zero(self):
        pop = [person("x", fitness=1.0), person("y", fitness=None, resource="Video")]
        metrics, _ = M.population_diagnostics(pop, {"computer science"}, {"computer science"})
        self.assertEqual(metrics["micro_fitness_n"], 1)
        self.assertEqual(metrics["micro_fitness_mean"], 1.0)

    def test_no_keyword_pairs_are_not_reported_as_distance_zero(self):
        pairs, los = M.graph_audit([person("x", ())], FakeAdapter(), "C", 50)
        self.assertEqual(pairs, [])
        self.assertIsNone(los[0]["mean_distance_among_connected_pairs"])
        self.assertEqual(los[0]["keyword_pair_count"], 0)

    def test_connected_and_disconnected_and_unresolved_graph_pairs(self):
        pop = [person("x", ("computer science", "software", "internet", "unknown"))]
        pairs, los = M.graph_audit(pop, FakeAdapter(), "C", 50)
        self.assertEqual(len(pairs), 6)
        self.assertEqual(los[0]["connected_pairs"], 1)
        self.assertEqual(los[0]["no_finite_path_pairs"], 2)
        self.assertEqual(los[0]["unresolved_label_pairs"], 3)
        self.assertEqual(los[0]["mean_distance_among_connected_pairs"], 2.0)

    def test_unrealized_offspring_cannot_be_scored_for_text_relevance(self):
        x = person("x", origin="keyword_mutation")
        x["content"] = ""
        rows = M.sample_content_review({"A": [person("a")], "B": [person("b")], "C": [x]})
        mutated = next(r for r in rows if r["created_by"] == "keyword_mutation")
        self.assertEqual(mutated["can_score_text_keyword_relevance"], "NO")
        self.assertEqual(mutated["unscorable_reason"], "NO_REALIZED_ACCEPTED_CONTENT")

    def test_manual_content_review_fields_are_blank(self):
        g50 = {x: [person(x)] for x in "ABC"}
        results = M.sample_content_review(g50)
        self.assertEqual(len(results), 3)
        self.assertTrue(all(r["manual_relevance_0_1_2"] == "" for r in results))

    def test_real_approved_pool_sha256(self):
        txt = Path(__file__).parents[1] / "reviews" / "m72_domain" / "GenoLOM_M72_AI_Draft_Core_27.txt"
        if not txt.is_file():
            self.skipTest("Optional exact approved-text fixture unavailable")
        words = M.load_approved_core(txt)
        self.assertEqual(len(words), 27)

    def test_readonly_end_to_end_with_short_synthetic_runs(self):
        # All synthetic artifacts remain unchanged; diagnostics go elsewhere.
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "evolution"
            ref = {"computer science", "software", "internet"}
            for condition in "ABC":
                run = root / f"run-{condition}"
                (run / "generations").mkdir(parents=True)
                (run / "metrics").mkdir(parents=True)
                (run / "run_manifest.json").write_text(json.dumps({"dataset_sha256":"same", "t_ref_sha256":"same"}))
                (run / "summary.json").write_text(json.dumps({"completed_final_generation":2,"unique_genome_count":4}))
                for gen in range(3):
                    pop = [person(f"{condition}-{gen}", ("computer science", "software"))]
                    snap = {"generation": gen, "active_population_size": len(pop), "active_population": pop}
                    (run / f"generations/generation_{gen:04d}.json").write_text(json.dumps(snap))
                    (run / f"metrics/generation_{gen:04d}.json").write_text(json.dumps({
                        "population_size":len(pop), "covered_reference_topic_count":2,
                        "topic_resource_counts":{k:1 for k in sorted(ref)} if gen==0 else {},
                        "recall":2/3, "precision":1, "generation_f1":.8,
                    }))
            # Override only the domain set for synthetic fixture via stub; use known real text.
            source_txt = Path(__file__).parents[1] / "reviews" / "m72_domain" / "GenoLOM_M72_AI_Draft_Core_27.txt"
            if not source_txt.is_file():
                self.skipTest("Optional exact approved-text fixture unavailable")
            # Synthetic reference must also include all 27 approved topics.
            approved = M.load_approved_core(source_txt)
            for condition in "ABC":
                run = root / f"run-{condition}"
                path = run / "metrics/generation_0000.json"
                metric = json.loads(path.read_text())
                metric["topic_resource_counts"] = {k: 1 for k in sorted(ref | approved)}
                path.write_text(json.dumps(metric))
            before = (root / "run-A/generations/generation_0002.json").read_bytes()
            out = Path(td) / "diagnostics"
            report = M.run_analysis(root, {c:f"run-{c}" for c in "ABC"}, source_txt, out,
                                    final_generation=2, graph_generations=(0, 2), adapter=FakeAdapter())
            self.assertTrue(report["same_frozen_dataset_and_reference_across_runs"])
            self.assertEqual(before, (root / "run-A/generations/generation_0002.json").read_bytes())
            with (out / "generation_diagnostics.csv").open() as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 9)
            self.assertTrue((out / "manual_keyword_relevance_sample_G50.csv").is_file())
            self.assertTrue((out / "graph_keyword_pairs_selected_generations.csv").is_file())
            self.assertTrue((out / "G50_comparison.csv").is_file())


if __name__ == "__main__":
    unittest.main()
