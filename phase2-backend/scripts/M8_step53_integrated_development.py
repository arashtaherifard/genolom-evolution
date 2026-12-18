#!/usr/bin/env python3
"""Run the isolated, real Book-fitness development integration (not final experiments)."""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import warnings

import yaml

from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.book_experiments.reference import Reference, REFERENCE_SHA, G0_SHA
from genolom_evolution.book_experiments.runner import BookDevelopmentRunner, VARIANTS
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.config import load_config
from genolom_evolution.dataio.generation0 import load_generation0


def write_json(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")


def write_jsonl(path, values):
    with path.open("x",encoding="utf-8") as f:
        for value in values:
            f.write(json.dumps(value,ensure_ascii=False,allow_nan=False)+"\n")


def git_version(root):
    try:
        return subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD"],
                                       text=True,stderr=subprocess.DEVNULL).strip()
    except (OSError,subprocess.CalledProcessError):
        return None


def code_hashes(root):
    paths=[root/"scripts/M8_step53_integrated_development.py"]
    paths.extend(sorted((root/"src/genolom_evolution").rglob("*.py")))
    return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def run(root, out, *, variants, fold_number, seed):
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite {out}")
    refpath=root/"data/m8_book_reference"
    inputs=SourceInputs(refpath)
    g0=load_generation0(root/"data/generation_0.xlsx")
    inputs.verify_g0(root/"data/generation_0.xlsx",g0)
    # The exact supplied loader uses json.load(open(...)); don't modify its frozen bytes.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",category=ResourceWarning,module=r"_genolom_book_loader_.*")
        fold=BookFold(Reference(refpath),fold_number)
    cfg=load_config(root/"configs/m8_step53_development.yaml")
    out.parent.mkdir(parents=True,exist_ok=True)
    # Only publish outputs after all runs and validations have succeeded.
    with tempfile.TemporaryDirectory(prefix=".step53_",dir=out.parent) as tmp:
        staged=Path(tmp)/"complete"
        staged.mkdir()
        summaries=[]
        for variant in variants:
            runner=BookDevelopmentRunner(g0,inputs,fold,cfg,seed=seed,variant=variant)
            summary=runner.run(generations=cfg["evolution"]["max_generations"],
                               per_generation=cfg["genome_evolution"]["attempt_budget"]["value"])
            runpath=staged/variant
            runpath.mkdir()
            write_json(runpath/"summary.json",summary)
            write_jsonl(runpath/"attempts.jsonl",runner.attempts)
            write_jsonl(runpath/"individuals.jsonl",runner.records.values())
            write_json(runpath/"checkpoints.json",runner.checkpoints)
            resolved=deepcopy(cfg)
            resolved["reproducibility"]["seed"]=seed
            resolved["m8_step53"]["effective_run"]={"fold":fold_number,"variant":variant,
                 "selection_mode":summary["selection_mode"],"keyword_mutation_enabled":summary["keyword_mutation_enabled"],
                 "actual_total_attempts":summary["requested_attempts"],"actual_slot_counts":summary["slot_counts"],
                 "slot_off_behavior":"noop_control","slot_on_behavior":"source_keyword_mutation"}
            (runpath/"config_resolved.yaml").write_text(yaml.safe_dump(resolved,sort_keys=True),encoding="utf-8")
            summaries.append(summary)
            print(f"{variant}: {summary['completed_attempts']} attempts; {summary['children']} children; "
                  f"KW {summary['keyword_children']}/{summary['keyword_attempts']}; "
                  f"S3 {summary['s3_flagged_children']}/{summary['children']}",flush=True)
        if len({json.dumps(x["slot_counts"],sort_keys=True) for x in summaries})!=1:
            raise RuntimeError("Variant schedules differ")
        # Compare actual full slot sequence, not merely counts.
        slots=[]
        for variant in variants:
            with (staged/variant/"attempts.jsonl").open(encoding="utf-8") as file:
                slots.append(tuple(json.loads(line)["slot"] for line in file))
        if any(s!=slots[0] for s in slots):
            raise RuntimeError("Variant schedule sequences differ")
        write_json(staged/"summary.json",{"status":"DEVELOPMENT_INTEGRATION_PASS_NOT_DESIGN_FREEZE",
                                            "matched_slot_sequences":True,"variants":summaries})
        write_json(staged/"manifest.json",{"status":"DEVELOPMENT_ONLY","fold":fold_number,"seed":seed,
                                            "g0_sha256":G0_SHA,"reference_sha256":REFERENCE_SHA,
                                            "code_git_head":git_version(root),"code_sha256":code_hashes(root),
                                            "notes":["Working source hashes reflect actual Python bytes, including uncommitted files.",
                                                     "Proposed S3 provenance, K_eff, archived source pool and composition union remain unfrozen.",
                                                     "No held-out performance or CS2023 outcome evaluation; no content generation."]})
        # out was checked before running; avoid clobbering another completed run.
        if out.exists():
            raise FileExistsError(f"Refusing to overwrite {out}")
        staged.rename(out)
    print("STEP 53 INTEGRATED DEVELOPMENT: PASS")
    print("Actual Book selection and source-grounded keyword edits enabled in specified variants.")
    print("S3 remains an escalation blocker for comparison runs.")
    print(f"Output: {out}")
    return summaries


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root",type=Path,required=True)
    parser.add_argument("--fold",type=int,choices=(0,1,2),default=0)
    parser.add_argument("--seed",type=int,default=42)
    parser.add_argument("--variant",choices=("all",*VARIANTS),default="all",
                        help="all = four primary development modes, excludes raw sensitivity")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    root=args.project_root.resolve()
    out=(args.output or root/f"outputs/m8_evaluation/step53_development/fold_{args.fold}_seed_{args.seed}_{args.variant}").resolve()
    if out.exists():
        parser.error(f"Refusing to overwrite {out}")
    variants=tuple(v for v in VARIANTS if v!="raw_off") if args.variant=="all" else (args.variant,)
    run(root,out,variants=variants,fold_number=args.fold,seed=args.seed)


if __name__=="__main__":
    main()
