"""Pinned October Book ontology and corrected, score-masked fold loader."""
from __future__ import annotations

import hashlib
import json
import sys
import types
from pathlib import Path

G0_SHA = "600f766adbd03798f8b9e46a1416641fa6c1fbe535acd027cf5da9a2b735126b"
REFERENCE_SHA = {
    "icsbook_ontology.json": "6e43f24b4baa80f5f297f8ef05b04f5bea52ec2fa8416f16e4719225ef7ceed5",
    "split_folds.json": "522e90636befbf9c840834f8187da61388e3cd2340205c2303650afe092cf6c3",
    "icsbook_label_fixes.json": "616bd2da5d6dd431c8e5b5070ea4a5858ca9e560a8182ec8de70aee9e675e32c",
    "ontology_split_v1_1.py": "9053e42d3361d435e55572a718e2f4dd23ccd2906e78c567f3822b4b406bde6c",
    "source_keyword_pools_PROPOSED.json": "edd9fa486ec761d22539c81c8d506763cf72c913f74b7c6674b95aef57dd6f09",
    "g0_source_mapping_PROPOSED.csv": "a40993e557eaee3593a8cae6f65043ef22af74ea65fc2a76f15b3e8c8def91db",
}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verified_bytes(path: Path, expected: str) -> bytes:
    data = path.read_bytes()
    if sha(data) != expected:
        raise ValueError(f"Frozen input hash mismatch: {path}")
    return data


class Reference:
    def __init__(self, path: Path):
        self.path = Path(path)
        # Verify all reference inputs before executing the supplied loader.
        data = {n: verified_bytes(self.path / n, h) for n, h in REFERENCE_SHA.items()}
        self.sections = {t["id"]: t["parent"] for t in json.loads(data["icsbook_ontology.json"])["topics"]
                         if t["type"] == "Section"}
        self.sections["ch1_review"] = "ch1"  # explicit chapter review bucket, not ontology section
        module_name = "_genolom_book_loader_" + REFERENCE_SHA["ontology_split_v1_1.py"][:12]
        if module_name not in sys.modules:
            module = types.ModuleType(module_name)
            sys.modules[module_name] = module
            try:
                exec(compile(data["ontology_split_v1_1.py"], str(self.path / "ontology_split_v1_1.py"), "exec"), module.__dict__)
            except Exception:
                del sys.modules[module_name]
                raise
        self.loader = sys.modules[module_name]

    def fold(self, number: int):
        if number not in (0, 1, 2):
            raise ValueError("Fold must be 0, 1, or 2")
        # Recheck data on each load; use the supplier's corrected matching semantics.
        for n in ("icsbook_ontology.json", "split_folds.json", "icsbook_label_fixes.json"):
            verified_bytes(self.path / n, REFERENCE_SHA[n])
        fit, held = self.loader.load_split(
            self.path / "icsbook_ontology.json", self.path / "split_folds.json",
            fold=number, mode="mask", fixes=self.path / "icsbook_label_fixes.json",
        )
        expected = ((819, 419), (836, 402), (832, 406))[number]
        if (len(fit.targets), len(held.targets)) != expected or fit.targets & held.targets:
            raise ValueError("Corrected fold partition mismatch")
        return fit, held
