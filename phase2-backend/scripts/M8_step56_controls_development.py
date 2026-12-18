#!/usr/bin/env python3
"""Paired uniform controls and raw-F1 sensitivity, development only."""
from __future__ import annotations

import argparse
from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
import warnings

import yaml

from genolom_evolution.book_experiments.control_runner import CONTROL_VARIANTS,UNIFORM_VARIANTS,UniformControlRunner
from genolom_evolution.book_experiments.evaluation import evaluate_record,evaluate_population
from genolom_evolution.book_experiments.reference import Reference,REFERENCE_SHA,G0_SHA
from genolom_evolution.book_experiments.runner import BookDevelopmentRunner
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.config import load_config
from genolom_evolution.dataio.generation0 import load_generation0

STATUS="DEVELOPMENT_CONTROLS_PASS_NOT_DESIGN_FREEZE"

def write(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")

def write_jsonl(path,records):
    with path.open("x",encoding="utf-8") as f:
        for record in records:
            f.write(json.dumps(record,ensure_ascii=False,allow_nan=False)+"\n")

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def inventory(path):
    files=sorted(p for p in path.rglob("*") if p.is_file())
    if not files or any(p.is_symlink() for p in path.rglob("*")):
        raise ValueError(f"Missing/symlinked input: {path}")
    return {str(p.relative_to(path)):sha(p) for p in files}

def write_csv(path,rows):
    rows=list(rows)
    with path.open("x",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

def git_head(root):
    try:
        return subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],
                    text=True,stderr=subprocess.DEVNULL).strip()
    except (OSError,subprocess.CalledProcessError):
        return None

def metric_row(variant,seed,attempt,generation,metrics):
    return {"variant":variant,"fold":0,"seed":seed,"attempt":attempt,"generation":generation,
        **{k:metrics[k] for k in ("active_count","unique_genomes","unique_genome_share","mean_raw_f1",
            "mean_capped_f1","mean_book_graph_fitness","covered_concepts","mean_resource_type_entropy_covered",
            "mean_interactivity_level_entropy_covered","s3_flagged_count","unrealized_count")},
        **{name+"_"+k:metrics["label_metrics"][name][k]
            for name in ("fitness","heldout") for k in ("tp","precision","recall","f1")},
        "hamming_mean_normalized_distance":(metrics["hamming"] or {}).get("mean_normalized_distance")}

def section_rows(variant,seed,attempt,records,initial):
    n=len(records)
    for section in sorted({s for r in initial.values() for s in r.source["planned_sections"]}):
        rows=[r for r in records if section in r.source["planned_sections"]]
        base={i for i,r in initial.items() if section in r.source["planned_sections"]}
        alive=sum(r.id in base for r in records)
        yield {"variant":variant,"fold":0,"seed":seed,"attempt":attempt,"group_type":"section_membership",
               "group":section,"g0_count":len(base),"g0_share":len(base)/len(initial),"active_count":len(rows),
               "active_share":len(rows)/n if n else None,"original_g0_surviving":alive,
               "original_g0_survival_rate":alive/len(base) if base else None,
               "mean_raw_f1":sum(r.source["f1"]["raw"] for r in rows)/len(rows) if rows else None}
    for group in ("section","chapter","mixed"):
        rows=[r for r in records if r.source["target_source"]==group]
        base={i for i,r in initial.items() if r.source["target_source"]==group}
        alive=sum(r.id in base for r in records)
        yield {"variant":variant,"fold":0,"seed":seed,"attempt":attempt,"group_type":"target_source",
               "group":group,"g0_count":len(base),"g0_share":len(base)/len(initial),"active_count":len(rows),
               "active_share":len(rows)/n if n else None,"original_g0_surviving":alive,
               "original_g0_survival_rate":alive/len(base) if base else None,
               "mean_raw_f1":sum(r.source["f1"]["raw"] for r in rows)/len(rows) if rows else None}

