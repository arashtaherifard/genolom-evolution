"""Provenance sidecar for the existing chapter-1 engine.

This is source-unit reconstruction, not per-source-gene instrumentation.
All derived children are conservatively flagged S3, even where an old
component snapshot allows the original source unit to be recovered.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path

from .reference import G0_SHA, REFERENCE_SHA, sha, verified_bytes


@dataclass(frozen=True)
class Trace:
    roots: tuple[str, ...]
    planned_sections: tuple[str, ...]
    realized_sections: tuple[str, ...]
    provenance_inherited: bool
    rule: str


class SourceInputs:
    def __init__(self, path: Path):
        path = Path(path)
        name = "source_keyword_pools_PROPOSED.json"
        self.data = json.loads(verified_bytes(path/name, REFERENCE_SHA[name]))
        name = "g0_source_mapping_PROPOSED.csv"
        rows = list(csv.DictReader(verified_bytes(path/name, REFERENCE_SHA[name]).decode().splitlines()))
        self.rows = {r["lo_id"]:r for r in rows}
        self.roots = self.data["per_lo"]
        self.pools = self.data["section_pools"]
        if len(rows) != 298 or len(self.rows) != 298 or self.rows.keys() != self.roots.keys():
            raise ValueError("Invalid source map size or identifiers")
        if self.data["dataset_sha256"] != G0_SHA:
            raise ValueError("Pool not bound to G0")
        for bucket, pool in self.pools.items():
            members = {i for i,v in self.roots.items() if v["source_bucket_proposed"] == bucket}
            expected = sorted({k for i in members for k in self.roots[i]["keywords"]})
            digest = sha((json.dumps(expected,ensure_ascii=False,separators=(",",":"))+"\n").encode())
            if (not members or set(pool["source_lo_ids"]) != members or pool["keywords"] != expected
                    or pool["keyword_pool_sha256"] != digest):
                raise ValueError(f"Invalid source pool {bucket}")
        for lo, r in self.rows.items():
            bucket = r["source_bucket_proposed"]
            if self.roots[lo]["source_bucket_proposed"] != bucket or bucket not in self.pools:
                raise ValueError(f"Inconsistent source bucket for {lo}")

    def verify_g0(self, dataset, individuals):
        verified_bytes(Path(dataset), G0_SHA)
        if len(individuals) != 298 or {x.individual_id for x in individuals} != self.roots.keys():
            raise ValueError("G0 identifiers do not agree with frozen inputs")
        for x in individuals:
            r = self.roots[x.individual_id]
            row = self.rows[x.individual_id]
            if (str(x.source_row_id) != row["source_row_id"] or
                    sha(x.content.encode()) != r["source_text_sha256"] or
                    tuple(r["keywords"][:7]) != x.genome.keywords or
                    x.content_status != "accepted"):
                raise ValueError(f"Invalid G0 provenance: {x.individual_id}")


class TraceStore:
    def __init__(self, inputs: SourceInputs):
        self.inputs = inputs
        self.traces: dict[str,Trace] = {}
        self.parents: dict[str,tuple[str,...]] = {}
        self.operators: dict[str,str] = {}

    def _record(self, lo, trace, parents, op):
        if lo in self.traces:
            raise ValueError(f"Duplicate trace: {lo}")
        self.traces[lo] = trace
        self.parents[lo] = tuple(parents)
        self.operators[lo] = op
        return trace

    def seed(self, x):
        r = self.inputs.roots.get(x.individual_id)
        if r is None or sha(x.content.encode()) != r["source_text_sha256"]:
            raise ValueError(f"Unknown or modified G0 source: {x.individual_id}")
        b = r["source_bucket_proposed"]
        return self._record(x.individual_id,Trace((x.individual_id,), (b,), (b,),
                            False,"archived_g0_source_row"),(), "initial_population")

    def child(self, x):
        parents = tuple(x.parent_ids)
        if not parents or any(p not in self.traces for p in parents):
            raise ValueError(f"Unknown direct parent: {x.individual_id}")
        if x.content_status != "unrealized" or x.content or x.realized_genome is not None:
            raise ValueError("Step52 is restricted to genome-only offspring")
        op = x.created_by
        if op in ("mutation","keyword_mutation","crossover"):
            source = x.extra.get("source_parent_id")
            if source not in parents:
                raise ValueError(f"Invalid base parent: {x.individual_id}")
            sources = (source,)
            rule = "base_parent_source_units_s3"
        elif op in ("fusion","composition"):
            if len(set(parents)) < 2:
                raise ValueError("Structural combination needs distinct parents")
            sources = parents
            rule = "union_parent_source_units_s3"
        elif op in ("defusion","decomposition"):
            parent_op, key = (("fusion","recovered_source_parent_id") if op=="defusion"
                              else ("composition","original_source_parent_id"))
            if len(parents)!=1 or self.operators[parents[0]] != parent_op:
                raise ValueError(f"Invalid structural parent for {op}")
            chosen = x.extra.get(key)
            if chosen not in self.parents[parents[0]]:
                raise ValueError(f"Invalid original component for {op}")
            sources = (chosen,)
            rule = "recovered_component_source_units_s3"
        else:
            raise ValueError(f"Unknown operator {op}")
        roots = tuple(sorted({r for p in sources for r in self.traces[p].roots}))
        sections = tuple(sorted({self.inputs.roots[r]["source_bucket_proposed"] for r in roots}))
        if not roots or not sections:
            raise ValueError(f"No source units: {x.individual_id}")
        return self._record(x.individual_id,Trace(roots,sections,(),True,rule),parents,op)

    def pool(self, x):
        trace = self.traces[x.individual_id]
        archived = self.inputs.roots.get(x.individual_id)
        if (archived and x.content_status == "accepted" and x.content and
                sha(x.content.encode()) == archived["source_text_sha256"]):
            return tuple(archived["keywords"]), "content_verified"
        # This cached pool is grounded in planned sources, not in generated content.
        return tuple(sorted({kw for b in trace.planned_sections for kw in self.inputs.pools[b]["keywords"]})), "source_grounded"
