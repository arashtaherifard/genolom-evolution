"""Read-only common metrics for frozen genome-only Book development outputs."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from math import comb, log, isfinite, isclose
from statistics import mean

from ..models.genome import GenoLOMGenome
from ..validation.genome_validator import validate_genome
from ..validation.proposal_rules import LEARNING_RESOURCE_TYPES, INTERACTIVITY_LEVELS
from .scoring import f1_score


def average(values):
    values = list(values)
    return mean(values) if values else None


def normalized_entropy(values, domain):
    counts = Counter(values)
    if not counts.keys() <= set(domain) or len(domain) < 2:
        raise ValueError("Invalid entropy descriptor/domain")
    n = sum(counts.values())
    if not n:
        return None
    return -sum((v/n)*log(v/n) for v in counts.values())/log(len(domain))


def label_score(predicted, target, unmatched=()):
    """Unique ID union + distinct truly unmapped keyword strings as FP."""
    p,t,u = set(predicted),set(target),set(unmatched)
    if not t:
        raise ValueError("Empty evaluation target")
    tp = len(p & t)
    n = len(p)+len(u)
    return {"target_count":len(t),"predicted_count":n,"matched_id_count":len(p),
            "unmatched_count":len(u),"tp":tp,"fp":n-tp,"fn":len(t)-tp,
            "precision":tp/n if n else None,"recall":tp/len(t),
            "f1":2*tp/(n+len(t))}


def heldout_groups(fold):
    # All corrected mask-mode ontology edges; undirected incidence only.
    adjacent = set()
    for e in fold.fit.edges:
        a,b = e["source"],e["target"]
        if a in fold.held.targets and b in fold.fit.targets:
            adjacent.add(a)
        if b in fold.held.targets and a in fold.fit.targets:
            adjacent.add(b)
    return frozenset(adjacent), frozenset(fold.held.targets-adjacent)


def aligned_hamming(signatures):
    """Mean mismatching fixed loci over distinct LO-ID pairs.

    Signatures use the engine's 11 aligned loci, keywords as one atomic tuple.
    No positional comparisons inside variable-length keyword lists.
    """
    sequences=list(signatures)
    if not sequences:
        return None
    k=len(sequences[0])
    if not k or any(len(s)!=k for s in sequences):
        raise ValueError("Unaligned Hamming inputs")
    n=len(sequences)
    if n<2:
        return None
    pairs=comb(n,2)
    diff=sum(pairs-sum(comb(c,2) for c in Counter(s[j] for s in sequences).values())
             for j in range(k))
    return {"mean_distance":diff/pairs,"mean_normalized_distance":diff/(pairs*k),
            "loci":k,"pairs":pairs}


@dataclass(frozen=True)
class EvaluatedLO:
    id: str
    genome: GenoLOMGenome
    fit: frozenset
    held: frozenset
    unmatched: frozenset
    source: dict
    generation: int
    attempt: int
    graph_connectivity: float | None
    graph_pairs: int


def evaluate_record(record, fold):
    i=record["lo_id"]
    genome=GenoLOMGenome.from_mapping(record["genome"])
    issues=validate_genome(genome)
    if issues or not i or not isfinite(genome.typicalLearningTime):
        raise ValueError(f"Invalid record {i}: {issues}")
    if genome.to_dict()!=record["genome"]:
        raise ValueError(f"Noncanonical genome {i}")
    s=record["source"]
    t=fold.target(s["planned_sections"])
    if (s["fold"]!=fold.number or set(s["target_ids"])!=t.ids
            or s["target_size"]!=len(t.ids) or s["target_source"]!=t.source):
        raise ValueError(f"Target mismatch: {i}")
    pred=fold.predict(genome.keywords)
    expected=asdict(f1_score(pred,t))
    if expected!=s["f1"]:
        # Float portability only; other values must match exactly.
        if expected.keys()!=s["f1"].keys() or any(
                not (v==s["f1"][k] or isinstance(v,float) and
                     isinstance(s["f1"][k],(int,float)) and
                     isclose(v,s["f1"][k],abs_tol=1e-12))
                for k,v in expected.items()):
            raise ValueError(f"Stored score mismatch: {i}")
    for field,computed in zip(("cohesion","dependence","book_graph_fitness"),fold.graph.score(pred)):
        if not isclose(s[field],computed,abs_tol=1e-12):
            raise ValueError(f"Stored graph score mismatch: {i}")
    gen,attempt=record["generation_created"],record["birth_attempt"]
    if gen<0 or attempt<0 or bool(gen)!=bool(attempt):
        raise ValueError(f"Invalid creation position: {i}")
    if gen and (record["content_status"]!="unrealized" or s["realized_sections"]
                or not s["provenance_inherited"]):
        raise ValueError(f"Unexpected realized content or missing S3: {i}")
    # Separate induced-subgraph connectivity across all matched Book IDs:
    # largest weakly connected component divided by matched IDs. All corrected
    # edge types and confidence levels, no unknown nodes or intermediates.
    matched=pred.fitness|pred.neutral
    adjacency={k:set() for k in matched}
    for e in fold.fit.edges:
        a,b=e["source"],e["target"]
        if a in adjacency and b in adjacency:
            adjacency[a].add(b); adjacency[b].add(a)
    remaining=set(matched); largest=0
    while remaining:
        queue=[remaining.pop()]; size=0
        while queue:
            size+=1
            for b in adjacency[queue.pop()] & remaining:
                remaining.remove(b); queue.append(b)
        largest=max(largest,size)
    return EvaluatedLO(i,genome,pred.fitness,pred.neutral,pred.unmatched,s,gen,attempt,
                       largest/len(matched) if matched else None,len(matched))


def evaluate_population(records, fold):
    records=list(records)
    ids=[r.id for r in records]
    if len(set(ids))!=len(ids):
        raise ValueError("Duplicate LO ID in population")
    fit=set(); held=set(); unknown=set(); concept_los=defaultdict(list)
    for r in records:
        fit.update(r.fit); held.update(r.held); unknown.update(r.unmatched)
        for c in r.fit|r.held:
            concept_los[c].append(r)
    near,far=heldout_groups(fold)
    scores={}
    for name,p,t in (
        ("fitness",fit,fold.fit.targets),("heldout",held,fold.held.targets),
        ("heldout_direct_edge",held&near,near),("heldout_no_direct_edge",held&far,far)):
        scores[name]=label_score(p,t,unknown) if t else None
    concepts=[]
    for c in sorted(fold.fit.targets|fold.held.targets):
        rows=concept_los[c]
        concepts.append({"concept_id":c,"concept_label":fold.fit.concepts[c]["prefLabel"],
             "partition":"fitness" if c in fold.fit.targets else "heldout",
             "direct_edge_to_fitness":c in near if c in fold.held.targets else None,
             "lo_count":len(rows),"covered":bool(rows),
             "resource_type_entropy":normalized_entropy(
                  (r.genome.learningResourceType for r in rows),LEARNING_RESOURCE_TYPES),
             "interactivity_level_entropy":normalized_entropy(
                  (r.genome.interactivityLevel for r in rows),INTERACTIVITY_LEVELS)})
    covered=[c for c in concepts if c["covered"]]
    signatures=[r.genome.signature() for r in records]
    n=len(records)
    summary={"active_count":n,"unique_genomes":len(set(signatures)),
          "unique_genome_share":len(set(signatures))/n if n else None,
          "mean_raw_f1":average(r.source["f1"]["raw"] for r in records),
          "mean_capped_f1":average(r.source["f1"]["capped"] for r in records),
          "mean_book_graph_fitness":average(r.source["book_graph_fitness"] for r in records),
          "label_metrics":scores,"covered_concepts":len(covered),
          "mean_resource_type_entropy_covered":average(c["resource_type_entropy"] for c in covered),
          "mean_interactivity_level_entropy_covered":average(c["interactivity_level_entropy"] for c in covered),
          "mean_induced_connectivity_matched_los":average(r.graph_connectivity for r in records if r.graph_pairs),
          "connectivity_scoreable_los":sum(bool(r.graph_pairs) for r in records),
          "hamming":aligned_hamming(signatures),
          "s3_flagged_count":sum(bool(r.source["provenance_inherited"]) for r in records),
          "unrealized_count":sum(bool(r.generation) for r in records),
          "sections":dict(sorted(Counter(s for r in records for s in set(r.source["planned_sections"])).items())),
          "target_source_groups":{g:{"count":sum(r.source["target_source"]==g for r in records),
               "share":sum(r.source["target_source"]==g for r in records)/n if n else None,
               "mean_raw_f1":average(r.source["f1"]["raw"] for r in records if r.source["target_source"]==g)}
               for g in ("section","chapter","mixed")}}
    return summary,concepts
