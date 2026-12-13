"""Dependency-free Step 47 scientific safeguards. Synthetic data only."""
from __future__ import annotations
import csv
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/M73_step47_validation.py'
spec = importlib.util.spec_from_file_location('m73_step47', SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class TestStep47(unittest.TestCase):
    def test_hash_and_source_family(self):
        a = 'Software engineering is a subfield of computer science. It examines how problems are solved using computer systems.'
        b = 'software engineering is a subfield of computer science it examines how problems are solved using computer systems'
        c = 'Neural networks have layers of artificial neurons and are trained from examples to classify different inputs.'
        src = {str(i): {'raw_text': text} for i, text in enumerate([a,b,c])}
        families = m.source_family_ids(src)
        self.assertEqual(families[m.digest(a.encode())], families[m.digest(b.encode())])
        self.assertNotEqual(families[m.digest(a.encode())], families[m.digest(c.encode())])

    def test_selection_balances_actions_and_no_leakage(self):
        rows = []
        for action in ('ADD', 'REMOVE', 'REPLACE'):
            for i in range(50):
                sha = m.digest(f'{action}|source|{i}'.encode())
                rows.append(dict(action=action, event_id=f'{action}{i}', source_text_sha256=sha))
        families = {r['source_text_sha256']: r['source_text_sha256'] for r in rows}
        chosen = m.choose_events(rows, families)
        self.assertEqual(len(chosen), 90)
        self.assertEqual(len({r['source_text_sha256'] for _,r in chosen}), 90)
        for ac in m.ACTIONS:
            self.assertEqual(sum(r['action'] == ac and sp == 'development' for sp,r in chosen),20)
            self.assertEqual(sum(r['action'] == ac and sp == 'heldout' for sp,r in chosen),10)
        self.assertEqual(chosen, m.choose_events(rows, families))

    def test_model_scores_not_used_by_selector(self):
        rows = []
        for a in m.ACTIONS:
            for i in range(40):
                sha = m.digest(f'{a}-{i}'.encode())
                rows.append(dict(action=a,event_id=f'{a}-{i}',source_text_sha256=sha,cosine_max=0.1))
        family = {r['source_text_sha256']:r['source_text_sha256'] for r in rows}
        first = [(s,r['event_id']) for s,r in m.choose_events(rows,family)]
        for r in rows: r['cosine_max']=1.0
        second = [(s,r['event_id']) for s,r in m.choose_events(rows,family)]
        self.assertEqual(first,second)

    def test_auc_and_balanced_accuracy(self):
        self.assertEqual(m.auc([1,1,0,0],[.9,.8,.2,.1]),1.)
        self.assertEqual(m.auc([1,0],[.5,.5]),.5)
        self.assertIsNone(m.auc([1,1],[.5,.6]))
        self.assertEqual(m.balanced_accuracy([1,1,0,0],[1,0,0,0]),.75)
        self.assertIsNone(m.balanced_accuracy([0,0],[0,0]))

    def test_dev_threshold_only(self):
        t, accuracy = m.pick_threshold([0,0,1,1],[.1,.2,.7,.8])
        self.assertGreater(t,.2)
        self.assertLess(t,.7)
        self.assertEqual(accuracy,1.)

    def test_csv_injection_protection(self):
        self.assertEqual(m.safe_csv_cell('=SUM(A1:A2)'), "'=SUM(A1:A2)")
        self.assertEqual(m.safe_csv_cell(' +HYPERLINK'), "' +HYPERLINK")
        self.assertEqual(m.safe_csv_cell('-3.5'),'-3.5')

    def _synthetic_out(self, root: Path):
        cases=[]
        for i in range(120):
            split='development' if i < 80 else 'heldout'
            excerpt=f'Original passage discussing information technology with sample number {i}.'
            cand='information technology'
            cases.append({'case_id':f'S47-{i:04d}', 'split':split, 'source_family_sha256':f'family{i}',
                          'source_sha256':f'source{i}', 'parent_g0_id':f'G0_LO_{i:03d}',
                          'seed':'42','generation':'1','event_id':f'event{i}', 'action':'ADD','role':'NEW',
                          'keyword':cand,'source_type':'paragraph','source_page':'1',
                          'cosine_max':str(.8 if i % 2 == 0 else .2),
                          'lexical_anchor':'1' if i%2==0 else '0',
                          'evidence_quality':'SOURCE_TEXT_PROXY_ONLY',
                          'source_excerpt_sha256':m.digest(excerpt.encode()),
                          'review_content_sha256':m.row_review_hash('paragraph',excerpt,cand),
                          'source_excerpt':excerpt})
        m.csv_out(root / 'COORDINATOR_PRIVATE.csv',m.COORD_FIELDS,cases)
        manifest={'status':'BLINDED_UNLABELED_SOURCE_HELDOUT_PREPARATION_ONLY',
                  'coordinator_csv_sha256':m.digest((root/'COORDINATOR_PRIVATE.csv').read_bytes())}
        (root/'validation_manifest.json').write_text(json.dumps(manifest))
        for sp in ('development','heldout'):
            review=[]
            for c in cases:
                if c['split']==sp:
                    review.append({'case_id':c['case_id'],'source_type':c['source_type'],
                                   'source_excerpt':c['source_excerpt'],'candidate_keyword':c['keyword'],
                                   'relevance_label':'','confidence_1_to_3':'','evidence_quote':'','notes':''})
            m.csv_out(root / f'REVIEW_BLIND_{sp.upper()}.csv',m.REVIEW_FIELDS,review)

    def test_incomplete_review_no_threshold(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self._synthetic_out(root)
            result=m.analyze(root,'AI_ONLY')
            self.assertEqual(result['reviewed'],0)
            self.assertEqual(result['status'],'LABELS_INCOMPLETE_NO_THRESHOLD')
            self.assertNotIn('dev_frozen_threshold',result)

    def test_completed_review_dev_fits_then_test(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self._synthetic_out(root)
            for sp in ('development','heldout'):
                p=root/f'REVIEW_BLIND_{sp.upper()}.csv'
                rows=m.csv_in(p)
                for r in rows:
                    i=int(r['case_id'].split('-')[1])
                    r['relevance_label']='SUPPORTED' if i%2==0 else 'UNSUPPORTED'
                    r['confidence_1_to_3']='2'
                m.csv_out(p,m.REVIEW_FIELDS,rows)
            result=m.analyze(root,'AI_ONLY')
            self.assertEqual(result['status'],'LABELED_EXPLORATORY_EVALUATION')
            self.assertEqual(result['comparisons']['heldout']['threshold_balanced_accuracy'],1.0)
            self.assertEqual(result['comparisons']['development']['cosine_auc'],1.0)
            self.assertEqual(result['label_provenance'],'AI_ONLY')

    def test_source_edit_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self._synthetic_out(root)
            p=root/'REVIEW_BLIND_HELDOUT.csv'
            rows=m.csv_in(p);rows[0]['source_excerpt']='Altered original text'
            m.csv_out(p,m.REVIEW_FIELDS,rows)
            with self.assertRaisesRegex(ValueError,'was changed'):
                m.analyze(root,'AI_ONLY')

    def test_bad_labels_are_refused(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self._synthetic_out(root)
            p=root/'REVIEW_BLIND_DEVELOPMENT.csv'
            rows=m.csv_in(p);rows[0]['relevance_label']='GOLD'
            m.csv_out(p,m.REVIEW_FIELDS,rows)
            with self.assertRaisesRegex(ValueError,'Invalid label'):
                m.analyze(root,'AI_ONLY')

if __name__ == '__main__':
    unittest.main()
