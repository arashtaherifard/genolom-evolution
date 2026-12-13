"""M7.3 Step 43: provenance-aware *shadow* semantic adjudication contract.

This is NOT a trained semantic model or an active mutation gate.
Definitive verdicts require TWO concordant, distinct self-reported human reviewers
of evidence explicitly verified to represent the CURRENT realized LO content.
Lexical anchors, an original G0 source, descriptions, and AI annotations remain
advisory. The caller must independently verify provenance and reviewer identities.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from hashlib import sha256
from typing import Literal, Sequence

Verdict = Literal["SUPPORTED", "UNSUPPORTED", "INSUFFICIENT_EVIDENCE"]
EvidenceKind = Literal[
    "VERIFIED_CURRENT_CONTENT", "DIRECT_G0_SOURCE", "INHERITED_DESCRIPTION",
    "DESCRIPTION_PROXY", "GENERIC_PLACEHOLDER", "MISSING"
]
ReviewerKind = Literal["HUMAN", "AI_PROVISIONAL"]


def evidence_digest(text: str) -> str:
    """Immutable link between a review and the exact text that was reviewed."""
    return sha256(str(text).encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class Review:
    reviewer_id: str
    reviewer_kind: ReviewerKind
    score: int | None   # 0 unsupported, 1 indirect, 2 explicit, None insufficient
    evidence_sha256: str
    keyword: str
    rationale: str = ""


@dataclass(frozen=True)
class Assessment:
    evaluator_version: str
    verdict: Verdict
    reason: str
    evidence_kind: EvidenceKind
    evidence_sha256: str
    keyword: str
    n_human_reviews: int
    n_ai_provisional_reviews: int
    lexical_anchor: bool
    mutation_decision: str = "UNCHANGED_SHADOW_ONLY"

    def to_dict(self) -> dict:
        return asdict(self)


def assess_relevance(
    *, keyword: str, text: str, evidence_kind: EvidenceKind,
    provenance_verified: bool = False, reviews: Sequence[Review] = (),
) -> Assessment:
    """Conservative tri-state adjudication, *never* a mutation decision.

    A missing phrase never implies semantic unsupportedness. A phrase match is
    only a lexical observation. AI-only reviews never yield final verdicts.
    Score 1 is deliberately abstained (partial support), not forced positive.
    """
    if not keyword or not keyword.strip():
        raise ValueError("keyword must be nonempty")
    if evidence_kind not in {
        "VERIFIED_CURRENT_CONTENT", "DIRECT_G0_SOURCE", "INHERITED_DESCRIPTION",
        "DESCRIPTION_PROXY", "GENERIC_PLACEHOLDER", "MISSING",
    }:
        raise ValueError("unrecognized evidence kind")
    if evidence_kind == "MISSING" and str(text).strip():
        raise ValueError("MISSING evidence cannot contain text")
    if evidence_kind != "MISSING" and not str(text).strip():
        raise ValueError("nonmissing evidence must have text")

    # Reuse the canonical Step-41 tokenizer to avoid competing lexical rules.
    from genolom_evolution.evolution.semantic_evidence import has_full_phrase
    digest = evidence_digest(text)
    observed = has_full_phrase(text, keyword)
    reviewer_ids: set[str] = set()
    valid_human: list[Review] = []
    n_ai = 0
    for review in reviews:
        if review.reviewer_kind not in ("HUMAN", "AI_PROVISIONAL"):
            raise ValueError("unknown reviewer_kind")
        if not review.reviewer_id.strip() or review.reviewer_id in reviewer_ids:
            raise ValueError("reviewer IDs must be nonempty and distinct")
        reviewer_ids.add(review.reviewer_id)
        if review.score not in (0, 1, 2, None):
            raise ValueError("score must be 0,1,2 or None")
        if review.evidence_sha256 != digest or review.keyword.casefold().strip() != keyword.casefold().strip():
            raise ValueError("review must refer to the exact evidence and keyword")
        if review.reviewer_kind == "HUMAN":
            valid_human.append(review)
        else:
            n_ai += 1

    verdict: Verdict = "INSUFFICIENT_EVIDENCE"
    if evidence_kind != "VERIFIED_CURRENT_CONTENT" or not provenance_verified:
        reason = "NO_VERIFIED_CURRENT_CONTENT_PROVENANCE"
    elif len(valid_human) < 2:
        reason = "TWO_INDEPENDENT_HUMAN_REVIEWS_REQUIRED"
    elif len(valid_human) != 2:
        # Avoid selecting favorable pairs post hoc; a separate adjudication
        # protocol must handle panels with >2 annotations.
        reason = "MORE_THAN_TWO_HUMAN_REVIEWS_NEED_ADJUDICATION"
    elif valid_human[0].score == valid_human[1].score == 2:
        verdict, reason = "SUPPORTED", "TWO_HUMAN_EXPLICIT_AGREEMENT"
    elif valid_human[0].score == valid_human[1].score == 0:
        verdict, reason = "UNSUPPORTED", "TWO_HUMAN_UNSUPPORTED_AGREEMENT"
    else:
        reason = "DISAGREEMENT_OR_PARTIAL_OR_UNASSESSABLE"
    return Assessment(
        evaluator_version="M7.3-ADJUDICATION-CONTRACT-V1", verdict=verdict,
        reason=reason, evidence_kind=evidence_kind,
        evidence_sha256=digest, keyword=keyword.strip(),
        n_human_reviews=len(valid_human), n_ai_provisional_reviews=n_ai,
        lexical_anchor=observed,
    )


__all__ = ["Review", "Assessment", "evidence_digest", "assess_relevance"]
