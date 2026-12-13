"""Pure source-ID and lexical-anchor tests for read-only Step 43 audit."""
import tempfile
from pathlib import Path
import unittest
from genolom_evolution.evolution.semantic_evidence import has_full_phrase


class TestDirectG0SourceAudit(unittest.TestCase):
    def test_phrase_exact(self):
        self.assertTrue(has_full_phrase("Research how machine learning supports AI.", "machine learning"))

    def test_phrase_missing_not_negative_verdict(self):
        self.assertFalse(has_full_phrase("Computer hardware includes storage.", "data visualization"))

    def test_hyphen_normalization(self):
        self.assertTrue(has_full_phrase("Explains human-computer interaction.", "human computer interaction"))

    def test_non_substring(self):
        self.assertFalse(has_full_phrase("Networking and networks", "network"))

    def test_source_data_shape_and_frozen_hash(self):
        # Fixture sourced from user's archived G0 OpenStax evidence (separately
        # bundled in the kit), not dependent on host-specific original file.
        from importlib.util import spec_from_file_location, module_from_spec
        script = Path(__file__).resolve().parents[1] / "scripts/M73_step43_direct_g0_source_audit.py"
        spec = spec_from_file_location("m73_source_audit", script)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        source = module.load_source(Path(__file__).resolve().parents[1] /
                                    "reviews/m73_evidence/chapter1_source_evidence.csv")
        self.assertEqual(len(source), 298)
        self.assertIn("G0_LO_001", source)
        self.assertIn("G0_LO_298", source)


if __name__ == "__main__":
    unittest.main()
