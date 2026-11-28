"""Focused standard-library QA for the M7.2 source-led crosswalk helpers."""
from pathlib import Path
import importlib.util
import unittest

FILE = Path(__file__).with_name("M72_build_source_crosswalk.py")
if not FILE.is_file():
    FILE = Path(__file__).resolve().parents[1] / "scripts" / "M72_build_source_crosswalk.py"
spec = importlib.util.spec_from_file_location("m72_crosswalk", FILE)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class CrosswalkTests(unittest.TestCase):
    def test_explicit_acronym_strip_only(self):
        self.assertEqual(mod.strip_explicit_acronym("computer science (CS)"), "computer science")
        self.assertEqual(mod.strip_explicit_acronym("Turing-complete"), "Turing-complete")
        self.assertEqual(mod.strip_explicit_acronym("C++"), "C++")

    def test_suggestions_are_existing_node_names_only(self):
        names = ["computer hardware", "image processing", "image recognition", "software engineering"]
        suggestions = mod.suggest_labels("image recognition", mod.index_terms(names))
        self.assertEqual(suggestions[0][0], "image recognition")
        self.assertTrue(all(name in names for name, _ in suggestions))

    def test_no_fake_semantic_suggestions_when_no_overlap(self):
        names = ["computer hardware", "data visualization"]
        self.assertEqual(mod.suggest_labels("vacuum tube", mod.index_terms(names)), [])

    def test_punctuation_normalization_is_for_search_not_cso_approval(self):
        self.assertEqual(mod.normalized_label("human-computer interaction"), "human computer interaction")
        self.assertIn("reviewer_decision", mod.FIELDS)
        self.assertIn("accepted_cso_concept", mod.FIELDS)


if __name__ == "__main__": unittest.main()
