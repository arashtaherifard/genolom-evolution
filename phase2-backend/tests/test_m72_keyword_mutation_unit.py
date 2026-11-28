"""Isolated KW-MUTATION-V1 tests; does not change the evolution scheduler."""
from dataclasses import replace
import random

import pytest

from genolom_evolution.evolution.keyword_mutation import (
    mutate_keywords, viable_keyword_mutation_actions,
)
from genolom_evolution.validation.genome_validator import validate_genome


class FakeOntology:
    valid = {"a", "b", "c", "d", "e", "f", "g", "h"}
    aliases = {"b-old": "b"}

    def resolve_topic(self, topic):
        return self.aliases.get(topic, topic if topic in self.valid else None)


def parent_with(generation0, *keywords):
    parent = generation0[0]
    return replace(parent, genome=replace(parent.genome, keywords=tuple(keywords)))


def test_zero_keyword_parent_can_add(generation0):
    r = mutate_keywords(parent_with(generation0), domain_pool=["b", "a"],
                        ontology=FakeOntology(), rng=random.Random(4))
    assert r.applied and r.action == "ADD"
    assert r.new_keywords in {("a",), ("b",)}
    assert r.eligible_actions == ("ADD",)
    assert not validate_genome(r.target_genome)


def test_remove_never_produces_zero_keywords(generation0):
    parent = parent_with(generation0, "a")
    assert viable_keyword_mutation_actions(parent.genome, domain_pool=["a"],
                                           ontology=FakeOntology()) == ()
    r = mutate_keywords(parent, domain_pool=["a"],
                        ontology=FakeOntology(), rng=random.Random(2))
    assert not r.applied and r.reason == "no_feasible_keyword_action"
    assert r.target_genome == parent.genome


def test_max_seven_blocks_add_but_not_replace_or_remove(generation0):
    parent = parent_with(generation0, "a", "b", "c", "d", "e", "f", "g")
    actions = viable_keyword_mutation_actions(parent.genome, domain_pool=["h"],
                                               ontology=FakeOntology())
    assert actions == ("REMOVE", "REPLACE")
    for seed in range(10):
        r = mutate_keywords(parent, domain_pool=["h"],
                            ontology=FakeOntology(), rng=random.Random(seed))
        assert r.applied
        assert r.action in {"REMOVE", "REPLACE"}
        assert len(r.new_keywords) <= 7


def test_canonical_alias_is_not_added_twice(generation0):
    parent = parent_with(generation0, "b-old", "a")
    actions = viable_keyword_mutation_actions(parent.genome,
                    domain_pool=["b", "a", "c"], ontology=FakeOntology())
    assert actions == ("ADD", "REMOVE", "REPLACE")
    for seed in range(12):
        r = mutate_keywords(parent, domain_pool=["b", "a", "c"],
                            ontology=FakeOntology(), rng=random.Random(seed))
        assert r.keyword_added in (None, "c")
        assert r.new_keywords.count("b") == 0


def test_reproducible_with_pool_input_permutation(generation0):
    parent = parent_with(generation0, "a", "b")
    a = mutate_keywords(parent, domain_pool=["d", "c"],
                        ontology=FakeOntology(), rng=random.Random(23)).to_dict()
    b = mutate_keywords(parent, domain_pool=["c", "d"],
                        ontology=FakeOntology(), rng=random.Random(23)).to_dict()
    assert a == b
    assert a["domain_pool_sha256"]
    assert a["target_genome"]["keywords"] == a["new_keywords"]


def test_existing_metadata_not_modified(generation0):
    parent = parent_with(generation0, "a", "b")
    r = mutate_keywords(parent, domain_pool=["c"],
                        ontology=FakeOntology(), rng=random.Random(21))
    original_fields = parent.genome.to_dict()
    target_fields = r.target_genome.to_dict()
    del original_fields["keywords"]
    del target_fields["keywords"]
    assert original_fields == target_fields
    assert parent.genome.keywords == ("a", "b")


def test_no_silent_pool_normalization(generation0):
    parent = parent_with(generation0, "a")
    with pytest.raises(ValueError, match="strict canonical"):
        mutate_keywords(parent, domain_pool=["b-old"],
                        ontology=FakeOntology(), rng=random.Random(1))
    with pytest.raises(ValueError, match="duplicate"):
        mutate_keywords(parent, domain_pool=["a", "a"],
                        ontology=FakeOntology(), rng=random.Random(1))
    with pytest.raises(ValueError, match="blank"):
        mutate_keywords(parent, domain_pool=[""],
                        ontology=FakeOntology(), rng=random.Random(1))


def test_action_provenance_tracks_exact_difference(generation0):
    parent = parent_with(generation0, "a", "b")
    for seed in range(20):
        r = mutate_keywords(parent, domain_pool=["c", "d"],
                            ontology=FakeOntology(), rng=random.Random(seed))
        assert r.applied
        if r.action == "ADD":
            assert len(r.new_keywords) == len(r.old_keywords) + 1
            assert r.keyword_removed is None and r.keyword_added is not None
        elif r.action == "REMOVE":
            assert len(r.new_keywords) == len(r.old_keywords) - 1
            assert r.keyword_removed is not None and r.keyword_added is None
        else:
            assert r.action == "REPLACE"
            assert len(r.new_keywords) == len(r.old_keywords)
            assert r.keyword_removed is not None and r.keyword_added is not None
        assert not validate_genome(r.target_genome)
