#!/usr/bin/env python3
"""Freeze a CS2023 developmental evaluation scope, then score immutable run outputs."""
from __future__ import annotations

import argparse
import csv
import json
import tempfile
from pathlib import Path

from M8_step55_book_evaluation import read,jsonl,write,write_csv,inventory,fingerprint,VARIANTS
from genolom_evolution.book_experiments.cs2023_evaluation import CSReference,CS_SHA,VERSION
from genolom_evolution.book_experiments.reference import Reference,REFERENCE_SHA,G0_SHA,verified_bytes
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.book_experiments.evaluation import evaluate_record
from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.dataio.generation0 import load_generation0

CONTROL_VARIANTS=("cap_off","cap_on","raw_off","uniform_off","uniform_on")


def reference(root):
    return CSReference(root/"data/m8_book_reference",root/"data/m8_cs2023_reference")


def code_hashes(root):
    return {"cli":fingerprint(Path(__file__)),
            "module":fingerprint(root/"src/genolom_evolution/book_experiments/cs2023_evaluation.py")}


def prepare(root,out,reviewed_mapping=None,reviewed_scope=None):
    root,out=map(lambda p:Path(p).resolve(),(root,out))
    if out.exists():
        raise FileExistsError(out)
    ref=reference(root)
    if bool(reviewed_mapping)!=bool(reviewed_scope):
        raise ValueError("Both reviewed mapping and reviewed scope required")
    scope=ref.scope()
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".step57_prepare_",dir=out.parent) as tmp:
        stage=Path(tmp)/"scope"; stage.mkdir()
        write(stage/"target_scope_PROPOSED.json",scope)
        write_csv(stage/"candidate_crosswalk_audit.csv",ref.rows)
        write_csv(stage/"review_mapping_TEMPLATE.csv",ref.template_rows())
        write(stage/"review_target_scope_TEMPLATE.json",{
            "version":VERSION,"chapter":"ch1","knowledge_areas":scope["knowledge_areas"],
            "approval_status":"UNREVIEWED","provenance":"","reviewer":"","evidence":"",
            "target_ids":[],"suggested_lexical_target_ids":scope["target_ids"]})
        status="LEXICAL_EXPLORATORY_ONLY"
        if reviewed_mapping:
            with Path(reviewed_mapping).open(encoding="utf-8",newline="") as f:
                rows=list(csv.DictReader(f))
            review=read(Path(reviewed_scope))
            targets,mapping,counts,prov=ref.reviewed(rows,review)
            # Copy exact reviewed inputs, not spreadsheet-safe altered exports.
            (stage/"review_mapping_FROZEN.csv").write_bytes(Path(reviewed_mapping).read_bytes())
            (stage/"review_scope_FROZEN.json").write_bytes(Path(reviewed_scope).read_bytes())
            write(stage/"review_audit.json",{"counts":counts,"provenance":prov,
                "target_count":len(targets),"approved_exact_equivalent_pairs":sum(map(len,mapping.values())),
                "caution":"Reviewer provenance is declared, not independently authenticated."})
            status="REVIEWED_DEVELOPMENT_ONLY"
        write(stage/"scope_manifest.json",{"version":VERSION,"status":status,
            "book_reference_sha256":REFERENCE_SHA,"cs_reference_sha256":CS_SHA,"code_sha256":code_hashes(root),
            "sealed_files":inventory(stage),
            "note":"Reference-only preparation; no run outputs read. Not a prospective freeze before historical runs."})
        if out.exists(): raise FileExistsError(out)
        stage.rename(out)
    print(f"STEP 57 SCOPE FROZEN: {status}; {len(ref.target_ids)} lexical candidate targets")
    print(f"Crosswalk: {ref.raw_unreviewed}/{ref.raw_count} source rows unreviewed. Output: {out}")
    return scope


