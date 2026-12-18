"""Post-run only, versioned CS2023 topic projection; never a fitness input."""
from __future__ import annotations

import csv
import json
import io
from collections import defaultdict, Counter
from functools import lru_cache
from pathlib import Path

from .reference import Reference, REFERENCE_SHA, verified_bytes
from .evaluation import label_score

VERSION = "m8-cs2023-development-v1"
AREAS = ("PDC", "OS", "SF", "AL", "SDF", "SEC", "AR", "FPL")
CS_SHA = {
    "cs2023_ontology.json": "d0e6cf59a7364c618e0fb59f16299d7eff45e57296c6ad45822b333e7f9f1572",
    "topics.csv": "0fae32724afa3c4f3a4092a227557ed6f0e914bdfed9ac0eca82b3fcb50f8fa4",
    "book_concept_to_cs2023_topic.csv": "37252f51014dcb28b29affbd0f622af50987ecbb28cbbd7e58bac9abfbd715e3",
    "CROSSWALK_REPORT.md": "59f1c2241b1a629da001c4d129c3b99b31985114a01cf7c4f382989286f4c16a",
}
PROVENANCE = {"AI_ONLY", "OWNER_APPROVED", "HUMAN_EXPERT"}
RELATIONSHIPS = {"exact", "equivalent", "broader", "narrower", "ambiguous", "unassessed"}


def csv_rows(data):
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"))))


