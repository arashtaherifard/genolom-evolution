"""Script invariants independent of heavyweight model libraries."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/M73_step45_embedding_shadow.py"
spec = importlib.util.spec_from_file_location("m73_step45_cli", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class TestCLI(unittest.TestCase):
    def test_model_fingerprint_deterministic(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "model.txt").write_text("mock-model", encoding="utf-8")
            self.assertEqual(module.fingerprint_model(p), module.fingerprint_model(p))
            first = module.fingerprint_model(p)
            (p / "model.txt").write_text("different-mock-model", encoding="utf-8")
            self.assertNotEqual(module.fingerprint_model(p), first)
    def test_missing_model_refused(self):
        with self.assertRaises(FileNotFoundError):
            module.fingerprint_model(Path("/no/such/model/directory"))
    def test_csv_injection_safe(self):
        self.assertEqual(module.safe_csv("=HYPERLINK('x')"), "'=HYPERLINK('x')")
    def test_empty_model_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                module.fingerprint_model(Path(d))

if __name__ == "__main__":
    unittest.main()