def load_scope(root,path,ref):
    m=read(path/"scope_manifest.json")
    files=inventory(path); files.pop("scope_manifest.json")
    if (m["version"]!=VERSION or m["book_reference_sha256"]!=REFERENCE_SHA or m["cs_reference_sha256"]!=CS_SHA
            or m["code_sha256"]!=code_hashes(root) or m["sealed_files"]!=files
            or read(path/"target_scope_PROPOSED.json")!=ref.scope()):
        raise ValueError("Frozen scope or evaluator changed")
    policies={n:(mp,ref.target_ids) for n,mp in ref.maps.items()}
    review=None
    if m["status"]=="REVIEWED_DEVELOPMENT_ONLY":
        with (path/"review_mapping_FROZEN.csv").open(encoding="utf-8",newline="") as f:
            rows=list(csv.DictReader(f))
        targets,mp,counts,prov=ref.reviewed(rows,read(path/"review_scope_FROZEN.json"))
        policies["reviewed_exact_equivalent"]=(mp,targets)
        review={"provenance":prov,"relationship_counts":counts}
    elif m["status"]!="LEXICAL_EXPLORATORY_ONLY":
        raise ValueError("Unknown frozen scope status")
    return m,policies,review


def validate_run(root,path,kind,step55_manifest):
    before=inventory(path)
    m=read(path/"manifest.json")
    if m["status"]!="DEVELOPMENT_ONLY" or m["g0_sha256"]!=G0_SHA or m["reference_sha256"]!=REFERENCE_SHA:
        raise ValueError("Unexpected run inputs")
    if kind=="all8":
        seal=read(step55_manifest)
        if (seal["run_file_sha256"]!=before or seal["g0_sha256"]!=G0_SHA
                or seal["reference_sha256"]!=REFERENCE_SHA):
            raise ValueError("Step55 input seal mismatch")
        expected=set(VARIANTS)
    else:
        sealed=m["sealed_before_heldout_sha256"]
        required={f"{v}/{f}" for v in CONTROL_VARIANTS for f in
                  ("attempts.jsonl","checkpoints.json","config_resolved.yaml","individuals.jsonl","summary.json")}
        if not required<=sealed.keys() or any(before.get(k)!=h for k,h in sealed.items()):
            raise ValueError("Step56 pre-heldout seal mismatch")
        expected=set(CONTROL_VARIANTS)
    summary=read(path/"summary.json")
    names=[s["variant"] for s in summary["variants"]]
    if len(names)!=len(expected) or set(names)!=expected or not summary["matched_slot_sequences"]:
        raise ValueError("Unexpected variant set or unmatched schedule")
    return m,summary,before