def evaluate(staged,fold,seed,variants):
    # All runs are complete before held-out metrics are calculated.
    result=[]; group_rows=[]; nested={}; initial_identity=None
    for v in variants:
        p=staged/v
        raw=jsonl(p/"individuals.jsonl")
        records={r["lo_id"]:evaluate_record(r,fold) for r in raw}
        if len(records)!=len(raw):
            raise ValueError("Duplicate record IDs")
        initial={i:r for i,r in records.items() if not r.generation}
        identity={i:(r.genome,r.fit,r.held,r.source["target_ids"],r.source["planned_sections"]) for i,r in initial.items()}
        if len(initial)!=298 or (initial_identity is not None and initial_identity!=identity):
            raise ValueError("Matched G0 mismatch")
        initial_identity=identity
        cp=read(p/"checkpoints.json")
        nested[v]=[]
        for checkpoint in cp:
            ids=checkpoint["active_ids"]
            if len(ids)!=len(set(ids)):
                raise ValueError("Duplicate checkpoint IDs")
            active=[records[i] for i in ids]
            if any(r.attempt>checkpoint["attempts"] for r in active):
                raise ValueError("Future candidate")
            metrics,_=evaluate_population(active,fold)
            if (metrics["active_count"]!=checkpoint["active_count"]
                or metrics["unique_genomes"]!=checkpoint["unique_genomes"]
                or abs(metrics["label_metrics"]["fitness"]["recall"]-checkpoint["fitness_fold_coverage"])>1e-12):
                raise ValueError("Stored checkpoint mismatch")
            row=metric_row(v,seed,checkpoint["attempts"],checkpoint["generation"],metrics)
            result.append(row)
            nested[v].append({"attempt":checkpoint["attempts"],"generation":checkpoint["generation"],**metrics})
            group_rows.extend(section_rows(v,seed,checkpoint["attempts"],active,initial))
    final=[r for r in result if r["attempt"]==500]
    by_mode={r["variant"]:r for r in final}
    comparisons=[]
    for a,b,meaning in (("uniform_on","uniform_off","keyword mutation with uniform parents"),
                        ("cap_off","uniform_off","fitness weighting without keyword mutation"),
                        ("cap_on","uniform_on","fitness weighting with keyword mutation"),
                        ("raw_off","cap_off","raw versus capped F1; both keyword-off")):
        x,y=by_mode[a],by_mode[b]
        comparisons.append({"variant_a":a,"variant_b":b,"contrast":meaning,"fold":0,"seed":seed,
                     **{k+"_delta":x[k]-y[k] if x[k] is not None and y[k] is not None else None
                        for k in ("mean_raw_f1","mean_capped_f1","fitness_f1","heldout_f1",
                                  "covered_concepts","active_count","unique_genomes","unique_genome_share")}})
    write_csv(staged/"checkpoint_metrics.csv",result)
    write_csv(staged/"final_metrics.csv",final)
    write_csv(staged/"section_and_target_source_metrics.csv",group_rows)
    write_csv(staged/"paired_development_differences.csv",comparisons)
    write(staged/"posthoc_metrics.json",{"status":"DEVELOPMENT_POSTHOC_ONLY","variants":nested,
          "notes":["Step55 common Book metrics. No CS2023.",
                   "All changes descriptive, not final comparison; one seed; S3 unresolved."]})
    return final,comparisons

