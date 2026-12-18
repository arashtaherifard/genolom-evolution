"""Step54 development integration of fitness sharing and MAP-Elites.

Reuses Step53 target, keyword evidence, operators and deterministic attempt
scheduler. The MAP-Elites archive replaces longevity-based active survival;
non-elites are retained only as history for lineage/component recovery.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import asdict
from copy import deepcopy

from ..evolution.lifecycle import reset_generation_state
from ..evolution.offspring import OffspringIdAllocator
from ..selection.parent_pool import ParentSelectionResult
from .diversity import MapArchive, SharingCandidate, eligible_cells, sharing_weights
from .runner import BookDevelopmentRunner, SPLIT_OPS, matched_schedule

DIVERSITY_VARIANTS={
    "sharing_off":("fitness_sharing",False),
    "sharing_on":("fitness_sharing",True),
    "map_off":("map_elites",False),
    "map_on":("map_elites",True),
}


class DiversityDevelopmentRunner(BookDevelopmentRunner):
    def __init__(self,g0,inputs,fold,config,*,seed,variant):
        if variant not in DIVERSITY_VARIANTS:
            raise ValueError("Unknown diversity development variant")
        method,kw = DIVERSITY_VARIANTS[variant]
        settings=config["m8_step54"]
        if settings["fitness_sharing"]!={"group_by":["planned_section","learningResourceType"],
                 "multi_target_aggregation":"mean_group_size","snapshot":"generation_start_active_population"}:
            raise ValueError("Unexpected sharing configuration")
        if settings["map_elites"]!={"descriptors":["learningResourceType","interactivityLevel"],
                 "quality":"f1_cap","tie_policy":"keep_incumbent",
                 "parent_sampling":"uniform_eligible_occupied_cells_without_replacement",
                 "admission":"immediate_archive","survival":"archive_incumbency_without_longevity",
                 "clock":"retain_generation_maturity_and_participation"}:
            raise ValueError("Unexpected MAP-Elites configuration")
        self.method=method
        self.archive=None
        self.archive_checkpoints=[]
        self.g0_checkpoint=None
        self.sharing_snapshots=[]
        self.sharing_generation=None
        self.current_sharing={}
        # Cap score is the static candidate quality in both methods.
        super().__init__(g0,inputs,fold,config,seed=seed,variant="cap_on" if kw else "cap_off")
        self.variant=variant
        self.g0_checkpoint=deepcopy(self.checkpoints[0])
        if method=="map_elites":
            self.archive=MapArchive()
            for x in self.session.population:
                self._offer(x,0)
            if not self.archive.cells:
                raise ValueError("Initial MAP-Elites archive is empty")
            self._sync_archive_membership()
            self.checkpoints=[]
            self.checkpoint(0)
            self._archive_checkpoint(0)

    def _score_record(self,x,plan,origins,attempt):
        super()._score_record(x,plan,origins,attempt)
        # Step53 static capped F1 remains the quality score in the candidate ledger;
        # actual dynamic parent weights are recorded separately and never rewritten.
        self.records[x.individual_id]["source"]["selection_score_semantics"]=(
            "static_f1_cap_quality_not_parent_sampling_weight")

    def _begin_sharing_generation(self):
        s=self.session
        active=s.active_population
        candidates=[SharingCandidate(x.individual_id,self.plans[x.individual_id].target.sections,
                                     x.genome.learningResourceType,
                                     self.records[x.individual_id]["source"]["f1"]["capped"]) for x in active]
        counts, weights=sharing_weights(candidates)
        for x in active:
            x.micro_fitness=weights[x.individual_id].adjusted
        self.current_sharing=weights
        self.sharing_generation=s.generation+1
        self.sharing_snapshots.append({
            "generation":self.sharing_generation,"active_ids":[x.individual_id for x in active],
            "groups":[{"section":g[0],"resource_type":g[1],"size":n} for g,n in sorted(counts.items())],
            "weights":{i:asdict(w) for i,w in sorted(weights.items())}})

    def _offer(self,x,attempt):
        source=self.records[x.individual_id]["source"]
        return self.archive.offer(lo_id=x.individual_id,genome=x.genome,
                                 capped_f1=source["f1"]["capped"],raw_f1=source["f1"]["raw"],
                                 attempt=attempt,generation=x.generation_created,parents=x.parent_ids)

    def _sync_archive_membership(self):
        active={e.lo_id for e in self.archive.incumbents()}
        for x in self.session.population:
            x.alive=x.individual_id in active
        if {x.individual_id for x in self.session.active_population}!=active:
            raise RuntimeError("Archive and selectable incumbents disagree")

    def _select(self,op):
        if self.method=="fitness_sharing":
            return super()._select(op)
        # Direct, uniform sample over eligible archive cells only. No F1 weighting.
        s=self.session
        items=[]
        for elite in self.archive.incumbents():
            p=s._find(elite.lo_id,include_pending=False)
            if op in SPLIT_OPS and p.created_by!=SPLIT_OPS[op][0]:
                continue
            if s.eligibility(p.individual_id,operator=op)["eligible"]:
                items.append(p)
        n=len(items)
        count=2 if op in ("crossover","fusion") else (
              self.config["genome_evolution"]["composition_parent_count"] if op=="composition" else 1)
        ids=tuple(p.individual_id for p in items)
        selected=self.archive.sample(ids,count,s.evolution_rng)
        # Step53 attempt ledger performs weighted-probability bookkeeping. Unit
        # weights explicitly represent the uniform distribution, not F1 quality.
        weights={i:1.0 for i in ids}
        probs={i:1/n for i in ids}
        return ParentSelectionResult(op,"uniform_eligible_occupied_cells",ids,ids,selected,weights,probs)

    def attempt(self,slot,global_attempt):
        if self.method=="fitness_sharing" and self.sharing_generation!=self.session.generation+1:
            self._begin_sharing_generation()
        if self.method=="map_elites":
            before={e.lo_id:e.cell for e in self.archive.incumbents()}
        super().attempt(slot,global_attempt)
        row=self.attempts[-1]
        if self.method=="fitness_sharing":
            if row["selection"]:
                row["selection"]["basis"]="generation_snapshot_f1_cap_divided_by_mean_group_size"
                for draw in row["selection"]["draws"]:
                    w=self.current_sharing[draw["id"]]
                    if draw["score"]!=w.adjusted:
                        raise RuntimeError("Sharing selection weight diverged from frozen snapshot")
                    draw["capped_f1"]=w.quality
                    draw["mean_group_size"]=w.mean_size
            return
        row["archive_occupied_before"]=len(before)
        if row["selection"]:
            row["selection"]["basis"]="uniform_eligible_occupied_cells"
            for draw in row["selection"]["draws"]:
                if draw["id"] not in before or draw["score"]!=1.0:
                    raise RuntimeError("MAP-Elites selected a non-incumbent or weighted parent")
                draw["cell"]=before[draw["id"]]
                draw["capped_f1"]=self.records[draw["id"]]["source"]["f1"]["capped"]
        # All staged children already passed Step53 target/provenance validation.
        # Offer each immediately; valid but losing candidates remain historical.
        s=self.session
        if set(s.pending_offspring)!=set(row["children"]):
            raise RuntimeError("Unexpected MAP-Elites pending candidate set")
        decisions=[]
        for i in row["children"]:
            child=s.pending_offspring.pop(i)
            decision=self._offer(child,global_attempt)
            decisions.append(decision)
            s.population.append(child)
        self._sync_archive_membership()
        row["archive_decisions"]=decisions
        row["archive_occupied_after"]=len(self.archive.cells)
        if decisions:
            row["status"]="valid_candidate_evaluated"

    def _archive_checkpoint(self,attempts):
        elites=self.archive.incumbents()
        self.archive_checkpoints.append({"attempts":attempts,"generation":self.session.generation,
            "occupied_cells":len(elites),"eligible_cells":len(eligible_cells()),
            "occupancy_fraction":len(elites)/len(eligible_cells()),
            "mean_capped_f1":sum(x.capped_f1 for x in elites)/len(elites),
            "best_capped_f1":max(x.capped_f1 for x in elites),
            "incumbents":[asdict(x) for x in elites]})

    def _archive_end_generation(self):
        """Keep generation counters/eligibility; archive, not perish, sets survival."""
        s=self.session
        if s.pending_offspring:
            raise RuntimeError("MAP-Elites failed immediate admission")
        completed=s.generation+1
        # Age only earlier-generation incumbents, matching legacy timing.
        for x in s.active_population:
            if x.generation_created<completed:
                x.age+=1
        s.generation=completed
        reset_generation_state(s.population)
        s.successful_parent_participations.clear()
        s.allocator=OffspringIdAllocator(completed+1)
        self._sync_archive_membership()

    def run(self,*,generations=5,per_generation=100):
        if self.method=="fitness_sharing":
            result=super().run(generations=generations,per_generation=per_generation)
            result["selection_mode"]="fitness_sharing"
            result["sharing_snapshots"]=len(self.sharing_snapshots)
            result["selection_population"]="legacy_active_population"
            ids=self.checkpoints[-1]["active_ids"]
            flagged=sum(self.records[i]["source"]["provenance_inherited"] for i in ids)
            result["final_active_s3_count"]=flagged
            result["final_active_s3_share"]=flagged/len(ids) if ids else None
            return result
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
                self._archive_end_generation()
                self.checkpoint(i)
                self._archive_checkpoint(i)
        children=[r for r in self.records.values() if r["generation_created"]>0]
        if len(children)!=sum(len(r["children"]) for r in self.attempts):
            raise RuntimeError("MAP-Elites candidate count inconsistent")
        if len(self.attempts)!=total or any(not r["status"] for r in self.attempts):
            raise RuntimeError("Attempt budget not fully accounted")
        if len(self.archive.seen)!=len(self.records):
            raise RuntimeError("Archive offer/candidate accounting differs")
        s3=sum(r["source"]["provenance_inherited"] for r in children)
        kw=[r for r in self.attempts if r["operator"]=="keyword_mutation"]
        accepted=[e for e in self.archive.history if e["attempt"]>0 and e["accepted"]]
        arc=self.archive_checkpoints[-1]
        final_ids=self.checkpoints[-1]["active_ids"]
        final_s3=sum(self.records[i]["source"]["provenance_inherited"] for i in final_ids)
        return {"status":"DEVELOPMENT_ONLY_NOT_COMPARATIVE_RESULTS","variant":self.variant,"fold":self.fold.number,
                "seed":self.seed,"selection_mode":"map_elites","keyword_mutation_enabled":self.kw_on,
                "requested_attempts":total,"completed_attempts":len(self.attempts),
                "g0_count":self.g0_checkpoint["active_count"],"g0_archive_cells":self.archive_checkpoints[0]["occupied_cells"],
                "children":len(children),"children_by_operator":dict(Counter(r["operator"] for r in children)),
                "slot_counts":dict(Counter(schedule)),"attempt_status_counts":dict(Counter(r["status"] for r in self.attempts)),
                "keyword_attempts":len(kw),"keyword_children":sum(len(r["children"]) for r in kw),
                "keyword_actions":dict(Counter((r["operator_detail"] or {}).get("action") or "none" for r in kw)),
                "archive_accepted_children":len(accepted),"archive_rejected_children":len(children)-len(accepted),
                "archive_outcomes":dict(Counter(e["outcome"] for e in self.archive.history if e["attempt"]>0)),
                "archive_final":{k:v for k,v in arc.items() if k!="incumbents"},
                "s3_flagged_children":s3,"s3_flagged_share":s3/len(children) if children else None,
                "s3_escalation_required":bool(children and s3/len(children)>.2),
                "selection_population":"current_archive_incumbents",
                "final_active_s3_count":final_s3,"final_active_s3_share":final_s3/len(final_ids),
                "final_checkpoint":{k:v for k,v in self.checkpoints[-1].items() if k!="active_ids"}}
