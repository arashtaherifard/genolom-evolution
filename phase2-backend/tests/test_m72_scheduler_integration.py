"""M7.2 opt-in scheduling tests. Synthetic approvals in tests are NOT real approvals."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import random

import pytest

from genolom_evolution.config import load_config
from genolom_evolution.dataio.generation0 import load_generation0
from genolom_evolution.evolution.domain_pool import load_approved_domain_pool
from genolom_evolution.evolution.keyword_mutation import approved_pool_checksum
from genolom_evolution.evolution.scheduling import (
    SUPPORTED_OPERATORS, GenomeGenerationPolicy, _weighted_choice,
)
from genolom_evolution.evolution.session import PriorityEvolutionSession
from genolom_evolution.experiments.genome_evolution import CompleteGenomeEvolutionRunner

ROOT = Path(__file__).resolve().parents[1]
OLD_OPERATORS = (
    "mutation", "crossover", "fusion", "defusion", "composition", "decomposition"
)


class LocalOntology:
    name = "m72-test-ontology"

    def __init__(self, known):
        self.known = set(known)

    def resolve_topic(self, topic):
        return topic if topic in self.known else None

    def undirected_distance(self, a, b):
        return 0 if a == b else 1 if a in self.known and b in self.known else None

    def ancestor_distance(self, a, b):
        return 0 if a == b and a in self.known else None

    def hierarchy_path(self, a, b):
        return (a,) if a == b and a in self.known else None


def cfg():
    result = load_config(ROOT / "configs/genome_evolution_development.yaml")
    result["genome_evolution"]["attempt_budget"] = {
        "mode": "fixed", "value": 4, "minimum": 0, "maximum": None
    }
    result["evolution"]["maturity_age"] = 0
    result["evolution"]["longevity"]["initial_chance"] = 20.0
    return result


def create_manifest(tmp_path, ontology, topics, *, status="APPROVED", checksum=None):
    path = tmp_path / "approved.json"
    path.write_text(json.dumps({
        "schema_version": "m72-domain-core-approved-v1",
        "approval_status": status,
        "approved_by": "SYNTHETIC_TEST_REVIEWER",
        "approved_at": "2026-11-28",
        "review_record": "SYNTHETIC_TEST_REVIEW_ONLY",
        "topics": topics,
        "topics_sha256": checksum if checksum is not None else approved_pool_checksum(topics),
    }), encoding="utf-8")
    return path


def test_base_operator_order_and_random_stream_unchanged():
    assert SUPPORTED_OPERATORS[:6] == OLD_OPERATORS
    weights = cfg()["genome_evolution"]["operator_weights"]
    actual_rng = random.Random(4321)
    reference_rng = random.Random(4321)
    actual = [_weighted_choice(actual_rng, weights) for _ in range(100)]
    expected = [reference_rng.choices(
        list(OLD_OPERATORS), weights=list(weights.values()), k=1
    )[0] for _ in range(100)]
    assert actual == expected


def test_a_b_c_weights_are_intended_and_baseline_has_no_extra_operators():
    a = load_config(ROOT / "configs/genome_evolution_development.yaml")
    b = load_config(ROOT / "configs/genome_evolution_m72_noop_control.yaml")
    c = load_config(ROOT / "configs/genome_evolution_m72_keyword_TEMPLATE.yaml")
    wa = a["genome_evolution"]["operator_weights"]
    wb = b["genome_evolution"]["operator_weights"]
    wc = c["genome_evolution"]["operator_weights"]
    assert set(wa) == set(OLD_OPERATORS)
    for operator in OLD_OPERATORS:
        assert wb[operator] == pytest.approx(wa[operator] * .95)
        assert wc[operator] == pytest.approx(wa[operator] * .95)
    assert wb["noop"] == pytest.approx(.05)
    assert wc["keyword_mutation"] == pytest.approx(.05)
    assert sum(wb.values()) == pytest.approx(1)
    assert sum(wc.values()) == pytest.approx(1)


def test_noop_consumes_attempts_without_offspring_or_failure(generation0):
    config = cfg()
    config["genome_evolution"]["operator_weights"] = {"noop": 1.0}
    session = PriorityEvolutionSession(generation0[:2], config, seed=3)
    policy = GenomeGenerationPolicy(config)
    result = policy.run(session, 1)
    assert result.attempted_by_operator == {"noop": 4}
    assert result.successful_by_operator == {}
    assert result.offspring_by_operator == {}
    assert result.skipped_by_operator == {}
    assert result.failure_reasons == {}
    assert session.pending_offspring == {}
    assert all(x.generation_participations == 0 for x in session.population)
    assert len(session.lineage.events) == 4
    for event in session.lineage.events:
        assert event.event_type == "operator_schedule_attempt"
        assert event.payload["status"] == "noop_control"


def test_noop_mix_deterministic_and_5_percent_in_expectation():
    weights = load_config(ROOT / "configs/genome_evolution_m72_noop_control.yaml")\
        ["genome_evolution"]["operator_weights"]
    a = [_weighted_choice(random.Random(seed), weights) for seed in range(1200)]
    b = [_weighted_choice(random.Random(seed), weights) for seed in range(1200)]
    assert a == b
    assert 35 < a.count("noop") < 95


def test_keyword_without_pool_blocked_even_before_attempts(generation0):
    config = cfg()
    config["genome_evolution"]["operator_weights"] = {"keyword_mutation": 1}
    session = PriorityEvolutionSession(generation0[:1], config, seed=2)
    with pytest.raises(ValueError, match="approved domain pool"):
        GenomeGenerationPolicy(config).run(session, 1)
    assert not session.pending_offspring


def test_manifest_fail_closed(tmp_path):
    ontology = LocalOntology({"a", "b"})
    with pytest.raises(ValueError, match="File missing"):
        load_approved_domain_pool(tmp_path / "missing.json", ontology)
    path = create_manifest(tmp_path, ontology, ["a"], status="PENDING")
    with pytest.raises(ValueError, match="not human-approved"):
        load_approved_domain_pool(path, ontology)
    path = create_manifest(tmp_path, ontology, ["a"], checksum="broken")
    with pytest.raises(ValueError, match="sha256 mismatch"):
        load_approved_domain_pool(path, ontology)
    path = create_manifest(tmp_path, ontology, ["wrong"])
    with pytest.raises(ValueError, match="strict canonical"):
        load_approved_domain_pool(path, ontology)
    path = create_manifest(tmp_path, ontology, ["a", "a"], checksum="invalid")
    with pytest.raises(ValueError, match="duplicate"):
        load_approved_domain_pool(path, ontology)


def test_keyword_scheduling_creates_child_and_provenance(generation0, tmp_path):
    parent = replace(
        generation0[0],
        genome=replace(generation0[0].genome, keywords=("a", "b")),
    )
    ontology = LocalOntology({"a", "b", "c"})
    pool = load_approved_domain_pool(
        create_manifest(tmp_path, ontology, ["c"]), ontology,
    )
    config = cfg()
    config["genome_evolution"]["operator_weights"] = {"keyword_mutation": 1.0}
    config["genome_evolution"]["attempt_budget"]["value"] = 1
    session = PriorityEvolutionSession([parent], config, seed=23)
    session.population[0].micro_fitness = .7
    result = GenomeGenerationPolicy(
        config, ontology=ontology, approved_domain_pool=pool
    ).run(session, 1)
    assert result.attempted_by_operator == {"keyword_mutation": 1}
    assert result.successful_by_operator == {"keyword_mutation": 1}
    assert result.offspring_by_operator == {"keyword_mutation": 1}
    child = list(session.pending_offspring.values())[0]
    assert child.created_by == "keyword_mutation"
    assert child.content_status == "unrealized"
    assert child.content == ""
    assert child.target_genome.keywords == child.genome.keywords
    prov = child.extra["keyword_mutation"]
    assert prov["generation"] == 1 and prov["offspring_id"] == child.individual_id
    assert prov["domain_pool_sha256"] == pool.topics_sha256
    assert prov["action"] in {"ADD", "REMOVE", "REPLACE"}
    assert prov["old_keywords"] == ["a", "b"]
    assert prov["new_keywords"] == list(child.genome.keywords)
    assert session.population[0].generation_participations == 1
    assert any(x.event_type == "keyword_mutation" for x in session.lineage.events)
    assert any(x.event_type == "operator_schedule_attempt" for x in session.lineage.events)


def test_keyword_session_deterministic_given_pool(generation0, tmp_path):
    parent = replace(generation0[0], genome=replace(generation0[0].genome, keywords=("a", "b")))
    ontology = LocalOntology({"a", "b", "c", "d"})
    pool = load_approved_domain_pool(create_manifest(tmp_path, ontology, ["d", "c"]), ontology)
    config = cfg()
    config["genome_evolution"]["operator_weights"] = {"keyword_mutation": 1}
    config["genome_evolution"]["attempt_budget"]["value"] = 2
    out = []
    for _ in range(2):
        session = PriorityEvolutionSession([deepcopy(parent)], config, seed=928)
        session.population[0].micro_fitness = .75
        result = GenomeGenerationPolicy(config, ontology=ontology, approved_domain_pool=pool).run(session, 1)
        out.append((result.to_dict(), [x.to_dict() for x in session.pending_offspring.values()]))
    assert out[0] == out[1]


def test_complete_runner_template_c_fails_before_artifacts(tmp_path):
    generation0 = load_generation0(ROOT / "data/generation_0.xlsx")
    ontology = LocalOntology({word for x in generation0 for word in x.genome.keywords})
    config = load_config(ROOT / "configs/genome_evolution_m72_keyword_TEMPLATE.yaml")
    template_manifest = config["genome_evolution"]["keyword_mutation"]["domain_pool_manifest"]
    assert template_manifest == "reviews/m72_domain/TEMPLATE_REQUIRES_APPROVAL.json", (
        "Unapproved template must point to a separate placeholder, not the live approved pool"
    )
    # Guarantee a nonexistent manifest even after the real pool is approved.
    missing_manifest = tmp_path / "unapproved_missing_domain_pool.json"
    assert not missing_manifest.exists()
    config["genome_evolution"]["keyword_mutation"]["domain_pool_manifest"] = str(missing_manifest)
    config["outputs"]["root"] = str(tmp_path / "outputs")
    with pytest.raises(ValueError, match="File missing"):
        CompleteGenomeEvolutionRunner(config, ontology).run(
            ROOT, generation_count=1, seed=8, run_id="blocked"
        )
    assert not (tmp_path / "outputs" / "blocked").exists()


def test_noop_runner_end_to_end_exports_attempts(generation0, tmp_path):
    ontology = LocalOntology({word for x in generation0 for word in x.genome.keywords})
    config = cfg()
    config["outputs"]["root"] = str(tmp_path)
    config["genome_evolution"]["operator_weights"] = {"noop": 1}
    config["genome_evolution"]["attempt_budget"]["value"] = 3
    run = CompleteGenomeEvolutionRunner(config, ontology).run(ROOT, generation_count=1, seed=9, run_id="noop-test")
    assert run.completed_final_generation == 1
    policy_file = tmp_path / "noop-test/logs/generation_policy.jsonl"
    policy = json.loads(policy_file.read_text().splitlines()[0])
    assert policy["attempted_by_operator"] == {"noop": 3}
    assert policy["offspring_by_operator"] == {}
    metrics = (tmp_path / "noop-test/metrics/generation_metrics.csv").read_text()
    assert "attempted_noop" in metrics
    manifest = json.loads((tmp_path / "noop-test/run_manifest.json").read_text())
    assert "approved_keyword_domain_pool" not in manifest


def test_keyword_runner_with_synthetic_approved_pool_writes_audit(tmp_path, generation0):
    known = {word for x in generation0 for word in x.genome.keywords}
    ontology = LocalOntology(known)
    topics = sorted(known)[:5]
    manifest_path = create_manifest(tmp_path, ontology, topics)
    config = cfg()
    config["outputs"]["root"] = str(tmp_path / "runs")
    config["genome_evolution"]["operator_weights"] = {"keyword_mutation": 1.0}
    config["genome_evolution"]["attempt_budget"]["value"] = 8
    config["genome_evolution"]["keyword_mutation"] = {
        "max_keywords": 7, "domain_pool_manifest": str(manifest_path)
    }
    result = CompleteGenomeEvolutionRunner(config, ontology).run(
        ROOT, generation_count=1, seed=42, run_id="synthetic-c-run"
    )
    assert result.completed_final_generation == 1
    run_root = tmp_path / "runs/synthetic-c-run"
    manifest = json.loads((run_root / "run_manifest.json").read_text())
    evidence = manifest["approved_keyword_domain_pool"]
    assert evidence["topics_sha256"] == approved_pool_checksum(topics)
    assert evidence["topic_count"] == len(topics)
    schedule = json.loads((run_root / "logs/generation_policy.jsonl").read_text().splitlines()[0])
    assert schedule["attempted_by_operator"] == {"keyword_mutation": 8}
    assert schedule["offspring_by_operator"].get("keyword_mutation", 0) >= 1
    events = [json.loads(line) for line in (run_root / "logs/evolution_events.jsonl").read_text().splitlines()]
    mutation_events = [event for event in events if event["event_type"] == "keyword_mutation"]
    assert mutation_events
    assert all(event["payload"]["domain_pool_sha256"] == evidence["topics_sha256"] for event in mutation_events)


def test_scheduler_rejects_invalid_weights_before_mutating(generation0):
    config = cfg()
    for weights in ({"nonsense": 1.0}, {"noop": -0.1, "mutation": 1}, {"noop": float("nan")}, {}):
        config["genome_evolution"]["operator_weights"] = weights
        session = PriorityEvolutionSession(generation0[:2], config, seed=2)
        with pytest.raises(ValueError):
            GenomeGenerationPolicy(config).run(session, 1)
        assert not session.pending_offspring
