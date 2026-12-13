"""M7.3 Step 45: model-backed *exploratory* semantic similarity (shadow only).

A cosine score is NOT entailment, content validity, an annotation or a
SUPPORTED/UNSUPPORTED verdict. All mutation decisions stay unchanged.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import math
import re
from typing import Callable, Sequence

VERSION = "M7.3-SEMANTIC-SIMILARITY-SHADOW-V1"


def chunk_text(text: str, *, max_words: int = 100) -> list[str]:
    """Deterministic bounded chunks; never silently truncate the source."""
    if max_words < 1:
        raise ValueError("max_words must be positive")
    words = str(text or "").split()
    return [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        raise ValueError("vectors must be nonempty and have identical dimensions")
    if any(not math.isfinite(float(x)) for x in (*a, *b)):
        raise ValueError("nonfinite embedding value")
    aa = sum(float(x) * float(x) for x in a)
    bb = sum(float(x) * float(x) for x in b)
    if aa <= 0.0 or bb <= 0.0:
        raise ValueError("zero-norm embedding")
    value = sum(float(x)*float(y) for x, y in zip(a, b)) / math.sqrt(aa * bb)
    return min(1.0, max(-1.0, value))


def eligible_source(text: str, source_type: str, *, min_words: int = 8) -> tuple[bool, str]:
    """A heading or short excerpt is unsuitable for detailed relevance inference."""
    if not str(text or "").strip():
        return False, "MISSING_SOURCE_TEXT"
    if str(source_type or "").casefold().startswith(("headline", "heading", "chapter title")):
        return False, "HEADING_ONLY_SOURCE"
    if len(re.findall(r"\b[\w]+\b", text)) < min_words:
        return False, "TOO_SHORT_SOURCE"
    return True, "SOURCE_TEXT_PROXY_ONLY"


@dataclass(frozen=True)
class SimilarityObservation:
    model_id: str
    keyword: str
    evidence_kind: str
    source_quality: str
    cosine_max_chunk: float | None
    n_chunks: int
    semantic_verdict: str = "INSUFFICIENT_EVIDENCE"
    mutation_decision: str = "UNCHANGED_SHADOW_ONLY"
    def to_dict(self) -> dict:
        return asdict(self)


def score_keyword(
    *, keyword: str, evidence_text: str, source_type: str,
    model_id: str, embed: Callable[[list[str]], Sequence[Sequence[float]]],
    max_words: int = 100,
) -> SimilarityObservation:
    if not keyword or not keyword.strip():
        raise ValueError("keyword required")
    if not model_id or not model_id.strip():
        raise ValueError("model_id required")
    okay, quality = eligible_source(evidence_text, source_type)
    if not okay:
        return SimilarityObservation(model_id, keyword, "DIRECT_G0_SOURCE", quality, None, 0)
    chunks = chunk_text(evidence_text, max_words=max_words)
    # Model input: bare concept label vs source-text chunk. Not semantic entailment.
    vecs = embed([keyword.strip(), *chunks])
    if len(vecs) != 1 + len(chunks):
        raise ValueError("embedding callback returned unexpected number of vectors")
    values = [cosine(vecs[0], v) for v in vecs[1:]]
    return SimilarityObservation(model_id, keyword, "DIRECT_G0_SOURCE", quality, max(values), len(chunks))


__all__ = ["VERSION", "chunk_text", "cosine", "eligible_source", "SimilarityObservation", "score_keyword"]