def run(root,out,*,seed=42,reference_run=None):
    root,out=Path(root).resolve(),Path(out).resolve()
    if out.exists():
        raise FileExistsError(out)
    refroot=Path(reference_run).resolve() if reference_run is not None else None
    if refroot and (out==refroot or refroot in out.parents):
        raise ValueError("Output must be outside reference")
    before=inventory(refroot) if refroot else None
    if refroot:
        manifest=read(refroot/"manifest.json")
        if (manifest["status"]!="DEVELOPMENT_ONLY" or manifest["fold"]!=0 or manifest["seed"]!=seed
                or manifest["g0_sha256"]!=G0_SHA or manifest["reference_sha256"]!=REFERENCE_SHA):
            raise ValueError("Reference run mismatch")
    ref=root/"data/m8_book_reference"
    sources=SourceInputs(ref)
    g0=load_generation0(root/"data/generation_0.xlsx")
    sources.verify_g0(root/"data/generation_0.xlsx",g0)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",category=ResourceWarning,module=r"_genolom_book_loader_.*")
        fold=BookFold(Reference(ref),0)
    config=load_config(root/"configs/m8_step56_development.yaml")
    if (config["m8_step56"]["protocol_status"]!="development_only"
            or config["m8_step56"]["sensitivity"]!={"factor":"selection_score","keyword_mutation":False,
                                                   "levels":["f1_cap","f1_raw"]}
            or config["evolution"]["max_generations"]!=5
            or config["genome_evolution"]["attempt_budget"]["value"]!=100):
        raise ValueError("Unexpected Step56 development configuration")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".step56_",dir=out.parent) as tmp:
        staged=Path(tmp)/"complete"; staged.mkdir()
        schedule=None; summaries=[]
        for v in CONTROL_VARIANTS:
            cls=UniformControlRunner if v in UNIFORM_VARIANTS else BookDevelopmentRunner
            tick=time.perf_counter()
            runner=cls(g0,sources,fold,config,seed=seed,variant=v)
            summary=runner.run(generations=5,per_generation=100)
            summary["wall_seconds"]=time.perf_counter()-tick
            seq=tuple(a["slot"] for a in runner.attempts)
            if len(seq)!=500 or (schedule is not None and seq!=schedule):
                raise RuntimeError("Attempt schedule mismatch")
            schedule=seq
            p=staged/v; p.mkdir()
            write(p/"summary.json",summary)
            write_jsonl(p/"attempts.jsonl",runner.attempts)
            write_jsonl(p/"individuals.jsonl",runner.records.values())
            write(p/"checkpoints.json",runner.checkpoints)
            resolved=deepcopy(config)
            resolved["reproducibility"]["seed"]=seed
            resolved["m8_step56"]["effective_run"]={"fold":0,"variant":v,
                "parent_sampling":summary["selection_mode"],"keyword_mutation":summary["keyword_mutation_enabled"],
                "offspring_admission":"all_valid_at_generation_end","survival":"legacy_longevity"}
            (p/"config_resolved.yaml").write_text(yaml.safe_dump(resolved,sort_keys=True),encoding="utf-8")
            if refroot and v in ("cap_off","cap_on"):
                for file,reader in (("attempts.jsonl",jsonl),("individuals.jsonl",jsonl),("checkpoints.json",read)):
                    if reader(p/file)!=reader(refroot/v/file):
                        raise ValueError(f"Step54 cap reference failed deterministic reproduction: {v}/{file}")
            summaries.append(summary)
            print(f"{v}: 500 attempts; {summary['children']} valid children; KW {summary['keyword_children']}/{summary['keyword_attempts']}; S3 {summary['s3_flagged_children']}/{summary['children']}",flush=True)
        write(staged/"summary.json",{"status":STATUS,"matched_slot_sequences":True,"variants":summaries})
        # The complete developmental ledgers are sealed before any held-out scoring.
        run_hashes=inventory(staged)
        final,contrasts=evaluate(staged,fold,seed,CONTROL_VARIANTS)
        if any(sha(staged/k)!=h for k,h in run_hashes.items()):
            raise RuntimeError("Run ledger changed during evaluation")
        if refroot and inventory(refroot)!=before:
            raise RuntimeError("Step54 reference changed")
        files=[Path(__file__),root/"configs/m8_step56_development.yaml",
               *sorted((root/"src/genolom_evolution").rglob("*.py"))]
        write(staged/"manifest.json",{"status":"DEVELOPMENT_ONLY","fold":0,"seed":seed,"g0_sha256":G0_SHA,
               "reference_sha256":REFERENCE_SHA,"code_git_head":git_head(root),
               "code_sha256":{str(p.relative_to(root)):sha(p) for p in files},
               "sealed_before_heldout_sha256":run_hashes,"step54_reproduced":bool(refroot),
               "step54_reference_sha256":before,
               "notes":["Uniform parent weights and score-independent stable order; same legacy longevity.",
                        "Raw F1 versus capped F1, keyword-off; all modes use same scheduled slots.",
                        "S3 unresolved; no comparison freeze, CS2023 or generated content."]})
        if out.exists():
            raise FileExistsError(out)
        staged.rename(out)
    print("STEP 56 CONTROL AND RAW SENSITIVITY DEVELOPMENT: PASS")
    print("No final comparison authorized. S3 remains unresolved.")
    print(f"Output: {out}")
    return summaries,final,contrasts

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root",type=Path,required=True)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--reference-run",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    root=args.project_root.resolve()
    ref=args.reference_run or root/f"outputs/m8_evaluation/step54_development/fold_0_seed_{args.seed}_all8"
    out=args.output or root/f"outputs/m8_evaluation/step56_development/fold_0_seed_{args.seed}_controls"
    run(root,out,seed=args.seed,reference_run=ref)

if __name__=="__main__":
    main()
