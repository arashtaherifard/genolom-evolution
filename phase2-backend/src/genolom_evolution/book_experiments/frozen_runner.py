"""Supervisor-approved source-unit protocol, isolated from historical runners."""
from dataclasses import replace
from collections import Counter
from statistics import mean
from .source_unit_shadow import SourceUnitShadowMixin
from .runner import BookDevelopmentRunner
from .diversity_runner import DiversityDevelopmentRunner
from .control_runner import UniformControlRunner

KINDS = ("section", "chapter", "mixed", "untraceable")


def provenance_kind(buckets):
    buckets = set(buckets)
    if not buckets:
        return "untraceable"
    if len(buckets) > 1:
        return "mixed"
    return "chapter" if next(iter(buckets)) in {"ch1_review", "s1_0"} else "section"


class FrozenSourceMixin(SourceUnitShadowMixin):
    """Explicit archived roots replace blanket S3 for supported transfers.

    Missing or inconsistent identity is never silently called traceable.
    Unsupported structural transfer stops before comparison results are published.
    """
    def _admit(self, child, plans, attempt):
        if child.created_by == "crossover":
            p = self.session._find(child.extra["source_parent_id"], include_pending=False)
            if (child.genome.keywords, child.genome.description) != (p.genome.keywords, p.genome.description):
                raise RuntimeError("Concept-bearing crossover changed: requires preplanned dual-source rule")
        super()._admit(child, plans, attempt)

    def _score_record(self, x, plan, origins, attempt):
        super()._score_record(x, plan, origins, attempt)
        t = self.source_units.transfers[x.individual_id]
        source = self.records[x.individual_id]["source"]
        kind = provenance_kind(t.planned_sections)
        if kind == "untraceable":
            raise RuntimeError("Missing source units: do not publish untraceable target")
        # Keep the legacy trace internally for the independently checked replay;
        # only the verified scientific provenance classification is changed.
        source.update(provenance_inherited=False,
                      legacy_s3_flag=t.legacy_s3_flag,
                      provenance_rule="explicit_verified_archived_source_units",
                      provenance_kind=kind,
                      source_unit_ids=list(t.source_unit_ids),
                      selected_source_components=list(t.selected_source_components),
                      source_resolution="known_chapter_or_section")
        f = source["f1"]
        source["prediction_count"] = f["tp"] + f["fp"]
        source["keyword_count"] = len(x.genome.keywords)

    def checkpoint(self, total_attempts):
        super().checkpoint(total_attempts)
        cp = self.checkpoints[-1]
        sources = [self.records[i]["source"] for i in cp["active_ids"]]
        counts = Counter(s["provenance_kind"] for s in sources)
        cp["source_kind_counts"] = {k:counts[k] for k in KINDS}
        for k in ("prediction_count", "keyword_count"):
            values = [s[k] for s in sources]
            cp[k] = {"min": min(values) if values else None, "max":max(values) if values else None,
                     "mean":mean(values) if values else None,
                     "histogram":dict(sorted(Counter(values).items()))}

    def run(self, **kwargs):
        result = super().run(**kwargs)
        result["status"] = "FROZEN_GENOME_ONLY"
        result["legacy_s3_children"] = sum(r["source"]["legacy_s3_flag"]
                                          for r in self.records.values() if r["birth_attempt"])
        if result["s3_escalation_required"]:
            raise RuntimeError("S3 escalation required")
        return result


class FrozenBookRunner(FrozenSourceMixin, BookDevelopmentRunner):
    pass


class FrozenDiversityRunner(FrozenSourceMixin, DiversityDevelopmentRunner):
    pass


class FrozenUniformRunner(FrozenSourceMixin, UniformControlRunner):
    pass
