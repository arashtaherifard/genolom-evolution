"""Common metrics and actual frozen-output checks."""
from __future__ import annotations

import csv
from dataclasses import replace
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from genolom_evolution.book_experiments.evaluation import (
    normalized_entropy, label_score, aligned_hamming, heldout_groups,
    evaluate_record,evaluate_population,
)
from genolom_evolution.book_experiments.reference import Reference
from genolom_evolution.book_experiments.scoring import BookFold

ROOT=Path(__file__).resolve().parents[1]

def script(name):
    spec=importlib.util.spec_from_file_location(name,ROOT/"scripts"/(name+".py"))
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


class Metrics(unittest.TestCase):
    def test_entropy_examples(self):
        self.assertAlmostEqual(normalized_entropy("AAAABBCC","ABCD"),.75)
        self.assertAlmostEqual(normalized_entropy("AAAABBBB","ABCDE"),.43067655807339306)
    def test_entropy_zero_blank_and_fixed_domain(self):
        self.assertEqual(normalized_entropy(["A"],"ABCD"),0)
        self.assertIsNone(normalized_entropy([],"ABCD"))
        with self.assertRaises(ValueError):
            normalized_entropy(["Z"],"ABCD")
    def test_label_counts_and_unknown(self):
        s=label_score(["a","a","b"],["a","b","c","d"],["x","x"])
        self.assertEqual((s["tp"],s["fp"],s["fn"]),(2,1,2))
        self.assertAlmostEqual(s["f1"],4/7)
    def test_empty_predictions(self):
        s=label_score([],["a"])
        self.assertIsNone(s["precision"])
        self.assertEqual(s["f1"],0)
        with self.assertRaises(ValueError): label_score([],[])
    def test_hamming_aligned_only(self):
        h=aligned_hamming([("a",("x",)),("a",("x","y")),("b",("x",))])
        self.assertEqual(h["pairs"],3)
        self.assertAlmostEqual(h["mean_distance"],4/3)
        self.assertAlmostEqual(h["mean_normalized_distance"],2/3)
        self.assertIsNone(aligned_hamming([("a",)]))
        with self.assertRaises(ValueError): aligned_hamming([("a",),("a","b")])


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        path=Path(cls.tmp.name)
        cls.source=path/"run"
        cls.out=path/"eval"
        cls.cli=script("M8_step55_book_evaluation")
        script("M8_step54_diversity_development").run(ROOT,cls.source,
                            variants=("graph_off","map_on"),fold_number=0,seed=42)
        cls.before=cls.cli.inventory(cls.source)
        cls.result=cls.cli.run(ROOT,cls.source,cls.out)
        cls.fold=BookFold(Reference(ROOT/"data/m8_book_reference"),0)
        cls.raw=cls.cli.jsonl(cls.source/"graph_off/individuals.jsonl")
        cls.records=[evaluate_record(r,cls.fold) for r in cls.raw if not r["generation_created"]]
    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_partition_and_strata(self):
        near,far=heldout_groups(self.fold)
        self.assertTrue(near and far)
        self.assertFalse(near&far)
        self.assertEqual(near|far,self.fold.held.targets)
        for c in near:
            self.assertTrue(any((e["source"]==c and e["target"] in self.fold.fit.targets)
                           or (e["target"]==c and e["source"] in self.fold.fit.targets)
                           for e in self.fold.fit.edges))
    def test_full_g0_and_map_separate(self):
        r=self.result
        self.assertEqual(r["baseline"]["active_count"],298)
        self.assertEqual(r["variants"]["map_on"][0]["active_count"],9)
        self.assertEqual(r["variants"]["map_on"][-1]["active_count"],18)
        self.assertEqual(len(r["variants"]["graph_off"]),6)
    def test_baseline_manual_concept_and_entropy(self):
        with (self.out/"baseline_population.csv").open() as f:
            rows={r["concept_id"]:r for r in csv.DictReader(f)}
        self.assertEqual(len(rows),1238)
        row=rows["computer_science"]
        matching=[r for r in self.records if "computer_science" in r.fit|r.held]
        self.assertEqual(int(row["lo_count"]),len(matching))
        self.assertEqual(sum(r["covered"]=="True" for r in rows.values()),35)
        self.assertTrue(any(not r["resource_type_entropy"] for r in rows.values() if r["covered"]=="False"))
    def test_population_union_scores(self):
        r=self.result["baseline"]
        m=r["label_metrics"]
        self.assertEqual(m["fitness"]["tp"],len(set().union(*(x.fit for x in self.records))))
        self.assertEqual(m["heldout"]["tp"],len(set().union(*(x.held for x in self.records))))
        self.assertEqual(m["heldout"]["target_count"],419)
        self.assertEqual(m["heldout"]["tp"],m["heldout_direct_edge"]["tp"]+m["heldout_no_direct_edge"]["tp"])
        self.assertAlmostEqual(m["heldout"]["f1"],.0594059405940594)
    def test_readonly_and_refuse_overwrite(self):
        self.assertEqual(self.cli.inventory(self.source),self.before)
        with self.assertRaises(ValueError): self.cli.run(ROOT,self.source,self.out)
        with self.assertRaises(ValueError): self.cli.run(ROOT,self.source,self.source/"new")
        manifest=self.cli.read(self.out/"evaluation_manifest.json")
        self.assertEqual(manifest["run_file_sha256"],self.before)
    def test_bad_record_score_and_duplicate_id(self):
        import copy
        bad=copy.deepcopy(self.raw[0])
        bad["source"]["f1"]["tp"]+=1
        with self.assertRaises(ValueError): evaluate_record(bad,self.fold)
        with self.assertRaises(ValueError): evaluate_population([self.records[0]]*2,self.fold)
    def test_no_false_content_claim(self):
        saved=self.cli.read(self.out/"metrics.json")
        self.assertEqual(saved["CS2023"],"NOT_EVALUATED")
        self.assertEqual(saved["status"],"DEVELOPMENT_POSTHOC_ONLY")
        rows=self.result["variants"]["map_on"][-1]
        self.assertEqual(rows["s3_flagged_count"],rows["unrealized_count"])
    def test_tampered_checkpoint_refused_without_publish(self):
        p=self.source/"graph_off/checkpoints.json"
        old=p.read_bytes()
        new=Path(self.tmp.name)/"bad"
        try:
            cps=json.loads(old)
            cps[-1]["active_ids"].append(cps[-1]["active_ids"][0])
            p.write_text(json.dumps(cps))
            with self.assertRaises(ValueError): self.cli.run(ROOT,self.source,new)
            self.assertFalse(new.exists())
        finally:
            p.write_bytes(old)

if __name__=="__main__":
    unittest.main()
