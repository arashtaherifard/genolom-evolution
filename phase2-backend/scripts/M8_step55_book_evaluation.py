#!/usr/bin/env python3
"""Evaluate frozen Step54 outputs, never imported by the evolutionary runner."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import tempfile
import warnings

from genolom_evolution.book_experiments.evaluation import evaluate_record,evaluate_population,heldout_groups
from genolom_evolution.book_experiments.reference import Reference,REFERENCE_SHA,G0_SHA,verified_bytes
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.dataio.generation0 import load_generation0
from genolom_evolution.book_experiments.provenance import SourceInputs

VARIANTS=("graph_off","graph_on","cap_off","cap_on","sharing_off","sharing_on","map_off","map_on")

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

def write(path,obj):
    path.write_text(json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")

def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def inventory(path):
    files=sorted(p for p in path.rglob("*") if p.is_file())
    if not files or any(p.is_symlink() for p in path.rglob("*")):
        raise ValueError("Missing or symlinked run inputs")
    return {str(p.relative_to(path)):fingerprint(p) for p in files}

def write_csv(path,rows):
    rows=list(rows)
    if not rows:
        raise ValueError("No rows to write")
    with path.open("x",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows({k:("'"+v if isinstance(v,str) and v.lstrip().startswith(
                             ("=","+","-","@","\t","\r")) else v) for k,v in row.items()}
                         for row in rows)

def flatten(summary,variant,fold,seed,attempt,generation):
    row={"variant":variant,"fold":fold,"seed":seed,"attempt":attempt,"generation":generation}
    for k,v in summary.items():
        if isinstance(v,dict):
            if k=="label_metrics":
                for metric,vals in v.items():
                    for field in ("target_count","predicted_count","matched_id_count","unmatched_count","tp","fp","fn","precision","recall","f1"):
                        row[metric+"_"+field]=vals[field] if vals else None
            elif k=="target_source_groups":
                for group,vals in v.items():
                    for field,vv in vals.items():
                        row["target_"+group+"_"+field]=vv
            elif k=="hamming":
                for field in ("mean_distance","mean_normalized_distance","loci","pairs"):
                    row["hamming_"+field]=v[field]
        elif k=="hamming":
            for field in ("mean_distance","mean_normalized_distance","loci","pairs"):
                row["hamming_"+field]=None
        else:
            row[k]=v
    return row

def run(root,source,out):
    root,source,out=map(lambda p:Path(p).resolve(),(root,source,out))
    if not source.is_dir() or out.exists() or out==source or source in out.parents:
        raise ValueError("Require existing run input and a fresh output outside it")
    before=inventory(source)
    m=read(source/"manifest.json")
    if (m["status"]!="DEVELOPMENT_ONLY" or m["g0_sha256"]!=G0_SHA
            or m["reference_sha256"]!=REFERENCE_SHA):
        raise ValueError("Unexpected development input manifest")
    verified_bytes(root/"data/generation_0.xlsx",G0_SHA)
    initial=load_generation0(root/"data/generation_0.xlsx")
    source_inputs=SourceInputs(root/"data/m8_book_reference")
    source_inputs.verify_g0(root/"data/generation_0.xlsx",initial)
    g0_expected={x.individual_id:(x.genome,source_inputs.roots[x.individual_id]["source_bucket_proposed"])
                 for x in initial}
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",category=ResourceWarning,module=r"_genolom_book_loader_.*")
        fold=BookFold(Reference(root/"data/m8_book_reference"),m["fold"])
    summary=read(source/"summary.json")
    names=[s["variant"] for s in summary["variants"]]
    if (not summary["matched_slot_sequences"] or not names or len(set(names))!=len(names)
            or not set(names)<=set(VARIANTS)):
        raise ValueError("Invalid run variant list")
    result=[]; concept_rows=[]; summaries={}; g0rows=None; schedule=None; shared0=None
    for v in names:
        directory=source/v
        raw=jsonl(directory/"individuals.jsonl")
        records={r["lo_id"]:evaluate_record(r,fold) for r in raw}
        if len(records)!=len(raw):
            raise ValueError(f"Duplicate records: {v}")
        g0={i:r for i,r in records.items() if not r.generation}
        g0_identity={i:(r.genome,r.fit,r.held,r.source["target_ids"],r.source["planned_sections"]) for i,r in g0.items()}
        if (len(g0)!=298 or set(g0)!=set(g0_expected)
                or any((r.genome,r.source["planned_sections"])!=(g0_expected[i][0],[g0_expected[i][1]])
                       or r.source["source_roots"]!=[i] for i,r in g0.items())
                or (shared0 is not None and g0_identity!=shared0)):
            raise ValueError(f"Population Zero mismatch: {v}")
        if shared0 is None:
            shared0=g0_identity
            g0rows,g0concepts=evaluate_population(g0.values(),fold)
        attempts=jsonl(directory/"attempts.jsonl")
        slots=tuple(a["slot"] for a in attempts)
        saved=read(directory/"summary.json")
        if saved!=next(s for s in summary["variants"] if s["variant"]==v):
            raise ValueError("Variant summary mismatch")
        if (saved["fold"]!=m["fold"] or saved["seed"]!=m["seed"]
                or saved["completed_attempts"]!=len(slots)
                or len(slots)!=saved["requested_attempts"]
                or (schedule is not None and slots!=schedule)
                or [a["attempt"] for a in attempts]!=list(range(1,len(slots)+1))):
            raise ValueError(f"Budget/slot/fold mismatch: {v}")
        schedule=slots
        child_ids=[i for a in attempts for i in a["children"]]
        if (len(child_ids)!=len(set(child_ids)) or len(child_ids)!=saved["children"]
                or set(child_ids)!=set(records)-set(g0)
                or any(records[i].attempt!=a["attempt"] for a in attempts for i in a["children"])):
            raise ValueError(f"Offspring ledger mismatch: {v}")
        cps=read(directory/"checkpoints.json")
        if (not cps or cps[0]["attempts"]!=0 or cps[-1]["attempts"]!=len(slots)
                or any(a["attempts"]>=b["attempts"] for a,b in zip(cps,cps[1:]))):
            raise ValueError("Checkpoint ordering or budget mismatch")
        if not v.startswith("map") and set(cps[0]["active_ids"])!=set(g0):
            raise ValueError("Nonarchive initial active population mismatch")
        if v.startswith("map"):
            if set(read(directory/"full_g0_checkpoint.json")["active_ids"])!=set(g0):
                raise ValueError("MAP full G0 mismatch")
        summaries[v]=[]
        for cp in cps:
            ids=cp["active_ids"]
            if len(ids)!=len(set(ids)) or len(ids)!=cp["active_count"]:
                raise ValueError("Invalid checkpoint IDs")
            active=[records[i] for i in ids]
            if any(r.attempt>cp["attempts"] for r in active):
                raise ValueError("Future child in checkpoint")
            metrics,concepts=evaluate_population(active,fold)
            if (metrics["unique_genomes"]!=cp["unique_genomes"]
                    or abs(metrics["label_metrics"]["fitness"]["recall"]-cp["fitness_fold_coverage"])>1e-12):
                raise ValueError("Stored diversity/coverage mismatch")
            row=flatten(metrics,v,m["fold"],m["seed"],cp["attempts"],cp["generation"])
            summaries[v].append({"attempt":cp["attempts"],"generation":cp["generation"],**metrics,
                "g0_survival":{g:{"initial":sum(r.source["target_source"]==g for r in g0.values()),
                    "surviving":sum(i in g0 and records[i].source["target_source"]==g for i in ids)}
                    for g in ("section","chapter","mixed")}})
            result.append(row)
            concept_rows.extend({"variant":v,"fold":m["fold"],"seed":m["seed"],"attempt":cp["attempts"],**c}
                                for c in concepts)
        print(f"{v}: {len(cps)} checkpoints; {len(records)} LO records verified",flush=True)
    near,far=heldout_groups(fold)
    baseline=flatten(g0rows,"full_g0",m["fold"],m["seed"],0,0)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".step55_",dir=out.parent) as tmp:
        staged=Path(tmp)/"complete"; staged.mkdir()
        write_csv(staged/"baseline_population.csv",({"fold":m["fold"],"seed":m["seed"],**c} for c in g0concepts))
        write_csv(staged/"checkpoint_metrics.csv",[baseline,*result])
        write_csv(staged/"per_concept_metrics.csv",concept_rows)
        write_csv(staged/"final_metrics.csv",[baseline,*[r for r in result if r["attempt"]==len(schedule)]])
        write(staged/"metrics.json",{"status":"DEVELOPMENT_POSTHOC_ONLY","fold":m["fold"],"seed":m["seed"],
           "full_g0":g0rows,"variants":summaries,"heldout_direct_edge_target_count":len(near),
           "heldout_no_direct_edge_target_count":len(far),"CS2023":"NOT_EVALUATED",
           "caution":"Heldout score-masked near transfer, not independent generalization; S3 unresolved."})
        write(staged/"evaluation_manifest.json",{"status":"DEVELOPMENT_POSTHOC_ONLY",
              "source":str(source),"run_file_sha256":before,"reference_sha256":REFERENCE_SHA,
              "g0_sha256":G0_SHA,"source_code_git_head":m["code_git_head"],
              "evaluator_sha256":{"cli":fingerprint(Path(__file__)),
                  "metrics":fingerprint(root/"src/genolom_evolution/book_experiments/evaluation.py")},
              "heldout_direct_edge_ids":sorted(near),"heldout_no_direct_edge_ids":sorted(far),
              "notes":["Whole-fold unique matched IDs, distinct unmatched raw keywords as FP; opposite partition neutral.",
                "Direct-edge strata intersect matched IDs with subgroup; other known IDs neutral; same unknown penalty.",
                "No writes into input; recorded hashes are a post-run freeze, not pre-existing proof of authenticity.",
                "Full G0 is separate from MAP initial archive; populations have different sizes.",
                "No parameter tuning, independent CS2023 scoring, content-quality or human validation."]})
        if inventory(source)!=before:
            raise ValueError("Run input changed during evaluation")
        if out.exists():
            raise FileExistsError(out)
        staged.rename(out)
    print("STEP 55 BOOK POSTHOC EVALUATION: PASS")
    print("No evolution behaviour changed. CS2023 not evaluated. S3 remains unresolved.")
    print(f"Output: {out}")
    return {"baseline":g0rows,"variants":summaries}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project-root",type=Path,required=True)
    p.add_argument("--input",type=Path)
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    base=a.project_root/"outputs/m8_evaluation"
    run(a.project_root,a.input or base/"step54_development/fold_0_seed_42_all8",
        a.output or base/"step55_book_evaluation/fold_0_seed_42_all8")

if __name__=="__main__":
    main()
