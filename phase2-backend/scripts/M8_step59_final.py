#!/usr/bin/env python3
"""Freeze approved genome-only experiment, execute sealed runs, analyze afterwards.

Preparation replays all eight variants plus controls; historical CS audit and
human reviewer packets are separate. Run output is never overwritten.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime,timezone
import json
import math
from pathlib import Path
from statistics import mean,stdev
import sys
import tempfile
from time import perf_counter
import yaml

from M8_step55_book_evaluation import read,jsonl,write,write_csv,inventory,fingerprint,VARIANTS
from M8_step54_diversity_development import write_jsonl,git_version
from M8_step59_cs_audit import audit
from M8_step59_review import prepare_review
from genolom_evolution.book_experiments.frozen_runner import FrozenBookRunner,FrozenDiversityRunner,FrozenUniformRunner
from genolom_evolution.book_experiments.frozen_evaluation import approved_record,summarize,equal_size
from genolom_evolution.book_experiments.diversity_runner import DIVERSITY_VARIANTS
from genolom_evolution.book_experiments.control_runner import UNIFORM_VARIANTS
from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.book_experiments.reference import Reference,G0_SHA,REFERENCE_SHA
from genolom_evolution.book_experiments.scoring import BookFold,Prediction,Target,f1_score
from genolom_evolution.book_experiments.runner import LEGACY_WEIGHTS,matched_schedule
from genolom_evolution.dataio.generation0 import load_generation0
from genolom_evolution.config import load_config

VERSION="m8_step59_supervisor_approved_v1"
SEEDS=(42,101,202,303,404)
CONTROLS=tuple(UNIFORM_VARIANTS)
ALL=(*VARIANTS,*CONTROLS)


def hash_inputs(root):
    files=[root/"data/generation_0.xlsx",
           *sorted((root/"data/m8_book_reference").glob("*")),
           *sorted((root/"data/m8_cs2023_reference").glob("*")),
           *sorted((root/"configs").glob("*.yaml")),
           *sorted((root/"src/genolom_evolution").rglob("*.py")),
           *sorted((root/"scripts").glob("M8_step*.py"))]
    return {str(p.relative_to(root)):fingerprint(p) for p in files if p.is_file()}


def inputs(root):
    p=root/"data/m8_book_reference"
    source=SourceInputs(p)
    dataset=root/"data/generation_0.xlsx"
    g0=load_generation0(dataset)
    source.verify_g0(dataset,g0)
    ref=Reference(p)
    folds={f:BookFold(ref,f) for f in range(3)}
    return source,g0,folds


def configuration(root):
    p=yaml.safe_load((root/"configs/m8_step59_final.yaml").read_text())
    if (p["protocol"]!="m8_genome_only_v4_2_supervisor" or p["seeds"]!=list(SEEDS)
            or p["folds"]!=[0,1,2] or p["main_variants"]!=list(VARIANTS)
            or p["uniform_variants"]!=list(CONTROLS) or p["map_subsamples"]!=100
            or (p["generations"],p["attempts_per_generation"])!=(5,100)
            or p["base_engine_config"]!="m8_step54_development.yaml"
            or p["uniform_engine_config"]!="m8_step56_development.yaml"):
        raise ValueError("Unexpected final design")
    return p


def plan(design):
    if design not in (120,80):
        raise ValueError("Design must be 120 or 80 main runs")
    return [{"fold":f,"seed":s,"variant":v} for f in range(3) for s in SEEDS for v in ALL
            if not (design==80 and f!=0 and v in VARIANTS[1::2])]


def engine_configs(root,p):
    return {v:load_config(root/"configs"/p["uniform_engine_config" if v in CONTROLS else "base_engine_config"])
            for v in ALL}


def run_one(g0,source,fold,cfg,seed,v,folder):
    started=perf_counter()
    cls=(FrozenDiversityRunner if v in DIVERSITY_VARIANTS else FrozenUniformRunner if v in CONTROLS else FrozenBookRunner)
    r=cls(g0,source,fold,cfg,seed=seed,variant=v)
    result=r.run(generations=5,per_generation=100)
    if result["completed_attempts"]!=500 or result["s3_flagged_children"] or result["s3_escalation_required"]:
        raise RuntimeError("Budget or eligible provenance freeze gate failed")
    folder.mkdir(parents=True,exist_ok=False)
    write_jsonl(folder/"individuals.jsonl",r.records.values())
    write_jsonl(folder/"attempts.jsonl",r.attempts)
    write(folder/"checkpoints.json",r.checkpoints)
    write_jsonl(folder/"source_unit_transfers.jsonl",(
        {**t.__dict__,"approved_s3":r.records[t.lo_id]["source"]["provenance_inherited"],
         "approved_provenance_kind":r.records[t.lo_id]["source"]["provenance_kind"]}
        for t in r.source_units.transfers.values()))
    write_jsonl(folder/"predeclared_source_unit_plans.jsonl",r.source_units.plans_by_attempt.values())
    if v.startswith("map"):
        write_jsonl(folder/"archive_history.jsonl",r.archive.history)
        write(folder/"archive_checkpoints.json",r.archive_checkpoints)
        write(folder/"full_g0_checkpoint.json",r.g0_checkpoint)
        write_csv(folder/"archive.csv",r.archive_checkpoints[-1]["incumbents"])
    if v.startswith("sharing"):
        write(folder/"sharing_snapshots.json",r.sharing_snapshots)
    (folder/"config_resolved.yaml").write_text(yaml.safe_dump(cfg,sort_keys=True),encoding="utf-8")
    result["wall_seconds"]=perf_counter()-started
    write(folder/"summary.json",result)
    write(folder/"run_seal.json",{"status":"SEALED_BEFORE_HELDOUT_AND_CS2023",
                                 "files_sha256":inventory(folder)})
    return result


def validate_seal(folder):
    actual=inventory(folder)
    seal=read(folder/"run_seal.json"); actual.pop("run_seal.json")
    if seal["status"]!="SEALED_BEFORE_HELDOUT_AND_CS2023" or seal["files_sha256"]!=actual:
        raise ValueError(f"Run seal mismatch: {folder}")


def fresh(path):
    path.mkdir(parents=True,exist_ok=False)


def task11(source,g0,folds,p,cfg):
    words=[w for r in g0 for w in r.genome.keywords]
    report={"g0_count":len(g0),"archived_roots_verified":len(source.roots),
            "source_bucket_counts":dict(Counter(r["source_bucket_proposed"] for r in source.roots.values())),
            "legacy_genes_with_direct_section_links":0,
            "approved_source_bearing_unit":"archived row identity, not metadata field",
            "crossover":"base keywords/description; metadata from both; dual-source content transfer unsupported, fail closed if introduced",
            "keyword_occurrences":len(words),"unique_keywords":len(set(words)),
            "keyword_length_counts":dict(Counter(len(r.genome.keywords) for r in g0)),
            "K_add":7,"K_min":1,"K_eff":"max(7, |P|)","operators":LEGACY_WEIGHTS,
            "operator_rates":{k:v.get("rate") for k,v in cfg["graph_off"]["evolution"].items()
                              if k in LEGACY_WEIGHTS and isinstance(v,dict)},
            "folds":[],"pool_hashes":{k:v["keyword_pool_sha256"] for k,v in source.pools.items()},
            "source_pool_construction":"same archived original extraction, full strict unique per row, frozen union by approved bucket; no fold or T access",
            "graph":{"cohesion_edges":["broader","partOf","related"],
                     "dependence_edges":"requires medium/high excluding generic targets (definitional dependency)",
                     "heldout_intermediates":True,"heldout_endpoints_neutral":True}}
    for n,f in folds.items():
        m=lambda w:bool(f.predict([w]).fitness or f.predict([w]).neutral)
        group=Counter(f.target([v["source_bucket_proposed"]]).source for v in source.roots.values())
        report["folds"].append({"fold":n,"fitness":len(f.fit.targets),"heldout":len(f.held.targets),
            "heldout_ch1":sum((f.held.concepts[c].get("introduced") or {}).get("chapter")=="ch1" for c in f.held.targets),
            "g0_matched_distinct_keywords":sum(map(m,set(words))),"g0_matched_occurrences":sum(map(m,words)),
            "g0_target_source_counts":dict(group)})
        for v in source.roots.values():
            t=f.target([v["source_bucket_proposed"]])
            if not t.ids or t.ids&f.held.targets:
                raise ValueError("Unmasked or empty target")
    ids=frozenset(map(str,range(10)))
    assert f1_score(Prediction(ids,frozenset(),frozenset()),Target(ids,"section",("test",))).capped==1
    return report


def prepare(root,out,design,all8,cs_results):
    root,out=Path(root).resolve(),Path(out).resolve()
    if out.exists():
        raise FileExistsError(out)
    p=configuration(root)
    sha=hash_inputs(root)
    source,g0,folds=inputs(root)
    cfg=engine_configs(root,p)
    report=task11(source,g0,folds,p,cfg)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".step59_prepare_",dir=out.parent) as tmp:
        stage=Path(tmp)/"freeze"; stage.mkdir()
        audit(root,all8,cs_results,stage/"cs_audit")
        prepare_review(root/"data/m8_book_reference/icsbook_ontology.json",stage/"requires_review")
        times=[]
        for v in ALL:
            result=run_one(g0,source,folds[0],cfg[v],42,v,stage/"pilot"/v)
            if v in VARIANTS:
                historical=all8/v
                pilot=stage/"pilot"/v
                old=jsonl(historical/"individuals.jsonl"); new=jsonl(pilot/"individuals.jsonl")
                fields=("lo_id","genome","parent_ids","operator","birth_attempt")
                if [{k:x[k] for k in fields} for x in old]!=[{k:x[k] for k in fields} for x in new]:
                    raise ValueError("Approved source policy unexpectedly changed historical genomes")
                if [x["active_ids"] for x in read(historical/"checkpoints.json")]!=[x["active_ids"] for x in read(pilot/"checkpoints.json")]:
                    raise ValueError("Approved source policy unexpectedly changed selection")
            times.append({"variant":v,"seconds":result["wall_seconds"],"children":result["children"],
                          "s3":result["s3_flagged_children"],"legacy_s3":result["legacy_s3_children"]})
            print(f"Pilot {v}: {result['wall_seconds']:.2f}s, {result['children']} children, S3 {result['s3_flagged_children']}",flush=True)
        # Raw-F1 sensitivity retained as an explicit separate pilot, no change to design.
        result=run_one(g0,source,folds[0],cfg["cap_off"],42,"raw_off",stage/"pilot"/"raw_off")
        times.append({"variant":"raw_off","seconds":result["wall_seconds"],"children":result["children"],
                      "s3":result["s3_flagged_children"],"legacy_s3":result["legacy_s3_children"]})
        t=max(r["seconds"] for r in times)
        estimates=[{"main_runs":d,"uniform_runs":30,"main_seconds_slowest_pilot":d*t,
                    "total_seconds_slowest_pilot":(d+30)*t,
                    "conservative_seconds_3x_plus_30min":3*(d+30)*t+1800} for d in (120,80)]
        report.update({"pilot":times,"pilot_s3_escalation":False,"timing":estimates})
        write(stage/"TASK11_FINAL_AUDIT.json",report)
        write_csv(stage/"pilot_times.csv",times)
        resolved={"protocol":p,"design":design,"run_count":design+30,"run_plan":plan(design),
                  "engine_configs":cfg,"runtime_note":"3x slowest wall clock plus 30 min posthoc allowance; estimate not guarantee"}
        (stage/"config_resolved.yaml").write_text(yaml.safe_dump(resolved,sort_keys=True),encoding="utf-8")
        if sha!=hash_inputs(root):
            raise RuntimeError("Source files changed during preflight")
        write(stage/"manifest.json",{"version":VERSION,"status":"FROZEN_APPROVED_GENOME_ONLY_PROTOCOL",
              "approval":"Supervisor reply 2026-12-20, as provided by project owner",
              "created_utc":datetime.now(timezone.utc).isoformat(),"git_head":git_version(root),
              "python":sys.version,"inputs_sha256":sha,"g0_sha256":G0_SHA,
              "book_reference_sha256":REFERENCE_SHA,"per_bucket_pool_sha256":report["pool_hashes"],
              "design":design,"main_runs":design,"uniform_runs":30,
              "review_status":"AWAITING_HUMAN_REVIEW_CS2023_AND_REQUIRES",
              "sealed_files":inventory(stage)})
        stage.rename(out)
    print(f"FREEZE PASS: {design} main + 30 controls; {out}")
    for e in estimates:
        print(f"{e['main_runs']}+30: conservative estimate {e['conservative_seconds_3x_plus_30min']/60:.1f} minutes")
    return report


def verify(root,freeze):
    manifest=read(freeze/"manifest.json")
    files=inventory(freeze); files.pop("manifest.json")
    if (manifest["version"]!=VERSION or manifest["status"]!="FROZEN_APPROVED_GENOME_ONLY_PROTOCOL"
            or files!=manifest["sealed_files"] or manifest["inputs_sha256"]!=hash_inputs(root)):
        raise ValueError("Frozen config, code, data or pilot output changed")
    config=yaml.safe_load((freeze/"config_resolved.yaml").read_text())
    if config["run_plan"]!=plan(manifest["design"]) or config["engine_configs"]!=engine_configs(root,configuration(root)):
        raise ValueError("Frozen run plan/config mismatch")
    return manifest,config


def execute(root,freeze,out):
    manifest,config=verify(root,freeze)
    source,g0,folds=inputs(root)
    if out.exists():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True,exist_ok=True)
    # A temporary staging area prevents a half-run matrix looking complete.
    with tempfile.TemporaryDirectory(prefix=".step59_runs_",dir=out.parent) as tmp:
        stage=Path(tmp)/"runs"; stage.mkdir()
        for i,p in enumerate(config["run_plan"],1):
            v,f,s=p["variant"],p["fold"],p["seed"]
            folder=stage/f"fold_{f}"/f"seed_{s}"/v
            result=run_one(g0,source,folds[f],config["engine_configs"][v],s,v,folder)
            print(f"{i}/{len(config['run_plan'])} {v} fold={f} seed={s}: {result['children']} births, {result['wall_seconds']:.2f}s",flush=True)
        verify(root,freeze)
        write(stage/"manifest.json",{"status":"ALL_RUNS_SEALED_BEFORE_HELDOUT_AND_CS2023",
             "freeze_manifest_sha256":fingerprint(freeze/"manifest.json"),
             "run_plan":config["run_plan"],"sealed_files":inventory(stage)})
        stage.rename(out)
    print("FORMAL RUN MATRIX COMPLETE:",out)


def flatten(m):
    return {"active_count":m["active_count"],"unique_genomes":m["unique_genomes"],
            "unique_genome_share":m["unique_genome_share"],"mean_raw_f1":m["mean_raw_f1"],
            "mean_capped_f1":m["mean_capped_f1"],"mean_graph_fitness":m["mean_book_graph_fitness"],
            "covered_concepts":m["covered_concepts"],
            "mean_resource_type_entropy":m["mean_resource_type_entropy_covered"],
            "mean_interactivity_level_entropy":m["mean_interactivity_level_entropy_covered"],
            "hamming_mean_normalized":m["hamming"]["mean_normalized_distance"] if m["hamming"] else None,
            "mean_induced_connectivity":m["mean_induced_connectivity_matched_los"],
            "unrealized_count":m["unrealized_count"],
            "keyword_count_mean":m["keyword_count_mean"],"keyword_count_max":m["keyword_count_max"],
            "keyword_count_min":m["keyword_count_min"],"prediction_count_mean":m["prediction_count_mean"],
            "prediction_count_max":m["prediction_count_max"],"prediction_count_min":m["prediction_count_min"],
            **{k:m[k] for k in m if k.startswith("provenance_")},
            **{f"{k}_{field}":(score[field] if score else None) for k,score in m["label_metrics"].items()
               for field in ("tp","fp","fn","f1","precision","recall","target_count")}}


def analyze(root,freeze,runs,out):
    # CS2023 is imported/loaded only in posthoc path; no CS2023 predictor to runner.
    from genolom_evolution.book_experiments.cs2023_evaluation import CSReference
    manifest,config=verify(root,freeze)
    seal=read(runs/"manifest.json")
    actual=inventory(runs); actual.pop("manifest.json")
    if (seal["status"]!="ALL_RUNS_SEALED_BEFORE_HELDOUT_AND_CS2023"
            or seal["sealed_files"]!=actual or seal["run_plan"]!=config["run_plan"]
            or seal["freeze_manifest_sha256"]!=fingerprint(freeze/"manifest.json")):
        raise ValueError("Incomplete or altered run matrix")
    source,g0,folds=inputs(root)
    cs=CSReference(root/"data/m8_book_reference",root/"data/m8_cs2023_reference")
    if out.exists(): raise FileExistsError(out)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".step59_analysis_",dir=out.parent) as tmp:
        stage=Path(tmp)/"metrics"; stage.mkdir()
        rows=[]; group_rows=[]; cs_rows=[]; size_rows=[]; equal_rows=[]; birth_rows=[]; section_rows=[]
        final_sets={}; final_rows={}
        for p in config["run_plan"]:
            v,f,s=p["variant"],p["fold"],p["seed"]
            folder=runs/f"fold_{f}"/f"seed_{s}"/v
            validate_seal(folder)
            raw=jsonl(folder/"individuals.jsonl")
            records={r["lo_id"]:approved_record(r,folds[f]) for r in raw}
            if len(records)!=len(raw): raise ValueError("Duplicate record")
            g0_ids={r.individual_id for r in g0}
            if {r.id for r in records.values() if not r.attempt}!=g0_ids:
                raise ValueError("G0 missing")
            attempts=jsonl(folder/"attempts.jsonl")
            if tuple(a["slot"] for a in attempts)!=matched_schedule(s,500):
                raise ValueError("Matched schedule differs")
            cp=read(folder/"checkpoints.json")
            arc=read(folder/"archive_checkpoints.json") if v.startswith("map") else [None]*len(cp)
            result=read(folder/"summary.json")
            born=[r for r in records.values() if r.attempt]
            if len(born)!=result["children"] or set(r.id for r in born)!={i for a in attempts for i in a["children"]}:
                raise ValueError("Birth ledger mismatch")
            for kind in ("section","chapter","mixed","untraceable"):
                birth_rows.append({**p,"kind":kind,"count":sum(r.source["provenance_kind"]==kind for r in born)})
            for c,a in zip(cp,arc):
                ids=c["active_ids"]
                active=[records[i] for i in ids]
                if len(set(ids))!=c["active_count"] or len(ids)!=len(set(ids)) or any(r.attempt>c["attempts"] for r in active):
                    raise ValueError("Invalid active population")
                m=summarize(active,folds[f])
                key={**p,"attempt":c["attempts"],"generation":c["generation"]}
                row={**key,**flatten(m),"occupied_cells":a["occupied_cells"] if a else None,
                     "eligible_cells":a["eligible_cells"] if a else None,
                     "wall_seconds":result["wall_seconds"],"born_total":result["children"],
                     "keyword_attempts":result["keyword_attempts"],"keyword_children":result["keyword_children"]}
                rows.append(row)
                for kind in ("section","chapter","mixed"):
                    g=[r for r in active if r.source["target_source"]==kind]
                    initial=[r for r in records.values() if r.attempt==0 and r.source["target_source"]==kind]
                    group_rows.append({**key,"target_source":kind,"count":len(g),
                       "share":len(g)/len(active) if active else None,
                       "g0_count":len(initial),"g0_share":len(initial)/len(g0),
                       "g0_surviving":sum(r.id in ids for r in initial),
                       "g0_survival_rate":sum(r.id in ids for r in initial)/len(initial) if initial else None,
                       "mean_raw_f1":mean(r.source["f1"]["raw"] for r in g) if g else None,
                       "mean_capped_f1":mean(r.source["f1"]["capped"] for r in g) if g else None})
                for bucket in sorted(source.pools):
                    g=[r for r in active if bucket in r.source["planned_sections"]]
                    ini=[r for r in records.values() if not r.attempt and bucket in r.source["planned_sections"]]
                    section_rows.append({**key,"source_bucket":bucket,"count":len(g),
                        "share":len(g)/len(active) if active else None,"g0_count":len(ini),
                        "g0_surviving":sum(r.id in ids for r in ini),
                        "mean_raw_f1":mean(r.source["f1"]["raw"] for r in g) if g else None})
                for r in active:
                    size_rows.append({**key,"lo_id":r.id,"keyword_count":r.source["keyword_count"],
                                      "prediction_count":r.source["prediction_count"],"target_size":r.source["target_size"],
                                      "target_source":r.source["target_source"],"source_kind":r.source["provenance_kind"],
                                      "raw_f1":r.source["f1"]["raw"],"capped_f1":r.source["f1"]["capped"]})
                if c["attempts"]==500:
                    final_sets[f,s,v]=active; final_rows[f,s,v]=row
                    words={w for r in active for w in r.genome.keywords}
                    for policy,mp in cs.maps.items():
                        stats,_=cs.evaluate(words,mp,cs.target_ids)
                        cs_rows.append({**key,"policy":policy,"status":"LEXICAL_EXPLORATORY_ONLY",**stats})
        for f,s,v in sorted(final_sets):
            if v not in ("map_off","map_on"): continue
            suffix=v.split("_")[1]
            for base in ("graph","cap","sharing","uniform"):
                other=base+"_"+suffix
                if (f,s,other) in final_sets:
                    eq=equal_size(final_sets[f,s,other],final_sets[f,s,v],folds[f],seed=405000+f*1000+s,draws=100)
                    equal_rows.append({"fold":f,"seed":s,"a":other,"b":v,**eq})
        raw_sensitivity=[]
        for variant in ("cap_off","raw_off"):
            folder=freeze/"pilot"/variant
            validate_seal(folder)
            all_records={r["lo_id"]:approved_record(r,folds[0]) for r in jsonl(folder/"individuals.jsonl")}
            for cp in read(folder/"checkpoints.json"):
                active=[all_records[i] for i in cp["active_ids"]]
                for kind in ("section","chapter","mixed"):
                    g=[r for r in active if r.source["target_source"]==kind]
                    initial=[r for r in all_records.values() if not r.attempt and r.source["target_source"]==kind]
                    raw_sensitivity.append({"variant":variant,"attempt":cp["attempts"],"target_source":kind,
                         "count":len(g),"share":len(g)/len(active),"g0_count":len(initial),"g0_share":len(initial)/298,
                         "mean_raw_f1":mean(r.source["f1"]["raw"] for r in g) if g else None,
                         "mean_capped_f1":mean(r.source["f1"]["capped"] for r in g) if g else None})
        finals=list(final_rows.values())
        paired=[]
        metrics=("unique_genome_share","mean_raw_f1","mean_capped_f1","covered_concepts",
                 "heldout_f1","heldout_ch1_f1","fitness_f1","mean_resource_type_entropy",
                 "mean_interactivity_level_entropy","active_count")
        pairs=[(VARIANTS[i],VARIANTS[i+1]) for i in range(0,8,2)]+[("uniform_off","uniform_on")]
        # Compare actual methods with original-formula reference under same KW setting.
        pairs += [("graph_"+x,v+"_"+x) for x in ("off","on") for v in ("cap","sharing","map")]
        for a,b in pairs:
            for f in range(3):
                for s in SEEDS:
                    if (f,s,a) in final_rows and (f,s,b) in final_rows:
                        ra,rb=final_rows[f,s,a],final_rows[f,s,b]
                        for metric in metrics:
                            if ra[metric] is not None and rb[metric] is not None:
                                paired.append({"a":a,"b":b,"fold":f,"seed":s,"metric":metric,
                                               "a_value":ra[metric],"b_value":rb[metric],"delta_b_minus_a":rb[metric]-ra[metric]})
        groups={}
        for r in paired: groups.setdefault((r["a"],r["b"],r["metric"]),[]).append(r["delta_b_minus_a"])
        aggregates=[{"a":a,"b":b,"metric":m,"n_paired_blocks":len(x),"mean_delta":mean(x),
                     "sd_delta":stdev(x) if len(x)>1 else None} for (a,b,m),x in groups.items()]
        # Explicit mutation-vs-selection interaction against matched uniform controls.
        interactions=[]
        for f in range(3):
            for s in SEEDS:
                for base in ("graph","cap","sharing","map"):
                    keys=[(f,s,base+"_on"),(f,s,base+"_off"),(f,s,"uniform_on"),(f,s,"uniform_off")]
                    if all(k in final_rows for k in keys):
                        for m in metrics:
                            vals=[final_rows[k][m] for k in keys]
                            if None not in vals:
                                interactions.append({"fold":f,"seed":s,"method":base,"metric":m,
                                   "kw_delta_selection":vals[0]-vals[1],"kw_delta_uniform":vals[2]-vals[3],
                                   "difference_of_differences":vals[0]-vals[1]-vals[2]+vals[3]})
        method_summary=[]
        for v in ALL:
            selected=[r for r in finals if r["variant"]==v]
            for m in (*metrics,"occupied_cells","keyword_count_mean","prediction_count_mean"):
                vals=[r[m] for r in selected if r[m] is not None]
                if vals: method_summary.append({"variant":v,"metric":m,"n":len(vals),"mean":mean(vals),
                       "sd":stdev(vals) if len(vals)>1 else None,"min":min(vals),"max":max(vals)})
        for name,data in (("method_summary",method_summary),("raw_f1_sensitivity_pilot",raw_sensitivity),("checkpoint_metrics",rows),("final_metrics",finals),("target_groups",group_rows),
             ("source_bucket_metrics",section_rows),("per_lo_checkpoint_sizes_and_scores",size_rows),
             ("birth_provenance",birth_rows),("cs2023_exploratory",cs_rows),("map_equal_size",equal_rows),
             ("paired_differences",paired),("paired_summary",aggregates),("uniform_interactions",interactions)):
            if data: write_csv(stage/(name+".csv"),data)
        verify(root,freeze)
        if inventory(runs)!={**actual,"manifest.json":fingerprint(runs/"manifest.json")}:
            raise ValueError("Sealed runs changed during analysis")
        write(stage/"analysis_manifest.json",{"status":"GENOME_ONLY_COMPARISON_CS2023_EXPLORATORY",
              "run_manifest_sha256":fingerprint(runs/"manifest.json"),"run_count":len(finals),
              "heldout_interpretation":"score-masked near transfer, not unseen concepts",
              "heldout_ch1_policy":"out-of-scope known IDs neutral; distinct unmatched strings FP",
              "map_sample_policy":"100 deterministic subsamples per paired block, averaged within block; no pseudoreplication",
              "cs2023_review":"pending human review","requires_review":"pending two independent human reviewers",
              "sealed_files":inventory(stage)})
        stage.rename(out)
    print(f"ANALYSIS PASS: {len(finals)} runs, {len(equal_rows)} equal-size paired comparisons; {out}")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("prepare","execute","analyze"))
    parser.add_argument("--project-root",type=Path,required=True)
    parser.add_argument("--freeze",type=Path); parser.add_argument("--runs",type=Path)
    parser.add_argument("--analysis",type=Path); parser.add_argument("--design",type=int,choices=(120,80),default=120)
    parser.add_argument("--all8-input",type=Path); parser.add_argument("--cs-results",type=Path)
    a=parser.parse_args(); root=a.project_root.resolve(); base=root/"outputs/m8_evaluation"
    freeze=a.freeze or base/"step59_freeze"; runs=a.runs or base/"step59_comparison_runs"; out=a.analysis or base/"step59_analysis"
    if a.mode=="prepare":
        prepare(root,freeze,a.design,a.all8_input or base/"step54_development/fold_0_seed_42_all8",
                a.cs_results or base/"step57_cs2023_evaluation/fold_0_seed_42")
    elif a.mode=="execute": execute(root,freeze,runs)
    else: analyze(root,freeze,runs,out)

if __name__=="__main__":
    main()
