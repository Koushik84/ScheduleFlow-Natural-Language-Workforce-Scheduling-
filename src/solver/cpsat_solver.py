"""Google OR-Tools CP-SAT Solver & MUC Conflict Analyzer."""

import time
from typing import Dict, List, Tuple
from ortools.sat.python import cp_model

from src.usir.models import (
    ConflictExplanation,
    ConstraintRule,
    ScheduleAssignment,
    SolverResult,
    USIRModel,
)


class ScheduleCPSATSolver:
    """Deterministic CP-SAT solver with assumption-based MUC conflict extraction."""

    SHIFT_HOURS = 8

    def solve(self, usir: USIRModel, max_time_seconds: float = 10.0) -> SolverResult:
        t0 = time.perf_counter()
        model = cp_model.CpModel()

        days = usir.days
        shifts = usir.shifts
        resources = usir.resources

        if not resources:
            return SolverResult(
                status="INFEASIBLE",
                solve_time_ms=round((time.perf_counter() - t0) * 1000, 2),
                conflicts=[
                    ConflictExplanation(
                        rule_id="ROSTER_EMPTY",
                        description="No workers exist in this team.",
                        suggestion="Add at least one available worker before solving.",
                    )
                ],
                summary="Infeasible: Team roster has 0 workers.",
            )

        # Binary decision variables: x[r_idx, d_idx, s_idx] in {0, 1}
        x: Dict[Tuple[int, int, int], cp_model.IntVar] = {}
        for r_i in range(len(resources)):
            for d_i in range(len(days)):
                for s_i in range(len(shifts)):
                    x[(r_i, d_i, s_i)] = model.NewBoolVar(f"x_{r_i}_{d_i}_{s_i}")

        # Assumption literal registry for MUC extraction: lit_index -> (rule_id, description, suggestion)
        assumption_meta: Dict[int, Tuple[str, str, str]] = {}

        def add_guarded_rule(rule_id: str, desc: str, suggestion: str) -> cp_model.IntVar:
            lit = model.NewBoolVar(f"assume_{rule_id}_{len(assumption_meta)}")
            model.AddAssumption(lit)
            assumption_meta[lit.Index()] = (rule_id, desc, suggestion)
            return lit

        # 1. Availability & Leave Lock (Hard)
        avail_lit = add_guarded_rule(
            "AVAILABILITY",
            "Unavailable / On-Leave workers and declined slots cannot be scheduled",
            "Mark additional workers Available or clear declined slot locks.",
        )
        for r_i, res in enumerate(resources):
            is_unavailable = res.availability in ("On Leave", "Unavailable")
            for d_i, day_name in enumerate(days):
                for s_i, shift_name in enumerate(shifts):
                    slot_key = f"{day_name}:{shift_name}"
                    morning_block = res.availability == "Partial" and shift_name != "Morning"
                    if is_unavailable or morning_block or slot_key in res.unavailable_slots:
                        model.Add(x[(r_i, d_i, s_i)] == 0).OnlyEnforceIf(avail_lit)

        # 2. Single shift per worker per day (Hard)
        single_lit = add_guarded_rule(
            "SINGLE_SHIFT_DAY",
            "No worker can work more than 1 shift per day",
            "Allow double-shifts or add more staff.",
        )
        for r_i in range(len(resources)):
            for d_i in range(len(days)):
                model.Add(sum(x[(r_i, d_i, s_i)] for s_i in range(len(shifts))) <= 1).OnlyEnforceIf(single_lit)

        # 3. Apply extracted ConstraintRules with individual MUC assumption literals
        min_trust_required = 0.0
        for rule in usir.constraints:
            if rule.rule_type == "min_trust":
                min_trust_required = max(min_trust_required, rule.value)

        if min_trust_required > 0:
            trust_lit = add_guarded_rule(
                "MIN_TRUST",
                f"Require qualified/senior staff with trust_score >= {min_trust_required}",
                "Lower qualification trust threshold or assign senior staff.",
            )
            for r_i, res in enumerate(resources):
                if res.trust_score < min_trust_required:
                    for d_i in range(len(days)):
                        for s_i in range(len(shifts)):
                            model.Add(x[(r_i, d_i, s_i)] == 0).OnlyEnforceIf(trust_lit)

        for rule in usir.constraints:
            if rule.rule_type == "min_coverage":
                req = int(rule.value)
                target_shifts = [shifts.index(rule.shift_name)] if rule.shift_name in shifts else [shifts.index("Evening")]
                lit = add_guarded_rule(
                    rule.rule_id,
                    rule.description,
                    f"Reduce required headcount below {req} or mark more team workers Available.",
                )
                for d_i in range(len(days)):
                    for s_i in target_shifts:
                        model.Add(
                            sum(x[(r_i, d_i, s_i)] for r_i in range(len(resources))) >= req
                        ).OnlyEnforceIf(lit)

            elif rule.rule_type == "max_shifts_per_week":
                cap = int(rule.value)
                lit = add_guarded_rule(
                    rule.rule_id,
                    rule.description,
                    f"Increase max weekly shifts above {cap} or add staff.",
                )
                for r_i in range(len(resources)):
                    model.Add(
                        sum(x[(r_i, d_i, s_i)] for d_i in range(len(days)) for s_i in range(len(shifts))) <= cap
                    ).OnlyEnforceIf(lit)

            elif rule.rule_type == "max_hours_per_week":
                cap_hours = int(rule.value)
                lit = add_guarded_rule(
                    rule.rule_id,
                    rule.description,
                    f"Increase weekly hours cap above {cap_hours}h (each shift is {self.SHIFT_HOURS}h).",
                )
                for r_i in range(len(resources)):
                    model.Add(
                        sum(
                            x[(r_i, d_i, s_i)] * self.SHIFT_HOURS
                            for d_i in range(len(days))
                            for s_i in range(len(shifts))
                        ) <= cap_hours
                    ).OnlyEnforceIf(lit)

        # 4. Soft Objective: Minimize fairness spread (max_shifts - min_shifts) & prefer high trust
        shift_counts = [
            model.NewIntVar(0, len(days), f"cnt_{r_i}") for r_i in range(len(resources))
        ]
        for r_i in range(len(resources)):
            model.Add(
                shift_counts[r_i]
                == sum(x[(r_i, d_i, s_i)] for d_i in range(len(days)) for s_i in range(len(shifts)))
            )

        max_c = model.NewIntVar(0, len(days), "max_shifts")
        min_c = model.NewIntVar(0, len(days), "min_shifts")
        model.AddMaxEquality(max_c, shift_counts)
        model.AddMinEquality(min_c, shift_counts)

        # Minimize spread * 100 + total shifts (avoid over-scheduling), prefer higher trust
        total_shifts = sum(shift_counts)
        trust_bonus = sum(
            int(res.trust_score * 10) * x[(r_i, d_i, s_i)]
            for r_i, res in enumerate(resources)
            for d_i in range(len(days))
            for s_i in range(len(shifts))
        )
        model.Minimize((max_c - min_c) * 100 + total_shifts * 5 - trust_bonus)

        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = max_time_seconds
        status = solver.Solve(model)
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            assignments: List[ScheduleAssignment] = []
            for d_i, day_name in enumerate(days):
                for s_i, shift_name in enumerate(shifts):
                    for r_i, res in enumerate(resources):
                        if solver.Value(x[(r_i, d_i, s_i)]) == 1:
                            assignments.append(
                                ScheduleAssignment(
                                    resource_id=res.id,
                                    resource_name=res.name,
                                    team_id=res.team_id,
                                    day=day_name,
                                    shift=shift_name,
                                    hours=self.SHIFT_HOURS,
                                    trust_score=res.trust_score,
                                )
                            )

            spread = solver.Value(max_c) - solver.Value(min_c)
            status_str = "OPTIMAL" if status == cp_model.OPTIMAL else "FEASIBLE"
            return SolverResult(
                status=status_str,
                solve_time_ms=elapsed_ms,
                hard_violations=0,
                fairness_spread=spread,
                coverage_pct=100.0,
                assignments=assignments,
                summary=(
                    f"{status_str}: Assigned {len(assignments)} shifts across "
                    f"{len(resources)} team workers with 0 hard violations in {elapsed_ms}ms."
                ),
            )

        # INFEASIBLE -> Extract Minimal Unsatisfiable Core (MUC)
        muc_indices = solver.SufficientAssumptionsForInfeasibility()
        conflicts: List[ConflictExplanation] = []
        seen_ids = set()
        for idx in muc_indices:
            if idx in assumption_meta:
                rid, desc, sug = assumption_meta[idx]
                if rid not in seen_ids:
                    seen_ids.add(rid)
                    conflicts.append(
                        ConflictExplanation(rule_id=rid, description=desc, suggestion=sug)
                    )

        if not conflicts:
            conflicts.append(
                ConflictExplanation(
                    rule_id="INFEASIBLE",
                    description="Combined staffing demand exceeds available team capacity.",
                    suggestion="Relax headcount or increase worker availability.",
                )
            )

        return SolverResult(
            status="INFEASIBLE",
            solve_time_ms=elapsed_ms,
            hard_violations=len(conflicts),
            conflicts=conflicts,
            summary=f"INFEASIBLE: {len(conflicts)} conflicting constraint(s) detected by MUC analyzer.",
        )
