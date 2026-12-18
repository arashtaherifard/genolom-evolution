"""ontology_split v1.1: same split as v1.0, with the label fixes from the 14 Dec 2026 dataset review.

    from ontology_split_v1_1 import load_split, match
    fit, held = load_split("icsbook_ontology.json", "split_folds.json", fold=0, mode="mask",
                           fixes="icsbook_label_fixes.json")
    hits = match(lo_keywords, fit)      # concept ids from fit.targets found in the keywords

Changes from v1.0 (ontology_split.py):
  1. Matching uses the crosswalk normaliser (case, punctuation, hyphens, plurals), so fitness,
     held-out and CS2023 scoring share one matching rule.
  2. Acronyms and 1-2 letter labels (IF, REST, APT, C, P ...) match case-sensitively; v1.0 lower-cased
     them, so "if", "rest", "apt" or "p" in LO text counted as concepts.
  3. 16 duplicate concepts are merged into one id, and 1 formula artefact is never a target. Without this,
     11 of them sit on the opposite side of the split from their twin in at least one fold, which leaks held-out concepts into fitness.
  4. 2 truncated labels are repaired ("Blockchain 2." -> "Blockchain 2.0", ECPA "of" -> "of 1986") and parenthetical labels also match
     their plain form ("just-in-time (JIT) compilation" -> "just-in-time compilation").
The ontology file, its edges and split_folds.json are unchanged. Edges of merged ids are re-pointed to the
kept id; edges of excluded ids are kept for dependency/connectivity.
"""
import json, re
from dataclasses import dataclass, field


def norm(s):
    s = s.lower().replace("’", "'")
    s = re.sub(r"[^a-z0-9+#]+", " ", s)
    toks = [t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith(("ss", "us", "is")) else t
            for t in s.split()]
    return " ".join(toks)


@dataclass
class Part:
    targets: set
    labels: dict           # normalised label -> concept id
    acronyms: dict         # case-sensitive label -> concept id
    edges: list
    concepts: dict = field(repr=False, default_factory=dict)


def _labels(concepts, ids, fx):
    txt, acr = {}, {}
    cs = set(fx.get("case_sensitive_labels", []))
    for cid in sorted(ids):
        c = concepts[cid]
        labs = [fx["fixed_labels"].get(cid, c["prefLabel"]), *c["altLabels"], *fx["extra_labels"].get(cid, [])]
        for lab in labs:
            if lab in cs or (lab.isupper() and len(lab) <= 5):
                acr.setdefault(lab, cid)
            else:
                n = norm(lab)
                if n:
                    txt.setdefault(n, cid)
    return txt, acr


def load_split(ontology_path, split_path, fold, mode="mask", fixes=None, relations=None, min_confidence="low"):
    onto = json.load(open(ontology_path, encoding="utf-8"))
    split = json.load(open(split_path, encoding="utf-8"))
    fx = json.load(open(fixes, encoding="utf-8")) if fixes else {}
    fx.setdefault("fixed_labels", {}); fx.setdefault("extra_labels", {})
    merge = {d: v["into"] for d, v in fx.get("merge_duplicates", {}).items()}
    drop = set(merge) | set(fx.get("exclude_from_targets", {}))
    f = next(x for x in split["folds"] if x["fold"] == fold)
    concepts = {c["id"]: c for c in onto["concepts"]}
    held, fit = set(f["held_out"]) - drop, set(f["fitness"]) - drop
    # a kept id whose duplicate was held out stays where the kept id is; the duplicate is never a target
    rank = {"low": 1, "medium": 2, "high": 3}
    rel = []
    for e in onto["relations"]:
        if rank[e["confidence"]] < rank[min_confidence] or (relations and e["relation"] not in relations):
            continue
        s, t = merge.get(e["source"], e["source"]), merge.get(e["target"], e["target"])
        if s != t:
            rel.append({**e, "source": s, "target": t})
    if mode == "mask":
        fit_edges = rel
    elif mode == "remove":
        fit_edges = [e for e in rel if e["source"] in fit and e["target"] in fit]
    else:
        raise ValueError("mode must be 'mask' or 'remove'")
    held_edges = [e for e in rel if e["source"] in held and e["target"] in held]
    ft, fa = _labels(concepts, fit, fx)
    ht, ha = _labels(concepts, held, fx)
    return Part(fit, ft, fa, fit_edges, concepts), Part(held, ht, ha, held_edges, concepts)


def match(text_or_keywords, part):
    """Concept ids of `part` whose labels occur as whole phrases in the text (or list of keywords)."""
    raw = " ; ".join(text_or_keywords) if isinstance(text_or_keywords, (list, tuple, set)) else text_or_keywords
    tx = " " + norm(raw) + " "
    out = {cid for lab, cid in part.labels.items() if f" {lab} " in tx}
    out |= {cid for lab, cid in part.acronyms.items() if re.search(rf"(?<![\w#+]){re.escape(lab)}s?(?![\w#+])", raw)}
    return out


if __name__ == "__main__":
    import sys
    onto, spl, fixes = sys.argv[1:4]
    for mode in ("mask", "remove"):
        for k in range(3):
            fit, held = load_split(onto, spl, k, mode, fixes)
            assert not (fit.targets & held.targets)
            assert not ((set(fit.labels.values()) | set(fit.acronyms.values())) & held.targets)
            shared = (set(fit.labels) & set(held.labels)) | (set(fit.acronyms) & set(held.acronyms))
            print(mode, k, "fitness targets", len(fit.targets), "edges", len(fit.edges),
                  "| held-out targets", len(held.targets), "edges", len(held.edges),
                  "| labels on both sides", len(shared))
