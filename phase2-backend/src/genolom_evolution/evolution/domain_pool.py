from __future__ import annotations

"""M7.2 approved domain-pool loading. Refuse to activate a draft pool.

A valid manifest documents a human review; this code cannot establish that
educational review actually took place. The artifact is still auditable.
"""

from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from .keyword_mutation import (
    TopicResolver, approved_pool_checksum, approved_pool_labels,
)

SCHEMA_VERSION = "m72-domain-core-approved-v1"


@dataclass(frozen=True, slots=True)
class ApprovedDomainPool:
    topics: tuple[str, ...]
    topics_sha256: str
    approved_by: str
    approved_at: str
    review_record: str
    manifest_path: str
    manifest_file_sha256: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "topic_count": len(self.topics),
            "topics_sha256": self.topics_sha256,
            "approved_by": self.approved_by,
            "approved_at": self.approved_at,
            "review_record": self.review_record,
            "manifest_path": self.manifest_path,
            "manifest_file_sha256": self.manifest_file_sha256,
        }


def load_approved_domain_pool(path: str | Path, ontology: TopicResolver) -> ApprovedDomainPool:
    manifest_path = Path(path).resolve()
    if not manifest_path.is_file():
        raise ValueError(
            "Keyword mutation requires a human-approved domain pool manifest. "
            f"File missing: {manifest_path}"
        )
    data_bytes = manifest_path.read_bytes()
    try:
        data = json.loads(data_bytes)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Keyword domain pool manifest must be valid UTF-8 JSON") from exc
    if not isinstance(data, dict):
        raise ValueError("Keyword domain pool manifest must contain an object")
    if data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Keyword domain pool manifest has unsupported schema_version")
    if data.get("approval_status") != "APPROVED":
        raise ValueError("Keyword domain pool is not human-approved (approval_status != APPROVED)")
    metadata = {}
    for key in ("approved_by", "approved_at", "review_record"):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Keyword domain pool requires nonempty {key}")
        metadata[key] = value.strip()
    labels = data.get("topics")
    if not isinstance(labels, list) or not labels:
        raise ValueError("Keyword domain pool topics must be a nonempty list")
    if not all(isinstance(label, str) for label in labels):
        raise ValueError("Keyword domain pool topics must be text labels")
    pool = approved_pool_labels(labels, ontology)
    actual_checksum = approved_pool_checksum(pool)
    if data.get("topics_sha256") != actual_checksum:
        raise ValueError("Keyword domain pool topics_sha256 mismatch; refuse unverified pool")
    return ApprovedDomainPool(
        topics=pool,
        topics_sha256=actual_checksum,
        manifest_path=str(manifest_path),
        manifest_file_sha256=sha256(data_bytes).hexdigest(),
        **metadata,
    )


__all__ = ["ApprovedDomainPool", "load_approved_domain_pool", "SCHEMA_VERSION"]
