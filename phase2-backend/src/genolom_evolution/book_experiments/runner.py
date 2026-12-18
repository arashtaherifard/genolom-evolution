"""Step 53 development-only integration. No change to historical engine paths.

The six original operations are delegated to PriorityEvolutionSession. A
separate matched-slot scheduler, provenance admission and new source-keyword
operation are intentionally isolated. S3 remains conservatively flagged.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
import math
import json
import random

from ..evolution.lifecycle import LongevityPolicy, initialize_longevity
from ..evolution.offspring import create_offspring
from ..evolution.rates import rate_trigger
from ..evolution.session import PriorityEvolutionSession
from ..experiments.seeding import derive_event_seed
from ..models.genome_roles import TargetGenome
from ..selection.parent_pool import select_parents
from ..tracking.events import EvolutionEvent
from ..validation.genome_validator import validate_genome
from .mutation import propose
from .provenance import TraceStore
from .reference import sha
from .scoring import Target

VARIANTS = {
    "graph_off": ("book_graph", False),
    "graph_on": ("book_graph", True),
    "cap_off": ("f1_cap", False),
    "cap_on": ("f1_cap", True),
    "raw_off": ("f1_raw", False),  # development sensitivity only
}
LEGACY_WEIGHTS = {"mutation": .35, "crossover": .35, "fusion": .10,
                  "defusion": .05, "composition": .10, "decomposition": .05}
SPLIT_OPS = {"defusion": ("fusion", "recovered_source_parent_id"),
             "decomposition": ("composition", "original_source_parent_id")}


@dataclass(frozen=True)
class Planned:
    roots: tuple[str, ...]
    target: Target


@dataclass(frozen=True)
class Evidence:
    origin: str
    introduced_lo: str
    evidence_source_lo_ids: tuple[str, ...]


def matched_schedule(seed, attempts, *, probability=.05):
    """Fixed slot sequence independent of fold, selection, and operator outcomes."""
    if not 0 <= probability < 1 or attempts < 1:
        raise ValueError("Invalid schedule parameters")
    rng = random.Random(derive_event_seed(seed, 0, "schedule", "m8", "matched_slots"))
    names = tuple(LEGACY_WEIGHTS) + ("keyword_slot",)
    weights = tuple(w*(1-probability) for w in LEGACY_WEIGHTS.values()) + (probability,)
    return tuple(rng.choices(names, weights=weights, k=attempts))


class BookDevelopmentRunner:
    def __init__(self, g0, inputs, fold, config, *, seed, variant):
        if variant not in VARIANTS:
            raise ValueError("Unknown development variant")
        if config["project"]["protocol_status"] != "development_only_pending_s3_and_design_freeze":
            raise ValueError("Development-only configuration required")
        if not config["evolution"]["genome_only_mode"] or config["content"]["enabled"]:
            raise ValueError("Content generation must remain disabled")
        if config["evolution"]["convergence"]["enabled"]:
            raise ValueError("Convergence stopping is not allowed in fixed-budget development")
        if config["genome_evolution"]["operator_weights"] != LEGACY_WEIGHTS:
            raise ValueError("Unexpected legacy operator weights")
        if config["selection"]["strategy"] != "fitness_proportionate":
            raise ValueError("Expected fitness-proportionate development selection")
        settings = config["m8_step53"]
        if (settings["composition_keywords"] != "ordered_union_of_component_keywords"
                or settings["source_policy"] != "proposed_source_units_s3"
                or settings["keyword_slot_probability"] != .05
                or settings["max_total_attempts"] != 500):
            raise ValueError("Unexpected draft Step53 protocol settings")
        self.fit_mode, self.kw_on = VARIANTS[variant]
        self.variant, self.seed, self.fold = variant, seed, fold
        self.config = deepcopy(config)
        self.trace = TraceStore(inputs)
        self.origins = {}
        self.plans = {}
        self.records = {}
        self.attempts = []
        self.checkpoints = []
        self.session = PriorityEvolutionSession(deepcopy(g0), self.config, seed=seed)
        l = config["evolution"]["longevity"]
        p = LongevityPolicy(float(l["initial_chance"]), float(l["reproduction_reward"]),
                             float(l["inactivity_penalty"]), float(config["evolution"]["perish"]["threshold"]))
        initialize_longevity(self.session.population, p)
        for x in self.session.population:
            tr = self.trace.seed(x)
            origin = {kw: (Evidence("population_zero", x.individual_id, (x.individual_id,)),)
                      for kw in x.genome.keywords}
            self._score_record(x, Planned(tr.roots, fold.target(tr.planned_sections)), origin, 0)
        if not self.session.active_population:
            raise ValueError("No G0 selection population")
        self.checkpoint(0)

    def plan(self, source_ids):
        """Freeze child roots and T before the operator runs, independent of keywords."""
        roots = tuple(sorted({r for i in source_ids for r in self.trace.traces[i].roots}))
        sections = tuple(sorted({self.trace.inputs.roots[r]["source_bucket_proposed"] for r in roots}))
        return Planned(roots, self.fold.target(sections))

    def preplan(self, operator, parent_ids):
        if operator in ("mutation", "keyword_mutation"):
            return {parent_ids[0]: self.plan(parent_ids)}
        if operator == "crossover":
            # The existing operator consumes rate draw THEN chooses its base parent.
            # Replay those two draws on a cloned RNG without advancing actual state.
            probe = random.Random()
            probe.setstate(self.session.evolution_rng.getstate())
            rate_trigger(self.config["evolution"]["crossover"]["rate"], probe)
            base = probe.choice(parent_ids)
            return {base: self.plan((base,))}
        if operator in ("fusion", "composition"):
            return {"union": self.plan(parent_ids)}
        if operator in SPLIT_OPS:
            source = parent_ids[0]
            expected, _ = SPLIT_OPS[operator]
            if self.trace.operators[source] != expected:
                raise RuntimeError("Structural source is not the expected operator")
            return {p: self.plan((p,)) for p in self.trace.parents[source]}
        raise RuntimeError(f"No preplan for {operator}")

    def _score_record(self, x, plan, origins, attempt):
        if set(x.genome.keywords) != set(origins) or any(not v for v in origins.values()):
            raise RuntimeError(f"Missing keyword evidence: {x.individual_id}")
        if len(set(x.genome.keywords)) != len(x.genome.keywords):
            raise RuntimeError("Nonunique raw keywords")
        if validate_genome(x.genome):
            raise RuntimeError(f"Invalid candidate admitted by underlying engine: {x.individual_id}")
        if x.generation_created > 0 and (x.content or x.realized_genome is not None
                                         or x.content_status != "unrealized" or x.target_genome != x.genome):
            raise RuntimeError(f"Not a genome-only candidate: {x.individual_id}")
        tr = self.trace.traces[x.individual_id]
        if tr.roots != plan.roots or tr.planned_sections != plan.target.sections:
            raise RuntimeError("Predeclared target does not agree with structural source")
        f, (coh, dep, graph) = self.fold.score(x.genome.keywords, plan.target)
        score = {"book_graph": graph, "f1_cap": f.capped, "f1_raw": f.raw}[self.fit_mode]
        if not all(math.isfinite(z) and 0 <= z <= 1 for z in (coh,dep,graph,score,f.raw,f.capped)):
            raise RuntimeError("Non-finite or out-of-range score")
        x.cohesion, x.dependence, x.micro_fitness = coh, dep, score
        self.plans[x.individual_id] = plan
        self.origins[x.individual_id] = origins
        origin_json = {k: [asdict(e) for e in v] for k,v in sorted(origins.items())}
        payload = {
            "fold": self.fold.number, "planned_sections": tr.planned_sections,
            "realized_sections": tr.realized_sections, "source_roots": tr.roots,
            "provenance_inherited": tr.provenance_inherited, "provenance_rule": tr.rule,
            "target_source": plan.target.source, "target_size": len(plan.target.ids),
            "target_ids": sorted(plan.target.ids), "f1": asdict(f),
            "book_graph_fitness": graph, "cohesion": coh, "dependence": dep,
            "selection_score": score, "selection_mode": self.fit_mode,
            "keyword_origins": origin_json,
        }
        x.extra["m8_development"] = payload
        self.records[x.individual_id] = {
            "lo_id": x.individual_id, "generation_created": x.generation_created,
            "birth_attempt": attempt, "operator": x.created_by, "parent_ids": x.parent_ids,
            "genome": x.genome.to_dict(), "content_status": x.content_status,
            "composition_keyword_policy": x.extra.get("m8_composition_keyword_policy"),
            "source": payload,
        }

    def _source_keyword_edit(self, parent_id, plan):
        session = self.session
        p = session._find(parent_id, include_pending=False)
        if not session.eligibility(parent_id,operator="keyword_mutation")["eligible"]:
            raise RuntimeError("Selected keyword parent unexpectedly ineligible")
        if self.plans[parent_id] != plan:
            raise RuntimeError("Keyword target changed before mutation")
        pool, origin = self.trace.pool(p)
        # No targets, scores, fold, or ontology are passed to propose().
        proposal = propose(p.genome.keywords, pool, origin, session.evolution_rng)
        p.generation_participations += 1
        detail = {**asdict(proposal), "pool_origin": origin, "pool_size": len(pool),
                  "parent_keywords": p.genome.keywords, "parent_id": parent_id,
                  "pool_sha256": sha((json.dumps(sorted(set(pool)),ensure_ascii=False,separators=(",",":"))+"\n").encode())}
        if proposal.failure:
            session.lineage.record(EvolutionEvent("m8_source_keyword_failed",session.generation+1,
                                                  parent_ids=(parent_id,),payload=detail))
            return detail
        g = replace(p.genome, keywords=proposal.keywords)
        if validate_genome(g):
            raise RuntimeError("Keyword-only edit unexpectedly invalid")
        child = create_offspring(allocator=session.allocator,generation=session.generation+1,
                                 parent_ids=(parent_id,),created_by="keyword_mutation",
                                 target_genome=g,content="",content_status="unrealized",
                                 source_type=p.source_type,source_page=p.source_page,source_row_id=p.source_row_id,
                                 use_target_as_current_genome=True)
        child.extra["source_parent_id"] = parent_id
        child.extra["m8_source_keyword_mutation"] = detail
        session.pending_offspring[child.individual_id] = child
        session._record_genome_success((parent_id,))
        session.lineage.record(EvolutionEvent("m8_source_keyword_mutation",session.generation+1,
                                              individual_ids=(child.individual_id,),parent_ids=(parent_id,),
                                              payload=detail))
        return detail

    def _admit(self, child, plans, attempt):
        op = child.created_by
        if op in ("mutation", "crossover", "keyword_mutation"):
            ids = (child.extra["source_parent_id"],)
            key = ids[0]
        elif op in ("fusion","composition"):
            ids = child.parent_ids
            key = "union"
        elif op in SPLIT_OPS:
            key = child.extra[SPLIT_OPS[op][1]]
            ids = (key,)
        else:
            raise RuntimeError(f"Unexpected child operation: {op}")
        if key not in plans:
            raise RuntimeError("Operator chose a source not predeclared before generation")
        plan = plans[key]
        tr = self.trace.child(child)
        if tr.roots != plan.roots or tr.planned_sections != plan.target.sections:
            raise RuntimeError("Provenance failed pre-admission consistency check")
        # Draft new composition representation; original component snapshots and old
        # first-component container stay in the legacy composition payload unchanged.
        if op == "composition":
            keys = tuple(dict.fromkeys(k for p in ids for k in self.session._find(p,include_pending=False).genome.keywords))
            child.genome = replace(child.genome,keywords=keys)
            child.target_genome = TargetGenome(child.genome)
            child.extra["m8_composition_keyword_policy"] = "ordered_union_of_component_keywords"
        keys = child.genome.keywords
        parent_evidence = defaultdict(set)
        for p in ids:
            for kw, items in self.origins[p].items():
                parent_evidence[kw].update(items)
        # All existing six operators preserve or combine keywords; splits recover
        # the historical component. A new string from any other path is an error.
        if op == "keyword_mutation":
            d = child.extra["m8_source_keyword_mutation"]
            added = d["added"]
            if added is not None:
                if d["added_origin"] == "content_verified":
                    evidence_ids = (ids[0],)
                elif d["added_origin"] == "source_grounded":
                    evidence_ids = tuple(sorted({i for b in tr.planned_sections
                                               for i in self.trace.inputs.pools[b]["source_lo_ids"]
                                               if added in self.trace.inputs.roots[i]["keywords"]}))
                else:
                    raise RuntimeError("Missing new keyword origin")
                if not evidence_ids or added in parent_evidence:
                    raise RuntimeError("New keyword has invalid source evidence")
                parent_evidence[added].add(Evidence(d["added_origin"],child.individual_id,evidence_ids))
        if not set(keys) <= parent_evidence.keys():
            raise RuntimeError("Unexpected keyword introduced outside the source mutation")
        if op in ("mutation","crossover","defusion","decomposition") and keys != self.session._find(ids[0]).genome.keywords:
            raise RuntimeError("Recovered or base-parent keywords changed")
        if op == "fusion" and set(keys) != set(parent_evidence):
            raise RuntimeError("Fusion keyword set is not parent union")
        origins = {k: tuple(sorted(parent_evidence[k],
                         key=lambda e:(e.origin,e.introduced_lo,e.evidence_source_lo_ids))) for k in keys}
        self._score_record(child,plan,origins,attempt)

    def _select(self, op):
        s=self.session
        candidates = s.active_population
        if op in SPLIT_OPS:
            candidates = [x for x in candidates if x.created_by == SPLIT_OPS[op][0]]
        count = (2 if op in ("fusion","crossover") else
                 self.config["genome_evolution"]["composition_parent_count"] if op=="composition" else 1)
        e = self.config["evolution"]
        return select_parents(candidates,operator=op,count=count,rng=s.evolution_rng,
                              strategy="fitness_proportionate",maturity_age=e["maturity_age"],
                              max_parent_participations_per_generation=e["max_parent_participations_per_generation"],
                              repeated_parent_selection=self.config["selection"].get("repeated_parent_selection",True))

    def attempt(self, slot, global_attempt):
        s=self.session
        generation=s.generation+1
        op=("keyword_mutation" if self.kw_on else "noop") if slot=="keyword_slot" else slot
        row={"attempt":global_attempt,"generation":generation,"slot":slot,"operator":op,
             "status":None,"reason":None,"parent_ids":[],"children":[],"plans":{},
             "selection":None,"operator_detail":None}
        self.attempts.append(row)
        if op=="noop":
            row["status"]="noop_control"
            return
        # Independent event RNG: same run seed/attempt/slot across variants. The
        # selected candidate set and hence choices can differ; schedule cannot.
        event_seed=derive_event_seed(self.seed,generation,str(global_attempt),slot,"m8_operator")
        s.evolution_rng.seed(event_seed)
        row["event_seed"]=event_seed
        try:
            selection=self._select(op)
        except ValueError as exc:
            if not str(exc).startswith(("No eligible parents","Requested more distinct parents")):
                raise
            row["status"],row["reason"]="unavailable",str(exc)
            return
        parents=selection.selected_ids
        row["parent_ids"]=parents
        total=sum(selection.fitnesses.values())
        remaining=dict(selection.fitnesses)
        draws=[]
        for p in parents:
            w=remaining[p]
            subtotal=sum(remaining.values())
            draws.append({"id":p,"score":w,"conditional_probability":w/subtotal if subtotal>0 else 1/len(remaining)})
            del remaining[p]
        row["selection"]={"eligible_count":len(selection.eligible_ids),"fitness_sum":total,
                           "draws":draws,"uniform_fallback":total<=0}
        plans=self.preplan(op,parents)
        row["plans"]={k:{"roots":v.roots,"sections":v.target.sections,"target_ids":sorted(v.target.ids),
                         "target_source":v.target.source} for k,v in plans.items()}
        before=set(s.pending_offspring)
        try:
            if op=="keyword_mutation":
                detail=self._source_keyword_edit(parents[0],plans[parents[0]])
            elif op=="fusion":
                binary=s.evolution_rng.choice(self.config["genome_evolution"]["fusion_binary_operators"])
                result=s.apply_fusion(*parents,binary_operator=binary)
                detail=result.operator_result
            elif op=="composition":
                detail=s.apply_composition(parents).operator_result
            else:
                detail=getattr(s,"apply_"+op)(*parents).operator_result
        except ValueError as exc:
            # Expected structural incompatibility is a consumed attempt. Integrity
            # errors, partial staging and all unknown failures abort the whole run.
            if (not str(exc).startswith(("Composition Matrix (Proposal Figure 15)",
                                        "Fusion threshold does not allow",
                                        "Defusion threshold does not allow"))
                    or set(s.pending_offspring)!=before):
                raise
            row["status"],row["reason"]="rejected",str(exc)
            return
        if op=="keyword_mutation":
            row["operator_detail"]=detail
        else:
            row["operator_detail"]={k:detail[k] for k in ("reason","reasons","binary_operator","rate_draw",
                                                            "applied","success","base_parent_id","validation_issues")
                                    if k in detail}
        children=[x for k,x in s.pending_offspring.items() if k not in before]
        if not children:
            row["status"]="no_offspring"
            row["reason"]=detail.get("failure") or detail.get("reason") or "legacy_operator_no_offspring"
            return
        for child in children:
            if child.created_by != op or set(child.parent_ids) != set(parents):
                raise RuntimeError("Legacy operator emitted unexpected parent or operation")
            self._admit(child,plans,global_attempt)
        row["children"]=[x.individual_id for x in children]
        row["status"]="admitted_pending_generation"

    def checkpoint(self, total_attempts):
        active=self.session.active_population
        ids=[x.individual_id for x in active]
        fit=[self.records[i]["source"] for i in ids]
        def mean(values):
            return sum(values)/len(values) if values else None
        fit_coverage=set()
        for x in active:
            fit_coverage.update(self.fold.predict(x.genome.keywords).fitness)
        # Held-out outcomes are not evaluated in development runner.
        groups={}
        for source in ("section","chapter","mixed"):
            records=[r for r in fit if r["target_source"]==source]
            g0_ids={i for i,c in self.records.items() if c["generation_created"]==0 and c["source"]["target_source"]==source}
            surviving=len(g0_ids & set(ids))
            groups[source]={"count":len(records),"share":len(records)/len(active) if active else None,
                            "mean_raw_f1":mean([r["f1"]["raw"] for r in records]),
                            "g0_initial_count":len(g0_ids),"g0_surviving_count":surviving,
                            "g0_survival_rate":surviving/len(g0_ids) if g0_ids else None}
        signatures={x.genome.signature() for x in active}
        self.checkpoints.append({"attempts":total_attempts,"generation":self.session.generation,
                                 "active_count":len(active),"unique_genomes":len(signatures),
                                 "unique_genome_share":len(signatures)/len(active) if active else None,
                                 "mean_raw_f1":mean([r["f1"]["raw"] for r in fit]),
                                 "mean_capped_f1":mean([r["f1"]["capped"] for r in fit]),
                                 "mean_book_graph_fitness":mean([r["book_graph_fitness"] for r in fit]),
                                 "fitness_fold_coverage":len(fit_coverage)/len(self.fold.fit.targets),
                                 "target_source_groups":groups,"active_ids":ids})

    def run(self, *, generations=5, per_generation=100):
        if self.attempts:
            raise RuntimeError("Development runner is single-use")
        total=generations*per_generation
        settings=self.config["m8_step53"]
        if not 1<=total<=settings["max_total_attempts"] or generations<1 or per_generation<1:
            raise ValueError("Development run must use 1–500 attempts")
        schedule=matched_schedule(self.seed,total,probability=settings["keyword_slot_probability"])
        for i,slot in enumerate(schedule,1):
            self.attempt(slot,i)
            if i%per_generation==0:
                pending=set(self.session.pending_offspring)
                if not pending<=self.records.keys():
                    raise RuntimeError("Unscored candidate pending admission")
                result=self.session.end_generation()
                if result["admitted_offspring_count"]!=len(pending):
                    raise RuntimeError("Unexpected generation admission count")
                self.checkpoint(i)
        children=[r for r in self.records.values() if r["generation_created"]>0]
        if len(children)!=sum(len(r["children"]) for r in self.attempts):
            raise RuntimeError("Attempt ledger / offspring count mismatch")
        if len(self.attempts)!=total or any(not r["status"] for r in self.attempts):
            raise RuntimeError("Attempt budget not fully accounted")
        s3=sum(r["source"]["provenance_inherited"] for r in children)
        kw=[r for r in self.attempts if r["operator"]=="keyword_mutation"]
        return {"status":"DEVELOPMENT_ONLY_NOT_COMPARATIVE_RESULTS","variant":self.variant,"fold":self.fold.number,
                "seed":self.seed,"selection_mode":self.fit_mode,"keyword_mutation_enabled":self.kw_on,
                "requested_attempts":total,"completed_attempts":len(self.attempts),"g0_count":len(self.checkpoints[0]["active_ids"]),
                "children":len(children),"children_by_operator":dict(Counter(r["operator"] for r in children)),
                "slot_counts":dict(Counter(schedule)),"attempt_status_counts":dict(Counter(r["status"] for r in self.attempts)),
                "keyword_attempts":len(kw),"keyword_children":sum(len(r["children"]) for r in kw),
                "keyword_actions":dict(Counter((r["operator_detail"] or {}).get("action") or "none" for r in kw)),
                "s3_flagged_children":s3,"s3_flagged_share":s3/len(children) if children else None,
                "s3_escalation_required":bool(children and s3/len(children)>.2),
                "final_checkpoint":{k:v for k,v in self.checkpoints[-1].items() if k!="active_ids"}}