class CSReference:
    def __init__(self, book_dir, cs_dir):
        book_dir, cs_dir = Path(book_dir), Path(cs_dir)
        ref = Reference(book_dir)
        self.loader = ref.loader
        book = json.loads(verified_bytes(book_dir / "icsbook_ontology.json", REFERENCE_SHA["icsbook_ontology.json"]))
        fixes = json.loads(verified_bytes(book_dir / "icsbook_label_fixes.json", REFERENCE_SHA["icsbook_label_fixes.json"]))
        self.concepts = {c["id"]: c for c in book["concepts"]}
        merge = {k:v["into"] for k,v in fixes["merge_duplicates"].items()}
        excluded = set(fixes["exclude_from_targets"])
        self.ids = set(self.concepts) - set(merge) - excluded
        if len(self.ids) != 1238 or not set(merge.values()) <= self.ids:
            raise ValueError("Unexpected repaired Book IDs")
        # No fold is supplied: canonical, full-book matcher shared by all runs.
        labels, acronyms = self.loader._labels(self.concepts, self.ids, fixes)
        self.part = self.loader.Part(self.ids, labels, acronyms, [], self.concepts)
        data = {n:verified_bytes(cs_dir/n,h) for n,h in CS_SHA.items()}
        curriculum = json.loads(data["cs2023_ontology.json"])
        self.topics = {t["id"]:t for t in curriculum["topics"]}
        units = {u["id"]:u["ka"] for u in curriculum["knowledge_units"]}
        self.topic_area = {i:units[t["ku"]] for i,t in self.topics.items()}
        topics_csv = csv_rows(data["topics.csv"])
        if (len(self.topics),len(units),len(curriculum["knowledge_areas"]),len(curriculum["outcomes"])) != (2631,166,17,1347):
            raise ValueError("CS2023 ontology shape differs")
        if len(topics_csv)!=len(self.topics) or {r["topic_id"] for r in topics_csv}!=set(self.topics):
            raise ValueError("Topic CSV identity mismatch")
        for r in topics_csv:
            t = self.topics[r["topic_id"]]
            if (r["topic"],r["ku"],r["tier"],r["pdf_page"]) != (t["label_clean"],t["ku"],t["tier"],str(t["page"])):
                raise ValueError("Topic metadata mismatch")
        raw = csv_rows(data["book_concept_to_cs2023_topic.csv"])
        if len(raw)!=2452 or len({(r["concept_id"],r["topic_id"]) for r in raw})!=len(raw):
            raise ValueError("Crosswalk identity mismatch")
        self.raw_count = len(raw)
        self.raw_unreviewed = sum(not r["expert_valid(1/0)"].strip() for r in raw)
        self.raw_label_counts = dict(Counter(r["label_type"] for r in raw))
        self.topic_unreviewed = sum(not r["expert_valid(1/0)"].strip() for r in topics_csv)
        self.rows = []
        self.pairs = {}
        for r in raw:
            original, tid = r["concept_id"], r["topic_id"]
            c,t = self.concepts[original], self.topics[tid]
            if (r["topic"],r["ku"],r["tier"],r["ka"]) != (t["label_clean"],t["ku"],t["tier"],self.topic_area[tid]):
                raise ValueError("Crosswalk metadata mismatch")
            if r["label_type"] not in ("single-word","multi-word"):
                raise ValueError("Unknown lexical rule")
            if original in excluded:
                continue
            cid=merge.get(original,original)
            chapter=(self.concepts[cid].get("introduced") or {}).get("chapter")
            row={**r,"canonical_id":cid,"canonical_chapter":chapter or "",
                 "topic_page":t["page"],"in_evaluation_areas":r["ka"] in AREAS}
            self.rows.append(row)
            if r["ka"] not in AREAS:
                continue
            k=(cid,tid)
            pair=self.pairs.setdefault(k,{"chapter":chapter,"multiword":False,"original_ids":set(),"labels":set()})
            pair["multiword"] |= r["label_type"]=="multi-word"
            pair["original_ids"].add(original)
            pair["labels"].add(r["concept"])
        self.target_ids = frozenset(t for (c,t),r in self.pairs.items() if r["chapter"]=="ch1")
        self.multi_target_ids = frozenset(t for (c,t),r in self.pairs.items() if r["chapter"]=="ch1" and r["multiword"])
        if not self.target_ids:
            raise ValueError("Empty lexical candidate scope")
        self.maps = {}
        for name in ("all_candidates","multiword_only"):
            mapping=defaultdict(set)
            for (c,t),r in self.pairs.items():
                if name=="all_candidates" or r["multiword"]:
                    mapping[c].add(t)
            self.maps[name]=dict(mapping)
        self.raw_all_mapped={r["canonical_id"] for r in self.rows}

    @lru_cache(maxsize=16384)
    def match(self, keyword):
        return frozenset(self.loader.match(keyword,self.part))

    def scope(self):
        return {"version":VERSION,"status":"PROPOSED_LEXICAL_SCOPE_NOT_APPROVED",
                "chapter":"ch1","knowledge_areas":list(AREAS),
                "tier_policy":"all supplied tiers and topic levels",
                "target_rule":"union of candidate topic IDs from corrected concepts introduced in chapter 1",
                "target_ids":sorted(self.target_ids),"multiword_target_ids":sorted(self.multi_target_ids),
                "chapter1_candidate_pairs":sum(r["chapter"]=="ch1" for r in self.pairs.values()),
                "chapter1_mapped_concepts":len({c for (c,t),r in self.pairs.items() if r["chapter"]=="ch1"}),
                "scoped_candidate_pairs":len(self.pairs),"raw_crosswalk_rows":self.raw_count,
                "raw_unreviewed_rows":self.raw_unreviewed,"raw_label_counts":self.raw_label_counts,
                "unreviewed_topics":self.topic_unreviewed,
                "primary_status":"BLOCKED_NO_APPROVED_SCOPE_AND_CROSSWALK"}

    def template_rows(self):
        for (c,t),p in sorted(self.pairs.items()):
            yield {"concept_id":c,"concept_label":self.concepts[c]["prefLabel"],
                   "chapter":p["chapter"] or "", "topic_id":t,"topic":self.topics[t]["label_clean"],
                   "ka":self.topic_area[t],"topic_page":self.topics[t]["page"],
                   "lexical_evidence":" | ".join(sorted(p["labels"])),
                   "relationship":"unassessed","approval_status":"UNREVIEWED",
                   "reviewer":"","provenance":"","evidence":""}

    def reviewed(self, rows, scope):
        """Activate reviewed-development scoring only with explicit evidence and complete scoped review."""
        if (scope.get("version")!=VERSION or scope.get("chapter")!="ch1"
                or scope.get("knowledge_areas")!=list(AREAS)
                or scope.get("approval_status")!="APPROVED"
                or scope.get("provenance") not in PROVENANCE
                or not str(scope.get("reviewer","")).strip()
                or not str(scope.get("evidence","")).strip()):
            raise ValueError("Target scope must be explicitly approved and evidenced")
        raw=scope.get("target_ids",[])
        if not isinstance(raw,list) or not raw or len(set(raw))!=len(raw):
            raise ValueError("Need nonempty unique approved target IDs")
        targets=frozenset(raw)
        if not targets <= {t for t,a in self.topic_area.items() if a in AREAS}:
            raise ValueError("Approved target outside the fixed eight KAs")
        keys=[(r["concept_id"],r["topic_id"]) for r in rows]
        if len(keys)!=len(set(keys)) or set(keys)!=set(self.pairs):
            raise ValueError("Review must cover every frozen in-area candidate pair exactly once")
        mapping=defaultdict(set); counts=Counter(); provenance={scope["provenance"]}
        for r,k in zip(rows,keys):
            rel,status=r["relationship"],r["approval_status"]
            prov=r["provenance"]
            if (rel not in RELATIONSHIPS or rel=="unassessed" or status not in ("APPROVED","REJECTED")
                    or prov not in PROVENANCE or not r["reviewer"].strip() or not r["evidence"].strip()):
                raise ValueError("Incomplete or unattributed mapping review")
            provenance.add(prov)
            counts[status+"_"+rel]+=1
            if status=="APPROVED" and rel in ("exact","equivalent"):
                mapping[k[0]].add(k[1])
        if not mapping:
            raise ValueError("No approved exact/equivalent mapping")
        return targets,dict(mapping),dict(counts),sorted(provenance)

    def evaluate(self, keywords, mapping, targets):
        keywords=set(keywords)
        if any(not isinstance(k,str) or not k.strip() for k in keywords):
            raise ValueError("Invalid keyword string")
        p=set(); matched=set(); mapped=set(); outside=set(); unmapped=set()
        unresolved=set(); multiple=set(); mapped_concepts=set()
        for k in keywords:
            concepts=self.match(k)
            matched.update(concepts)
            destinations=set().union(*(mapping.get(c,set()) for c in concepts))
            if destinations:
                mapped.add(k); p.update(destinations)
                mapped_concepts.update(c for c in concepts if mapping.get(c))
                if len(destinations)>1:
                    multiple.add(k)
            else:
                unmapped.add(k)
            if not concepts:
                unresolved.add(k)
            elif not any(c in self.maps["all_candidates"] for c in concepts) and concepts & self.raw_all_mapped:
                outside.add(k)
        stats=label_score(p,targets)
        stats.update({"distinct_keywords":len(keywords),"mapped_keywords":len(mapped),
                      "keyword_mapping_rate":len(mapped)/len(keywords) if keywords else None,
                      "matched_book_concepts":len(matched),"mapped_book_concepts":len(mapped_concepts),
                      "concept_mapping_rate":len(mapped_concepts)/len(matched) if matched else None,
                      "unmapped_keywords":len(unmapped),"unmatched_book_keywords":len(unresolved),
                      "outside_area_only_keywords":len(outside),"multi_destination_keywords":len(multiple)})
        return stats,{"predicted_topic_ids":sorted(p),"unmapped_keywords":sorted(unmapped),
                      "unmatched_book_keywords":sorted(unresolved),"multi_destination_keywords":sorted(multiple),
                      "outside_area_only_keywords":sorted(outside)}
