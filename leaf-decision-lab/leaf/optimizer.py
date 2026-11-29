"""Lexicographic MILP allocation engine built with PuLP (CBC)."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
import pandas as pd
import pulp

from leaf.metrics import compute_plan_metrics
from leaf.objectives import PLANS, PlanSpec
from leaf.validation import validate_scenario, verify_solution_constraints


@dataclass
class PlanResult:
    plan: PlanSpec
    status: str
    is_optimal: bool
    primary_value: float
    secondary_value: float
    allocation_df: pd.DataFrame
    summary: Dict[str, Any]
    constraint_checks: Dict[str, bool]
    error_message: Optional[str] = None


def load_scenario(path: str | Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _get_solver() -> pulp.LpSolver:
    return pulp.PULP_CBC_CMD(msg=False)


def _build_base_problem(
    scenario: Dict[str, Any],
    allow_reuse: bool,
    sense: int,
    name: str,
):
    clusters = scenario["clusters"]
    skus = scenario["skus"]
    budget = float(scenario["budget"])

    prob = pulp.LpProblem(name, sense)
    new_vars: Dict[Tuple[str, str], pulp.LpVariable] = {}
    reuse_vars: Dict[Tuple[str, str], pulp.LpVariable] = {}

    for c_id, c_info in clusters.items():
        for s_id, s_info in skus.items():
            dem = int(c_info["demand"][s_id])
            new_vars[(c_id, s_id)] = pulp.LpVariable(
                f"new_{c_id}_{s_id}", lowBound=0, upBound=dem, cat="Integer"
            )
            eligible = allow_reuse and (c_id in s_info["eligible_clusters"]) and (int(s_info["reusable_stock"]) > 0)
            up_r = min(dem, int(s_info["reusable_stock"])) if eligible else 0
            reuse_vars[(c_id, s_id)] = pulp.LpVariable(
                f"reuse_{c_id}_{s_id}", lowBound=0, upBound=up_r, cat="Integer"
            )
            # Demand cap
            prob += (
                new_vars[(c_id, s_id)] + reuse_vars[(c_id, s_id)] <= dem,
                f"demand_{c_id}_{s_id}",
            )

    # Stock cap per SKU
    for s_id, s_info in skus.items():
        prob += (
            pulp.lpSum(reuse_vars[(c_id, s_id)] for c_id in clusters)
            <= int(s_info["reusable_stock"]),
            f"stock_{s_id}",
        )

    # Total budget constraint
    total_spend_expr = pulp.lpSum(
        new_vars[(c_id, s_id)] * float(skus[s_id]["new_cost"])
        + reuse_vars[(c_id, s_id)] * float(skus[s_id]["reuse_cost"])
        for c_id in clusters
        for s_id in skus
    )
    prob += (total_spend_expr <= budget, "budget_cap")

    # Helper expressions
    cell_fulfil_exprs = []
    cluster_fulfil_exprs: Dict[str, pulp.LpAffineExpression] = {}
    for c_id, c_info in clusters.items():
        c_terms = []
        for s_id in skus:
            dem = int(c_info["demand"][s_id])
            term = (new_vars[(c_id, s_id)] + reuse_vars[(c_id, s_id)]) / float(dem) if dem > 0 else 1.0
            cell_fulfil_exprs.append(term)
            c_terms.append(term)
        cluster_fulfil_exprs[c_id] = pulp.lpSum(c_terms) / float(len(skus))

    avg_fulfil_expr = pulp.lpSum(cell_fulfil_exprs) / float(len(cell_fulfil_exprs))
    total_reuse_expr = pulp.lpSum(reuse_vars.values())
    total_stock = sum(int(s["reusable_stock"]) for s in skus.values())
    reuse_prop_expr = (total_reuse_expr / float(total_stock)) if total_stock > 0 else total_reuse_expr

    return prob, new_vars, reuse_vars, {
        "total_spend": total_spend_expr,
        "avg_fulfil": avg_fulfil_expr,
        "cluster_fulfil": cluster_fulfil_exprs,
        "reuse_prop": reuse_prop_expr,
    }


def solve_plan(scenario: Dict[str, Any], plan_key: str) -> PlanResult:
    """Solve a single policy plan using 2-stage lexicographic MILP."""
    if plan_key not in PLANS:
        raise ValueError(f"Unknown plan key: {plan_key}")
    spec = PLANS[plan_key]

    input_errors = validate_scenario(scenario)
    if input_errors:
        return PlanResult(
            plan=spec,
            status="InvalidInput",
            is_optimal=False,
            primary_value=0.0,
            secondary_value=0.0,
            allocation_df=pd.DataFrame(),
            summary={},
            constraint_checks={"all_passed": False},
            error_message="; ".join(input_errors),
        )

    solver = _get_solver()

    # Stage 1: Primary objective
    prob1, n1, r1, expr1 = _build_base_problem(
        scenario, spec.allow_reuse, pulp.LpMaximize, f"{plan_key}_stage1"
    )
    if plan_key in ("procurement_baseline", "coverage_first"):
        prob1 += expr1["avg_fulfil"]
    elif plan_key == "equity_first":
        z1 = pulp.LpVariable("min_cluster_fulfil", lowBound=0.0, upBound=1.0, cat="Continuous")
        for c_id, c_expr in expr1["cluster_fulfil"].items():
            prob1 += (z1 <= c_expr, f"equity_floor_{c_id}")
        prob1 += z1
    elif plan_key == "circularity_first":
        prob1 += expr1["reuse_prop"]

    status1 = prob1.solve(solver)
    if pulp.LpStatus[status1] != "Optimal":
        return PlanResult(
            plan=spec,
            status=pulp.LpStatus[status1],
            is_optimal=False,
            primary_value=0.0,
            secondary_value=0.0,
            allocation_df=pd.DataFrame(),
            summary={},
            constraint_checks={"all_passed": False},
            error_message=f"Stage 1 solver did not reach Optimal (status={pulp.LpStatus[status1]}).",
        )

    obj_val = pulp.value(prob1.objective)
    best_primary = float(obj_val) if obj_val is not None else 0.0
    tol = 1e-6

    # Stage 2: Lock primary result, optimise secondary objective
    sec_sense = pulp.LpMinimize if plan_key in ("procurement_baseline", "coverage_first") else pulp.LpMaximize
    prob2, n2, r2, expr2 = _build_base_problem(
        scenario, spec.allow_reuse, sec_sense, f"{plan_key}_stage2"
    )

    if plan_key in ("procurement_baseline", "coverage_first"):
        prob2 += (expr2["avg_fulfil"] >= best_primary - tol, "lock_primary_fulfil")
        prob2 += expr2["total_spend"]
    elif plan_key == "equity_first":
        z2 = pulp.LpVariable("min_cluster_fulfil", lowBound=0.0, upBound=1.0, cat="Continuous")
        for c_id, c_expr in expr2["cluster_fulfil"].items():
            prob2 += (z2 <= c_expr, f"equity_floor_{c_id}")
        prob2 += (z2 >= best_primary - tol, "lock_primary_equity")
        # Secondary: maximise overall fulfilment, tiny tie-break on spend
        prob2 += expr2["avg_fulfil"] - 1e-9 * expr2["total_spend"]
    elif plan_key == "circularity_first":
        prob2 += (expr2["reuse_prop"] >= best_primary - tol, "lock_primary_reuse")
        prob2 += expr2["avg_fulfil"] - 1e-9 * expr2["total_spend"]

    status2 = prob2.solve(solver)
    if pulp.LpStatus[status2] != "Optimal":
        return PlanResult(
            plan=spec,
            status=pulp.LpStatus[status2],
            is_optimal=False,
            primary_value=best_primary,
            secondary_value=0.0,
            allocation_df=pd.DataFrame(),
            summary={},
            constraint_checks={"all_passed": False},
            error_message=f"Stage 2 solver did not reach Optimal (status={pulp.LpStatus[status2]}).",
        )

    new_alloc = {k: int(round(pulp.value(v))) for k, v in n2.items()}
    reuse_alloc = {k: int(round(pulp.value(v))) for k, v in r2.items()}
    checks = verify_solution_constraints(scenario, new_alloc, reuse_alloc, allow_reuse=spec.allow_reuse)
    alloc_df, summary = compute_plan_metrics(scenario, new_alloc, reuse_alloc)

    if not checks["all_passed"]:
        sec_val = pulp.value(prob2.objective)
        return PlanResult(
            plan=spec,
            status="ConstraintViolation",
            is_optimal=False,
            primary_value=best_primary,
            secondary_value=float(sec_val) if sec_val is not None else 0.0,
            allocation_df=alloc_df,
            summary=summary,
            constraint_checks=checks,
            error_message="Post-solve constraint verification failed.",
        )

    sec_val = pulp.value(prob2.objective)
    return PlanResult(
        plan=spec,
        status="Optimal",
        is_optimal=True,
        primary_value=round(best_primary, 6),
        secondary_value=round(float(sec_val) if sec_val is not None else 0.0, 6),
        allocation_df=alloc_df,
        summary=summary,
        constraint_checks=checks,
    )


def solve_all_plans(scenario: Dict[str, Any]) -> Dict[str, PlanResult]:
    """Solve all four competing policy plans for side-by-side comparison."""
    return {key: solve_plan(scenario, key) for key in PLANS}
