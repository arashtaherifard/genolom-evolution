"""Tests for the isolated, corrected Book experiment foundation."""
from __future__ import annotations

import json
import random
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from genolom_evolution.book_experiments.reference import Reference, verified_bytes
from genolom_evolution.book_experiments.scoring import BookFold, BookGraph, Prediction, Target, f1_score
from genolom_evolution.book_experiments.provenance import SourceInputs, TraceStore
from genolom_evolution.book_experiments.mutation import propose
from genolom_evolution.dataio.generation0 import load_generation0

ROOT=Path(__file__).resolve().parents[1]
REF=ROOT/"data/m8_book_reference"


def pred(fit=(),held=(),unknown=()):
    return Prediction(frozenset(fit),frozenset(held),frozenset(unknown))


def target(ids):
    return Target(frozenset(ids),"section",("s1_1",))


class ScoreTests(unittest.TestCase):
    def test_manual_4_over_7(self):
        x=f1_score(pred(("a","b"),unknown=("x",)),target(("a","b","c","d")))
        self.assertEqual((x.tp,x.fp,x.fn),(2,1,2))
        self.assertEqual(x.raw,4/7)
        self.assertEqual(x.capped,4/7)

    def test_perfect_three(self):
        self.assertEqual(f1_score(pred("abc"),target("abc")).raw,1.)

    def test_capped_seven_of_forty(self):
        x=f1_score(pred(map(str,range(7))),target(map(str,range(40))))
        self.assertEqual(x.capped,1.)
        self.assertEqual(x.raw,14/47)

    def test_more_than_seven(self):
        x=f1_score(pred(map(str,range(12))),target(map(str,range(40))))
        self.assertEqual(x.k_eff,12)
        self.assertEqual(x.capped,1.)
        self.assertEqual(x.raw,24/52)

    def test_neutral_does_not_change_f1(self):
        a,b=[f1_score(p,target("abc")) for p in (pred("a"),pred("a","z"))]
        self.assertEqual((a.tp,a.fp,a.fn,a.raw,a.capped),(b.tp,b.fp,b.fn,b.raw,b.capped))
        self.assertEqual(b.neutral_count,1)

    def test_unknown_counts(self):
        x=f1_score(pred(unknown=("other",)),target("a"))
        self.assertEqual((x.tp,x.fp,x.fn,x.raw),(0,1,1,0.))

    def test_empty_p_and_t(self):
        self.assertIsNone(f1_score(pred(),target("a")).precision)
        self.assertEqual(f1_score(pred(held="a"),target("b")).capped,0.)
        with self.assertRaises(ValueError):
            f1_score(pred(),target(()))


class GraphTests(unittest.TestCase):
    def setUp(self):
        def edge(a,b,r,c="medium",**kw):
            return dict(source=a,target=b,relation=r,confidence=c,**kw)
        self.graph=BookGraph({a:{"prefLabel":a} for a in ("a","b","h","data","d")},
            [edge("a","h","broader"),edge("h","b","partOf"),
             edge("a","h","requires"),edge("h","b","requires"),
             edge("a","data","requires"),edge("b","d","requires","low"),
             edge("a","d","requires",generic_target=True)])

    def test_held_node_path(self):
        self.assertEqual(self.graph.distance("a","b"),2)
        self.assertEqual(self.graph.distance("a","b",True),2)
        self.assertIsNone(self.graph.distance("b","a",True))
        self.assertEqual(self.graph.score(pred(("a","b"),("h",))),(.5,.25,.375))

    def test_generic_and_low_edges_excluded(self):
        self.assertEqual(self.graph.prerequisites("a"),{"h"})
        self.assertEqual(self.graph.prerequisites("a",transitive=True),{"h","b"})
        self.assertEqual(self.graph.prerequisites("b"),set())

    def test_unknown_and_masked_endpoints(self):
        self.assertEqual(self.graph.score(pred(unknown=("x",))),(0.,0.,0.))
        self.assertEqual(self.graph.score(pred(held=("h",))),(0.,0.,0.))
        self.assertEqual(self.graph.score(pred(("a",),unknown=("x",))),(0.,0.,0.))


