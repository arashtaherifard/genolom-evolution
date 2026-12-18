"""Per-LO targets, held-out-neutral label metrics, and Book graph proxies."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations

K = 7
K_MIN = 1
# Exact lexical generic list from supplied Book build_ontology.py. The
# generic_target flag also captures high in-degree targets (>40 in source).
GENERIC = frozenset("data system process method technique approach information set type way tool model value function program computer user software".split())


@dataclass(frozen=True)
class Target:
    ids: frozenset[str]
    source: str
    sections: tuple[str, ...]


@dataclass(frozen=True)
class Prediction:
    fitness: frozenset[str]
    neutral: frozenset[str]
    unmatched: frozenset[str]

    @property
    def size(self):
        return len(self.fitness) + len(self.unmatched)


@dataclass(frozen=True)
class F1:
    tp: int
    fp: int
    fn: int
    precision: float | None
    recall: float
    raw: float
    capped: float
    k_eff: int
    neutral_count: int
    unmatched_count: int


def f1_score(pred: Prediction, target: Target, k=K) -> F1:
    if not target.ids or k < 1:
        raise ValueError("Nonempty target and positive keyword cap required")
    tp = len(pred.fitness & target.ids)
    p, t = pred.size, len(target.ids)
    k_eff = max(k, p)  # Proposed extension: multi-match and fusion may exceed K.
    return F1(tp, p-tp, t-tp, tp/p if p else None, tp/t,
              2*tp/(p+t), 2*tp/(p+min(t,k_eff)), k_eff,
              len(pred.neutral), len(pred.unmatched))


class BookGraph:
    def __init__(self, concepts, edges):
        self.concepts = frozenset(concepts)
        self.undirected = defaultdict(set)
        self.requires = defaultdict(set)
        for e in edges:
            a, b = e["source"], e["target"]
            if e["relation"] in ("broader", "partOf", "related"):
                self.undirected[a].add(b)
                self.undirected[b].add(a)
            if (e["relation"] == "requires" and e["confidence"] in ("medium", "high")
                    and not e.get("generic_target", False)
                    and concepts[b]["prefLabel"].casefold() not in GENERIC):
                self.requires[a].add(b)

    @lru_cache(maxsize=8192)
    def distances(self, start: str, directed: bool):
        adj = self.requires if directed else self.undirected
        dist = {start: 0}
        queue = deque([start])
        while queue:
            a = queue.popleft()
            for b in adj.get(a, ()):
                if b not in dist:
                    dist[b] = dist[a] + 1
                    queue.append(b)
        return dist

    def distance(self, a, b, directed=False):
        if a not in self.concepts or b not in self.concepts:
            return None
        return self.distances(a, directed).get(b)

    def prerequisites(self, concept, *, transitive=False):
        if concept not in self.concepts:
            raise ValueError(f"Unknown book concept: {concept}")
        ids = self.distances(concept, True) if transitive else self.requires.get(concept, ())
        return frozenset(ids) - {concept}

    def score(self, prediction: Prediction):
        # Masked endpoints; held-out nodes remain available as path intermediates.
        fit = sorted(prediction.fitness)
        n = prediction.size
        if not n:
            return 0., 0., 0.
        # Unknown endpoints are retained but disconnected; unknown singleton = 0.
        if n == 1:
            cohesion = float(bool(fit))
        else:
            d = (self.distance(a,b) for a,b in combinations(fit,2))
            cohesion = sum(1/x for x in d if x) / (n*(n-1)/2)
        dependence = sum(max((1/d for b in fit if b != a
                              if (d := self.distance(a,b,True))), default=0.)
                         for a in fit) / n
        return cohesion, dependence, .5*(cohesion+dependence)


class BookFold:
    def __init__(self, reference, number):
        self.number = number
        self.fit, self.held = reference.fold(number)
        self.match = reference.loader.match
        self.section_chapter = dict(reference.sections)
        self.graph = BookGraph(self.fit.concepts, self.fit.edges)
        self.by_section = defaultdict(set)
        self.by_chapter = defaultdict(set)
        for cid in self.fit.targets:
            intro = self.fit.concepts[cid].get("introduced") or {}
            if intro.get("chapter"):
                self.by_chapter[intro["chapter"]].add(cid)
            if intro.get("section"):
                self.by_section[intro["section"]].add(cid)

    def target(self, sections):
        sections = tuple(sorted(set(sections)))
        if not sections:
            raise ValueError("Missing planned sections")
        ids, methods = set(), set()
        for section in sections:
            chapter = self.section_chapter.get(section)
            if chapter is None:
                raise ValueError(f"Unknown source section: {section}")
            own = self.by_section.get(section)
            if own:
                ids.update(own)
                methods.add("section")
            else:
                fallback = self.by_chapter.get(chapter)
                if not fallback:
                    raise ValueError(f"No fitness target for {section}")
                ids.update(fallback)
                methods.add("chapter")
        return Target(frozenset(ids), next(iter(methods)) if len(methods)==1 else "mixed", sections)

    @lru_cache(maxsize=16384)
    def _matches(self, keyword):
        return frozenset(self.match([keyword],self.fit)), frozenset(self.match([keyword],self.held))

    def predict(self, keywords):
        fit, neutral, unknown = set(), set(), set()
        for kw in set(str(k).strip() for k in keywords) - {""}:
            f,h = self._matches(kw)
            fit.update(f)
            neutral.update(h)
            if not (f or h):
                unknown.add(kw)
        return Prediction(frozenset(fit),frozenset(neutral),frozenset(unknown))

    def score(self, keywords, target):
        if not target.ids <= self.fit.targets:
            raise ValueError("Target contains non-fitness IDs")
        if target != self.target(target.sections):
            raise ValueError("Target is not the fixed provenance target in this fold")
        pred = self.predict(keywords)
        return f1_score(pred,target), self.graph.score(pred)
