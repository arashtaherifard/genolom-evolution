"""Target-blind source-keyword proposal; does not modify the historical engine."""
from __future__ import annotations

from dataclasses import dataclass

from .scoring import K, K_MIN


@dataclass(frozen=True)
class KeywordProposal:
    feasible: tuple[str,...]
    action: str | None
    keywords: tuple[str,...]
    added: str | None
    removed: str | None
    added_origin: str | None
    failure: str | None


def propose(keywords, pool, origin, rng, *, k=K, k_min=K_MIN):
    if not (0 <= k_min < k):
        raise ValueError("Invalid keyword limits")
    if origin not in ("content_verified","source_grounded"):
        raise ValueError("Invalid new keyword evidence origin")
    old = tuple(keywords)
    if len(set(old)) != len(old) or any(not isinstance(x,str) or not x.strip() for x in old):
        raise ValueError("Expected distinct nonempty keywords")
    new = sorted(set(pool)-set(old))
    if any(not isinstance(x,str) or not x.strip() for x in new):
        raise ValueError("Invalid pool keywords")
    feasible = tuple(a for a, ok in (
        ("ADD",bool(new) and len(old)<k),
        ("REPLACE",bool(new) and bool(old)),
        ("REMOVE",len(old)>k_min),
    ) if ok)
    if not feasible:
        return KeywordProposal((),None,old,None,None,None,"no_feasible_keyword_action")
    action = rng.choice(feasible)
    added = rng.choice(new) if action != "REMOVE" else None
    removed = rng.choice(old) if action != "ADD" else None
    result = list(old)
    if action == "REPLACE":
        result[result.index(removed)] = added
    elif action == "ADD":
        result.append(added)
    else:
        result.remove(removed)
    return KeywordProposal(feasible,action,tuple(result),added,removed,
                           origin if added is not None else None,None)
