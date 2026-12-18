#!/usr/bin/env python3
"""Read-only development smoke for corrected Task Guide v4.2 foundations."""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from random import Random

from genolom_evolution.book_experiments.reference import Reference, REFERENCE_SHA, G0_SHA
from genolom_evolution.book_experiments.provenance import SourceInputs, TraceStore
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.book_experiments.mutation import propose
from genolom_evolution.dataio.generation0 import load_generation0
from genolom_evolution.config import load_config
from genolom_evolution.evolution.session import PriorityEvolutionSession
from genolom_evolution.evolution.scheduling import GenomeGenerationPolicy
from genolom_evolution.evolution.lifecycle import LongevityPolicy, initialize_longevity
from genolom_evolution.validation.genome_validator import validate_genome


def csv_out(path, rows):
    with path.open("x", encoding="utf-8", newline="") as f:
        writer=csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def run(root, out):
    refpath = root/"data/m8_book_reference"
    ref = Reference(refpath)
    folds = [BookFold(ref,i) for i in range(3)]
    inputs = SourceInputs(refpath)
    dataset=root/"data/generation_0.xlsx"
    g0=load_generation0(dataset)
    inputs.verify_g0(dataset,g0)
    if any(validate_genome(x.genome) for x in g0):
        raise ValueError("Invalid G0 genome")
    traces=TraceStore(inputs)
    score_rows, proposal_rows, trace_rows = [],[],[]
    proposed_rng=Random(52042)  # Independent of the actual scheduler's RNG.
    def inspect(x, trace):
        if not trace.planned_sections:
            raise ValueError("Empty planned sections")
        pool, origin=traces.pool(x)
        kw=x.genome.keywords
        # Freeze every fold's T from provenance prior to keyword proposal.
        targets=[fold.target(trace.planned_sections) for fold in folds]
        if x.generation_created==0:
            row=inputs.rows[x.individual_id]
            for i,t in enumerate(targets):
                if (set(row[f"fold{i}_target_ids"].split("|"))!=t.ids
                    or row[f"fold{i}_target_source"].replace("chapter_fallback","chapter")!=t.source):
                    raise ValueError(f"Audit target mismatch: {x.individual_id}, fold {i}")
        proposal=propose(kw,pool,origin,proposed_rng)
        trace_rows.append({"lo_id":x.individual_id,"generation":x.generation_created,"operator":x.created_by,
                           "g0_roots":"|".join(trace.roots),"planned_sections":"|".join(trace.planned_sections),
                           "realized_sections":"|".join(trace.realized_sections),"provenance_inherited":trace.provenance_inherited,
                           "rule":trace.rule,"legacy_source_row_missing":not bool(x.source_row_id)})
        proposal_rows.append({"lo_id":x.individual_id,"generation":x.generation_created,
                              "pool_origin":origin,"pool_size":len(pool),
                              "feasible":"|".join(proposal.feasible),"chosen_action":proposal.action or "",
                              "added":proposal.added or "","removed":proposal.removed or "",
                              "added_origin":proposal.added_origin or "","failure":proposal.failure or "",
                              "keywords_before":json.dumps(kw),"keywords_after_proposed":json.dumps(proposal.keywords)})
        if proposal.added is not None and proposal.added not in pool:
            raise ValueError("Keyword escaped source pool")
        for fold,t in zip(folds,targets):
            if t!=fold.target(trace.planned_sections):
                raise ValueError("Target changed during keyword proposal")
            f, (coh,dep,graph_fitness)=fold.score(kw,t)
            # Hypothetical proposals only. No proposal is applied to an Individual.
            f_after,_=fold.score(proposal.keywords,t)
            score_rows.append({"lo_id":x.individual_id,"generation":x.generation_created,
                             "operator":x.created_by,"fold":fold.number,"target_source":t.source,
                             "target_size":len(t.ids),"target_ids":"|".join(sorted(t.ids)),
                             **asdict(f),"cohesion":coh,"dependence":dep,"book_original_formula":graph_fitness,
                             "hypothetical_mutation_raw_f1":f_after.raw,"hypothetical_mutation_capped_f1":f_after.capped})
    for x in g0:
        inspect(x,traces.seed(x))
    cfg=load_config(root/"configs/genome_evolution_development.yaml")
    cfg["selection"]["strategy"]="uniform"
    cfg["genome_evolution"]["attempt_budget"]={"mode":"fixed","value":100}
    weights=cfg["genome_evolution"]["operator_weights"]
    expected={"mutation":.35,"crossover":.35,"fusion":.10,"defusion":.05,"composition":.10,"decomposition":.05}
    if weights!=expected:
        raise ValueError(f"Unexpected historical operator weights: {weights}")
    session=PriorityEvolutionSession(g0,cfg,seed=42)
    l=cfg["evolution"]["longevity"]
    initialize_longevity(session.population,LongevityPolicy(float(l["initial_chance"]),float(l["reproduction_reward"]),
                                                           float(l["inactivity_penalty"]),float(cfg["evolution"]["perish"]["threshold"])))
    history=[]
    for gen in range(1,6):
        for x in session.active_population:
            x.micro_fitness=1.0  # Old uniform structural smoke, not the new comparison runner.
        result=GenomeGenerationPolicy(cfg).run(session,gen)
        history.append(result.to_dict())
        for child in session.pending_offspring.values():
            inspect(child,traces.child(child))
        session.end_generation()
    children=[r for r in trace_rows if r["generation"]>0]
    flagged=sum(r["provenance_inherited"] for r in children)
    n=len(children)
    summary={
        "status":"DEVELOPMENT_FOUNDATION_SHADOW_NOT_COMPARISON_OR_FREEZE",
        "seed":42,"proposal_rng_seed":52042,"g0_sha256":G0_SHA,"reference_sha256":REFERENCE_SHA,
        "g0_count":len(g0),"attempts":sum(r["requested_attempts"] for r in history),
        "children":n,"children_by_operator":dict(Counter(r["operator"] for r in children)),
        "s3_flagged_children":flagged,"s3_flagged_share":flagged/n if n else None,
        "s3_escalation_required":bool(n and flagged/n>.20),
        "children_missing_legacy_source_row":sum(r["legacy_source_row_missing"] for r in children),
        "children_nonempty_planned_sections":sum(bool(r["planned_sections"]) for r in children),
        "children_nonempty_realized_sections":sum(bool(r["realized_sections"]) for r in children),
        "g0_proposals_by_feasible_set":dict(Counter(r["feasible"] or "NONE" for r in proposal_rows if r["generation"]==0)),
        "child_proposals_by_feasible_set":dict(Counter(r["feasible"] or "NONE" for r in proposal_rows if r["generation"]>0)),
        "g0_target_source_by_fold":{str(i):dict(Counter(r["target_source"] for r in score_rows if r["generation"]==0 and r["fold"]==i)) for i in range(3)},
        "folds":[{"fold":f.number,"fitness":len(f.fit.targets),"heldout":len(f.held.targets),
                  "cohesion_undirected_edges":sum(len(v) for v in f.graph.undirected.values())//2,
                  "requires_directed_edges":sum(len(v) for v in f.graph.requires.values())} for f in folds],
        "score_rows":len(score_rows),"proposal_rows":len(proposal_rows),
        "generations":history,"historical_operator_weights":weights,
        "notes":["Scores and keyword proposals are shadow-only; no mutation or selection decisions changed.",
                 "All derived children lack native gene-level source links and are conservatively flagged S3.",
                 "Archived row-extraction union is a proposed pool, not fresh section extraction.",
                 "Historical composition envelope scored as-is; aggregate keyword representation unresolved.",
                 "K_eff=max(7, distinct mapped fitness concepts + distinct unmatched keywords) is proposed.",
                 "No content generation, CS2023 scoring, or held-out performance claims."]
    }
    out.mkdir(parents=True,exist_ok=False)
    csv_out(out/"provenance.csv",trace_rows)
    csv_out(out/"shadow_scores.csv",score_rows)
    csv_out(out/"shadow_keyword_proposals.csv",proposal_rows)
    (out/"foundation_summary.json").write_text(json.dumps(summary,indent=2)+"\n",encoding="utf-8")
    print("STEP 52 DEVELOPMENT FOUNDATION: PASS")
    print(f"G0: {len(g0)} | attempts: {summary['attempts']} | children: {n} | scored rows: {len(score_rows)}")
    print(f"S3 flagged: {flagged}/{n}; escalation required: {summary['s3_escalation_required']}")
    print("No new selection or keyword mutation behaviour activated.")
    print(f"Output: {out}")
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root",type=Path,required=True)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    root=args.project_root.resolve()
    out=(args.output or root/"outputs/m8_evaluation/step52_foundation").resolve()
    if out.exists():
        parser.error(f"Refusing to overwrite {out}")
    run(root,out)


if __name__=="__main__":
    main()
