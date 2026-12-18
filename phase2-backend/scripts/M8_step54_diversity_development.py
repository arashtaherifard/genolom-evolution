#!/usr/bin/env python3
"""Development only: paired Fitness Sharing and MAP-Elites integration."""
from __future__ import annotations

import argparse
import csv
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
import warnings

import yaml

from genolom_evolution.book_experiments.diversity import eligible_cells
from genolom_evolution.book_experiments.diversity_runner import DIVERSITY_VARIANTS,DiversityDevelopmentRunner
from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.book_experiments.reference import Reference,REFERENCE_SHA,G0_SHA
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.book_experiments.runner import BookDevelopmentRunner
from genolom_evolution.config import load_config
from genolom_evolution.dataio.generation0 import load_generation0

BASE_VARIANTS=("graph_off","graph_on","cap_off","cap_on")

def write_json(path,value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")

def write_jsonl(path,values):
    with path.open("x",encoding="utf-8") as file:
        for value in values:
            file.write(json.dumps(value,ensure_ascii=False,allow_nan=False)+"\n")

def write_archive(path,archive):
    fields=("learning_resource_type","interactivity_level","lo_id","F1_LO","F1_cap","attempt","generation","parent_ids")
    with path.open("x",encoding="utf-8",newline="") as file:
        w=csv.DictWriter(file,fieldnames=fields,lineterminator="\n")
        w.writeheader()
        for e in archive.incumbents():
            w.writerow(dict(learning_resource_type=e.cell[0],interactivity_level=e.cell[1],lo_id=e.lo_id,
                            F1_LO=e.raw_f1,F1_cap=e.capped_f1,attempt=e.attempt,generation=e.generation,
                            parent_ids=json.dumps(e.parents)))

def git_version(root):
    try:
        return subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],
                                       stderr=subprocess.DEVNULL,text=True).strip()
    except (OSError,subprocess.CalledProcessError):
        return None

