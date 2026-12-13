"""M7.3 Step48: no downloaded model, network or experiment outputs required."""
from __future__ import annotations

import csv
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1]/"scripts/M73_step48_hard_challenge.py"
spec=importlib.util.spec_from_file_location('m73_step48',SCRIPT)
step48=importlib.util.module_from_spec(spec)
spec.loader.exec_module(step48)


class TestStep48(unittest.TestCase):
    def test_digest(self):
        self.assertEqual(step48.digest(b'abc'),sha256(b'abc').hexdigest())

    def test_literal_phrase_matching(self):
        self.assertTrue(step48.lexical_anchor('A computer-network can connect systems','computer network'))
        self.assertFalse(step48.lexical_anchor('neural networks','network'))
        self.assertFalse(step48.lexical_anchor('a software engineer','software engineering'))

    def test_csv_injection_safe(self):
        self.assertEqual(step48.csv_safe('=1+1'),"'=1+1")
        self.assertEqual(step48.csv_safe('@SUM(A1)'),"'@SUM(A1)")
        self.assertEqual(step48.csv_safe('-2.30'),'-2.30')

    def test_review_hash_sensitive_to_keyword_and_content(self):
        a=step48.review_hash('paragraph','A programming example.','computer programming')
        self.assertEqual(a,step48.review_hash('paragraph','A programming example.','computer programming'))
        self.assertNotEqual(a,step48.review_hash('paragraph','A programming example.','machine learning'))
        self.assertNotEqual(a,step48.review_hash('paragraph','Different text.','computer programming'))

    def test_normalize_crlf_source_hash(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'data';p.write_bytes(b'one\r\ntwo\r\n')
            self.assertEqual(step48.normalized_source_sha(p),sha256(b'one\ntwo\n').hexdigest())
            p.write_bytes(b'one\rtwo\n')
            with self.assertRaises(ValueError):
                step48.normalized_source_sha(p)

    def case_fixture(self, root:Path):
        paths=root/'meta';paths.mkdir(exist_ok=True)
        intents_path=paths/'design.csv';intents_path.write_text('AI designed test cases\n')
        cpath=paths/'prior.csv';cpath.write_text('frozen private provenance\n')
        sources={};intents=[];family={}
        classes=tuple(step48.CHALLENGE_COUNTS)
        for i in range(48):
            id=f'G0_LO_{i+1:03}'
            text=f'Describes a technical computing concept in enough detail to evaluate candidate number {i}. '
            sources[id]={"raw_text":text,"page":"2","type":"paragraph"}
            family[step48.digest(text.encode())]=f'family-{i}'
            intents.append({"source_g0_id":id,"candidate_keyword":"computer science",
                            "challenge_design_intent":classes[i//16],
                            "author_design_note":"private design rationale"})
        return (sources,family,intents,intents_path,cpath,None)

    def generate_fixture(self,root:Path,out:Path):
        with patch.object(step48,'validate_inputs',return_value=self.case_fixture(root)):
            return step48.prepare(root,out)

    def test_prepare_blind_source_separated(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/'out';self.generate_fixture(root,out)
            review=step48.csv_read(out/'REVIEW_BLIND.csv')
            coord=step48.csv_read(out/'COORDINATOR_PRIVATE.csv')
            self.assertEqual(len(review),48)
            self.assertEqual(len({r['case_id'] for r in review}),48)
            self.assertEqual(len({r['source_family_sha256'] for r in coord}),48)
            self.assertNotIn('challenge_design_intent',review[0])
            self.assertNotIn('model_score',review[0])
            self.assertEqual(sum(r['relevance_label']=='' for r in review),48)
            self.assertEqual(set(r['challenge_design_intent'] for r in coord),set(step48.CHALLENGE_COUNTS))

    def test_refuse_overwrite_original_review(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/'out';self.generate_fixture(root,out)
            original=(out/'REVIEW_BLIND.csv').read_bytes()
            with patch.object(step48,'validate_inputs',return_value=self.case_fixture(root)):
                with self.assertRaises(FileExistsError):
                    step48.prepare(root,out)
            self.assertEqual((out/'REVIEW_BLIND.csv').read_bytes(),original)

    def test_detect_changed_candidate_keyword(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/'out';self.generate_fixture(root,out)
            r=step48.csv_read(out/'REVIEW_BLIND.csv');r[0]['candidate_keyword']='injected different concept'
            step48.csv_write(out/'REVIEW_BLIND.csv',step48.REVIEW_FIELDS,r)
            with self.assertRaisesRegex(ValueError,'modified'):
                step48.loaded_review(out)

    def test_detect_changed_private_coordinator(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/'out';self.generate_fixture(root,out)
            with (out/'COORDINATOR_PRIVATE.csv').open('ab') as f:f.write(b'\n')
            with self.assertRaisesRegex(ValueError,'modified'):
                step48.loaded_review(out)

    def test_analyze_blank_never_thresholds(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/'out';self.generate_fixture(root,out)
            result=step48.analyze(out,'AI_ONLY')
            self.assertEqual(result['status'],'LABELS_INCOMPLETE_NO_METRICS')
            self.assertEqual(result['reviewed'],0)
            self.assertNotIn('threshold',result)

    def test_reject_invalid_label(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/'out';self.generate_fixture(root,out)
            r=step48.csv_read(out/'REVIEW_BLIND.csv');r[0]['relevance_label']='UNSURE_BUT_YES'
            step48.csv_write(out/'REVIEW_BLIND.csv',step48.REVIEW_FIELDS,r)
            with self.assertRaisesRegex(ValueError,'Invalid label'):
                step48.analyze(out,'AI_ONLY')

    def test_completed_labels_no_score_no_threshold(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/'out';self.generate_fixture(root,out)
            r=step48.csv_read(out/'REVIEW_BLIND.csv')
            for i,row in enumerate(r):row['relevance_label']='SUPPORTED' if i%2 else 'UNSUPPORTED'
            step48.csv_write(out/'REVIEW_BLIND.csv',step48.REVIEW_FIELDS,r)
            result=step48.analyze(out,'AI_ONLY')
            self.assertEqual(result['status'],'LABELED_EXPLORATORY_CHALLENGE')
            self.assertNotIn('dev_frozen_threshold',result)
            self.assertNotIn('threshold',result)

    def test_unattributed_review_no_metrics(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);out=root/'out';self.generate_fixture(root,out)
            r=step48.csv_read(out/'REVIEW_BLIND.csv')
            for row in r:row['relevance_label']='SUPPORTED'
            step48.csv_write(out/'REVIEW_BLIND.csv',step48.REVIEW_FIELDS,r)
            result=step48.analyze(out,'UNSPECIFIED')
            self.assertEqual(result['status'],'LABEL_PROVENANCE_UNSPECIFIED_NO_METRICS')

    def test_no_model_path_refused_without_loading_model(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                step48.main(['--project-root',d,'--score'])


if __name__=='__main__':unittest.main()
