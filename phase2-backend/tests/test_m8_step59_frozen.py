import unittest
from pathlib import Path
from collections import Counter
from genolom_evolution.book_experiments.scoring import f1_score,Prediction,Target,BookFold
from genolom_evolution.book_experiments.reference import Reference
from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.book_experiments.frozen_runner import FrozenBookRunner,FrozenDiversityRunner,FrozenUniformRunner,provenance_kind
from genolom_evolution.book_experiments.frozen_evaluation import approved_record,ch1_scores,equal_size
from genolom_evolution.dataio.generation0 import load_generation0
from genolom_evolution.config import load_config

ROOT=Path(__file__).resolve().parents[1]

class TestApprovedProtocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p=ROOT/"data/m8_book_reference"
        cls.source=SourceInputs(p)
        cls.g0=load_generation0(ROOT/"data/generation_0.xlsx")
        cls.fold=BookFold(Reference(p),0)
        cls.cfg=load_config(ROOT/"configs/m8_step54_development.yaml")
        cls.runner=FrozenBookRunner(cls.g0,cls.source,cls.fold,cls.cfg,seed=42,variant="cap_on")
        cls.summary=cls.runner.run()

    def test_effective_cap_10(self):
        ids=frozenset(map(str,range(10)))
        score=f1_score(Prediction(ids,frozenset(),frozenset()),Target(ids,"section",("test",)))
        self.assertEqual((score.raw,score.capped,score.k_eff),(1,1,10))

    def test_chapter_and_mixed(self):
        self.assertEqual(provenance_kind(["ch1_review"]),"chapter")
        self.assertEqual(provenance_kind(["s1_0"]),"chapter")
        self.assertEqual(provenance_kind(["s1_1"]),"section")
        self.assertEqual(provenance_kind(["s1_1","ch1_review"]),"mixed")
        self.assertEqual(provenance_kind([]),"untraceable")
        self.assertEqual(len(self.fold.target(["ch1_review"]).ids & self.fold.held.targets),0)

    def test_g0_target_groups(self):
        c=Counter(r["source"]["target_source"] for r in self.runner.records.values() if not r["birth_attempt"])
        self.assertEqual(c,{"section":166,"chapter":132})

    def test_born_verified_no_blanket_s3(self):
        self.assertEqual(self.summary["s3_flagged_children"],0)
        self.assertEqual(self.summary["legacy_s3_children"],self.summary["children"])
        for r in self.runner.records.values():
            self.assertEqual(bool(r["source"]["legacy_s3_flag"]),bool(r["birth_attempt"]))
            self.assertEqual(r["source"]["source_unit_ids"],["book-row:"+i for i in r["source"]["source_roots"]])
            self.assertFalse(r["source"]["provenance_inherited"])
            if r["birth_attempt"]:
                self.assertEqual(r["content_status"],"unrealized")

    def test_crossover_actual_base_and_two_direct_parents(self):
        rows=[r for r in self.runner.records.values() if r["operator"]=="crossover"]
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(len(r["parent_ids"]),2)
            base,=r["source"]["selected_source_components"]
            self.assertEqual(r["genome"]["keywords"],self.runner.records[base]["genome"]["keywords"])
            self.assertEqual(r["genome"]["description"],self.runner.records[base]["genome"]["description"])
            self.assertEqual(r["source"]["source_unit_ids"],self.runner.records[base]["source"]["source_unit_ids"])

    def test_checkpoint_sizes(self):
        for c in self.runner.checkpoints:
            self.assertEqual(sum(c["source_kind_counts"].values()),c["active_count"])
            for k in ("prediction_count","keyword_count"):
                self.assertEqual(sum(c[k]["histogram"].values()),c["active_count"])
    
    def test_posthoc_chapter_heldout(self):
        rows=[approved_record(self.runner.records[i],self.fold) for i in self.runner.checkpoints[-1]["active_ids"]]
        score=ch1_scores(rows,self.fold)
        self.assertEqual(score["target_count"],14)
        self.assertLessEqual(score["tp"],14)

    def test_equal_size(self):
        active=[approved_record(self.runner.records[i],self.fold) for i in self.runner.checkpoints[-1]["active_ids"]]
        a,b=active[:15],active[:10]
        x=equal_size(a,b,self.fold,seed=42,draws=3)
        self.assertEqual(x["sample_size"],10)
        self.assertEqual(x,equal_size(a,b,self.fold,seed=42,draws=3))

    def test_map_uniform(self):
        for cls,v,cfg in ((FrozenDiversityRunner,"map_on",self.cfg),
                          (FrozenUniformRunner,"uniform_on",load_config(ROOT/"configs/m8_step56_development.yaml"))):
            r=cls(self.g0,self.source,self.fold,cfg,seed=42,variant=v)
            z=r.run(generations=1,per_generation=100)
            self.assertEqual(z["s3_flagged_children"],0)
            self.assertEqual(z["completed_attempts"],100)

if __name__=="__main__":
    unittest.main()
