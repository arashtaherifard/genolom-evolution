"""Integration invariants for the provisional Book-ontology development runner."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import unittest
from unittest.mock import patch

from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.book_experiments.reference import Reference
from genolom_evolution.book_experiments.runner import BookDevelopmentRunner, matched_schedule
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.config import load_config
from genolom_evolution.dataio.generation0 import load_generation0

ROOT=Path(__file__).resolve().parents[1]
REF=ROOT/"data/m8_book_reference"


class IntegratedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs=SourceInputs(REF)
        cls.g0=load_generation0(ROOT/"data/generation_0.xlsx")
        cls.inputs.verify_g0(ROOT/"data/generation_0.xlsx",cls.g0)
        cls.ref=Reference(REF)
        cls.fold=BookFold(cls.ref,0)
        cls.cfg=load_config(ROOT/"configs/m8_step53_development.yaml")
        cls.runs={}
        cls.summaries={}
        for variant in ("graph_off","graph_on","cap_off","cap_on"):
            r=cls.runner(variant)
            cls.summaries[variant]=r.run()
            cls.runs[variant]=r

    @classmethod
    def runner(cls,variant,fold=None):
        return BookDevelopmentRunner(cls.g0,cls.inputs,fold or cls.fold,cls.cfg,seed=42,variant=variant)

    def test_exact_budget_and_slot_sequence(self):
        slots=matched_schedule(42,500)
        self.assertEqual(len(slots),500)
        self.assertEqual(slots,matched_schedule(42,500))
        self.assertNotEqual(slots,matched_schedule(43,500))
        for r in self.runs.values():
            self.assertEqual(tuple(a["slot"] for a in r.attempts),slots)
            self.assertEqual([a["attempt"] for a in r.attempts],list(range(1,501)))
            self.assertEqual(len(r.checkpoints),6)
            self.assertEqual([a["attempts"] for a in r.checkpoints],[0,100,200,300,400,500])
            self.assertTrue(all(a["status"] for a in r.attempts))

    def test_keyword_toggle_and_no_substitution(self):
        for name,r in self.runs.items():
            kw=[a for a in r.attempts if a["slot"]=="keyword_slot"]
            self.assertTrue(kw)
            if name.endswith("_off"):
                self.assertTrue(all(a["status"]=="noop_control" and a["operator"]=="noop" and not a["children"] for a in kw))
            else:
                self.assertTrue(all(a["operator"]=="keyword_mutation" for a in kw))
                self.assertGreater(sum(len(a["children"]) for a in kw),0)
                self.assertTrue(any(a["status"]=="no_offspring" for a in kw))

    def test_actual_selection_scores_and_probabilities(self):
        for name,r in self.runs.items():
            for record in r.records.values():
                src=record["source"]
                expected=src["book_graph_fitness"] if name.startswith("graph") else src["f1"]["capped"]
                self.assertEqual(src["selection_score"],expected)
                self.assertAlmostEqual(src["book_graph_fitness"],.5*(src["cohesion"]+src["dependence"]))
            for a in r.attempts:
                sel=a["selection"]
                if sel:
                    for d in sel["draws"]:
                        self.assertEqual(d["score"],r.records[d["id"]]["source"]["selection_score"])
                        self.assertGreaterEqual(d["conditional_probability"],0)
                        self.assertLessEqual(d["conditional_probability"],1)
                    if sel["fitness_sum"]:
                        self.assertAlmostEqual(sel["draws"][0]["conditional_probability"],
                                               sel["draws"][0]["score"]/sel["fitness_sum"])
        a,b=self.runs["graph_off"],self.runs["cap_off"]
        self.assertTrue(any(a.records[i]["source"]["selection_score"]!=b.records[i]["source"]["selection_score"]
                            for i in a.checkpoints[0]["active_ids"]))

    def test_every_child_has_predeclared_target(self):
        for r in self.runs.values():
            for a in r.attempts:
                for i in a["children"]:
                    c=r.records[i]["source"]
                    self.assertTrue(any(c["source_roots"]==p["roots"] and c["target_ids"]==p["target_ids"]
                                        for p in a["plans"].values()))
                    self.assertTrue(c["target_ids"])
                    self.assertFalse(set(c["target_ids"]) & r.fold.held.targets)
                    self.assertEqual(tuple(c["planned_sections"]),r.trace.traces[i].planned_sections)

    def test_real_keyword_edits_and_origin_records(self):
        observed=set()
        for name in ("graph_on","cap_on"):
            r=self.runs[name]
            for a in r.attempts:
                if a["operator"]!="keyword_mutation" or not a["children"]:
                    continue
                self.assertEqual(len(a["children"]),1)
                i=a["children"][0]
                child=r.records[i]
                parent=r.records[a["parent_ids"][0]]
                before=set(parent["genome"]["keywords"])
                after=set(child["genome"]["keywords"])
                detail=a["operator_detail"]
                self.assertEqual(after-before,{detail["added"]} if detail["added"] else set())
                self.assertEqual(before-after,{detail["removed"]} if detail["removed"] else set())
                self.assertEqual(child["source"]["target_ids"],parent["source"]["target_ids"])
                self.assertEqual(child["source"]["source_roots"],parent["source"]["source_roots"])
                self.assertEqual(child["source"]["planned_sections"],parent["source"]["planned_sections"])
                observed.add(detail["action"])
                if detail["added"]:
                    origins=child["source"]["keyword_origins"][detail["added"]]
                    self.assertEqual(origins[0]["introduced_lo"],i)
                    self.assertEqual(origins[0]["origin"],detail["added_origin"])
                    for root in origins[0]["evidence_source_lo_ids"]:
                        self.assertIn(detail["added"],self.inputs.roots[root]["keywords"])
        self.assertTrue({"ADD","REMOVE","REPLACE"}<=observed)

    def test_failed_kw_attempt_consumes_budget(self):
        for name in ("graph_on","cap_on"):
            r=self.runs[name]
            failed=[a for a in r.attempts if a["operator"]=="keyword_mutation" and a["status"]=="no_offspring"]
            self.assertTrue(failed)
            for a in failed:
                self.assertEqual(a["reason"],"no_feasible_keyword_action")
                self.assertFalse(a["children"])
                self.assertFalse(a["operator_detail"]["feasible"])

    def test_all_keywords_have_provenance(self):
        for r in self.runs.values():
            for i,c in r.records.items():
                self.assertEqual(set(c["genome"]["keywords"]),set(c["source"]["keyword_origins"]))
                for kw,items in c["source"]["keyword_origins"].items():
                    self.assertTrue(items)
                    for e in items:
                        self.assertIn(e["origin"],("population_zero","source_grounded","content_verified"))
                        self.assertIn(e["introduced_lo"],r.records)
                        for root in e["evidence_source_lo_ids"]:
                            self.assertIn(kw,self.inputs.roots[root]["keywords"])

    def test_composition_union_and_recovery(self):
        for r in self.runs.values():
            counts=Counter(c["operator"] for c in r.records.values())
            self.assertTrue(all(counts[op]>0 for op in ("composition","decomposition","fusion","defusion")))
            for i,c in r.records.items():
                op=c["operator"]
                if op in ("composition","fusion"):
                    expected={k for p in c["parent_ids"] for k in r.records[p]["genome"]["keywords"]}
                    self.assertEqual(set(c["genome"]["keywords"]),expected)
                elif op in ("decomposition","defusion"):
                    expected=r.trace.traces[i].roots
                    possible=[r.records[p] for p in r.trace.parents[c["parent_ids"][0]]
                              if r.trace.traces[p].roots==expected]
                    self.assertTrue(any(p["genome"]["keywords"]==c["genome"]["keywords"]
                                        and p["source"]["target_ids"]==c["source"]["target_ids"] for p in possible))
            # The legacy composition component genomes remain unchanged.
            for x in r.session.population:
                if x.created_by=="composition":
                    for comp in x.extra["composition"]["components"]:
                        self.assertEqual(comp["genome"],r.records[comp["source_parent_id"]]["genome"])

    def test_children_are_unrealized_and_s3_not_hidden(self):
        for name,r in self.runs.items():
            s=self.summaries[name]
            self.assertEqual(s["children"],s["s3_flagged_children"])
            self.assertTrue(s["s3_escalation_required"])
            self.assertEqual(s["children"],sum(len(a["children"]) for a in r.attempts))
            self.assertTrue(all(not x.content and x.realized_genome is None and x.content_status=="unrealized"
                                for x in r.session.population if x.generation_created>0))
            self.assertTrue(all(not c["source"]["realized_sections"] for c in r.records.values()
                                if c["generation_created"]>0))

    def test_identical_g0_and_repeatability(self):
        a,b=self.runs["graph_off"],self.runs["cap_on"]
        for i in a.checkpoints[0]["active_ids"]:
            self.assertEqual(a.records[i]["genome"],b.records[i]["genome"])
            self.assertEqual(a.records[i]["source"]["target_ids"],b.records[i]["source"]["target_ids"])
        r1,r2=self.runner("cap_on"),self.runner("cap_on")
        self.assertEqual(r1.run(generations=2,per_generation=25),r2.run(generations=2,per_generation=25))
        self.assertEqual(r1.attempts,r2.attempts)
        self.assertEqual(r1.records,r2.records)

    def test_raw_sensitivity_and_other_folds(self):
        for f in (1,2):
            r=self.runner("raw_off",BookFold(self.ref,f))
            result=r.run(generations=1,per_generation=10)
            self.assertEqual(result["completed_attempts"],10)
            for record in r.records.values():
                src=record["source"]
                self.assertEqual(src["selection_score"],src["f1"]["raw"])
                self.assertFalse(set(src["target_ids"]) & r.fold.held.targets)

    def test_reject_invalid_protocol(self):
        cfg=load_config(ROOT/"configs/m8_step53_development.yaml")
        cfg["content"]["enabled"]=True
        with self.assertRaises(ValueError):
            BookDevelopmentRunner(self.g0,self.inputs,self.fold,cfg,seed=42,variant="cap_on")
        r=self.runner("cap_on")
        with self.assertRaises(ValueError):
            r.run(generations=6,per_generation=100)

    def test_preplan_mismatch_fails_closed(self):
        r=self.runner("cap_on")
        # A controlled explicit source-mutation attempt from a G0 row with
        # usable keywords; corrupt its predeclared plan with another section.
        p=next(x for x in r.session.population if len(x.genome.keywords)>1)
        other=next(x for x in r.session.population if r.trace.traces[x.individual_id].planned_sections
                   !=r.trace.traces[p.individual_id].planned_sections)
        badplan=r.plan((other.individual_id,))
        with self.assertRaises(RuntimeError):
            r._source_keyword_edit(p.individual_id,badplan)
        self.assertFalse(r.session.pending_offspring)

if __name__=="__main__":
    unittest.main()
