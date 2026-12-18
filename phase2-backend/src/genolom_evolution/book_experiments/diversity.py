"""Development-only Fitness Sharing and MAP-Elites primitives.

No changes to historical engine, Step52 or Step53. All fitness values supplied
to these functions are fitness-side capped F1, not held-out outcomes.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
from typing import Iterable

from ..validation.genome_validator import validate_genome
from ..validation.proposal_rules import (
    LEARNING_RESOURCE_TYPES, INTERACTIVITY_LEVELS, ALLOWED_INTERACTIVITY_LEVELS,
)


def valid_quality(score):
    if not isinstance(score,(int,float)) or not math.isfinite(score) or not 0 <= score <= 1:
        raise ValueError("Quality must be finite in [0,1]")
    return float(score)


@dataclass(frozen=True)
class SharingCandidate:
    lo_id: str
    sections: tuple[str,...]
    resource_type: str
    quality: float


@dataclass(frozen=True)
class SharingWeight:
    groups: tuple[tuple[str,str],...]
    sizes: tuple[int,...]
    mean_size: float
    quality: float
    adjusted: float


def sharing_weights(population: Iterable[SharingCandidate]):
    """Freeze group counts from one population snapshot (self included).

    An LO participates once in each distinct planned-section × resource group.
    For multi-section LOs use the arithmetic mean of those sizes.
    """
    candidates=tuple(population)
    groups={}
    quality={}
    counts=Counter()
    for c in candidates:
        if c.lo_id in groups or not c.lo_id:
            raise ValueError("Duplicate or missing candidate ID")
        if not c.sections or any(not s for s in c.sections):
            raise ValueError("Missing planned sections")
        if c.resource_type not in LEARNING_RESOURCE_TYPES:
            raise ValueError("Invalid resource type")
        quality[c.lo_id]=valid_quality(c.quality)
        groups[c.lo_id]=tuple((s,c.resource_type) for s in sorted(set(c.sections)))
        counts.update(groups[c.lo_id])
    weights={}
    for i, memberships in groups.items():
        sizes=tuple(counts[g] for g in memberships)
        mean_size=sum(sizes)/len(sizes)
        weights[i]=SharingWeight(memberships,sizes,mean_size,quality[i],quality[i]/mean_size)
    return dict(counts),weights


def eligible_cells():
    """Validator allows any LRT with any level supported by an interactivity type.

    Operator reachability is not used to shrink the fixed descriptor domain.
    """
    levels=set().union(*ALLOWED_INTERACTIVITY_LEVELS.values()) & INTERACTIVITY_LEVELS
    return tuple((r,l) for r in sorted(LEARNING_RESOURCE_TYPES) for l in sorted(levels))


def cell_key(genome):
    issues=validate_genome(genome)
    if issues:
        raise ValueError(f"Invalid candidate genome: {issues[0].code}")
    cell=(genome.learningResourceType,genome.interactivityLevel)
    if cell not in eligible_cells():
        raise ValueError("Genome lacks allowed archive descriptors")
    return cell


@dataclass(frozen=True)
class Elite:
    lo_id: str
    cell: tuple[str,str]
    capped_f1: float
    raw_f1: float
    attempt: int
    generation: int
    parents: tuple[str,...]


class MapArchive:
    """One incumbent per cell. Strictly higher F1_cap replaces; ties retain."""
    def __init__(self):
        self.cells: dict[tuple[str,str],Elite]={}
        self.seen=set()
        self.history=[]

    def offer(self, *, lo_id, genome, capped_f1, raw_f1, attempt, generation, parents):
        cell=cell_key(genome)
        if not lo_id or lo_id in self.seen:
            raise ValueError("Archive candidate IDs must be unique")
        if attempt<0 or generation<0:
            raise ValueError("Invalid archive entry position")
        cap,raw=valid_quality(capped_f1),valid_quality(raw_f1)
        if raw>cap+1e-12:
            raise ValueError("Raw F1 cannot exceed capped F1")
        item=Elite(lo_id,cell,cap,raw,attempt,generation,tuple(parents))
        before=self.cells.get(cell)
        accepted=before is None or item.capped_f1>before.capped_f1
        self.seen.add(lo_id)
        if accepted:
            self.cells[cell]=item
        outcome=("fill" if before is None else "replace") if accepted else (
                 "tie_keep" if item.capped_f1==before.capped_f1 else "lower_keep")
        event={"attempt":attempt,"generation":generation,"lo_id":lo_id,"cell":cell,
               "raw_f1":raw,"capped_f1":cap,"parents":tuple(parents),"outcome":outcome,
               "accepted":accepted,"incumbent_before":None if before is None else before.lo_id,
               "incumbent_after":self.cells[cell].lo_id,
               "incumbent_before_cap":None if before is None else before.capped_f1,
               "incumbent_after_cap":self.cells[cell].capped_f1}
        self.history.append(event)
        return event

    def incumbents(self):
        return tuple(self.cells[c] for c in sorted(self.cells))

    def sample(self, eligible_ids, count, rng):
        # Uniform occupied cells; one incumbent per cell. Without replacement for
        # multi-parent operations. Eligibility is evaluated by the legacy engine.
        valid=set(eligible_ids)
        items=[x for x in self.incumbents() if x.lo_id in valid]
        if len(items)<count:
            raise ValueError("Requested more distinct parents than eligible occupied cells.")
        if count<1:
            raise ValueError("Invalid parent count")
        return tuple(x.lo_id for x in rng.sample(items,count))
