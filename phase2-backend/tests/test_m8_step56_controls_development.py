"""Uniform controls, fixed-budget sensitivity and matched output tests."""
from __future__ import annotations

import csv
import importlib.util
import random
from pathlib import Path
import tempfile
import unittest

from genolom_evolution.book_experiments.control_runner import (
    UniformControlRunner,uniform_parent_draw,CONTROL_VARIANTS,
)
from genolom_evolution.book_experiments.provenance import SourceInputs
from genolom_evolution.book_experiments.reference import Reference
from genolom_evolution.book_experiments.scoring import BookFold
from genolom_evolution.config import load_config
from genolom_evolution.dataio.generation0 import load_generation0

ROOT=Path(__file__).resolve().parents[1]

def cli():
    p=ROOT/"scripts/M8_step56_controls_development.py"
    spec=importlib.util.spec_from_file_location("m8_step56_cli",p)
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

class SamplingTests(unittest.TestCase):
    def test_order_independent_and_distinct(self):
        a=uniform_parent_draw(["C","A","B"],3,random.Random(2))
        b=uniform_parent_draw(["B","C","A"],3,random.Random(2))
        self.assertEqual(a,b); self.assertEqual(set(a),{"A","B","C"})
    def test_empty_duplicate_or_excess(self):
        for ids,n in (([],1),(["a","a"],1),(["a"],2),(["a"],0)):
            with self.assertRaises(ValueError):
                uniform_parent_draw(ids,n,random.Random(1))
    def test_approx_uniform_draw_frequency(self):
        rng=random.Random(42); counts={i:0 for i in "ABCD"}
        for _ in range(4000):
            counts[uniform_parent_draw(counts,1,rng)[0]]+=1
        self.assertTrue(all(900<c<1100 for c in counts.values()))


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.output=Path(cls.tmp.name)/"control"
        cls.cli=cli()
        cls.summaries,cls.final,cls.contrasts=cls.cli.run(ROOT,cls.output)
        cls.by={x["variant"]:x for x in cls.summaries}
        cls.final_by={x["variant"]:x for x in cls.final}
    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_matched_schedule_and_budget(self):
        self.assertEqual(set(self.by),set(CONTROL_VARIANTS))
        rows=[self.cli.jsonl(self.output/v/"attempts.jsonl") for v in CONTROL_VARIANTS]
        slots=[tuple(a["slot"] for a in r) for r in rows]
        self.assertTrue(all(len(x)==500 and x==slots[0] for x in slots))
        self.assertEqual(self.by["uniform_on"]["keyword_attempts"],19)
        self.assertEqual(self.by["uniform_off"]["keyword_attempts"],0)
    def test_uniform_weights_actual_all_draws(self):
        for v in ("uniform_off","uniform_on"):
            rows=self.cli.jsonl(self.output/v/"attempts.jsonl")
            for r in rows:
                s=r["selection"]
                if not s:
                    continue
                self.assertEqual(s["basis"],"uniform_eligible_sorted_ids")
                for j,d in enumerate(s["draws"]):
                    self.assertEqual(d["score"],1.0)
                    self.assertEqual(d["conditional_probability"],1/(s["eligible_count"]-j))
            records=self.cli.jsonl(self.output/v/"individuals.jsonl")
            self.assertTrue(all(r["source"]["selection_score"]==1 for r in records))
            self.assertTrue(any(r["source"]["f1"]["capped"]==0 for r in records))
    def test_score_perturbation_does_not_change_draw(self):
        ref=ROOT/"data/m8_book_reference"
        r=UniformControlRunner(load_generation0(ROOT/"data/generation_0.xlsx"),SourceInputs(ref),
             BookFold(Reference(ref),0),load_config(ROOT/"configs/m8_step56_development.yaml"),seed=42,variant="uniform_off")
        r.session.evolution_rng.seed(88); a=r._select("mutation")
        for j,x in enumerate(r.session.active_population):
            x.micro_fitness=(j%100)/100
        r.session.evolution_rng.seed(88); b=r._select("mutation")
        self.assertEqual(a,b)
    def test_birth_admission_and_real_longevity(self):
        for v in ("uniform_off","uniform_on"):
            records=self.cli.jsonl(self.output/v/"individuals.jsonl")
            cps=self.cli.read(self.output/v/"checkpoints.json")
            for cp in cps:
                born={r["lo_id"] for r in records if r["generation_created"]==cp["generation"]}
                self.assertTrue(born<=set(cp["active_ids"]))
            self.assertLess(cps[-1]["active_count"],len(records))
            self.assertTrue(all(r["content_status"]=="unrealized" and r["source"]["provenance_inherited"]
                                for r in records if r["generation_created"]))
    def test_raw_only_changes_score_and_matched_g0(self):
        raw=self.cli.jsonl(self.output/"raw_off/individuals.jsonl")
        cap=self.cli.jsonl(self.output/"cap_off/individuals.jsonl")
        a=[r for r in raw if not r["generation_created"]]
        b=[r for r in cap if not r["generation_created"]]
        self.assertEqual(len(a),298)
        for x,y in zip(a,b):
            self.assertEqual(x["genome"],y["genome"])
            self.assertEqual(x["source"]["target_ids"],y["source"]["target_ids"])
            self.assertEqual(x["source"]["f1"],y["source"]["f1"])
        self.assertTrue(all(r["source"]["selection_score"]==r["source"]["f1"]["raw"] for r in raw))
        self.assertTrue(all(r["source"]["selection_score"]==r["source"]["f1"]["capped"] for r in cap))
        self.assertEqual(self.by["raw_off"]["keyword_attempts"],0)
    def test_actual_dev_results(self):
        self.assertEqual([self.by[v]["children"] for v in CONTROL_VARIANTS],[173,195,172,165,174])
        self.assertEqual(self.by["uniform_on"]["keyword_children"],10)
        self.assertEqual(self.final_by["uniform_on"]["covered_concepts"],25)
        self.assertAlmostEqual(self.final_by["raw_off"]["mean_raw_f1"],.20410329367060995)
    def test_seal_sha_and_no_overwrite(self):
        m=self.cli.read(self.output/"manifest.json")
        self.assertEqual(m["status"],"DEVELOPMENT_ONLY")
        self.assertFalse(m["step54_reproduced"])
        for k,h in m["sealed_before_heldout_sha256"].items():
            self.assertEqual(self.cli.sha(self.output/k),h)
        with self.assertRaises(FileExistsError): self.cli.run(ROOT,self.output)
    def test_group_table_and_contrasts(self):
        with (self.output/"section_and_target_source_metrics.csv").open() as f:
            rows=list(csv.DictReader(f))
        relevant=[r for r in rows if r["variant"]=="raw_off" and r["attempt"]=="0" and r["group_type"]=="target_source"]
        self.assertEqual(sum(int(r["g0_count"]) for r in relevant),298)
        self.assertEqual(len(self.contrasts),4)
        one=next(c for c in self.contrasts if c["variant_a"]=="uniform_on")
        self.assertEqual(one["covered_concepts_delta"],3)
        self.assertTrue(all(s["s3_escalation_required"] for s in self.summaries))
    def test_mismatch_refused(self):
        bad=Path(self.tmp.name)/"bad_ref"; bad.mkdir()
        (bad/"manifest.json").write_text('{"status":"UNAPPROVED"}')
        out=Path(self.tmp.name)/"refused"
        with self.assertRaises(ValueError): self.cli.run(ROOT,out,reference_run=bad)
        self.assertFalse(out.exists())

if __name__=="__main__":
    unittest.main()
