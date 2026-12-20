"""Post-freeze metrics for the approved genome-only protocol."""
from collections import Counter, defaultdict
from dataclasses import replace
from statistics import mean
import random
from .evaluation import evaluate_record, evaluate_population, label_score, average, normalized_entropy, aligned_hamming
from ..validation.proposal_rules import LEARNING_RESOURCE_TYPES, INTERACTIVITY_LEVELS
from .frozen_runner import KINDS, provenance_kind


def approved_record(record,fold):
    s=record["source"]
    if (s["provenance_inherited"] or not s["source_unit_ids"]
            or s["provenance_kind"]!=provenance_kind(s["planned_sections"])
            or s["prediction_count"]!=s["f1"]["tp"]+s["f1"]["fp"]
            or s["keyword_count"]!=len(record["genome"]["keywords"])
            or set(s["source_unit_ids"])!={"book-row:"+r for r in s["source_roots"]}):
        raise ValueError("Approved source ledger inconsistent")
    # Reuse independent validation of genome, target, mapped score and graph.
    # The historical validator demanded legacy S3 for every child.
    old={**record,"source":{**s,"provenance_inherited":bool(record["birth_attempt"])}}
    return replace(evaluate_record(old,fold),source=s)


def ch1_scores(records,fold):
    target={c for c in fold.held.targets
            if (fold.held.concepts[c].get("introduced") or {}).get("chapter")=="ch1"}
    held={c for r in records for c in r.held}
    unknown={w for r in records for w in r.unmatched}
    # Same scoped policy as held-out boundary groups: known out-of-scope IDs
    # neutral, distinct wholly unmatched strings remain FP.
    return label_score(held&target,target,unknown)


def summarize(records,fold):
    metrics,_=evaluate_population(records,fold)
    metrics["label_metrics"]["heldout_ch1"]=ch1_scores(records,fold)
    for k in ("prediction_count","keyword_count"):
        vals=[r.source[k] for r in records]
        metrics[k+"_mean"]=average(vals)
        metrics[k+"_max"]=max(vals) if vals else None
        metrics[k+"_min"]=min(vals) if vals else None
    metrics.update({"provenance_"+k:sum(r.source["provenance_kind"]==k for r in records) for k in KINDS})
    return metrics


def sample_metrics(records,fold):
    """Cheap common metrics; all sample metrics computed on equal LO-ID counts."""
    sigs={r.genome.signature() for r in records}
    concepts=defaultdict(list)
    for r in records:
        for c in r.fit|r.held: concepts[c].append(r)
    return {"unique_genome_share":len(sigs)/len(records),
            "mean_raw_f1":mean(r.source["f1"]["raw"] for r in records),
            "mean_capped_f1":mean(r.source["f1"]["capped"] for r in records),
            "covered_concepts":len(concepts),
            "mean_resource_type_entropy":average(normalized_entropy((r.genome.learningResourceType for r in group),LEARNING_RESOURCE_TYPES) for group in concepts.values()) or 0.,
            "mean_interactivity_level_entropy":average(normalized_entropy((r.genome.interactivityLevel for r in group),INTERACTIVITY_LEVELS) for group in concepts.values()) or 0.,
            "fitness_f1":label_score({c for r in records for c in r.fit},fold.fit.targets,{w for r in records for w in r.unmatched})["f1"],
            "heldout_ch1_f1":ch1_scores(records,fold)["f1"],
            "heldout_f1":label_score({c for r in records for c in r.held},
                                    fold.held.targets,{w for r in records for w in r.unmatched})["f1"]}


def equal_size(a,b,fold,*,seed,draws=100):
    a=sorted(a,key=lambda r:r.id); b=sorted(b,key=lambda r:r.id)
    n=min(len(a),len(b))
    if not n or draws<1:
        raise ValueError("Cannot compare empty sample")
    rng=random.Random(seed)
    ma=[]; mb=[]
    for _ in range(draws):
        ma.append(sample_metrics(rng.sample(a,n),fold))
        mb.append(sample_metrics(rng.sample(b,n),fold))
    return {"sample_size":n,"draws":draws,"population_a":len(a),"population_b":len(b),
            **{k+"_a":mean(r[k] for r in ma) for k in ma[0]},
            **{k+"_b":mean(r[k] for r in mb) for k in mb[0]},
            **{k+"_delta_b_minus_a":mean(y[k]-x[k] for x,y in zip(ma,mb)) for k in ma[0]}}
