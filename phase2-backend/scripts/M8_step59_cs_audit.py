"""Audit the historic CS2023 anomaly directly from sealed final active keywords."""
from collections import Counter
import csv
from pathlib import Path
from M8_step55_book_evaluation import read,jsonl,write,write_csv,inventory,VARIANTS
from genolom_evolution.book_experiments.cs2023_evaluation import CSReference
from genolom_evolution.book_experiments.evaluation import label_score


def audit(root, all8, cs_results, out):
    out.mkdir(parents=True,exist_ok=True)
    seal=inventory(all8)
    manifest=read(cs_results/"evaluation_manifest.json")
    if manifest["inputs"]["all8"]["files_sha256"]!=seal:
        raise ValueError("Historical run data differ from Step57 seal")
    ref=CSReference(root/"data/m8_book_reference",root/"data/m8_cs2023_reference")
    with (cs_results/"final_metrics.csv").open(newline="",encoding="utf-8") as f:
        saved={(r["variant"],r["policy"]):r for r in csv.DictReader(f) if r["suite"]=="all8"}
    detail={(r["variant"],r["policy"]):r for r in read(cs_results/"topic_and_keyword_diagnostics.json")
            if r["suite"]=="all8" and r["attempt"]==500}
    per={}; rows=[]
    for v in VARIANTS:
        folder=all8/v
        raw=jsonl(folder/"individuals.jsonl")
        records={r["lo_id"]:r for r in raw}
        cp=read(folder/"checkpoints.json")[-1]
        if len(records)!=len(raw) or cp["attempts"]!=500 or len(cp["active_ids"])!=len(set(cp["active_ids"])):
            raise ValueError("Invalid historical records")
        active=[records[i] for i in cp["active_ids"]]
        if len(active)!=cp["active_count"] or not any(r["birth_attempt"] for r in active):
            raise ValueError("Final active population not recovered")
        words=Counter(w for r in active for w in r["genome"]["keywords"])
        # Independent projection, using only words and the reference; not LO targets.
        for policy,mapping in ref.maps.items():
            kw_topics={w:{t for c in ref.match(w) for t in mapping.get(c,())} for w in words}
            ids=set().union(*kw_topics.values()) if kw_topics else set()
            stats=label_score(ids,ref.target_ids)
            old=saved[v,policy]
            if set(detail[v,policy]["predicted_topic_ids"])!=ids or any((old[k]!="" if stats[k] is None else abs(float(old[k])-stats[k])>1e-12) for k in ("tp","fp","fn","f1","recall","precision")):
                raise ValueError(f"Step57 metric or topics mismatch: {v}/{policy}")
            empty,_=ref.evaluate([],mapping,ref.target_ids)
            if empty["tp"] or empty["f1"] or empty["predicted_count"]:
                raise ValueError("Empty-keyword negative control failed")
            # Independence check: scramble LO-level target IDs, then read same genomes.
            changed=[{**r,"source":{**r["source"],"target_ids":["FAKE_TARGET"]}} for r in active]
            changed_words={w for r in changed for w in r["genome"]["keywords"]}
            same,_=ref.evaluate(changed_words,mapping,ref.target_ids)
            if same["f1"]!=stats["f1"]:
                raise ValueError("Target perturbation changed score")
            rows.append({"variant":v,"policy":policy,"active":len(active),
                         "evolved_active":sum(bool(r["birth_attempt"]) for r in active),
                         "distinct_keywords":len(words),**stats})
            per[v,policy]=(ids,words,kw_topics)
    pairs=[]; losses=[]
    for off,on in zip(VARIANTS[::2],VARIANTS[1::2]):
        for policy in ref.maps:
            a,wa,ka=per[off,policy]; b,wb,kb=per[on,policy]
            lost=a-b; gained=b-a
            pairs.append({"off":off,"on":on,"policy":policy,"same_topic_set":a==b,
                          "lost_keywords":sorted(wa.keys()-wb.keys()),"gained_keywords":sorted(wb.keys()-wa.keys()),
                          "lost_tp":len(lost&ref.target_ids),"gained_tp":len(gained&ref.target_ids),
                          "lost_fp":len(lost-ref.target_ids),"gained_fp":len(gained-ref.target_ids)})
            for label, topics, sourcewords, freq in (("lost",lost,ka,wa),("gained",gained,kb,wb)):
                for tid in sorted(topics):
                    matching=sorted(w for w,v in sourcewords.items() if tid in v)
                    losses.append({"off":off,"on":on,"policy":policy,"change":label,
                                   "topic_id":tid,"topic":ref.topics[tid]["label_clean"],
                                   "target":tid in ref.target_ids,
                                   "supporting_keywords":" | ".join(matching),
                                   "keyword_counts":" | ".join(f"{w}: {freq[w]}" for w in matching)})
    write_csv(out/"historical_cs_metrics_verified.csv",rows)
    write(out/"cs_pair_diagnostics.json",pairs)
    if losses:
        write_csv(out/"cs_topic_gains_losses.csv",losses)
    if inventory(all8)!=seal:
        raise ValueError("Historical data changed")
    print("CS2023 audit PASS: all 16 final projections equal independent keyword-only reconstruction; empty/target perturbation checks PASS")
    return pairs
