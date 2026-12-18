from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest

from genolom_evolution.book_experiments.cs2023_evaluation import CSReference, AREAS, VERSION

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import M8_step57_cs2023_evaluation as cli


class ReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref=CSReference(ROOT/"data/m8_book_reference",ROOT/"data/m8_cs2023_reference")

    def test_reference_counts_and_scope(self):
        ref=self.ref
        scope=ref.scope()
        self.assertEqual(len(ref.ids),1238)
        self.assertEqual(len(ref.topics),2631)
        self.assertEqual(scope["raw_crosswalk_rows"],2452)
        self.assertEqual(scope["raw_unreviewed_rows"],2452)
        self.assertEqual(scope["unreviewed_topics"],2631)
        self.assertEqual(scope["raw_label_counts"],{"single-word":1902,"multi-word":550})
        self.assertEqual(len(scope["target_ids"]),105)
        self.assertEqual(len(scope["multiword_target_ids"]),11)
        self.assertEqual(scope["chapter1_candidate_pairs"],114)
        self.assertEqual(scope["chapter1_mapped_concepts"],8)
        self.assertEqual(scope["scoped_candidate_pairs"],1372)
        self.assertEqual(scope["primary_status"],"BLOCKED_NO_APPROVED_SCOPE_AND_CROSSWALK")

    def test_scope_and_mapping_invariant(self):
        self.assertTrue(self.ref.multi_target_ids<=self.ref.target_ids)
        for t in self.ref.target_ids:
            self.assertIn(self.ref.topic_area[t],AREAS)
        for c,topics in self.ref.maps["multiword_only"].items():
            self.assertTrue(topics<=self.ref.maps["all_candidates"][c])
        for c,t in self.ref.pairs:
            self.assertIn(c,self.ref.ids)
            self.assertIn(self.ref.topic_area[t],AREAS)

    def test_fold_independent_and_acronym(self):
        self.assertEqual(self.ref.match("algorithm"),self.ref.match("algorithms"))
        self.assertTrue(self.ref.match("algorithm"))
        self.assertNotEqual(self.ref.match("REST"),self.ref.match("rest"))

    def test_topic_metrics_and_unique_mapping(self):
        a,b,c=sorted(self.ref.target_ids)[:3]
        cid=next(iter(self.ref.match("algorithm")))
        s,d=self.ref.evaluate(["algorithm","algorithm","algorithms","zxq-not-a-real-concept"],
                              {cid:{a,b}},{a,c})
        self.assertEqual(s["tp"],1)
        self.assertEqual(s["fp"],1)
        self.assertEqual(s["fn"],1)
        self.assertEqual(s["f1"],.5)
        self.assertEqual(s["mapped_keywords"],2)
        self.assertEqual(s["distinct_keywords"],3)
        self.assertEqual(s["multi_destination_keywords"],2)
        self.assertEqual(s["unmapped_keywords"],1)
        self.assertEqual(d["predicted_topic_ids"],[a,b])

    def test_empty_predictions_not_inflated(self):
        s,_=self.ref.evaluate(["zxq-not-a-real-concept"],{},self.ref.target_ids)
        self.assertIsNone(s["precision"])
        self.assertEqual(s["recall"],0)
        self.assertEqual(s["f1"],0)
        with self.assertRaises(ValueError):
            self.ref.evaluate([],{},set())

    def test_review_requires_explicit_scope_and_all_pairs(self):
        rows=list(self.ref.template_rows())
        with self.assertRaises(ValueError):
            self.ref.reviewed(rows,{})
        scope={"version":VERSION,"chapter":"ch1","knowledge_areas":list(AREAS),
               "approval_status":"APPROVED","provenance":"AI_ONLY","reviewer":"synthetic test",
               "evidence":"synthetic test only","target_ids":[sorted(self.ref.target_ids)[0]]}
        with self.assertRaises(ValueError):
            self.ref.reviewed(rows,scope)
        with self.assertRaises(ValueError):
            self.ref.reviewed(rows[:-1],scope)
        for r in rows:
            r.update(relationship="broader",approval_status="REJECTED",reviewer="synthetic test",
                     provenance="AI_ONLY",evidence="synthetic test only")
        rows[0].update(relationship="equivalent",approval_status="APPROVED")
        rows[1].update(relationship="broader",approval_status="APPROVED")
        targets,mp,counts,prov=self.ref.reviewed(rows,scope)
        self.assertEqual(sum(map(len,mp.values())),1)
        self.assertEqual(counts["APPROVED_broader"],1)
        self.assertEqual(prov,["AI_ONLY"])
        self.assertEqual(len(targets),1)

    def test_tampered_reference_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            import shutil
            p=Path(d)/"ref"
            shutil.copytree(ROOT/"data/m8_cs2023_reference",p)
            with (p/"topics.csv").open("a") as f: f.write("\n")
            with self.assertRaisesRegex(ValueError,"hash mismatch"):
                CSReference(ROOT/"data/m8_book_reference",p)


class FreezeTests(unittest.TestCase):
    def test_prepare_seal_no_run_inputs_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"scope"
            cli.prepare(ROOT,p)
            ref=cli.reference(ROOT)
            m,policies,review=cli.load_scope(ROOT,p,ref)
            self.assertEqual(m["status"],"LEXICAL_EXPLORATORY_ONLY")
            self.assertIsNone(review)
            self.assertEqual(set(policies),{"all_candidates","multiword_only"})
            self.assertEqual(policies["all_candidates"][1],policies["multiword_only"][1])
            with self.assertRaises(FileExistsError): cli.prepare(ROOT,p)
            with (p/"review_mapping_TEMPLATE.csv").open("a") as f: f.write("\n")
            with self.assertRaisesRegex(ValueError,"changed"): cli.load_scope(ROOT,p,ref)

    def test_declined_review_template_not_accepted(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"scope"
            cli.prepare(ROOT,p)
            with self.assertRaises(ValueError):
                cli.prepare(ROOT,Path(d)/"reviewed",p/"review_mapping_TEMPLATE.csv",
                            p/"review_target_scope_TEMPLATE.json")
            self.assertFalse((Path(d)/"reviewed").exists())

    def test_step55_seal_mismatch(self):
        from genolom_evolution.book_experiments.reference import REFERENCE_SHA,G0_SHA
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"run"; p.mkdir()
            (p/"manifest.json").write_text(json.dumps({"status":"DEVELOPMENT_ONLY",
                "g0_sha256":G0_SHA,"reference_sha256":REFERENCE_SHA}))
            seal=Path(d)/"seal.json"; seal.write_text(json.dumps({"run_file_sha256":{},
                "g0_sha256":G0_SHA,"reference_sha256":REFERENCE_SHA}))
            with self.assertRaisesRegex(ValueError,"seal mismatch"):
                cli.validate_run(ROOT,p,"all8",seal)


if __name__=="__main__":
    unittest.main()
