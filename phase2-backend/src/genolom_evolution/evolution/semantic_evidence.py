"""M7.3-SHADOW-V1: read-only lexical evidence descriptors, NOT a semantic gate.

No ontology, model, RNG, network, or evolutionary algorithm dependencies.
No judgments about educational correctness or content relevance are made.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import re
import unicodedata
from typing import Literal

Action = Literal["ADD", "REMOVE", "REPLACE"]


def phrase_tokens(value: str) -> tuple[str, ...]:
    norm = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return tuple(re.findall(r"[^\W_]+", norm, flags=re.UNICODE))


def has_full_phrase(text: str, phrase: str) -> bool:
    words, needle = phrase_tokens(text), phrase_tokens(phrase)
    return bool(needle) and len(needle) <= len(words) and any(
        words[i:i + len(needle)] == needle for i in range(len(words) - len(needle) + 1)
    )


def evidence_quality(description: str) -> str:
    """Coarse deterministic quality flags; not a semantic classifier.

    This flags *some* known generic templates, not every weak description.
    """
    d = " ".join(phrase_tokens(description))
    if not d:
        return "MISSING"
    if (
        "fusion target derived deterministically" in d
        or "description itself was excluded" in d
        or "created via fusion" in d
        or "created through fusion" in d
    ):
        return "KNOWN_PLACEHOLDER"
    if (
        d.startswith("represents the chapter title")
        or d.startswith("represents a chapter title")
        or d.startswith("chapter title introducing")
        or d.startswith("generic learning object")
    ):
        return "GENERIC_HEADING"
    if len(phrase_tokens(description)) < 6:
        return "SHORT_DESCRIPTION"
    return "UNVERIFIED_DESCRIPTION_PROXY"


@dataclass(frozen=True)
class ShadowEvidence:
    evaluator_version: str
    action: Action
    evidence_quality: str
    direct_g0_parent: bool
    description_word_count: int
    added_keyword_anchor: bool | None
    removed_keyword_anchor: bool | None
    advisory: str
    semantic_verdict: str
    mutation_decision: str

    def to_dict(self) -> dict:
        return asdict(self)


def evaluate_shadow(
    *, action: Action, description: str, parent_id: str = "",
    added_keyword: str | None = None, removed_keyword: str | None = None,
) -> ShadowEvidence:
    """Report text evidence without accepting/rejecting any proposed mutation.

    G0 in parent ID signals direct-parent origin only; it is NOT content provenance.
    Missing phrase means unknown relevance, never 'unsupported'.
    """
    if action not in ("ADD", "REMOVE", "REPLACE"):
        raise ValueError(f"Unsupported action: {action}")
    if action in ("ADD", "REPLACE") and not str(added_keyword or "").strip():
        raise ValueError("An added keyword is required for ADD/REPLACE")
    if action in ("REMOVE", "REPLACE") and not str(removed_keyword or "").strip():
        raise ValueError("A removed keyword is required for REMOVE/REPLACE")

    quality = evidence_quality(description)
    added_anchor = (has_full_phrase(description, added_keyword) if action in ("ADD", "REPLACE") else None)
    removed_anchor = (has_full_phrase(description, removed_keyword) if action in ("REMOVE", "REPLACE") else None)
    if quality in {"MISSING", "KNOWN_PLACEHOLDER", "GENERIC_HEADING", "SHORT_DESCRIPTION"}:
        advisory = "INSUFFICIENT_DESCRIPTION"
    elif removed_anchor:
        advisory = "OLD_KEYWORD_LEXICALLY_ANCHORED"
    elif added_anchor:
        advisory = "NEW_KEYWORD_LEXICALLY_ANCHORED"
    else:
        advisory = "NO_EXPLICIT_LEXICAL_ANCHOR"

    return ShadowEvidence(
        evaluator_version="M7.3-SHADOW-V1",
        action=action,
        evidence_quality=quality,
        direct_g0_parent=str(parent_id).startswith("G0_LO_"),
        description_word_count=len(phrase_tokens(description)),
        added_keyword_anchor=added_anchor,
        removed_keyword_anchor=removed_anchor,
        advisory=advisory,
        semantic_verdict="UNDETERMINED",  # Never infer semantic support from lexical overlap.
        mutation_decision="UNCHANGED_SHADOW_ONLY",
    )


__all__ = ["ShadowEvidence", "phrase_tokens", "has_full_phrase", "evidence_quality", "evaluate_shadow"]
