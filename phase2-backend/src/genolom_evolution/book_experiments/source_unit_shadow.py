"""Step58 proposed source-unit lineage, read-only relative to selection.

A unit is an immutable archived G0 source row, not an actual legacy genome
gene, a keyword, a description, or a realized descendant's content. The
legacy S3 marker is retained intact until the protocol is approved.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType

from .provenance import SourceInputs
from .reference import sha
from .runner import BookDevelopmentRunner
from .diversity_runner import DiversityDevelopmentRunner
from .control_runner import UniformControlRunner

BASE_OPS = frozenset(("mutation", "keyword_mutation", "crossover"))
COMBINE_OPS = frozenset(("fusion", "composition"))
SPLITS = {"defusion": ("fusion", "recovered_source_parent_id", "defusion_component"),
          "decomposition": ("composition", "original_source_parent_id", "original_component")}
VERSION = "source-unit-shadow-v1"
REVIEW_BUCKET = "ch1_review"


@dataclass(frozen=True)
class SourceUnit:
    unit_id: str
    root_lo_id: str
    source_row_id: str
    source_page: str
    source_type: str
    text_sha256: str
    planned_bucket: str
    source_resolution: str


@dataclass(frozen=True)
class Transfer:
    lo_id: str
    operator: str
    birth_attempt: int
    direct_parents: tuple[str, ...]
    selected_source_components: tuple[str, ...]
    source_unit_ids: tuple[str, ...]
    planned_sections: tuple[str, ...]
    legacy_s3_flag: bool
    has_chapter_review_root: bool
    resolution: str
    realized_sections: tuple[str, ...]
    components: tuple[tuple[str, tuple[str,...]], ...] = ()


class SourceUnitLedger:
    def __init__(self, inputs: SourceInputs):
        self.inputs = inputs
        units = {}
        for i, row in sorted(inputs.rows.items()):
            r = inputs.roots[i]
            bucket = r["source_bucket_proposed"]
            unit = SourceUnit("book-row:"+i, i, row["source_row_id"],
                row["source_page_original"], row["source_type"], r["source_text_sha256"], bucket,
                "chapter_review_only" if bucket==REVIEW_BUCKET else "proposed_section")
            if not all((unit.source_row_id,unit.source_page,unit.text_sha256,bucket)):
                raise ValueError("Missing G0 source unit data")
            units[unit.unit_id]=unit
        self.units=MappingProxyType(units)
        self.transfers={}
        self.pending=None
        self.plans_by_attempt={}

    def _record(self, x, ids, sources, attempt, flag, components=()):
        i=x.individual_id
        if i in self.transfers or not ids or not set(ids)<=self.units.keys():
            raise ValueError("Invalid source-unit identity")
        ids=tuple(sorted(set(ids)))
        sections=tuple(sorted({self.units[u].planned_bucket for u in ids}))
        review=any(self.units[u].source_resolution=="chapter_review_only" for u in ids)
        result=Transfer(i,x.created_by,attempt,tuple(x.parent_ids),tuple(sources),ids,sections,
                        flag,review,"EXPLICIT_UNIT_TRANSFER_PROPOSED",
                        sections if attempt==0 else (),tuple(components))
        self.transfers[i]=result
        # Prepared source-unit gene proposal, in an isolated sidecar. Not a
        # change to GenoLOMGenome or a source for the existing fitness adapter.
        x.extra["m8_step58_proposed_source_units"]=ids
        return result

    def seed(self,x):
        unit=self.units.get("book-row:"+x.individual_id)
        if (unit is None or x.parent_ids or x.generation_created!=0 or
                x.content_status!="accepted" or sha(x.content.encode())!=unit.text_sha256 or
                str(x.source_row_id)!=unit.source_row_id):
            raise ValueError("Invalid archived source root")
        return self._record(x,(unit.unit_id,),(),0,False)

    def inherited_units(self, sources):
        if not sources or len(set(sources))!=len(sources):
            raise ValueError("Missing or repeated source components")
        if any(s not in self.transfers for s in sources):
            raise ValueError("Unknown source component")
        return tuple(sorted({u for s in sources for u in self.transfers[s].source_unit_ids}))

    def preplan(self, op, parents, keys, attempt):
        """Freeze proposed unit IDs before the legacy operator generates a child."""
        parents=tuple(parents); keys=set(keys)
        if not parents or len(set(parents))!=len(parents) or any(p not in self.transfers for p in parents):
            raise ValueError("Unknown or duplicate direct parents")
        if op in BASE_OPS:
            if len(keys)!=1 or not keys<=set(parents) or len(parents)!=(2 if op=="crossover" else 1):
                raise ValueError("Invalid base source plan")
            sources={k:(k,) for k in keys}
        elif op in COMBINE_OPS:
            if len(parents)<2 or keys!={"union"}:
                raise ValueError("Invalid combine plan")
            sources={"union":parents}
        elif op in SPLITS:
            if len(parents)!=1:
                raise ValueError("Invalid split parent count")
            p=self.transfers[parents[0]]
            required=SPLITS[op][0]
            if p.operator!=required or keys!={s for s,_ in p.components}:
                raise ValueError("Split plan must use the exact stored original components")
            sources={k:(k,) for k in keys}
            for k,ids in p.components:
                if self.inherited_units((k,))!=ids:
                    raise ValueError("Component source-unit snapshot changed")
        else:
            raise ValueError("Unsupported source-changing operator")
        plans={k:(s,self.inherited_units(s)) for k,s in sources.items()}
        if attempt in self.plans_by_attempt:
            raise ValueError("Duplicate preplanned attempt")
        self.pending=(op,parents,attempt,plans)
        self.plans_by_attempt[attempt]={"attempt":attempt,"operator":op,"parent_ids":parents,
            "plans":{k:{"source_components":sources,"source_unit_ids":ids}
                     for k,(sources,ids) in plans.items()}}
        return plans

    def child(self,x,attempt):
        if not self.pending or x.content_status!="unrealized" or x.content or x.realized_genome is not None:
            raise ValueError("Unplanned or realized child")
        op,parents,pending_attempt,plans=self.pending
        if (attempt!=pending_attempt or x.created_by!=op or
                len(x.parent_ids)!=len(parents) or set(x.parent_ids)!=set(parents)):
            raise ValueError("Child differs from predeclared event")
        components=()
        if op in BASE_OPS:
            key=x.extra.get("source_parent_id")
            if op=="crossover" and x.extra.get("crossover",{}).get("base_parent_id")!=key:
                raise ValueError("Crossover base evidence mismatch")
        elif op in COMBINE_OPS:
            key="union"
            if op=="fusion":
                if tuple(x.extra.get("source_parent_ids",()))!=tuple(x.parent_ids):
                    raise ValueError("Fusion source snapshot mismatch")
                provenance=x.extra.get("fusion_provenance",{})
                # Fusion's selected parent IDs are explicitly stored in the
                # operator result; registry snapshots are keyed by identity.
                if tuple(provenance.get("parent_ids",()))!=tuple(x.parent_ids):
                    raise ValueError("Fusion provenance parent IDs mismatch")
            else:
                stored=x.extra.get("composition",{}).get("components",[])
                if tuple(c.get("source_parent_id") for c in stored)!=tuple(x.parent_ids):
                    raise ValueError("Composition component snapshot mismatch")
            components=tuple((p,self.transfers[p].source_unit_ids) for p in x.parent_ids)
        else:
            _,pointer,evidence=SPLITS[op]
            key=x.extra.get(pointer)
            snapshot=x.extra.get(evidence,{})
            if snapshot.get("source_parent_id")!=key:
                raise ValueError("Recovered component identity mismatch")
        if key not in plans:
            raise ValueError("Actual source was not predeclared")
        sources,ids=plans[key]
        return self._record(x,ids,sources,attempt,True,components)

    def check_legacy(self, transfer, trace, plan):
        roots=tuple(sorted(self.units[u].root_lo_id for u in transfer.source_unit_ids))
        if (roots!=trace.roots or roots!=plan.roots or transfer.planned_sections!=trace.planned_sections
                or transfer.planned_sections!=plan.target.sections or
                transfer.legacy_s3_flag!=trace.provenance_inherited or
                transfer.realized_sections!=trace.realized_sections):
            raise RuntimeError("Proposed unit lineage and legacy source plans disagree")


class SourceUnitShadowMixin:
    def __init__(self,g0,inputs,fold,config,*,seed,variant):
        self.source_units=SourceUnitLedger(inputs)
        super().__init__(g0,inputs,fold,config,seed=seed,variant=variant)

    def preplan(self,operator,parent_ids):
        plans=super().preplan(operator,parent_ids)
        attempt=self.attempts[-1]["attempt"]
        proposed=self.source_units.preplan(operator,parent_ids,plans.keys(),attempt)
        for parent_id in parent_ids:
            p=self.session._find(parent_id,include_pending=False)
            if p.extra.get("m8_step58_proposed_source_units")!=self.source_units.transfers[parent_id].source_unit_ids:
                raise RuntimeError("Live parent source-unit sidecar differs from ledger")
        for k,(_,ids) in proposed.items():
            roots=tuple(sorted(self.source_units.units[u].root_lo_id for u in ids))
            sections=tuple(sorted({self.source_units.units[u].planned_bucket for u in ids}))
            if plans[k].roots!=roots or plans[k].target!=self.fold.target(sections):
                raise RuntimeError("Before-generation proposed source plan mismatch")
        return plans

    def _admit(self,child,plans,attempt):
        self.source_units.child(child,attempt)
        super()._admit(child,plans,attempt)

    def _score_record(self,x,plan,origins,attempt):
        transfer=(self.source_units.seed(x) if attempt==0 else
                  self.source_units.transfers[x.individual_id])
        self.source_units.check_legacy(transfer,self.trace.traces[x.individual_id],plan)
        super()._score_record(x,plan,origins,attempt)


class SourceUnitBookRunner(SourceUnitShadowMixin, BookDevelopmentRunner):
    pass


class SourceUnitDiversityRunner(SourceUnitShadowMixin, DiversityDevelopmentRunner):
    pass


class SourceUnitUniformRunner(SourceUnitShadowMixin, UniformControlRunner):
    pass


def transfer_stats(transfers):
    rows=list(transfers)
    return {"count":len(rows),"legacy_s3_count":sum(t.legacy_s3_flag for t in rows),
            "explicit_unit_transfer_count":sum(t.resolution=="EXPLICIT_UNIT_TRANSFER_PROPOSED" for t in rows),
            "chapter_review_root_count":sum(t.has_chapter_review_root for t in rows),
            "multiple_source_units_count":sum(len(t.source_unit_ids)>1 for t in rows),
            "multiple_planned_buckets_count":sum(len(t.planned_sections)>1 for t in rows),
            "realized_count":sum(bool(t.realized_sections) for t in rows)}
