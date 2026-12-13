"""Pure unit tests: no model download, no PyTorch, no mutations."""
import math
import unittest
from genolom_evolution.evolution.semantic_similarity_shadow import (
    VERSION, chunk_text, cosine, eligible_source, score_keyword,
)


def fake_embed(texts):
    # Deterministic two-dimensional fake embeddings; tests interface and
    # scoring mathematics only, NOT any actual model's semantics.
    return [[1.0, 0.0] if "target" in t.lower() else [0.0, 1.0] for t in texts]


class TestSemanticSimilarityShadow(unittest.TestCase):
    def test_version(self):
        self.assertIn("SHADOW", VERSION)
    def test_chunks_cover_all_words(self):
        text = " ".join(str(i) for i in range(255))
        chunks = chunk_text(text, max_words=100)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(" ".join(chunks), text)
    def test_reject_invalid_chunksize(self):
        with self.assertRaises(ValueError):
            chunk_text("hi", max_words=0)
    def test_cosine_orthogonal(self):
        self.assertEqual(cosine([1, 0], [0, 1]), 0)
    def test_cosine_opposite(self):
        self.assertEqual(cosine([1, 0], [-1, 0]), -1)
    def test_cosine_no_zero_norm(self):
        with self.assertRaises(ValueError):
            cosine([0, 0], [1, 0])
    def test_cosine_mismatched_dims(self):
        with self.assertRaises(ValueError):
            cosine([1], [1, 2])
    def test_cosine_reject_nan(self):
        with self.assertRaises(ValueError):
            cosine([math.nan, 0], [1, 0])
    def test_headline_abstains(self):
        okay, reason = eligible_source("A detailed textbook chapter on computing and computers", "headline")
        self.assertFalse(okay)
        self.assertEqual(reason, "HEADING_ONLY_SOURCE")
    def test_short_abstains(self):
        self.assertEqual(eligible_source("a tiny bit", "paragraph"), (False, "TOO_SHORT_SOURCE"))
    def test_missing_abstains(self):
        self.assertEqual(eligible_source("", "paragraph"), (False, "MISSING_SOURCE_TEXT"))
    def test_full_score_is_shadow_only(self):
        r = score_keyword(keyword="target", evidence_text="This is a target keyword that discusses the computing topic in detail", source_type="paragraph", model_id="test-fake", embed=fake_embed)
        self.assertEqual(r.cosine_max_chunk, 1)
        self.assertEqual(r.semantic_verdict, "INSUFFICIENT_EVIDENCE")
        self.assertEqual(r.mutation_decision, "UNCHANGED_SHADOW_ONLY")
    def test_weak_evidence_does_not_call_model(self):
        def must_not_call(_):
            raise AssertionError("should not embed headline")
        r = score_keyword(keyword="target", evidence_text="Target is the chapter heading about machine learning", source_type="headline", model_id="test-fake", embed=must_not_call)
        self.assertIsNone(r.cosine_max_chunk)
    def test_return_count_checked(self):
        with self.assertRaisesRegex(ValueError, "unexpected number"):
            score_keyword(keyword="target", evidence_text="The target educational computer science topic has many clear illustrative cases", source_type="paragraph", model_id="test-fake", embed=lambda texts: [[1.0, 0.0]])
    def test_requires_model_id(self):
        with self.assertRaisesRegex(ValueError, "model_id required"):
            score_keyword(keyword="target", evidence_text="The target educational computer science topic has many clear illustrative cases", source_type="paragraph", model_id="", embed=fake_embed)

if __name__ == "__main__":
    unittest.main()