def run(root,out,*,variants,fold_number,seed):
    if out.exists():
        raise FileExistsError(f"Refusing overwrite: {out}")
    reference_path=root/"data/m8_book_reference"
    sources=SourceInputs(reference_path)
    g0=load_generation0(root/"data/generation_0.xlsx")
    sources.verify_g0(root/"data/generation_0.xlsx",g0)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",category=ResourceWarning,module=r"_genolom_book_loader_.*")
        fold=BookFold(Reference(reference_path),fold_number)
    cfg=load_config(root/"configs/m8_step54_development.yaml")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".step54_",dir=out.parent) as tmp:
        staged=Path(tmp)/"complete"
        staged.mkdir()
        summaries=[]
        slot_sequences=[]
        for variant in variants:
            cls=DiversityDevelopmentRunner if variant in DIVERSITY_VARIANTS else BookDevelopmentRunner
            start=time.perf_counter()
            runner=cls(g0,sources,fold,cfg,seed=seed,variant=variant)
            summary=runner.run(generations=cfg["evolution"]["max_generations"],
                               per_generation=cfg["genome_evolution"]["attempt_budget"]["value"])
            summary["wall_seconds"]=time.perf_counter()-start
            path=staged/variant
            path.mkdir()
            write_json(path/"summary.json",summary)
            write_jsonl(path/"attempts.jsonl",runner.attempts)
            write_jsonl(path/"individuals.jsonl",runner.records.values())
            write_json(path/"checkpoints.json",runner.checkpoints)
            if variant.startswith("sharing"):
                write_json(path/"sharing_snapshots.json",runner.sharing_snapshots)
            if variant.startswith("map"):
                write_json(path/"full_g0_checkpoint.json",runner.g0_checkpoint)
                write_json(path/"archive_checkpoints.json",runner.archive_checkpoints)
                write_jsonl(path/"archive_history.jsonl",runner.archive.history)
                write_archive(path/"archive.csv",runner.archive)
                write_json(path/"eligible_cells.json",eligible_cells())
            resolved=deepcopy(cfg)
            resolved["reproducibility"]["seed"]=seed
            resolved["m8_step54"]["effective_run"]={"fold":fold_number,"variant":variant,
                 "selection_mode":summary["selection_mode"],"keyword_mutation_enabled":summary["keyword_mutation_enabled"],
                 "actual_total_attempts":summary["requested_attempts"],"actual_slot_counts":summary["slot_counts"],
                 "effective_parent_sampling":("uniform_eligible_occupied_cells_without_replacement" if variant.startswith("map")
                                             else "fitness_proportionate"),
                 "effective_survival":("archive_incumbency_without_longevity" if variant.startswith("map")
                                       else "legacy_longevity"),
                 "effective_archive_admission":("immediate" if variant.startswith("map") else None)}
            (path/"config_resolved.yaml").write_text(yaml.safe_dump(resolved,sort_keys=True),encoding="utf-8")
            summaries.append(summary)
            slot_sequences.append(tuple(x["slot"] for x in runner.attempts))
            arc=summary.get("archive_final")
            suffix=f"; cells {arc['occupied_cells']}/{arc['eligible_cells']}" if arc else ""
            print(f"{variant}: {summary['completed_attempts']} attempts; {summary['children']} valid children; "
                  f"KW {summary['keyword_children']}/{summary['keyword_attempts']}; "
                  f"S3 {summary['s3_flagged_children']}/{summary['children']}{suffix}",flush=True)
        if any(s!=slot_sequences[0] for s in slot_sequences):
            raise RuntimeError("Matched slot sequences not identical")
        write_json(staged/"summary.json",{"status":"DEVELOPMENT_DIVERSITY_PASS_NOT_DESIGN_FREEZE",
                                            "matched_slot_sequences":True,"variants":summaries})
        source_files=[root/"scripts/M8_step54_diversity_development.py",
                      *sorted((root/"src/genolom_evolution").rglob("*.py"))]
        write_json(staged/"manifest.json",{"status":"DEVELOPMENT_ONLY","fold":fold_number,"seed":seed,
                     "g0_sha256":G0_SHA,"reference_sha256":REFERENCE_SHA,"code_git_head":git_version(root),
                     "code_sha256":{str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in source_files},
                     "notes":["Actual working code bytes hashed, including uncommitted source.",
                              "MAP-Elites immediate archive survival replaces longevity; maturity and participation retained.",
                              "Uniform eligible occupied cells; no final design freeze, held-out outcome, CS2023 or content generation.",
                              "Step52/53 source policy, chapter fallback, pools, K_eff, composition and slots remain provisional."]})
        if out.exists():
            raise FileExistsError(f"Refusing overwrite: {out}")
        staged.rename(out)
    print("STEP 54 DIVERSITY DEVELOPMENT: PASS")
    print("Fitness Sharing weights and MAP-Elites archive selection active.")
    print("S3 remains an escalation blocker for comparison runs.")
    print(f"Output: {out}")
    return summaries


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root",type=Path,required=True)
    parser.add_argument("--fold",type=int,choices=(0,1,2),default=0)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--variant",choices=("all","all8",*BASE_VARIANTS,*DIVERSITY_VARIANTS),default="all",
                        help="all = four new diversity modes; all8 = all eight developmental modes")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    root=args.project_root.resolve()
    out=(args.output or root/f"outputs/m8_evaluation/step54_development/fold_{args.fold}_seed_{args.seed}_{args.variant}").resolve()
    if out.exists():
        parser.error(f"Refusing overwrite: {out}")
    variants=tuple(DIVERSITY_VARIANTS) if args.variant=="all" else (
             (*BASE_VARIANTS,*DIVERSITY_VARIANTS) if args.variant=="all8" else (args.variant,))
    run(root,out,variants=variants,fold_number=args.fold,seed=args.seed)

if __name__=="__main__":
    main()