def score_run(root,path,kind,step55_manifest,ref,policies):
    m,summary,before=validate_run(root,path,kind,step55_manifest)
    fold=BookFold(Reference(root/"data/m8_book_reference"),m["fold"])
    g0_path=root/"data/generation_0.xlsx"
    verified_bytes(g0_path,G0_SHA)
    initial=load_generation0(g0_path)
    source=SourceInputs(root/"data/m8_book_reference")
    source.verify_g0(g0_path,initial)
    g0_expected={r.individual_id:(r.genome,source.roots[r.individual_id]["source_bucket_proposed"]) for r in initial}
    flat=[]; detail=[]; schedule=None; shared0=None
    def add(variant,attempt,generation,active):
        words={w for r in active for w in r.genome.keywords}
        for name,(mp,targets) in policies.items():
            stats,ids=ref.evaluate(words,mp,targets)
            row={"suite":kind,"variant":variant,"fold":m["fold"],"seed":m["seed"],
                 "attempt":attempt,"generation":generation,"policy":name,"active_count":len(active),
                 "s3_flagged_count":sum(bool(r.source["provenance_inherited"]) for r in active),**stats}
            flat.append(row)
            detail.append({**row,**ids})
    for saved in summary["variants"]:
        v=saved["variant"]; directory=path/v
        raw=jsonl(directory/"individuals.jsonl")
        records={r["lo_id"]:evaluate_record(r,fold) for r in raw}
        g0={i:r for i,r in records.items() if not r.generation}
        if (len(records)!=len(raw) or len(g0)!=298 or set(g0)!=set(g0_expected)
                or any((r.genome,r.source["planned_sections"])!=(g0_expected[i][0],[g0_expected[i][1]])
                       or r.source["source_roots"]!=[i] for i,r in g0.items())):
            raise ValueError("G0 or duplicate record mismatch")
        identity={i:(r.genome,r.source["planned_sections"]) for i,r in g0.items()}
        if shared0 is None:
            shared0=identity; add("full_g0",0,0,list(g0.values()))
        elif shared0!=identity:
            raise ValueError("Population Zero differs")
        attempts=jsonl(directory/"attempts.jsonl")
        slots=tuple(a["slot"] for a in attempts)
        if (read(directory/"summary.json")!=saved or saved["fold"]!=m["fold"] or saved["seed"]!=m["seed"]
                or saved["completed_attempts"]!=len(slots) or saved["requested_attempts"]!=len(slots)
                or [a["attempt"] for a in attempts]!=list(range(1,len(slots)+1))
                or (schedule is not None and slots!=schedule)):
            raise ValueError("Budget or schedule mismatch")
        schedule=slots
        child_ids=[i for a in attempts for i in a["children"]]
        if (len(child_ids)!=len(set(child_ids)) or len(child_ids)!=saved["children"]
                or set(child_ids)!=set(records)-set(g0)
                or any(records[i].attempt!=a["attempt"] for a in attempts for i in a["children"])):
            raise ValueError("Offspring ledger mismatch")
        cps=read(directory/"checkpoints.json")
        if (not cps or cps[0]["attempts"]!=0 or cps[-1]["attempts"]!=len(slots)
                or any(a["attempts"]>=b["attempts"] for a,b in zip(cps,cps[1:]))):
            raise ValueError("Checkpoint ordering or budget mismatch")
        if v.startswith("map"):
            if set(read(directory/"full_g0_checkpoint.json")["active_ids"])!=set(g0):
                raise ValueError("MAP full G0 mismatch")
        elif set(cps[0]["active_ids"])!=set(g0):
            raise ValueError("G0 active mismatch")
        for cp in cps:
            ids=cp["active_ids"]
            if len(ids)!=len(set(ids)) or len(ids)!=cp["active_count"]:
                raise ValueError("Invalid checkpoint IDs")
            active=[records[i] for i in ids]
            if any(r.attempt>cp["attempts"] for r in active):
                raise ValueError("Future child in checkpoint")
            add(v,cp["attempts"],cp["generation"],active)
        print(f"{kind}/{v}: {len(cps)} checkpoints; {len(records)} verified LO records",flush=True)
    if inventory(path)!=before:
        raise ValueError("Run input changed during scoring")
    return m,before,schedule,flat,detail


