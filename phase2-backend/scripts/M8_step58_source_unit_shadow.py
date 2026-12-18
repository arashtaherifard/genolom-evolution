#!/usr/bin/env python3
"""Instrument explicit proposed source units while reproducing sealed development runs."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import json
from math import isclose
from pathlib import Path
import tempfile

from M8_step55_book_evaluation import read,jsonl,write,write_csv,inventory,fingerprint,VARIANTS
from M8_step54_diversity_development import write_jsonl,git_version
from genolom_evolution.book_experiments.source_unit_shadow import (
    SourceUnitBookRunner,SourceUnitDiversityRunner,SourceUnitUniformRunner,transfer_stats,VERSION)
from genolom_evolution.book_experiments.diversity_runner import DIVERSITY_VARIANTS
from genolom_evolution.book_experiments.control_runner import UNIFORM_VARIANTS, CONTROL_VARIANTS
from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.book_experiments.reference import Reference,REFERENCE_SHA,G0_SHA
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.dataio.generation0 import load_generation0
from genolom_evolution.config import load_config


def compare(a,b,path="$"):
    """Match all discrete evidence exactly; allow only small float serialization drift."""
    if type(a) is not type(b):
        raise ValueError(f"Replay type differs: {path}")
    if isinstance(a,dict):
        if a.keys()!=b.keys(): raise ValueError(f"Replay keys differ: {path}")
        for k in a: compare(a[k],b[k],path+"."+k)
    elif isinstance(a,list):
        if len(a)!=len(b): raise ValueError(f"Replay length differs: {path}")
        for i,(x,y) in enumerate(zip(a,b)): compare(x,y,f"{path}[{i}]")
    elif isinstance(a,float):
        if not isclose(a,b,abs_tol=1e-12,rel_tol=1e-12):
            raise ValueError(f"Replay score differs: {path}")
    elif a!=b:
        raise ValueError(f"Replay value differs: {path}")


def normalized(obj):
    return json.loads(json.dumps(obj,allow_nan=False))


def assert_replay(runner,summary,folder):
    for name,obj in (("individuals.jsonl",list(runner.records.values())),
                     ("attempts.jsonl",runner.attempts),("checkpoints.json",runner.checkpoints)):
        expected=(jsonl(folder/name) if name.endswith(".jsonl") else read(folder/name))
        compare(normalized(obj),expected,name)
    historical=read(folder/"summary.json")
    historical.pop("wall_seconds",None)
    compare(normalized(summary),historical,"summary")
    if runner.variant.startswith("map"):
        compare(normalized(runner.archive.history),jsonl(folder/"archive_history.jsonl"),"archive_history")
        compare(normalized(runner.archive_checkpoints),read(folder/"archive_checkpoints.json"),"archive_checkpoints")
        compare(normalized(runner.g0_checkpoint),read(folder/"full_g0_checkpoint.json"),"full_g0")
    elif runner.variant.startswith("sharing"):
        compare(normalized(runner.sharing_snapshots),read(folder/"sharing_snapshots.json"),"sharing_snapshots")


def validate_inputs(all8,controls,step57):
    manifest=read(step57)
    if (manifest["status"]!="LEXICAL_EXPLORATORY_ONLY" or manifest["fold"]!=0 or manifest["seed"]!=42
            or manifest["attempts"]!=500 or manifest["book_reference_sha256"]!=REFERENCE_SHA):
        raise ValueError("Expected sealed Step57 developmental input")
    seals={}
    for suite,directory,variants in (("all8",all8,VARIANTS),("controls",controls,CONTROL_VARIANTS)):
        seals[suite]=inventory(directory)
        if seals[suite]!=manifest["inputs"][suite]["files_sha256"]:
            raise ValueError(f"Frozen {suite} inputs changed after Step57")
        m=read(directory/"manifest.json")
        if (m["status"]!="DEVELOPMENT_ONLY" or m["fold"]!=0 or m["seed"]!=42 or
                m["g0_sha256"]!=G0_SHA or m["reference_sha256"]!=REFERENCE_SHA):
            raise ValueError(f"Unexpected {suite} inputs")
        names=[r["variant"] for r in read(directory/"summary.json")["variants"]]
        if len(names)!=len(variants) or set(names)!=set(variants):
            raise ValueError(f"Unexpected {suite} variants")
    return seals


def summary_row(variant, cohort, transfers):
    stats=transfer_stats(transfers); n=stats["count"]
    return {"variant":variant,"cohort":cohort,**stats,
            "legacy_s3_share":stats["legacy_s3_count"]/n if n else None,
            "chapter_review_root_share":stats["chapter_review_root_count"]/n if n else None}


def make_report(rows,roots,operator_rows):
    births=[r for r in rows if r["cohort"]=="born"]
    total=sum(r["count"] for r in births)
    flagged=sum(r["legacy_s3_count"] for r in births)
    explicit=sum(r["explicit_unit_transfer_count"] for r in births)
    split_count=sum(r["count"] for r in operator_rows if r["operator"] in ("defusion","decomposition"))
    lines=["# Step 58 — S3 escalation and proposed source-unit lineage",
       "", "**Status: DEVELOPMENT ONLY / DECISION REQUIRED BEFORE COMPARISON.**",
       "", "Prepared for Narges and Team 405, based on the Task Guide v4.2 and sealed Step54/56/57 development evidence.",
       "", "## What the actual engine supports",
       "", "The 12 legacy genome fields have no source-section pointer. G0 stores its source row, page, and text on Individual. Metadata genes do not refer to an independent textbook fragment; do not fabricate one source pointer per metadata value or infer origin from keywords.",
       "",f"All 298 archived roots have row/page/text-hash evidence. Section mapping is still PROPOSED: {len(roots)-sum(u.source_resolution=='chapter_review_only' for u in roots.values())} section/introduction roots and {sum(u.source_resolution=='chapter_review_only' for u in roots.values())} chapter-review roots. The latter cannot be claimed to come from a known subsection.",
       "", "## Instrumented replay",
       "",f"The eight development variants and three additional controls (duplicate cap arms omitted) each replayed 500 attempts at fold 0, seed 42. Every replay matches its sealed historical individual, attempt and checkpoint ledgers and summary (floating point tolerance 1e-12; no discrete mismatch). All archive and sharing histories also checked.",
       "",f"Legacy S3: {flagged}/{total} emitted children, 100%; exceeds the guide's 20% reporting threshold. Proposed explicit units: {explicit}/{total}, including {split_count} split children. This is a separate engineering traceability diagnostic, **not an approved S3 reclassification**.",
       "", "| Variant | Born | Legacy S3 | Explicit units | Born with chapter-review root | Final active | Final active S3 |",
       "|---|---:|---:|---:|---:|---:|---:|"]
    by={(r["variant"],r["cohort"]):r for r in rows}
    for b in births:
        f=by[b["variant"],"final_active"]
        lines.append(f"| {b['variant']} | {b['count']} | {b['legacy_s3_count']} | {b['explicit_unit_transfer_count']} | {b['chapter_review_root_count']} | {f['count']} | {f['legacy_s3_count']} |")
    lines += ["","## Recommended protocol decision",
        "", "Approve or reject an explicit source-unit sidecar as the representation of source-bearing material: each archived source row has a stable ID with its frozen text hash and proposed section. Metadata/keyword mutation preserves IDs; crossover keeps the selected base because it inherits that parent's keywords/description (not sources of metadata values); fusion/composition carry the union while storing immutable component source-unit snapshots; defusion/decomposition recover only the selected component snapshot. No operator presently replaces a source-content gene. A future source-replacement operator needs a new explicit rule.",
        "", "The shadow ledger freezes IDs before generation and checks actual operator source pointers, component identities and existing target plans. No fitness, target, operator, keyword or content behavior changed. No claim is made that descendant content carries these concepts; it is unrealized. Unit transfer is based on actual live structural lineage, not keyword evidence.",
        "", "Approve or revise handling of the 122 chapter-review G0 rows (explicit chapter-level exception) and 10 chapter-introduction rows (known intro section with empty section target and chapter fallback). Report chapter-review-root share separately, plus target-source share already available from Step56. If precise source section is required, curate evidence from the source text/structure without keywords or exclude affected scope by an explicitly approved redesign; do not invent section assignments.",
        "", "Also confirm the remaining Step51 draft choices: matched 5% no-op/KW slot; K_add=7 and effective cap max(7, |P|); chapter-1 scope; cached original extraction union per section; composition keyword union; matched-ID masking; Book graph edges. CS2023 current lexical projection is exploratory only; the crosswalk and target scope are not approved.",
        "", "Please record the decision in the task guide before authorizing a comparison protocol. The existing S3 flag remains unchanged and comparison runs remain blocked in the current code. This report has not been sent to Narges automatically.", ""]
    return "\n".join(lines)


def run(root,all8,controls,step57,out):
    root,all8,controls,step57,out=map(lambda p:Path(p).resolve(),(root,all8,controls,step57,out))
    if out.exists() or any(out==p or p in out.parents for p in (all8,controls)):
        raise ValueError("Require a fresh output outside inputs")
    seals=validate_inputs(all8,controls,step57); step57_sha=fingerprint(step57)
    base=root/"data/m8_book_reference"
    sources=SourceInputs(base)
    g0=load_generation0(root/"data/generation_0.xlsx")
    sources.verify_g0(root/"data/generation_0.xlsx",g0)
    fold=BookFold(Reference(base),0)
    rows=[]; op_rows=[]; units=None
    scopes=[(all8,VARIANTS,root/"configs/m8_step54_development.yaml"),
            (controls,tuple(v for v in CONTROL_VARIANTS if v not in VARIANTS),root/"configs/m8_step56_development.yaml")]
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".step58_",dir=out.parent) as tmp:
        stage=Path(tmp)/"complete"; stage.mkdir()
        for source,variants,cfg in scopes:
            config=load_config(cfg)
            for v in variants:
                cls=(SourceUnitDiversityRunner if v in DIVERSITY_VARIANTS else
                     SourceUnitUniformRunner if v in UNIFORM_VARIANTS else SourceUnitBookRunner)
                runner=cls(g0,sources,fold,config,seed=42,variant=v)
                summary=runner.run(generations=5,per_generation=100)
                assert_replay(runner,summary,source/v)
                ledger=runner.source_units
                if units is None:
                    units=ledger.units
                    write_jsonl(stage/"source_units_PROPOSED.jsonl",(asdict(u) for u in units.values()))
                elif units!=ledger.units:
                    raise RuntimeError("Source registry varies by variant")
                if set(ledger.transfers)!=set(runner.records):
                    raise RuntimeError("Not every generated LO has a transfer record")
                born=[t for t in ledger.transfers.values() if t.birth_attempt]
                initial=[t for t in ledger.transfers.values() if not t.birth_attempt]
                final=[ledger.transfers[i] for i in runner.checkpoints[-1]["active_ids"]]
                if (len(born)!=summary["children"] or sum(t.legacy_s3_flag for t in born)!=summary["s3_flagged_children"]
                        or any(t.realized_sections for t in born)):
                    raise RuntimeError("S3 or unrealized accounting mismatch")
                for name,cohort in (("full_g0",initial),("born",born),("final_active",final)):
                    rows.append(summary_row(v,name,cohort))
                for op in sorted({t.operator for t in born}):
                    op_rows.append({"variant":v,"operator":op,**transfer_stats(t for t in born if t.operator==op)})
                folder=stage/v; folder.mkdir()
                write_jsonl(folder/"source_unit_transfers.jsonl",(asdict(t) for t in ledger.transfers.values()))
                write_jsonl(folder/"predeclared_source_unit_plans.jsonl",ledger.plans_by_attempt.values())
                print(f"{v}: replay PASS; {len(born)} births; S3 {sum(t.legacy_s3_flag for t in born)}/{len(born)}; "
                      f"explicit proposed units {len(born)}/{len(born)}; chapter-review roots {sum(t.has_chapter_review_root for t in born)}",flush=True)
        write_csv(stage/"provenance_by_variant.csv",rows)
        write_csv(stage/"provenance_by_operator.csv",op_rows)
        (stage/"S3_ESCALATION_REPORT_EN.md").write_text(make_report(rows,units,op_rows),encoding="utf-8")
        write(stage/"manifest.json",{"version":VERSION,"status":"DEVELOPMENT_ONLY_S3_ESCALATION_REQUIRED",
            "comparison_authorized":False,"legacy_s3_reclassified":False,
            "source_unit_policy_approved":False,"fold":0,"seed":42,"attempts_per_variant":500,
            "g0_sha256":G0_SHA,"book_reference_sha256":REFERENCE_SHA,"step57_manifest_sha256":step57_sha,
            "input_seals":seals,"git_head":git_version(root),
            "code_sha256":{str(p.relative_to(root)):fingerprint(p) for p in
                [root/"scripts/M8_step58_source_unit_shadow.py",*sorted((root/"src/genolom_evolution").rglob("*.py"))]},
            "output_seal":inventory(stage)})
        if inventory(all8)!=seals["all8"] or inventory(controls)!=seals["controls"] or fingerprint(step57)!=step57_sha:
            raise RuntimeError("Frozen inputs changed during replay")
        if out.exists(): raise FileExistsError(out)
        stage.rename(out)
    print("STEP 58 SOURCE-UNIT SHADOW: PASS; S3 escalation still required")
    print(f"Output: {out}")
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project-root",type=Path,required=True)
    p.add_argument("--all8-input",type=Path); p.add_argument("--controls-input",type=Path)
    p.add_argument("--step57-manifest",type=Path); p.add_argument("--output",type=Path)
    a=p.parse_args(); base=a.project_root/"outputs/m8_evaluation"
    run(a.project_root,a.all8_input or base/"step54_development/fold_0_seed_42_all8",
        a.controls_input or base/"step56_development/fold_0_seed_42_controls",
        a.step57_manifest or base/"step57_cs2023_evaluation/fold_0_seed_42/evaluation_manifest.json",
        a.output or base/"step58_source_unit_shadow/fold_0_seed_42")

if __name__=="__main__":
    main()
