"""Unit tests for M7.3 shadow evaluator: advisory, never active filtering."""
import unittest
from genolom_evolution.evolution.semantic_evidence import (
    evaluate_shadow, evidence_quality, has_full_phrase, phrase_tokens,
)


class TestM73ShadowEvidence(unittest.TestCase):
    def test_tokens_normalize_case_and_hyphens(self):
        self.assertEqual(phrase_tokens("Human–Computer Interaction"), ("human", "computer", "interaction"))

    def test_full_phrase_boundary(self):
        self.assertTrue(has_full_phrase("Discusses human-computer interaction.", "human computer interaction"))
        self.assertFalse(has_full_phrase("Machine learning", "learning machine"))
        self.assertFalse(has_full_phrase("Networking", "network"))

    def test_known_fusion_placeholder(self):
        d = "Fusion target derived deterministically from two parent GenoLOM genomes; description itself was excluded from bitwise DNA."
        self.assertEqual(evidence_quality(d), "KNOWN_PLACEHOLDER")
        r = evaluate_shadow(action="ADD", description=d, added_keyword="software")
        self.assertEqual(r.advisory, "INSUFFICIENT_DESCRIPTION")
        self.assertEqual(r.semantic_verdict, "UNDETERMINED")

    def test_heading_is_generic_even_with_anchor(self):
        d = "Represents the chapter title introducing the topic of computer science."
        r = evaluate_shadow(action="ADD", description=d, added_keyword="computer science")
        self.assertTrue(r.added_keyword_anchor)
        self.assertEqual(r.advisory, "INSUFFICIENT_DESCRIPTION")

    def test_missing_does_not_mean_unsupported(self):
        r = evaluate_shadow(action="ADD", description="Explains computer hardware components and different storage technologies.", added_keyword="machine learning")
        self.assertFalse(r.added_keyword_anchor)
        self.assertEqual(r.advisory, "NO_EXPLICIT_LEXICAL_ANCHOR")
        self.assertEqual(r.semantic_verdict, "UNDETERMINED")
        self.assertEqual(r.mutation_decision, "UNCHANGED_SHADOW_ONLY")

    def test_protect_old_lexical_anchor(self):
        r = evaluate_shadow(action="REPLACE", description="Discusses neural network output layer and its role.",
                            parent_id="G0_LO_020", added_keyword="social sciences", removed_keyword="output layer")
        self.assertTrue(r.removed_keyword_anchor)
        self.assertFalse(r.added_keyword_anchor)
        self.assertEqual(r.advisory, "OLD_KEYWORD_LEXICALLY_ANCHORED")
        self.assertTrue(r.direct_g0_parent)

    def test_remove_unanchored_remains_unchanged(self):
        r = evaluate_shadow(action="REMOVE", description="Explains memory and storage components.", removed_keyword="information technology")
        self.assertFalse(r.removed_keyword_anchor)
        self.assertEqual(r.mutation_decision, "UNCHANGED_SHADOW_ONLY")

    def test_evolved_parent_not_g0(self):
        r = evaluate_shadow(action="ADD", description="Explains computer hardware and storage.",
                            parent_id="G12_LO_200", added_keyword="computer hardware")
        self.assertFalse(r.direct_g0_parent)
        self.assertTrue(r.added_keyword_anchor)
        self.assertEqual(r.semantic_verdict, "UNDETERMINED")

    def test_invalid_missing_fields(self):
        with self.assertRaises(ValueError):
            evaluate_shadow(action="REPLACE", description="Test", added_keyword="new")
        with self.assertRaises(ValueError):
            evaluate_shadow(action="ADD", description="Test")
        with self.assertRaises(ValueError):
            evaluate_shadow(action="INVALID", description="Test", added_keyword="new")

    def test_determinism(self):
        kwargs = dict(action="REPLACE", description="A neural network's output layer.",
                      parent_id="G0_LO_003", added_keyword="machine learning", removed_keyword="output layer")
        self.assertEqual(evaluate_shadow(**kwargs), evaluate_shadow(**kwargs))


if __name__ == "__main__":
    unittest.main()