def evaluate(root,scope,all8,controls,step55_manifest,out):
    root,scope,all8,controls,step55_manifest,out=map(lambda p:Path(p).resolve(),
        (root,scope,all8,controls,step55_manifest,out))
    if out.exists() or any(out==p or p in out.parents for p in (scope,all8,controls)):
        raise ValueError("Require fresh output outside frozen inputs")
    ref=reference(root); seal=inventory(scope)
    scope_manifest,policies,review=load_scope(root,scope,ref)
    step55_sha=fingerprint(step55_manifest)
    rows=[]; details=[]; manifests={}
    common=None
    for kind,path in (("all8",all8),("controls",controls)):
        m,files,slots,flat,detail=score_run(root,path,kind,step55_manifest,ref,policies)
        signature=(m["fold"],m["seed"],slots)
        if common is not None and common!=signature:
            raise ValueError("Mismatched development suites")
        common=signature
        manifests[kind]={"path":str(path),"files_sha256":files,"source_git_head":m["code_git_head"]}
        rows.extend(flat); details.extend(detail)
    # Replicated cap arms are reported separately but must produce identical projection rows.
    def arms(suite):
        return [{k:v for k,v in r.items() if k!="suite"} for r in rows
                if r["suite"]==suite and r["variant"] in ("cap_off","cap_on")]
    key=lambda r:(r["variant"],r["attempt"],r["policy"])
    if sorted(arms("all8"),key=key)!=sorted(arms("controls"),key=key):
        raise ValueError("Repeated cap arms differ")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".step57_evaluate_",dir=out.parent) as tmp:
        stage=Path(tmp)/"complete"; stage.mkdir()
        write_csv(stage/"checkpoint_metrics.csv",rows)
        write_csv(stage/"final_metrics.csv",[r for r in rows if r["variant"]=="full_g0" or r["attempt"]==len(common[2])])
        write(stage/"topic_and_keyword_diagnostics.json",details)
        write(stage/"evaluation_manifest.json",{"version":VERSION,"status":scope_manifest["status"],
            "primary_status":"BLOCKED_NO_APPROVED_SCOPE_AND_CROSSWALK" if review is None else "REVIEWED_DEVELOPMENT_ONLY",
            "review":review,"scope_files_sha256":seal,"step55_manifest_sha256":step55_sha,
            "book_reference_sha256":REFERENCE_SHA,"cs_reference_sha256":CS_SHA,"code_sha256":code_hashes(root),
            "inputs":manifests,"fold":common[0],"seed":common[1],"attempts":len(common[2]),
            "cautions":["Development only; S3 unresolved; genome-only, not learning outcome validation.",
              "The proposed targets and mapping share a lexical crosswalk, so exploratory F1 is not independent validation.",
              "Both lexical policies use exactly the same proposed target set; multiword is sensitivity, not truth.",
              "Only unique mapped topic IDs are scored; unmapped keyword counts and multi-destination counts are separate.",
              "All eight KAs, all tiers; chapter 1 candidate targets, predictions on all corrected book concepts.",
              "Two cap variants are duplicate control reproductions, not independent samples.",
              "No selection input, no tuning, no human or expert approval implied."]})
        if (inventory(scope)!=seal or fingerprint(step55_manifest)!=step55_sha
                or inventory(all8)!=manifests["all8"]["files_sha256"] or inventory(controls)!=manifests["controls"]["files_sha256"]):
            raise ValueError("Input changed during evaluation")
        if out.exists(): raise FileExistsError(out)
        stage.rename(out)
    print(f"STEP 57 CS2023 EVALUATION: PASS; {scope_manifest['status']}")
    print("S3 remains an escalation blocker. No evolution behavior changed.")
    print(f"Output: {out}")
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project-root",type=Path,required=True)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare",action="store_true"); mode.add_argument("--evaluate",action="store_true")
    p.add_argument("--scope",type=Path); p.add_argument("--output",type=Path)
    p.add_argument("--all8-input",type=Path); p.add_argument("--controls-input",type=Path)
    p.add_argument("--step55-manifest",type=Path)
    p.add_argument("--reviewed-mapping",type=Path); p.add_argument("--reviewed-scope",type=Path)
    a=p.parse_args(); base=a.project_root/"outputs/m8_evaluation"
    scope=a.scope or base/"step57_cs2023_scope"
    if a.prepare:
        prepare(a.project_root,scope,a.reviewed_mapping,a.reviewed_scope)
    else:
        if a.reviewed_mapping or a.reviewed_scope:
            p.error("Review files must be frozen during --prepare, not evaluation")
        evaluate(a.project_root,scope,
            a.all8_input or base/"step54_development/fold_0_seed_42_all8",
            a.controls_input or base/"step56_development/fold_0_seed_42_controls",
            a.step55_manifest or base/"step55_book_evaluation/fold_0_seed_42_all8/evaluation_manifest.json",
            a.output or base/"step57_cs2023_evaluation/fold_0_seed_42")


if __name__=="__main__":
    main()