class KeywordTests(unittest.TestCase):
    def test_empty_pool_remove_allowed(self):
        x=propose(("a","b"),(),"source_grounded",random.Random(1))
        self.assertEqual(x.feasible,("REMOVE",))
        self.assertEqual(len(x.keywords),1)
        self.assertIsNone(x.added_origin)

    def test_empty_pool_and_singleton_fail(self):
        x=propose(("a",),(),"source_grounded",random.Random(1))
        self.assertEqual(x.failure,"no_feasible_keyword_action")
        self.assertEqual(x.keywords,("a",))

    def test_add_from_zero(self):
        x=propose((),("new",),"source_grounded",random.Random(1))
        self.assertEqual((x.feasible,x.added,x.added_origin),(("ADD",),"new","source_grounded"))

    def test_cap_and_minimum(self):
        x=propose(tuple(map(str,range(7))),("extra",),"source_grounded",random.Random(2))
        self.assertNotIn("ADD",x.feasible)
        x=propose(("a",),("b",),"source_grounded",random.Random(2))
        self.assertNotIn("REMOVE",x.feasible)

    def test_no_candidate_duplication(self):
        for seed in range(50):
            x=propose(("a","b"),("a","b","c"),"content_verified",random.Random(seed))
            self.assertEqual(len(x.keywords),len(set(x.keywords)))
            if x.added:
                self.assertEqual(x.added,"c")
                self.assertEqual(x.added_origin,"content_verified")

    def test_sorted_pool_reproducibility(self):
        a=propose(("a",),("x","y"),"source_grounded",random.Random(7))
        b=propose(("a",),("y","x","y"),"source_grounded",random.Random(7))
        self.assertEqual(a,b)


class ActualInputsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference=Reference(REF)
        cls.folds=[BookFold(cls.reference,i) for i in range(3)]
        cls.inputs=SourceInputs(REF)
        cls.g0=load_generation0(ROOT/"data/generation_0.xlsx")
        cls.inputs.verify_g0(ROOT/"data/generation_0.xlsx",cls.g0)

    def test_fold_counts_and_mask(self):
        self.assertEqual([(len(f.fit.targets),len(f.held.targets)) for f in self.folds],
                         [(819,419),(836,402),(832,406)])
        self.assertEqual([sum(len(v) for v in f.graph.requires.values()) for f in self.folds],[1482]*3)
        f=self.folds[0]
        self.assertTrue(any(e["source"] in f.fit.targets and e["target"] in f.held.targets for e in f.fit.edges))

    def test_hash_refuses_edit(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/"ref"
            shutil.copytree(REF,dest)
            with (dest/"split_folds.json").open("ab") as fp:
                fp.write(b" ")
            with self.assertRaisesRegex(ValueError,"hash mismatch"):
                Reference(dest)

    def test_target_matches_all_g0_fold_audit_rows(self):
        for row in self.inputs.rows.values():
            for i,f in enumerate(self.folds):
                t=f.target((row["source_bucket_proposed"],))
                self.assertEqual(t.ids,set(row[f"fold{i}_target_ids"].split("|")))

    def test_fusion_target_union_and_mixed(self):
        f=self.folds[0]
        a=f.target(("s1_1",))
        b=f.target(("s1_0",))
        c=f.target(("s1_1","s1_0"))
        self.assertEqual(c.ids,a.ids|b.ids)
        self.assertEqual(c.source,"mixed")

    def test_wholly_heldout_section_fallback(self):
        f=self.folds[0]
        t=f.target(("s2_1",))
        self.assertEqual(t.source,"chapter")
        self.assertEqual(t.ids,f.by_chapter["ch2"])

    def test_empty_and_unknown_sections_refused(self):
        for sections in ((),("s1_999",),("keyword_based",)):
            with self.assertRaises(ValueError):
                self.folds[0].target(sections)

    def test_held_only_and_mixed_ids(self):
        for f in self.folds:
            words={k for x in self.g0 for k in x.genome.keywords}
            mixed=next(k for k in sorted(words) if all(f._matches(k)))
            p=f.predict((mixed,))
            self.assertTrue(p.fitness and p.neutral)
            self.assertFalse(p.unmatched)
            self.assertFalse(p.fitness & p.neutral)

    def test_target_is_not_mutable_by_keywords(self):
        for f in self.folds:
            t=f.target(("s1_1",))
            f.score(("unmatched arbitrary","data"),t)
            self.assertEqual(f.target(("s1_1",)),t)
            with self.assertRaises(ValueError):
                f.score(("anything",),Target(frozenset(f.held.targets),"section",("s1_1",)))

    def test_source_pools_g0(self):
        self.assertEqual({b:len(p["keywords"]) for b,p in self.inputs.pools.items()},
                         {"s1_0":20,"s1_1":62,"s1_2":42,"s1_3":35,"ch1_review":26})

    def test_keyword_pool_independent_of_folds(self):
        s=TraceStore(self.inputs)
        x=self.g0[8]
        s.seed(x)
        pool,tag=s.pool(x)
        self.assertEqual(tag,"content_verified")
        self.assertEqual(len(pool),17)
        props=[]
        for f in self.folds:
            f.target(s.traces[x.individual_id].planned_sections)
            props.append(propose(x.genome.keywords,pool,tag,random.Random(42)))
        self.assertTrue(all(x==props[0] for x in props))

    def test_structural_provenance(self):
        s=TraceStore(self.inputs)
        a,b=self.g0[10],self.g0[69]
        ta,tb=s.seed(a),s.seed(b)
        def child(id,op,parents,**extra):
            return SimpleNamespace(individual_id=id,created_by=op,parent_ids=parents,extra=extra,
                                   content_status="unrealized",content="",realized_genome=None)
        a_id,b_id=a.individual_id,b.individual_id
        for op in ("mutation","keyword_mutation","crossover"):
            t=s.child(child(op,op,(a_id,b_id) if op=="crossover" else (a_id,),source_parent_id=a_id))
            self.assertEqual(t.planned_sections,ta.planned_sections)
            self.assertTrue(t.provenance_inherited)
        for op,recovery,key in (("fusion","defusion","recovered_source_parent_id"),
                                ("composition","decomposition","original_source_parent_id")):
            x=child(op,op,(a_id,b_id))
            t=s.child(x)
            self.assertEqual(set(t.planned_sections),set(ta.planned_sections)|set(tb.planned_sections))
            self.assertFalse(t.realized_sections)
            pool,tag=s.pool(x)
            self.assertEqual(tag,"source_grounded")
            self.assertEqual(set(pool),set(self.inputs.pools["s1_1"]["keywords"])|set(self.inputs.pools["s1_2"]["keywords"]))
            r=s.child(child(recovery,recovery,(op,),**{key:b_id}))
            self.assertEqual(r.planned_sections,tb.planned_sections)
            with self.assertRaises(ValueError):
                s.child(child("bad"+op,recovery,(op,),**{key:"mutation"}))
        with self.assertRaises(ValueError):
            s.child(child("bad","mutation",("missing",),source_parent_id="missing"))

    def test_no_content_generation(self):
        s=TraceStore(self.inputs)
        a=self.g0[0]
        t=s.seed(a)
        self.assertEqual(t.realized_sections,t.planned_sections)
        with self.assertRaises(ValueError):
            s.child(SimpleNamespace(individual_id="bad",created_by="mutation",parent_ids=(a.individual_id,),
                       extra={"source_parent_id":a.individual_id},content_status="accepted",content="invented",realized_genome=None))


if __name__=="__main__":
    unittest.main()
