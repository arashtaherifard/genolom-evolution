"""Development controls: no fitness-based parent selection, matched raw-F1 sensitivity."""
from __future__ import annotations

from ..selection.parent_pool import ParentSelectionResult
from .runner import BookDevelopmentRunner, SPLIT_OPS

UNIFORM_VARIANTS={"uniform_off":False,"uniform_on":True}
CONTROL_VARIANTS=("cap_off","cap_on","raw_off",*UNIFORM_VARIANTS)

def uniform_parent_draw(ids,count,rng):
    """Stable order independent of scores; same no-replacement draw cadence as legacy."""
    remaining=sorted(ids)
    if len(remaining)!=len(set(remaining)):
        raise ValueError("Duplicate eligible parent")
    if not remaining:
        raise ValueError("No eligible parents for uniform control")
    if count<1 or count>len(remaining):
        raise ValueError("Requested more distinct parents than eligible individuals.")
    selected=[]
    for _ in range(count):
        j=rng.choices(range(len(remaining)),weights=[1.0]*len(remaining),k=1)[0]
        selected.append(remaining.pop(j))
    return tuple(selected)


class UniformControlRunner(BookDevelopmentRunner):
    """All valid children are admitted; only parent weighting/order changes.

    Legacy longevity is intentionally retained to isolate the effect of parent
    selection. This is not a no-mortality accumulation experiment.
    """
    def __init__(self,g0,inputs,fold,config,*,seed,variant):
        if variant not in UNIFORM_VARIANTS:
            raise ValueError("Unknown uniform control")
        settings=config["m8_step56"]
        if settings["uniform_control"]!={"parent_sampling":"uniform_eligible_sorted_ids_without_replacement",
                 "offspring_admission":"all_valid_at_generation_end","survival":"unchanged_legacy_longevity"}:
            raise ValueError("Unexpected uniform-control protocol")
        super().__init__(g0,inputs,fold,config,seed=seed,
                         variant="cap_on" if UNIFORM_VARIANTS[variant] else "cap_off")
        self.variant=variant
        self.fit_mode="uniform"

    def _score_record(self,x,plan,origins,attempt):
        # Base runner calculates all scientific metrics with original scorer.
        # Only the actual selection field is overridden. Even zero-F1 LOs
        # get unit selection weight. Score is never used to rank candidates.
        mode=self.fit_mode
        self.fit_mode="f1_cap"
        try:
            super()._score_record(x,plan,origins,attempt)
        finally:
            self.fit_mode=mode
        x.micro_fitness=1.0
        data=self.records[x.individual_id]["source"]
        data["selection_score"]=1.0
        data["selection_mode"]="uniform"
        data["selection_score_semantics"]="constant_unit_weight_not_fitness"

    def _select(self,op):
        s=self.session
        ids=tuple(sorted(x.individual_id for x in s.active_population
                    if (op not in SPLIT_OPS or x.created_by==SPLIT_OPS[op][0])
                    and s.eligibility(x.individual_id,operator=op)["eligible"]))
        count=2 if op in ("crossover","fusion") else (
            self.config["genome_evolution"]["composition_parent_count"] if op=="composition" else 1)
        selected=uniform_parent_draw(ids,count,s.evolution_rng)
        weights={i:1.0 for i in ids}
        probabilities={i:1/len(ids) for i in ids}
        return ParentSelectionResult(op,"uniform_eligible_ids",ids,ids,selected,weights,probabilities)

    def attempt(self,slot,global_attempt):
        super().attempt(slot,global_attempt)
        selection=self.attempts[-1]["selection"]
        if selection:
            selection["basis"]="uniform_eligible_sorted_ids"
            for j,d in enumerate(selection["draws"]):
                if d["score"]!=1.0 or d["conditional_probability"]!=1/(selection["eligible_count"]-j):
                    raise RuntimeError("Uniform parent probability mismatch")
                d["measured_capped_f1"]=self.records[d["id"]]["source"]["f1"]["capped"]

    def run(self,*,generations=5,per_generation=100):
        summary=super().run(generations=generations,per_generation=per_generation)
        for cp in self.checkpoints:
            # At every checkpoint all children born during that generation
            # must be included (some can perish at subsequent boundaries).
            born={i for i,r in self.records.items()
                  if r["generation_created"]==cp["generation"]}
            if not born<=set(cp["active_ids"]):
                raise RuntimeError("Uniform control valid offspring not admitted")
        summary.update({"selection_mode":"uniform","parent_selection":"uniform_eligible_sorted_ids",
                        "survival":"unchanged_legacy_longevity",
                        "offspring_admission":"all_valid_at_generation_end"})
        return summary
