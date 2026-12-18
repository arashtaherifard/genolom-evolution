"""Source-unit integrity, transfer policy, and live behavior preservation."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest

from genolom_evolution.book_experiments.source_unit_shadow import (
    SourceUnitLedger,SourceUnitBookRunner,transfer_stats)
from genolom_evolution.book_experiments.reference import Reference
from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.book_experiments.runner import BookDevelopmentRunner
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.config import load_config
from genolom_evolution.dataio.generation0 import load_generation0

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from M8_step58_source_unit_shadow import compare,normalized


def child(i,op,parents,extra):
    return SimpleNamespace(individual_id=i,created_by=op,parent_ids=tuple(parents),
        content="",content_status="unrealized",realized_genome=None,extra=extra)


class LedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources=SourceInputs(ROOT/"data/m8_book_reference")
        cls.g0=load_generation0(ROOT/"data/generation_0.xlsx")
        cls.a=next(x for x in cls.g0 if cls.sources.roots[x.individual_id]["source_bucket_proposed"]=="s1_1")
        cls.b=next(x for x in cls.g0 if cls.sources.roots[x.individual_id]["source_bucket_proposed"]=="s1_2")
        cls.review=next(x for x in cls.g0 if cls.sources.roots[x.individual_id]["source_bucket_proposed"]=="ch1_review")

    def setUp(self):
        self.ledger=SourceUnitLedger(self.sources)
        self.A,self.B,self.R=(deepcopy(x) for x in (self.a,self.b,self.review))
        for x in (self.A,self.B,self.R): self.ledger.seed(x)
        self.aid,self.bid,self.rid=(x.individual_id for x in (self.A,self.B,self.R))

    def test_registry_identity_and_proposed_buckets(self):
        self.assertEqual(len(self.ledger.units),298)
        self.assertEqual(sum(u.source_resolution=="chapter_review_only" for u in self.ledger.units.values()),122)
        self.assertTrue(self.ledger.transfers[self.rid].has_chapter_review_root)
        self.assertFalse(self.ledger.transfers[self.aid].legacy_s3_flag)
        self.assertEqual(self.ledger.transfers[self.aid].source_unit_ids,("book-row:"+self.aid,))
        with self.assertRaises(TypeError):
            self.ledger.units["x"]=None

    def test_mutation_and_keyword_preserve_source(self):
        for attempt,op in enumerate(("mutation","keyword_mutation"),1):
            self.ledger.preplan(op,(self.aid,),(self.aid,),attempt)
            x=child(f"C{attempt}",op,(self.aid,),{"source_parent_id":self.aid})
            t=self.ledger.child(x,attempt)
            self.assertEqual(t.source_unit_ids,("book-row:"+self.aid,))
            self.assertTrue(t.legacy_s3_flag)
            self.assertFalse(t.realized_sections)

    def test_crossover_base_only(self):
        self.ledger.preplan("crossover",(self.aid,self.bid),(self.bid,),1)
        t=self.ledger.child(child("C","crossover",(self.aid,self.bid),
            {"source_parent_id":self.bid,"crossover":{"base_parent_id":self.bid}}),1)
        self.assertEqual(t.planned_sections,("s1_2",))
        self.assertEqual(t.selected_source_components,(self.bid,))

    def test_fusion_split_exact_component(self):
        parents=(self.aid,self.bid)
        self.ledger.preplan("fusion",parents,("union",),1)
        f=self.ledger.child(child("F","fusion",parents,{"source_parent_ids":list(parents),
                    "fusion_provenance":{"parent_ids":list(parents)}}),1)
        self.assertEqual(f.planned_sections,("s1_1","s1_2"))
        self.ledger.preplan("defusion",("F",),parents,2)
        d=self.ledger.child(child("D","defusion",("F",),{"recovered_source_parent_id":self.bid,
                    "defusion_component":{"source_parent_id":self.bid}}),2)
        self.assertEqual(d.planned_sections,("s1_2",))
        self.assertEqual(d.source_unit_ids,("book-row:"+self.bid,))

    def test_composition_split_chapter_review(self):
        parents=(self.aid,self.rid)
        self.ledger.preplan("composition",parents,("union",),1)
        c=self.ledger.child(child("C","composition",parents,
                    {"composition":{"components":[{"source_parent_id":i} for i in parents]}}),1)
        self.assertTrue(c.has_chapter_review_root)
        self.ledger.preplan("decomposition",("C",),parents,2)
        t=self.ledger.child(child("D","decomposition",("C",),{"original_source_parent_id":self.aid,
                    "original_component":{"source_parent_id":self.aid}}),2)
        self.assertFalse(t.has_chapter_review_root)
        self.assertEqual(t.planned_sections,("s1_1",))

    def test_refuse_wrong_base_hidden_source_or_realized(self):
        self.ledger.preplan("crossover",(self.aid,self.bid),(self.aid,),1)
        with self.assertRaises(ValueError):
            self.ledger.child(child("C","crossover",(self.aid,self.bid),
                              {"source_parent_id":self.bid,"crossover":{"base_parent_id":self.bid}}),1)
        x=child("C","crossover",(self.aid,self.bid),
                {"source_parent_id":self.aid,"crossover":{"base_parent_id":self.aid}})
        x.content_status="accepted"
        with self.assertRaises(ValueError): self.ledger.child(x,1)
        with self.assertRaises(ValueError): self.ledger.preplan("mutation",("fake",),("fake",),2)
        with self.assertRaises(ValueError): self.ledger.preplan("source_replacement",(self.aid,),(self.aid,),3)

    def test_refuse_split_of_wrong_type(self):
        with self.assertRaises(ValueError):
            self.ledger.preplan("defusion",(self.aid,),(self.aid,),1)

    def test_replay_compare_fails_discrete_changes(self):
        compare({"x":0.1},{"x":0.10000000000000001})
        for a,b in (({"x":True},{"x":1}),([1,2],[2,1]),({"x":0.1},{"x":0.2})):
            with self.assertRaises(ValueError): compare(a,b)


class LiveReplayTests(unittest.TestCase):
    def test_actual_cap_on_preserves_all_outputs_and_s3(self):
        base=ROOT/"data/m8_book_reference"
        src=SourceInputs(base)
        g0=load_generation0(ROOT/"data/generation_0.xlsx")
        fold=BookFold(Reference(base),0)
        cfg=load_config(ROOT/"configs/m8_step54_development.yaml")
        old=BookDevelopmentRunner(g0,src,fold,cfg,seed=42,variant="cap_on")
        new=SourceUnitBookRunner(g0,src,fold,cfg,seed=42,variant="cap_on")
        a=old.run(generations=5,per_generation=100); b=new.run(generations=5,per_generation=100)
        compare(normalized(a),normalized(b))
        for k in ("records","attempts","checkpoints"):
            compare(normalized(getattr(old,k)),normalized(getattr(new,k)))
        ledger=new.source_units
        births=[t for t in ledger.transfers.values() if t.birth_attempt]
        self.assertEqual(len(births),195)
        self.assertEqual(set(t.operator for t in births),{"mutation","crossover","fusion","defusion",
                    "composition","decomposition","keyword_mutation"})
        self.assertEqual(transfer_stats(births)["legacy_s3_count"],len(births))
        self.assertEqual(transfer_stats(births)["realized_count"],0)
        self.assertEqual(set(ledger.transfers),set(new.records))
        self.assertTrue(all(t.birth_attempt in ledger.plans_by_attempt for t in births))


if __name__=="__main__":
    unittest.main()
