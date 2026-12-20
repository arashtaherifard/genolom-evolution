"""Stratified, blinded evidence packet for two independent HUMAN reviewers."""
from collections import defaultdict, Counter
import random
import csv
from pathlib import Path
from M8_step55_book_evaluation import read,write,write_csv
from genolom_evolution.book_experiments.scoring import GENERIC

LABELS=("SUPPORTED_PREREQUISITE","DEFINITIONAL_ONLY","UNSUPPORTED","INSUFFICIENT_EVIDENCE")


def prepare_review(book_file,out):
    out.mkdir(parents=True,exist_ok=False)
    book=read(book_file)
    concepts={r["id"]:r for r in book["concepts"]}
    groups=defaultdict(list)
    for e in book["relations"]:
        if e["relation"]!="requires":
            continue
        a,b=concepts[e["source"]],concepts[e["target"]]
        chapter1=any((c.get("introduced") or {}).get("chapter")=="ch1" for c in (a,b))
        included=e["confidence"] in ("medium","high") and not e.get("generic_target",False) and b["prefLabel"].casefold() not in GENERIC
        groups[(chapter1,e["confidence"],included)].append(e)
    rng=random.Random(4052026)
    # Equal allocation by stratum until exhausted, oversampling small strata deliberately.
    for g in groups.values():
        rng.shuffle(g)
    sizes={str(k):len(v) for k,v in groups.items()}
    chosen=[]
    while len(chosen)<100:
        for k in sorted(groups):
            if groups[k] and len(chosen)<100:
                chosen.append((k,groups[k].pop()))
    rng.shuffle(chosen)
    rows=[]; private=[]
    for i,(k,e) in enumerate(chosen,1):
        a,b=concepts[e["source"]],concepts[e["target"]]
        ident=f"DEP_{i:03}"
        rows.append({"review_id":ident,"concept_to_learn":a["prefLabel"],"proposed_prerequisite":b["prefLabel"],
                     "source_definition":a.get("definition") or "", "target_definition":b.get("definition") or "",
                     "book_page":e.get("book_page") or "", "book_evidence":e.get("evidence") or "",
                     "label":"","reviewer_evidence":"","notes":""})
        private.append({"review_id":ident,"source_id":a["id"],"target_id":b["id"],
                        "chapter1":k[0],"confidence":k[1],"used_in_graph":k[2]})
    for name in ("A","B"):
        write_csv(out/f"REVIEWER_{name}_BLIND.csv",rows)
    write_csv(out/"COORDINATOR_PRIVATE.csv",private)
    write(out/"sampling_manifest.json",{"status":"AWAITING_TWO_INDEPENDENT_HUMANS","seed":4052026,
          "sample_count":len(rows),"population_stratum_sizes":sizes,
          "sample_stratum_sizes":dict(Counter(str(k) for k,e in chosen)),
          "labels":LABELS,"note":"Stratified oversampling; sample agreement not population prevalence."})
    (out/"REVIEW_INSTRUCTIONS.md").write_text(
        "# Independent educational prerequisite review\n\n"
        "Review individually, without seeing the other review, method/confidence or model scores. "
        "For each directional pair, check the supplied quote and book page (read surrounding text if needed). "
        "SUPPORTED_PREREQUISITE = evidence supports learning the proposed prerequisite before the source concept; "
        "DEFINITIONAL_ONLY = concept occurs in a definition but instructional precedence not established; "
        "UNSUPPORTED = evidence contradicts or does not support the proposed direction despite adequate context; "
        "INSUFFICIENT_EVIDENCE = evidence too limited to decide. Record explicit evidence and page. "
        "Do not fill with AI-generated labels or discuss until both files are locked. "
        "Coordinator: compute unweighted four-category Cohen's kappa, agreement, confusion and then adjudicate separately. "
        "No human-review or educational-prerequisite claim before completion.\n",encoding="utf-8")


def agreement(a,b,expected):
    def load(path):
        with Path(path).open(newline="",encoding="utf-8") as f:
            rows=list(csv.DictReader(f))
        if len(rows)!=len(expected) or {r["review_id"] for r in rows}!=set(expected):
            raise ValueError("Review IDs incomplete or duplicated")
        if any(r["label"] not in LABELS or not r["reviewer_evidence"].strip() for r in rows):
            raise ValueError("Incomplete human review")
        return {r["review_id"]:r["label"] for r in rows}
    a,b=load(a),load(b)
    n=len(a); x=Counter(a.values()); y=Counter(b.values())
    observed=sum(a[i]==b[i] for i in a)/n
    chance=sum(x[k]*y[k] for k in LABELS)/n**2
    return {"n":n,"agreement":observed,"cohen_kappa":(observed-chance)/(1-chance) if chance<1 else None,
            "confusion":{k:{j:sum(a[i]==k and b[i]==j for i in a) for j in LABELS} for k in LABELS},
            "provenance":"DECLARED_HUMAN_INDEPENDENT_NOT_AUTHENTICATED"}


if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(); p.add_argument("reviewer_a",type=Path); p.add_argument("reviewer_b",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    write(a.out,agreement(a.reviewer_a,a.reviewer_b,[f"DEP_{i:03}" for i in range(1,101)]))
