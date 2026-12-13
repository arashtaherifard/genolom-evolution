#!/usr/bin/env python3
"""M7.3 Step48: source-disjoint, AI-designed *challenge* review, not ground truth.

prepare: generate blind source-keyword pairs from frozen G0 passages, held out
         from the Step47 source families. Never modifies evolutionary runs.
score:   read blind pairs; score with a pre-downloaded local MiniLM model.
analyze: use independently entered review labels; never fit a threshold here.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import platform
import re

SOURCE_SHA = "3b65bb0785d6c85023ce42501746948ff54cee317b84a583b6c2da9561d95953"
POOL_SHA = "06abf5a555e51fb56da316f2ecf457b83189f2f455b5655f33f1be3804186bbb"
MODEL_SHA = "f9283d89305d4e142fce36aa7e5eb89909568d77aee1dd2b58bdd2c0664f5127"
CHALLENGE_COUNTS = {"PARAPHRASE_POSITIVE_CANDIDATE":16, "HARD_NEGATIVE_CANDIDATE":16,
                    "AMBIGUOUS_CANDIDATE":16}
REVIEW_FIELDS = ["case_id", "source_type", "source_excerpt", "candidate_keyword",
                 "relevance_label", "confidence_1_to_3", "evidence_quote", "notes"]
COORD_FIELDS = ["case_id", "source_g0_id", "source_family_sha256", "candidate_keyword",
                "challenge_design_intent", "author_design_note", "source_type",
                "source_page", "source_excerpt_sha256", "review_content_sha256"]
LABELS = {"SUPPORTED", "UNSUPPORTED", "AMBIGUOUS", "INSUFFICIENT_SOURCE"}
SALT = "genolom-m73-step48-hard-challenge-v1"


def digest(data:bytes)->str:
    return sha256(data).hexdigest()


def csv_read(path:Path)->list[dict]:
    with path.open(encoding="utf-8-sig",newline="") as handle:
        return list(csv.DictReader(handle))


def csv_safe(v:object)->str:
    s=str(v)
    if s.lstrip().startswith(("=","+","-","@")) and not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)",s.strip()):
        return "'"+s
    return s


def csv_write(path:Path,fields:list[str],rows:list[dict])->None:
    with path.open("w",encoding="utf-8",newline="") as handle:
        w=csv.DictWriter(handle,fieldnames=fields,extrasaction="ignore")
        w.writeheader();w.writerows([{f:csv_safe(r.get(f,"")) for f in fields} for r in rows])


def load_s47(root:Path):
    filename=root/"scripts/M73_step47_validation.py"
    spec=importlib.util.spec_from_file_location("m73_step47_validation_for_step48",filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Missing Step47 source-family utility: {filename}")
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    return mod


def review_hash(kind:str,text:str,keyword:str)->str:
    return digest(json.dumps([kind,text,keyword],ensure_ascii=False,separators=(",",":")).encode())


def normalized_source_sha(path:Path)->str:
    data=path.read_bytes()
    if b"\r" in data.replace(b"\r\n",b""):
        raise ValueError("Invalid standalone CR in G0 source evidence")
    return digest(data.replace(b"\r\n",b"\n"))


def validate_inputs(root:Path):
    s47=load_s47(root)
    source_path=root/"reviews/m73_evidence/chapter1_source_evidence.csv"
    if normalized_source_sha(source_path)!=SOURCE_SHA:
        raise ValueError("Frozen G0 source evidence SHA mismatch")
    source_rows=csv_read(source_path)
    if len(source_rows)!=298 or len({r["lo_id"] for r in source_rows})!=298:
        raise ValueError("Expected 298 unique G0 source rows")
    sources={r["lo_id"]:r for r in source_rows}
    approved=json.loads((root/"reviews/m72_domain/domain_core_approved.json").read_text())
    topics=approved.get("topics",[])
    if (approved.get("topics_sha256")!=POOL_SHA or approved.get("approval_status")!="APPROVED"
        or len(topics)!=27 or len(set(topics))!=27
        or digest(("\n".join(topics)+"\n").encode())!=POOL_SHA):
        raise ValueError("M7.2 approved 27-concept pool mismatch")
    pool=set(approved["topics"])
    family=s47.source_family_ids(sources)
    step47=root/"outputs/m73_evaluation/step47_semantic_validation"
    prior_manifest=json.loads((step47/"validation_manifest.json").read_text())
    if prior_manifest.get("source_normalized_sha256")!=SOURCE_SHA or prior_manifest.get("approved_pool_sha256")!=POOL_SHA:
        raise ValueError("Step47 source/pool mismatch")
    coord_path=step47/"COORDINATOR_PRIVATE.csv"
    if digest(coord_path.read_bytes())!=prior_manifest.get("coordinator_csv_sha256"):
        raise ValueError("Step47 coordinator was modified")
    previous=csv_read(coord_path)
    if len(previous)!=120:
        raise ValueError("Step47 coordinator count changed")
    excluded={r["source_family_sha256"] for r in previous}
    intents_path=root/"reviews/m73_hard_cases/challenge_seed_intents.csv"
    intents=csv_read(intents_path)
    if len(intents)!=48 or len({r['source_g0_id'] for r in intents})!=48:
        raise ValueError("Expected 48 different original G0 sources")
    if Counter(r['challenge_design_intent'] for r in intents)!=Counter(CHALLENGE_COUNTS):
        raise ValueError("Wrong challenge category distribution")
    used=set()
    for r in intents:
        lo_id=r['source_g0_id'];keyword=r['candidate_keyword']
        if lo_id not in sources or keyword not in pool:
            raise ValueError(f"Unknown source or keyword: {lo_id} / {keyword}")
        s=sources[lo_id]
        if s['type'].casefold().startswith(('headline','heading')) or len(re.findall(r"\w+",s['raw_text']))<8:
            raise ValueError(f"Insufficient source passage for challenge case: {lo_id}")
        fam=family[digest(s['raw_text'].encode())]
        if fam in excluded or fam in used:
            raise ValueError(f"Source leakage or repeated family: {lo_id}")
        used.add(fam)
        if r['challenge_design_intent']=='PARAPHRASE_POSITIVE_CANDIDATE' and lexical_anchor(s['raw_text'],keyword):
            raise ValueError(f"Paraphrase challenge has literal phrase match: {lo_id} {keyword}")
    return sources, family, intents, intents_path, coord_path, s47


def lexical_anchor(text:str,keyword:str)->bool:
    norm=lambda s:re.sub(r"\s+"," ",re.sub(r"[-‐‑–—]"," ",s.casefold())).strip()
    return bool(re.search(r"(?<!\w)"+re.escape(norm(keyword))+r"(?!\w)",norm(text)))


def prepare(root:Path,out:Path)->dict:
    sources,family,intents,intents_path,coord_path,_=validate_inputs(root)
    if any((out/f).exists() for f in ("REVIEW_BLIND.csv","COORDINATOR_PRIVATE.csv","challenge_manifest.json")):
        raise FileExistsError(f"Step48 output already exists; refusing to overwrite annotations: {out}")
    provisional=[]
    for r in intents:
        s=sources[r['source_g0_id']]
        provisional.append({**r,"source_type":s['type'],"source_page":s['page'],
                            "source_excerpt":s['raw_text'],"source_family_sha256":family[digest(s['raw_text'].encode())]})
    provisional.sort(key=lambda r:digest((SALT+'|'+r['source_g0_id']+'|'+r['candidate_keyword']).encode()))
    blind=[];private=[]
    for index,r in enumerate(provisional,1):
        case=f"S48-{index:04d}"
        h=review_hash(r['source_type'],r['source_excerpt'],r['candidate_keyword'])
        blind.append({"case_id":case,"source_type":r['source_type'],"source_excerpt":r['source_excerpt'],
                      "candidate_keyword":r['candidate_keyword'],"relevance_label":"",
                      "confidence_1_to_3":"","evidence_quote":"","notes":""})
        private.append({"case_id":case,"source_g0_id":r['source_g0_id'],
                        "source_family_sha256":r['source_family_sha256'],"candidate_keyword":r['candidate_keyword'],
                        "challenge_design_intent":r['challenge_design_intent'],"author_design_note":r['author_design_note'],
                        "source_type":r['source_type'],"source_page":r['source_page'],
                        "source_excerpt_sha256":digest(r['source_excerpt'].encode()),"review_content_sha256":h})
    out.mkdir(parents=True,exist_ok=True)
    csv_write(out/"REVIEW_BLIND.csv",REVIEW_FIELDS,blind)
    csv_write(out/"COORDINATOR_PRIVATE.csv",COORD_FIELDS,private)
    manifest={
        "study":"M7.3_STEP48_AI_DESIGNED_HARD_CHALLENGE",
        "status":"BLINDED_UNLABELED_INDEPENDENT_SOURCE_FAMILIES_NOT_GOLD_LABELS",
        "frozen_g0_source_normalized_sha256":SOURCE_SHA,
        "approved_pool_sha256":POOL_SHA,
        "step47_coordinator_sha256":digest(coord_path.read_bytes()),
        "challenge_design_file_sha256":digest(intents_path.read_bytes()),
        "review_rows":48,"source_families":48,"source_family_overlap_with_step47":0,
        "design_intent_counts":CHALLENGE_COUNTS,
        "review_csv_sha256":digest((out/"REVIEW_BLIND.csv").read_bytes()),
        "coordinator_csv_sha256":digest((out/"COORDINATOR_PRIVATE.csv").read_bytes()),
        "caution":[
            "AI-authored challenge intents are not ground-truth semantic labels.",
            "Source-family independence does not guarantee topic independence.",
            "All cases use original G0 passages; evolved-LO content is still unverified.",
            "This is an external challenge evaluation set; never tune a threshold here.",
            "No mutation, scheduler, micro-fitness, prior run or frozen input changed.",
        ],
    }
    (out/"challenge_manifest.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print("STEP 48 HARD CHALLENGE PREPARATION: PASS")
    print("48 blinded cases / 48 source families, none shared with Step47")
    print("No relevance labels or threshold generated; no evolution behavior changed")
    print("Output:",out)
    return manifest


def loaded_review(out:Path):
    manifest=json.loads((out/"challenge_manifest.json").read_text())
    if manifest.get('status')!='BLINDED_UNLABELED_INDEPENDENT_SOURCE_FAMILIES_NOT_GOLD_LABELS':
        raise ValueError("Unexpected challenge manifest")
    private_path=out/"COORDINATOR_PRIVATE.csv"
    if digest(private_path.read_bytes())!=manifest['coordinator_csv_sha256']:
        raise ValueError("Private coordinator was modified")
    private=csv_read(private_path);review=csv_read(out/"REVIEW_BLIND.csv")
    if len(private)!=48 or len(review)!=48 or len({r['case_id'] for r in private})!=48 or len({r['case_id'] for r in review})!=48:
        raise ValueError("Case count or unique ID mismatch")
    by_id={r['case_id']:r for r in private}
    if set(by_id)!={r['case_id'] for r in review}:
        raise ValueError("Reviewer cases mismatch")
    for r in review:
        if review_hash(r['source_type'],r['source_excerpt'],r['candidate_keyword'])!=by_id[r['case_id']]['review_content_sha256']:
            raise ValueError(f"Source or keyword modified: {r['case_id']}")
    return manifest,private,review


def run_score(root:Path,out:Path,model_path:Path,device:str):
    validate_inputs(root)
    manifest,private,review=loaded_review(out)
    score_path=out/"MODEL_SCORES_PRIVATE.csv"
    if score_path.exists():
        raise FileExistsError("Scores already exist; refuse to overwrite")
    import importlib.util
    script=root/"scripts/M73_step45_embedding_shadow.py"
    spec=importlib.util.spec_from_file_location("m73_step45_fingerprint",script)
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    from genolom_evolution.evolution.semantic_similarity_shadow import score_keyword
    actual_model_sha=mod.fingerprint_model(model_path)
    if actual_model_sha!=MODEL_SHA:
        raise ValueError("Model contents don't match frozen Step45 benchmark fingerprint")
    from sentence_transformers import SentenceTransformer
    import sentence_transformers
    model=SentenceTransformer(str(model_path),device=device,trust_remote_code=False,local_files_only=True)
    model.eval()
    def embed(texts):
        return model.encode(texts,batch_size=16,show_progress_bar=False,
                            convert_to_numpy=True,normalize_embeddings=True).tolist()
    out_rows=[]
    for r in review:
        obs=score_keyword(keyword=r['candidate_keyword'],evidence_text=r['source_excerpt'],
                          source_type=r['source_type'],model_id=actual_model_sha,embed=embed)
        out_rows.append({"case_id":r['case_id'],
                         "cosine_max":f"{obs.cosine_max_chunk:.6f}" if obs.cosine_max_chunk is not None else "",
                         "n_chunks":obs.n_chunks,"source_quality":obs.source_quality,
                         "lexical_anchor":int(lexical_anchor(r['source_excerpt'],r['candidate_keyword'])),
                         "semantic_verdict":"INSUFFICIENT_EVIDENCE",
                         "mutation_decision":"UNCHANGED_SHADOW_ONLY"})
    fields=list(out_rows[0]);csv_write(score_path,fields,out_rows)
    result={"status":"UNVALIDATED_SHADOW_SCORES_ONLY","model_content_sha256":actual_model_sha,
            "sentence_transformers_version":sentence_transformers.__version__,
            "python":platform.python_version(),"device":device,"cases":48,
            "score_rows":sum(bool(r['cosine_max']) for r in out_rows),
            "score_csv_sha256":digest(score_path.read_bytes()),
            "challenge_manifest_sha256":digest((out/"challenge_manifest.json").read_bytes()),
            "limitations":"Scores are not labels. No threshold fit; no evolution modified."}
    (out/"score_manifest.json").write_text(json.dumps(result,indent=2)+"\n")
    print("STEP 48 SHADOW EMBEDDING SCORING: PASS")
    print(f"Scored {result['score_rows']}/48 challenge pairs; no mutation decisions changed")
    return result


def analyze(out:Path,label_provenance:str):
    manifest,private,review=loaded_review(out)
    by_id={r['case_id']:r for r in private}
    classes=Counter()
    for r in review:
        lab=r['relevance_label'].strip().upper()
        if lab and lab not in LABELS:
            raise ValueError(f"Invalid label: {r['case_id']}: {lab}")
        if r['confidence_1_to_3'].strip() and r['confidence_1_to_3'].strip() not in ('1','2','3'):
            raise ValueError("Confidence must be 1–3")
        classes[lab]+=1
    result={"status":"LABELS_INCOMPLETE_NO_METRICS","label_provenance":label_provenance,
            "reviewed":48-classes[''],"total":48,"label_counts":dict(classes),
            "caution":"Author challenge intents are not ground truth. AI_ONLY labels are not independent validation."}
    if classes['']:
        pass
    elif label_provenance=='UNSPECIFIED':
        result['status']='LABEL_PROVENANCE_UNSPECIFIED_NO_METRICS'
    else:
        result['status']='LABELED_EXPLORATORY_CHALLENGE'
        by_group=Counter((by_id[r['case_id']]['challenge_design_intent'],r['relevance_label'].strip().upper()) for r in review)
        result['labels_by_author_intent']={str(k):v for k,v in sorted(by_group.items())}
        p=out/"MODEL_SCORES_PRIVATE.csv"
        if p.exists():
            score_manifest=json.loads((out/"score_manifest.json").read_text())
            if digest(p.read_bytes())!=score_manifest['score_csv_sha256']:
                raise ValueError("Model scores changed after scoring")
            scores={r['case_id']:r for r in csv_read(p)}
            if len(scores)!=48 or set(scores)!={r['case_id'] for r in review}:
                raise ValueError("Scored case IDs mismatch")
            pairs=[]
            for r in review:
                lab=r['relevance_label'].strip().upper()
                if lab in ('SUPPORTED','UNSUPPORTED') and scores[r['case_id']]['cosine_max']:
                    pairs.append((int(lab=='SUPPORTED'),float(scores[r['case_id']]['cosine_max']),int(scores[r['case_id']]['lexical_anchor'])))
            result['scoreable_binary_cases']=len(pairs)
            if pairs and len({p[0] for p in pairs})==2:
                s47spec=importlib.util.spec_from_file_location('m73_step47_evaluate',__import__('pathlib').Path(__file__).parent/'M73_step47_validation.py')
                s47=importlib.util.module_from_spec(s47spec);s47spec.loader.exec_module(s47)
                truth=[p[0] for p in pairs];cos=[p[1] for p in pairs];lex=[p[2] for p in pairs]
                result['embedding_auc']=s47.auc(truth,cos)
                result['lexical_auc']=s47.auc(truth,lex)
                result['lexical_balanced_accuracy']=s47.balanced_accuracy(truth,lex)
            result['note']='No Step48 threshold is estimated; any external Step47 threshold must be separately recorded as AI-only exploratory.'
    (out/'challenge_analysis.json').write_text(json.dumps(result,indent=2)+'\n')
    print(f"STEP 48 ANALYZE: {result['status']} ({result['reviewed']}/48 labels); provenance={label_provenance}")
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-root',type=Path,default=Path.cwd())
    p.add_argument('--output',type=Path,default=None)
    modes=p.add_mutually_exclusive_group()
    modes.add_argument('--score',action='store_true')
    modes.add_argument('--analyze',action='store_true')
    p.add_argument('--model-path',type=Path)
    p.add_argument('--device',default='cpu')
    p.add_argument('--label-provenance',choices=['UNSPECIFIED','AI_ONLY','HUMAN_SINGLE','HUMAN_ADJUDICATED'],default='UNSPECIFIED')
    a=p.parse_args(argv);root=a.project_root.resolve()
    out=(a.output or root/'outputs/m73_evaluation/step48_hard_challenge').resolve()
    if a.score:
        if not a.model_path or not a.model_path.is_dir():
            p.error('--score requires existing local --model-path')
        run_score(root,out,a.model_path.resolve(),a.device)
    elif a.analyze:
        analyze(out,a.label_provenance)
    else:
        prepare(root,out)


if __name__=='__main__':
    main()
