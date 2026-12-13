"""Step-43 semantic adjudication contract tests (shadow only)."""
import unittest
from genolom_evolution.evolution.semantic_relevance import (
    Review, assess_relevance, evidence_digest,
)

TEXT = "This lesson defines human-computer interaction as studying people and interfaces."
KEY = "human computer interaction"


def reviews(scores=(2, 2), kinds=("HUMAN", "HUMAN")):
    return [Review(f"reviewer_{i}", k, s, evidence_digest(TEXT), KEY)
            for i, (s, k) in enumerate(zip(scores, kinds), 1)]


def run(kind="VERIFIED_CURRENT_CONTENT", verified=True, r=None):
    return assess_relevance(keyword=KEY, text=TEXT, evidence_kind=kind,
                            provenance_verified=verified, reviews=reviews() if r is None else r)


class TestRelevanceContract(unittest.TestCase):
    def test_two_human_explicitly_supported(self):
        a = run()
        self.assertEqual(a.verdict, "SUPPORTED")
        self.assertTrue(a.lexical_anchor)
        self.assertEqual(a.mutation_decision, "UNCHANGED_SHADOW_ONLY")

    def test_two_human_unsupported_not_phrase_absence(self):
        a = run(r=reviews((0, 0)))
        self.assertEqual(a.verdict, "UNSUPPORTED")

    def test_ai_review_is_not_human_validation(self):
        a = run(r=reviews((2, 2), ("AI_PROVISIONAL", "AI_PROVISIONAL")))
        self.assertEqual(a.verdict, "INSUFFICIENT_EVIDENCE")
        self.assertEqual(a.n_ai_provisional_reviews, 2)

    def test_only_one_human_review_abstains(self):
        self.assertEqual(run(r=reviews()[:1]).verdict, "INSUFFICIENT_EVIDENCE")

    def test_conflicting_human_review_abstains(self):
        self.assertEqual(run(r=reviews((2, 0))).verdict, "INSUFFICIENT_EVIDENCE")

    def test_indirect_agreement_abstains(self):
        self.assertEqual(run(r=reviews((1, 1))).verdict, "INSUFFICIENT_EVIDENCE")

    def test_unverified_source_abstains(self):
        self.assertEqual(run(kind="DIRECT_G0_SOURCE").verdict, "INSUFFICIENT_EVIDENCE")

    def test_description_proxy_abstains(self):
        self.assertEqual(run(kind="DESCRIPTION_PROXY").verdict, "INSUFFICIENT_EVIDENCE")

    def test_unverified_provenance_abstains(self):
        self.assertEqual(run(verified=False).verdict, "INSUFFICIENT_EVIDENCE")

    def test_ai_plus_human_is_insufficient(self):
        self.assertEqual(run(r=reviews((2, 2), ("HUMAN", "AI_PROVISIONAL"))).verdict,
                         "INSUFFICIENT_EVIDENCE")

    def test_mismatched_hash_rejected(self):
        with self.assertRaises(ValueError):
            run(r=[Review("a", "HUMAN", 2, "bad", KEY)])

    def test_duplicate_reviewer_rejected(self):
        r = reviews()
        with self.assertRaises(ValueError):
            run(r=[r[0], r[0]])

    def test_missing_evidence(self):
        a = assess_relevance(keyword="machine learning", text="", evidence_kind="MISSING")
        self.assertEqual(a.verdict, "INSUFFICIENT_EVIDENCE")
        with self.assertRaises(ValueError):
            assess_relevance(keyword="machine learning", text="hello", evidence_kind="MISSING")

    def test_phrase_absence_not_negative(self):
        a = assess_relevance(keyword="machine learning", text=TEXT,
                             evidence_kind="VERIFIED_CURRENT_CONTENT", provenance_verified=True)
        self.assertFalse(a.lexical_anchor)
        self.assertEqual(a.verdict, "INSUFFICIENT_EVIDENCE")

    def test_excess_human_reviews_need_adjudication(self):
        r = reviews() + [Review("c", "HUMAN", 2, evidence_digest(TEXT), KEY)]
        self.assertEqual(run(r=r).reason, "MORE_THAN_TWO_HUMAN_REVIEWS_NEED_ADJUDICATION")

    def test_determinism(self):
        self.assertEqual(run().to_dict(), run().to_dict())


if __name__ == "__main__":
    unittest.main()
