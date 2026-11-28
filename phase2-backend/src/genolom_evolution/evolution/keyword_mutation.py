from __future__ import annotations

"""M7.2 KW-MUTATION-V1: isolated, genome-only keyword mutation.

OUR_OPERATIONALIZATION. Not an implementation of a uniquely specified
keyword mutation rule in the original project proposal.

This module deliberately has no scheduler or fitness integration. Call it
only with a reviewer-approved, frozen and strictly CSO-canonical domain pool.
"""

from dataclasses import dataclass, replace
from hashlib import sha256
import random
from typing import Any, Protocol, Sequence

from ..models.genome import GenoLOMGenome
from ..models.individual import Individual
from ..validation.genome_validator import validate_genome


class TopicResolver(Protocol):
    def resolve_topic(self, topic: str) -> str | None: ...


@dataclass(frozen=True, slots=True)
class KeywordMutationResult:
    parent_id: str
    applied: bool
    action: str | None
    old_keywords: tuple[str, ...]
    new_keywords: tuple[str, ...]
    keyword_removed: str | None
    keyword_added: str | None
    eligible_actions: tuple[str, ...]
    domain_pool_sha256: str
    target_genome: GenoLOMGenome
    validation_issues: tuple[dict[str, Any], ...]
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "parent_id": self.parent_id,
            "applied": self.applied,
            "action": self.action,
            "old_keywords": list(self.old_keywords),
            "new_keywords": list(self.new_keywords),
            "keyword_removed": self.keyword_removed,
            "keyword_added": self.keyword_added,
            "eligible_actions": list(self.eligible_actions),
            "domain_pool_sha256": self.domain_pool_sha256,
            "target_genome": self.target_genome.to_dict(),
            "validation_issues": list(self.validation_issues),
            "reason": self.reason,
        }


def _validated_pool(domain_pool: Sequence[str], ontology: TopicResolver) -> tuple[str, ...]:
    """Do not silently normalize ambiguous aliases in an experimental pool."""
    if isinstance(domain_pool, str):
        raise TypeError("domain_pool must be a sequence of canonical CSO labels, not a string")
    raw = tuple(str(label).strip() for label in domain_pool)
    if any(not label for label in raw):
        raise ValueError("domain_pool cannot contain blank labels")
    if len(raw) != len(set(raw)):
        raise ValueError("domain_pool cannot contain duplicate labels")
    invalid = [label for label in raw if ontology.resolve_topic(label) != label]
    if invalid:
        raise ValueError(
            "domain_pool contains labels that are not strict canonical CSO nodes: "
            + repr(invalid[:8])
        )
    # Ordering of user-supplied source rows cannot alter a seeded experiment.
    return tuple(sorted(raw))


def approved_pool_labels(domain_pool: Sequence[str], ontology: TopicResolver) -> tuple[str, ...]:
    """Validate and sort exact canonical CSO labels, without alias coercion."""
    return _validated_pool(domain_pool, ontology)


def approved_pool_checksum(pool: Sequence[str]) -> str:
    """Hash newline-separated sorted labels (UTF-8), including final newline."""
    if not pool or any(not str(label).strip() for label in pool):
        raise ValueError("An approved domain pool must contain nonblank labels")
    if len(pool) != len(set(pool)):
        raise ValueError("An approved domain pool cannot contain duplicates")
    return _pool_hash(tuple(sorted(pool)))


def _pool_hash(pool: tuple[str, ...]) -> str:
    return sha256(("\n".join(pool) + "\n").encode("utf-8")).hexdigest()


def viable_keyword_mutation_actions(
    genome: GenoLOMGenome,
    *,
    domain_pool: Sequence[str],
    ontology: TopicResolver,
    max_keywords: int = 7,
) -> tuple[str, ...]:
    """Return feasible actions in frozen order: ADD, REMOVE, REPLACE.

    The maximum applies to newly added keywords only; inherited genomes are
    never truncated to conform to it. The REMOVE floor is 1 keyword.
    """
    if max_keywords < 1:
        raise ValueError("max_keywords must be >= 1")
    pool = _validated_pool(domain_pool, ontology)
    covered = {ontology.resolve_topic(term) or term for term in genome.keywords}
    alternatives = [label for label in pool if label not in covered]
    actions: list[str] = []
    if alternatives and len(genome.keywords) < max_keywords:
        actions.append("ADD")
    if len(genome.keywords) >= 2:
        actions.append("REMOVE")
    if alternatives and len(genome.keywords) >= 1:
        actions.append("REPLACE")
    return tuple(actions)


def mutate_keywords(
    parent: Individual,
    *,
    domain_pool: Sequence[str],
    ontology: TopicResolver,
    rng: random.Random,
    max_keywords: int = 7,
) -> KeywordMutationResult:
    """Perform *one* uniformly chosen feasible action, with no rate gate.

    Existing keyword strings are preserved except for the one targeted edit.
    A new label is never added if its CSO canonical node is already present.
    Generation/offspring IDs are to be attached by the session at integration.
    """
    if max_keywords < 1:
        raise ValueError("max_keywords must be >= 1")
    pool = _validated_pool(domain_pool, ontology)
    old = parent.genome.keywords
    canonical_existing = {ontology.resolve_topic(term) or term for term in old}
    available = tuple(label for label in pool if label not in canonical_existing)
    actions: list[str] = []
    if available and len(old) < max_keywords:
        actions.append("ADD")
    if len(old) >= 2:
        actions.append("REMOVE")
    if available and len(old) >= 1:
        actions.append("REPLACE")
    common = {
        "parent_id": parent.individual_id,
        "old_keywords": old,
        "eligible_actions": tuple(actions),
        "domain_pool_sha256": _pool_hash(pool),
    }
    if not actions:
        return KeywordMutationResult(
            applied=False, action=None, new_keywords=old,
            keyword_removed=None, keyword_added=None,
            target_genome=parent.genome, validation_issues=(),
            reason="no_feasible_keyword_action", **common,
        )

    action = rng.choice(actions)
    removed: str | None = None
    added: str | None = None
    if action == "ADD":
        added = rng.choice(available)
        new = (*old, added)
    elif action == "REMOVE":
        index = rng.randrange(len(old))
        removed = old[index]
        new = old[:index] + old[index + 1:]
    else:  # REPLACE
        index = rng.randrange(len(old))
        removed = old[index]
        added = rng.choice(available)
        new = old[:index] + (added,) + old[index + 1:]

    target = replace(parent.genome, keywords=new)
    issues = tuple(issue.to_dict() for issue in validate_genome(target))
    return KeywordMutationResult(
        applied=not issues,
        action=action,
        new_keywords=new,
        keyword_removed=removed,
        keyword_added=added,
        target_genome=target,
        validation_issues=issues,
        reason=None if not issues else "target_genome_invalid",
        **common,
    )


__all__ = [
    "TopicResolver", "KeywordMutationResult", "viable_keyword_mutation_actions",
    "mutate_keywords", "approved_pool_labels", "approved_pool_checksum",
]
