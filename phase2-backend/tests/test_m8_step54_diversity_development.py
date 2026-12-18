"""Unit and actual-snapshot integration tests for Step54."""
from __future__ import annotations

from collections import Counter
import csv
from dataclasses import replace
from pathlib import Path
import random
import tempfile
import unittest

from genolom_evolution.book_experiments.diversity import (
    MapArchive, SharingCandidate, cell_key, eligible_cells, sharing_weights,
)
from genolom_evolution.book_experiments.diversity_runner import DiversityDevelopmentRunner
from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.book_experiments.reference import Reference
from genolom_evolution.book_experiments.runner import matched_schedule
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.config import load_config
from genolom_evolution.dataio.generation0 import load_generation0
from genolom_evolution.validation.genome_validator import validate_genome

ROOT=Path(__file__).resolve().parents[1]
REF=ROOT/"data/m8_book_reference"


class SharingTests(unittest.TestCase):
    def test_equal_f1_crowding_penalty(self):
        counts,w=sharing_weights([SharingCandidate("A",("s1_1",),"Figure",.6),
                                  SharingCandidate("B",("s1_1",),"Figure",.6),
                                  SharingCandidate("C",("s1_2",),"Figure",.6)])
        self.assertEqual(counts[("s1_1","Figure")],2)
        self.assertEqual(w["A"].adjusted,.3)
        self.assertEqual(w["C"].adjusted,.6)

    def test_multi_target_mean_group_size(self):
        counts,w=sharing_weights([SharingCandidate("A",("s1_1","s1_2","s1_2"),"Figure",.6),
                                  SharingCandidate("B",("s1_1",),"Figure",.6),
                                  SharingCandidate("C",("s1_1",),"Figure",.6)])
        self.assertEqual(w["A"].sizes,(3,1))
        self.assertEqual(w["A"].mean_size,2)
        self.assertEqual(w["A"].adjusted,.3)
        self.assertEqual(counts[("s1_2","Figure")],1)

    def test_different_resource_types_separate(self):
        _,w=sharing_weights([SharingCandidate("A",("s1_1",),"Figure",.6),
                             SharingCandidate("B",("s1_1",),"Slide",.6)])
        self.assertEqual(w["A"].adjusted,.6)
        self.assertEqual(w["B"].adjusted,.6)

    def test_invalid_and_empty_snapshot(self):
        self.assertEqual(sharing_weights([]),({},{}))
        for bad in (SharingCandidate("A",(),"Figure",.5),
                    SharingCandidate("A",("s1_1",),"invalid",.5),
                    SharingCandidate("A",("s1_1",),"Figure",float("nan"))):
            with self.assertRaises(ValueError):
                sharing_weights([bad])
        x=SharingCandidate("A",("s1_1",),"Figure",.5)
        with self.assertRaises(ValueError):
            sharing_weights([x,x])


class ArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g=load_generation0(ROOT/"data/generation_0.xlsx")[0].genome

    def offer(self,a,id,cap,raw=None,g=None,attempt=1):
        return a.offer(lo_id=id,genome=g or self.g,capped_f1=cap,raw_f1=cap if raw is None else raw,
                       attempt=attempt,generation=1,parents=())

    def test_abbb_and_independent_cell(self):
        a=MapArchive()
        for i,cap,raw,expected in (("A",.6,.4,"A"),("B",.8,.5,"B"),
                                   ("C",.7,.6,"B"),("D",.8,.7,"B")):
            event=self.offer(a,i,cap,raw)
            self.assertEqual(event["incumbent_after"],expected)
        other=replace(self.g,learningResourceType="Slide" if self.g.learningResourceType!="Slide" else "Figure")
        self.offer(a,"E",.2,g=other)
        self.assertEqual(len(a.cells),2)
        self.assertEqual(a.cells[cell_key(self.g)].lo_id,"B")
        self.assertEqual([x["outcome"] for x in a.history],["fill","replace","lower_keep","tie_keep","fill"])

    def test_fixed_eligible_cells_all_validator_possible(self):
        self.assertEqual(len(eligible_cells()),100)
        mapping={"Very Low":"Expositive","Low":"Mixed","Medium":"Active","High":"Active","Very High":"Active"}
        for r,l in eligible_cells():
            g=replace(self.g,learningResourceType=r,interactivityLevel=l,interactivityType=mapping[l])
            self.assertFalse(validate_genome(g))
            self.assertEqual(cell_key(g),(r,l))

    def test_invalid_archive_candidates(self):
        a=MapArchive()
        for g in (replace(self.g,learningResourceType=""),replace(self.g,interactivityLevel=""),
                  replace(self.g,learningResourceType="Unknown")):
            with self.assertRaises(ValueError):
                self.offer(a,"bad",.5,g=g)
        with self.assertRaises(ValueError):
            self.offer(a,"bad",1.01)
        with self.assertRaises(ValueError):
            self.offer(a,"bad",.3,.4)
        self.offer(a,"A",.5)
        with self.assertRaises(ValueError):
            self.offer(a,"A",.7)

    def test_uniform_eligible_cell_sampling_and_distinct_parents(self):
        a=MapArchive()
        for i,r in enumerate(("Slide","Figure","Graph")):
            self.offer(a,str(i),.1+i*.3,g=replace(self.g,learningResourceType=r))
        rng=random.Random(42)
        counts=Counter(a.sample(("0","1","2"),1,rng)[0] for _ in range(3000))
        self.assertTrue(all(850<n<1150 for n in counts.values()))
        self.assertEqual(set(a.sample(("0","2"),2,random.Random(42))),{"0","2"})
        with self.assertRaises(ValueError):
            a.sample(("0",),2,rng)
        self.assertEqual(a.sample(("1",),1,rng),("1",))


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs=SourceInputs(REF)
        cls.g0=load_generation0(ROOT/"data/generation_0.xlsx")
        cls.inputs.verify_g0(ROOT/"data/generation_0.xlsx",cls.g0)
        cls.reference=Reference(REF)
        cls.fold=BookFold(cls.reference,0)
        cls.cfg=load_config(ROOT/"configs/m8_step54_development.yaml")
        cls.runs={}
        cls.summaries={}
        for name in ("sharing_off","sharing_on","map_off","map_on"):
            r=DiversityDevelopmentRunner(cls.g0,cls.inputs,cls.fold,cls.cfg,seed=42,variant=name)
            cls.summaries[name]=r.run()
            cls.runs[name]=r

    def test_matched_schedule_and_budget(self):
        expected=matched_schedule(42,500)
        for name,r in self.runs.items():
            summary=self.summaries[name]
            self.assertEqual(summary["completed_attempts"],500)
            self.assertEqual(tuple(a["slot"] for a in r.attempts),expected)
            self.assertEqual([c["attempts"] for c in r.checkpoints],[0,100,200,300,400,500])
            self.assertEqual(summary["g0_count"],298)
            self.assertEqual(summary["children"],sum(len(a["children"]) for a in r.attempts))
            self.assertEqual(summary["children"],summary["s3_flagged_children"])
            self.assertTrue(summary["s3_escalation_required"])

    def test_sharing_frozen_actual_weights(self):
        for name in ("sharing_off","sharing_on"):
            r=self.runs[name]
            self.assertEqual(len(r.sharing_snapshots),5)
            changed=False
            for snapshot in r.sharing_snapshots:
                gen=snapshot["generation"]
                self.assertEqual(set(snapshot["weights"]),set(r.checkpoints[gen-1]["active_ids"]))
                # Independently re-count from the same immutable snapshot IDs.
                counts=Counter((s,r.records[i]["genome"]["learningResourceType"])
                               for i in snapshot["active_ids"]
                               for s in r.records[i]["source"]["planned_sections"])
                self.assertEqual(counts,{(g["section"],g["resource_type"]):g["size"] for g in snapshot["groups"]})
                for a in r.attempts:
                    if a["generation"]!=gen or not a["selection"]:
                        continue
                    self.assertEqual(a["selection"]["basis"],"generation_snapshot_f1_cap_divided_by_mean_group_size")
                    for d in a["selection"]["draws"]:
                        w=snapshot["weights"][d["id"]]
                        self.assertEqual(d["score"],w["quality"]/w["mean_size"])
                        self.assertEqual(d["score"],w["adjusted"])
                        changed|=d["score"]<w["quality"]
            self.assertTrue(changed)

    def test_map_archive_history_and_parent_sampling(self):
        for name in ("map_off","map_on"):
            r=self.runs[name]
            history=r.archive.history
            self.assertEqual(len(history),len(r.records))
            self.assertEqual(len([v for v in history if v["attempt"]==0]),298)
            self.assertEqual(r.g0_checkpoint["active_count"],298)
            # Replay history in exact offer order before each selected operation.
            current={}
            def apply(event):
                cell=event["cell"]
                before=current.get(cell)
                self.assertEqual(event["incumbent_before"],None if before is None else before["lo_id"])
                if event["accepted"]:
                    if before is not None:
                        self.assertGreater(event["capped_f1"],before["capped_f1"])
                    current[cell]=event
                else:
                    self.assertIsNotNone(before)
                    self.assertLessEqual(event["capped_f1"],before["capped_f1"])
                self.assertEqual(event["incumbent_after"],current[cell]["lo_id"])
            for h in history:
                if h["attempt"]==0:
                    apply(h)
            for a in r.attempts:
                self.assertEqual(a["archive_occupied_before"],len(current))
                if a["selection"]:
                    self.assertEqual(a["selection"]["basis"],"uniform_eligible_occupied_cells")
                    n=a["selection"]["eligible_count"]
                    self.assertEqual(a["selection"]["fitness_sum"],n)
                    for j,d in enumerate(a["selection"]["draws"]):
                        self.assertEqual(current[d["cell"]]["lo_id"],d["id"])
                        self.assertEqual(d["conditional_probability"],1/(n-j))
                for event in a["archive_decisions"]:
                    apply(event)
                self.assertEqual(a["archive_occupied_after"],len(current))
            self.assertEqual({e.lo_id for e in r.archive.incumbents()},
                             {v["lo_id"] for v in current.values()})
            self.assertEqual({e.lo_id for e in r.archive.incumbents()},set(r.checkpoints[-1]["active_ids"]))
            occupied=[c["occupied_cells"] for c in r.archive_checkpoints]
            self.assertEqual(occupied,sorted(occupied))

    def test_map_candidate_and_elite_counts_distinguished(self):
        for name in ("map_off","map_on"):
            r=self.runs[name]; summary=self.summaries[name]
            self.assertEqual(summary["archive_accepted_children"]+summary["archive_rejected_children"],summary["children"])
            self.assertGreater(summary["archive_accepted_children"],0)
            self.assertGreater(summary["archive_rejected_children"],0)
            self.assertEqual(summary["archive_final"]["eligible_cells"],100)
            self.assertEqual(summary["archive_final"]["occupied_cells"],summary["final_checkpoint"]["active_count"])
            self.assertTrue(all(not x.content and x.realized_genome is None for x in r.session.population if x.generation_created>0))

    def test_keyword_toggle_and_no_target_changes(self):
        for name,r in self.runs.items():
            rows=[a for a in r.attempts if a["slot"]=="keyword_slot"]
            if name.endswith("_off"):
                self.assertTrue(all(a["status"]=="noop_control" and not a["children"] for a in rows))
            else:
                self.assertGreater(sum(len(a["children"]) for a in rows),0)
                for a in rows:
                    for i in a["children"]:
                        child=r.records[i]; parent=r.records[a["parent_ids"][0]]
                        self.assertEqual(child["source"]["target_ids"],parent["source"]["target_ids"])
                        self.assertEqual(child["source"]["source_roots"],parent["source"]["source_roots"])
                        self.assertEqual(set(child["genome"]["keywords"]),set(child["source"]["keyword_origins"]))

    def test_repeat_and_other_fold(self):
        fold=BookFold(self.reference,1)
        kwargs=dict(seed=101,variant="map_on")
        a=DiversityDevelopmentRunner(self.g0,self.inputs,fold,self.cfg,**kwargs)
        b=DiversityDevelopmentRunner(self.g0,self.inputs,fold,self.cfg,**kwargs)
        self.assertEqual(a.run(generations=2,per_generation=25),b.run(generations=2,per_generation=25))
        self.assertEqual(a.attempts,b.attempts)
        self.assertEqual(a.archive.history,b.archive.history)
        for c in a.records.values():
            self.assertFalse(set(c["source"]["target_ids"])&fold.held.targets)


if __name__=="__main__":
    unittest.main()
