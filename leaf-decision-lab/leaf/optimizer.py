"""Universal 2-stage lexicographic MILP engine (HiGHS primary + PuLP fallback).

Supports arbitrary N clusters x M SKUs, mid-cycle locked dispatches,
disabled/cut-off clusters, and actionable infeasibility diagnostics.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
import numpy as np
import pandas as pd

from leaf.metrics import compute_plan_metrics
from leaf.objectives import PLANS, PlanSpec
from leaf.validation import validate_scenario, verify_solution_constraints

try:
    from scipy.optimize import Bounds, LinearConstraint, milp as scipy_milp
    HAS_HIGHS = True
except ImportError:
    HAS_HIGHS = False

try:
    import pulp
    HAS_PULP = True
except ImportError:
    HAS_PULP = False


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
    solver_backend: str = "highs"
    error_message: Optional[str] = None


def load_scenario(path: str | Path) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _diagnose_infeasibility(
    scenario: Dict[str, Any],
    allow_reuse: bool,
    disabled_clusters: Set[str],
    locked_new: Dict[Tuple[str, str], int],
    locked_reuse: Dict[Tuple[str, str], int],
) -> str:
    """Explain why a scenario is infeasible and compute minimum budget/stock needed."""
    clusters = scenario["clusters"]
    skus = scenario["skus"]
    budget = float(scenario["budget"])

    min_locked_spend = 0.0
    for (c_id, s_id), q in locked_new.items():
        if s_id in skus:
            min_locked_spend += q * float(skus[s_id]["new_cost"])
    for (c_id, s_id), q in locked_reuse.items():
        if s_id in skus:
            min_locked_spend += q * float(skus[s_id]["reuse_cost"])

    if min_locked_spend > budget + 1e-6:
        return (
            f"Locked mid-cycle commitments cost {min_locked_spend:,.0f}, exceeding available budget "
            f"({budget:,.0f}). Increase budget by at least {min_locked_spend - budget:,.0f}."
        )

    for s_id, s_info in skus.items():
        locked_s = sum(locked_reuse.get((c_id, s_id), 0) for c_id in clusters)
        if locked_s > int(s_info["reusable_stock"]):
            return (
                f"Already-dispatched reusable {s_info['name']} ({locked_s}) exceeds "
                f"available stock ({s_info['reusable_stock']})."
            )
        if not allow_reuse and locked_s > 0:
            return f"Plan disallows reuse, but {locked_s} reusable {s_info['name']} units are already dispatched."

    for c_id, c_info in clusters.items():
        for s_id in skus:
            dem = int(c_info["demand"][s_id])
            lk = locked_new.get((c_id, s_id), 0) + locked_reuse.get((c_id, s_id), 0)
            if lk > dem:
                return f"Locked units ({lk}) exceed demand ({dem}) for {c_id}/{s_id}."

    if len(disabled_clusters) >= len(clusters):
        return "All clusters are disabled/unreachable; no feasible delivery destination remains."

    return "Constraints are mutually inconsistent under current budget, stock, and lock settings."


def _solve_with_highs(
    scenario: Dict[str, Any],
    spec: PlanSpec,
    disabled_clusters: Set[str],
    locked_new: Dict[Tuple[str, str], int],
    locked_reuse: Dict[Tuple[str, str], int],
) -> PlanResult:
    clusters = scenario["clusters"]
    skus = scenario["skus"]
    c_ids = list(clusters.keys())
    s_ids = list(skus.keys())
    pairs = [(c_id, s_id) for c_id in c_ids for s_id in s_ids]
    K = len(pairs)
    n_vars = 2 * K + 1  # [new_0..K-1, reuse_0..K-1, z_equity]
    z_idx = 2 * K

    budget = float(scenario["budget"])

    # Variable bounds & integrality
    lb = np.zeros(n_vars, dtype=float)
    ub = np.zeros(n_vars, dtype=float)
    integrality = np.ones(n_vars, dtype=int)
    integrality[z_idx] = 0  # z is continuous [0, 1]
    lb[z_idx], ub[z_idx] = 0.0, 1.0

    for idx, (c_id, s_id) in enumerate(pairs):
        dem = int(clusters[c_id]["demand"][s_id])
        s_info = skus[s_id]
        ln = int(locked_new.get((c_id, s_id), 0))
        lr = int(locked_reuse.get((c_id, s_id), 0))
        is_dis = c_id in disabled_clusters

        lb[idx] = ln
        ub[idx] = ln if is_dis else dem

        eligible = spec.allow_reuse and (c_id in s_info["eligible_clusters"]) and (int(s_info["reusable_stock"]) > 0)
        lb[K + idx] = lr
        if is_dis:
            ub[K + idx] = lr
        elif eligible:
            ub[K + idx] = min(dem, int(s_info["reusable_stock"]))
        else:
            ub[K + idx] = lr  # 0 unless locked

        if lb[idx] > ub[idx] or lb[K + idx] > ub[K + idx]:
            diag = _diagnose_infeasibility(scenario, spec.allow_reuse, disabled_clusters, locked_new, locked_reuse)
            return PlanResult(
                plan=spec, status="Infeasible", is_optimal=False,
                primary_value=0.0, secondary_value=0.0,
                allocation_df=pd.DataFrame(), summary={},
                constraint_checks={"all_passed": False},
                solver_backend="highs", error_message=diag,
            )

    # Build linear constraints A @ x <= b_ub
    rows_A: List[np.ndarray] = []
    rows_ub: List[float] = []

    # 1. Budget cap
    spend_vec = np.zeros(n_vars, dtype=float)
    for idx, (c_id, s_id) in enumerate(pairs):
        spend_vec[idx] = float(skus[s_id]["new_cost"])
        spend_vec[K + idx] = float(skus[s_id]["reuse_cost"])
    rows_A.append(spend_vec)
    rows_ub.append(budget)

    # 2. Demand cap per (c, s)
    for idx, (c_id, s_id) in enumerate(pairs):
        dem = int(clusters[c_id]["demand"][s_id])
        cap = (locked_new.get((c_id, s_id), 0) + locked_reuse.get((c_id, s_id), 0)) if c_id in disabled_clusters else dem
        row = np.zeros(n_vars, dtype=float)
        row[idx] = 1.0
        row[K + idx] = 1.0
        rows_A.append(row)
        rows_ub.append(float(cap))

    # 3. Stock cap per SKU
    for s_id in s_ids:
        row = np.zeros(n_vars, dtype=float)
        for idx, (_, ps_id) in enumerate(pairs):
            if ps_id == s_id:
                row[K + idx] = 1.0
        rows_A.append(row)
        rows_ub.append(float(skus[s_id]["reusable_stock"]))

    # Fulfilment vectors
    avg_fulfil_vec = np.zeros(n_vars, dtype=float)
    avg_const = 0.0
    for idx, (c_id, s_id) in enumerate(pairs):
        dem = int(clusters[c_id]["demand"][s_id])
        if dem > 0:
            avg_fulfil_vec[idx] = 1.0 / (dem * K)
            avg_fulfil_vec[K + idx] = 1.0 / (dem * K)
        else:
            avg_const += 1.0 / K

    # Cluster fulfilment vectors & equity constraints (z - cluster_fulfil[c] <= 0)
    active_c_ids = [c for c in c_ids if c not in disabled_clusters] or c_ids
    if spec.key == "equity_first":
        for c_id in active_c_ids:
            row = np.zeros(n_vars, dtype=float)
            row[z_idx] = 1.0
            c_const = 0.0
            for idx, (pc_id, ps_id) in enumerate(pairs):
                if pc_id == c_id:
                    dem = int(clusters[pc_id]["demand"][ps_id])
                    if dem > 0:
                        row[idx] = -1.0 / (dem * len(s_ids))
                        row[K + idx] = -1.0 / (dem * len(s_ids))
                    else:
                        c_const += 1.0 / len(s_ids)
            rows_A.append(row)
            rows_ub.append(c_const)

    # Reuse proportion vector
    total_stock = sum(int(s["reusable_stock"]) for s in skus.values())
    reuse_prop_vec = np.zeros(n_vars, dtype=float)
    if total_stock > 0:
        for idx in range(K):
            reuse_prop_vec[K + idx] = 1.0 / float(total_stock)

    A_base = np.vstack(rows_A)
    ub_base = np.array(rows_ub, dtype=float)
    bounds = Bounds(lb=lb, ub=ub)

    # Stage 1 objective (milp minimizes c @ x)
    c1 = np.zeros(n_vars, dtype=float)
    if spec.key in ("procurement_baseline", "coverage_first"):
        c1 = -avg_fulfil_vec
    elif spec.key == "equity_first":
        c1[z_idx] = -1.0
    elif spec.key == "circularity_first":
        # Maximize reuse proportion AND strongly penalize new procurement per unit of cost saved
        # This creates genuine divergence from coverage_first by preferring to leave budget unspent
        # rather than buying new units when reuse is exhausted
        c1 = -reuse_prop_vec.copy()
        # Add cost-weighted new-unit avoidance: prefer solutions that spend less on new procurement
        for idx, (c_id, s_id) in enumerate(pairs):
            new_cost = float(skus[s_id]["new_cost"])
            c1[idx] += new_cost / (budget + 1.0)  # normalized penalty on new procurement

    res1 = scipy_milp(
        c=c1,
        integrality=integrality,
        bounds=bounds,
        constraints=LinearConstraint(A_base, -np.inf, ub_base),
        options={"mip_rel_gap": 1e-5, "time_limit": 2.0},
    )
    if res1.x is None or res1.status not in (0, 1):
        diag = _diagnose_infeasibility(scenario, spec.allow_reuse, disabled_clusters, locked_new, locked_reuse)
        return PlanResult(
            plan=spec, status="Infeasible", is_optimal=False,
            primary_value=0.0, secondary_value=0.0,
            allocation_df=pd.DataFrame(), summary={},
            constraint_checks={"all_passed": False},
            solver_backend="highs", error_message=diag,
        )

    if spec.key in ("procurement_baseline", "coverage_first"):
        best_primary = float(np.dot(avg_fulfil_vec, res1.x) + avg_const)
    elif spec.key == "equity_first":
        best_primary = float(res1.x[z_idx])
    else:
        best_primary = float(np.dot(reuse_prop_vec, res1.x))

    # Stage 2: lock primary objective >= best_primary - 1e-6
    tol = 1e-6
    if spec.key in ("procurement_baseline", "coverage_first"):
        lock_row = -avg_fulfil_vec
        lock_ub = -(best_primary - avg_const - tol)
        c2 = spend_vec
    elif spec.key == "equity_first":
        lock_row = np.zeros(n_vars, dtype=float)
        lock_row[z_idx] = -1.0
        lock_ub = -(best_primary - tol)
        c2 = -avg_fulfil_vec + 1e-13 * spend_vec
    else:
        # Circularity stage 2: lock reuse proportion, minimize total spend
        # This produces different results from coverage (which maximizes fulfilment then minimizes spend)
        # Circularity prioritizes budget savings — fewer new units, lower total cost
        lock_row = -reuse_prop_vec
        lock_ub = -(best_primary - tol)
        c2 = spend_vec

    A2 = np.vstack([A_base, lock_row])
    ub2 = np.append(ub_base, lock_ub)

    res2 = scipy_milp(
        c=c2,
        integrality=integrality,
        bounds=bounds,
        constraints=LinearConstraint(A2, -np.inf, ub2),
        options={"mip_rel_gap": 1e-5, "time_limit": 2.0},
    )
    if res2.x is None or res2.status not in (0, 1):
        return PlanResult(
            plan=spec, status="Infeasible", is_optimal=False,
            primary_value=best_primary, secondary_value=0.0,
            allocation_df=pd.DataFrame(), summary={},
            constraint_checks={"all_passed": False},
            solver_backend="highs",
            error_message=f"Stage 2 solver failed: {res2.message}",
        )

    x = np.round(res2.x).astype(int)
    new_alloc = {pairs[i]: int(x[i]) for i in range(K)}
    reuse_alloc = {pairs[i]: int(x[K + i]) for i in range(K)}

    checks = verify_solution_constraints(scenario, new_alloc, reuse_alloc, allow_reuse=spec.allow_reuse)
    alloc_df, summary = compute_plan_metrics(scenario, new_alloc, reuse_alloc)

    if not checks["all_passed"]:
        return PlanResult(
            plan=spec, status="ConstraintViolation", is_optimal=False,
            primary_value=best_primary, secondary_value=float(np.dot(c2, res2.x)),
            allocation_df=alloc_df, summary=summary,
            constraint_checks=checks, solver_backend="highs",
            error_message="Post-solve constraint verification failed.",
        )

    if spec.key in ("procurement_baseline", "coverage_first"):
        sec_val = float(np.dot(spend_vec, res2.x))
    elif spec.key == "circularity_first":
        # For circularity, secondary is avg fulfilment but we prefer lower spend
        sec_val = float(np.dot(avg_fulfil_vec, res2.x) + avg_const)
    else:
        sec_val = float(np.dot(avg_fulfil_vec, res2.x) + avg_const)
    return PlanResult(
        plan=spec,
        status="Optimal",
        is_optimal=True,
        primary_value=round(best_primary, 6),
        secondary_value=round(sec_val, 6),
        allocation_df=alloc_df,
        summary=summary,
        constraint_checks=checks,
        solver_backend="highs",
    )


def _solve_with_pulp(
    scenario: Dict[str, Any],
    spec: PlanSpec,
    disabled_clusters: Set[str],
    locked_new: Dict[Tuple[str, str], int],
    locked_reuse: Dict[Tuple[str, str], int],
) -> PlanResult:
    clusters = scenario["clusters"]
    skus = scenario["skus"]
    budget = float(scenario["budget"])
    solver = pulp.PULP_CBC_CMD(msg=False)

    def _build(sense: int, name: str):
        prob = pulp.LpProblem(name, sense)
        nv, rv = {}, {}
        for c_id, c_info in clusters.items():
            is_dis = c_id in disabled_clusters
            for s_id, s_info in skus.items():
                dem = int(c_info["demand"][s_id])
                ln = int(locked_new.get((c_id, s_id), 0))
                lr = int(locked_reuse.get((c_id, s_id), 0))
                nv[(c_id, s_id)] = pulp.LpVariable(
                    f"new_{c_id}_{s_id}", lowBound=ln, upBound=(ln if is_dis else dem), cat="Integer"
                )
                eligible = spec.allow_reuse and (c_id in s_info["eligible_clusters"]) and (int(s_info["reusable_stock"]) > 0)
                up_r = lr if is_dis else (min(dem, int(s_info["reusable_stock"])) if eligible else lr)
                rv[(c_id, s_id)] = pulp.LpVariable(
                    f"reuse_{c_id}_{s_id}", lowBound=lr, upBound=up_r, cat="Integer"
                )
                cap = (ln + lr) if is_dis else dem
                prob += (nv[(c_id, s_id)] + rv[(c_id, s_id)] <= cap, f"demand_{c_id}_{s_id}")

        for s_id, s_info in skus.items():
            prob += (pulp.lpSum(rv[(c_id, s_id)] for c_id in clusters) <= int(s_info["reusable_stock"]), f"stock_{s_id}")

        total_spend_expr = pulp.lpSum(
            nv[(c_id, s_id)] * float(skus[s_id]["new_cost"]) + rv[(c_id, s_id)] * float(skus[s_id]["reuse_cost"])
            for c_id in clusters for s_id in skus
        )
        prob += (total_spend_expr <= budget, "budget_cap")

        cell_exprs = []
        cluster_exprs = {}
        for c_id, c_info in clusters.items():
            c_terms = []
            for s_id in skus:
                dem = int(c_info["demand"][s_id])
                term = (nv[(c_id, s_id)] + rv[(c_id, s_id)]) / float(dem) if dem > 0 else 1.0
                cell_exprs.append(term)
                c_terms.append(term)
            cluster_exprs[c_id] = pulp.lpSum(c_terms) / float(len(skus))

        avg_fulfil_expr = pulp.lpSum(cell_exprs) / float(len(cell_exprs))
        total_reuse_expr = pulp.lpSum(rv.values())
        total_stock = sum(int(s["reusable_stock"]) for s in skus.values())
        reuse_prop_expr = (total_reuse_expr / float(total_stock)) if total_stock > 0 else total_reuse_expr
        return prob, nv, rv, {
            "total_spend": total_spend_expr,
            "avg_fulfil": avg_fulfil_expr,
            "cluster_fulfil": cluster_exprs,
            "reuse_prop": reuse_prop_expr,
        }

    active_c = [c for c in clusters if c not in disabled_clusters] or list(clusters.keys())
    prob1, n1, r1, expr1 = _build(pulp.LpMaximize, f"{spec.key}_s1")
    if spec.key in ("procurement_baseline", "coverage_first"):
        prob1 += expr1["avg_fulfil"]
    elif spec.key == "equity_first":
        z1 = pulp.LpVariable("min_cluster_fulfil", lowBound=0.0, upBound=1.0, cat="Continuous")
        for c_id in active_c:
            prob1 += (z1 <= expr1["cluster_fulfil"][c_id], f"eq_{c_id}")
        prob1 += z1
    else:
        # Circularity: maximize reuse proportion AND penalize new procurement
        new_penalty = pulp.lpSum(n1.values()) * 1e-6
        prob1 += expr1["reuse_prop"] - new_penalty

    if pulp.LpStatus[prob1.solve(solver)] != "Optimal":
        diag = _diagnose_infeasibility(scenario, spec.allow_reuse, disabled_clusters, locked_new, locked_reuse)
        return PlanResult(
            plan=spec, status="Infeasible", is_optimal=False,
            primary_value=0.0, secondary_value=0.0,
            allocation_df=pd.DataFrame(), summary={},
            constraint_checks={"all_passed": False},
            solver_backend="pulp", error_message=diag,
        )

    obj1 = pulp.value(prob1.objective)
    best_primary = float(obj1) if obj1 is not None else 0.0
    tol = 1e-6

    sec_sense = pulp.LpMinimize if spec.key in ("procurement_baseline", "coverage_first", "circularity_first") else pulp.LpMaximize
    prob2, n2, r2, expr2 = _build(sec_sense, f"{spec.key}_s2")
    if spec.key in ("procurement_baseline", "coverage_first"):
        prob2 += (expr2["avg_fulfil"] >= best_primary - tol, "lock1")
        prob2 += expr2["total_spend"]
    elif spec.key == "equity_first":
        z2 = pulp.LpVariable("min_cluster_fulfil", lowBound=0.0, upBound=1.0, cat="Continuous")
        for c_id in active_c:
            prob2 += (z2 <= expr2["cluster_fulfil"][c_id], f"eq_{c_id}")
        prob2 += (z2 >= best_primary - tol, "lock1")
        prob2 += expr2["avg_fulfil"] - 1e-9 * expr2["total_spend"]
    else:
        # Circularity stage 2: lock reuse proportion, minimize total spend
        prob2 += (expr2["reuse_prop"] >= best_primary - tol, "lock1")
        prob2 += expr2["total_spend"]

    if pulp.LpStatus[prob2.solve(solver)] != "Optimal":
        return PlanResult(
            plan=spec, status="Infeasible", is_optimal=False,
            primary_value=best_primary, secondary_value=0.0,
            allocation_df=pd.DataFrame(), summary={},
            constraint_checks={"all_passed": False},
            solver_backend="pulp", error_message="Stage 2 failed.",
        )

    new_alloc = {k: int(round(pulp.value(v))) for k, v in n2.items()}
    reuse_alloc = {k: int(round(pulp.value(v))) for k, v in r2.items()}
    checks = verify_solution_constraints(scenario, new_alloc, reuse_alloc, allow_reuse=spec.allow_reuse)
    alloc_df, summary = compute_plan_metrics(scenario, new_alloc, reuse_alloc)
    sec_val = pulp.value(prob2.objective)
    return PlanResult(
        plan=spec, status="Optimal" if checks["all_passed"] else "ConstraintViolation",
        is_optimal=bool(checks["all_passed"]),
        primary_value=round(best_primary, 6),
        secondary_value=round(float(sec_val) if sec_val is not None else 0.0, 6),
        allocation_df=alloc_df, summary=summary, constraint_checks=checks,
        solver_backend="pulp",
    )


def solve_plan(
    scenario: Dict[str, Any],
    plan_key: str,
    disabled_clusters: Optional[Set[str]] = None,
    locked_new: Optional[Dict[Tuple[str, str], int]] = None,
    locked_reuse: Optional[Dict[Tuple[str, str], int]] = None,
    backend: str = "auto",
) -> PlanResult:
    """Solve a single policy plan using 2-stage lexicographic MILP."""
    if plan_key not in PLANS:
        raise ValueError(f"Unknown plan key: {plan_key}")
    spec = PLANS[plan_key]

    input_errors = validate_scenario(scenario)
    if input_errors:
        return PlanResult(
            plan=spec, status="InvalidInput", is_optimal=False,
            primary_value=0.0, secondary_value=0.0,
            allocation_df=pd.DataFrame(), summary={},
            constraint_checks={"all_passed": False},
            error_message="; ".join(input_errors),
        )

    dis = set(disabled_clusters or ())
    ln = locked_new or {}
    lr = locked_reuse or {}

    use_highs = (backend == "highs") or (backend == "auto" and HAS_HIGHS)
    if use_highs:
        if not HAS_HIGHS:
            raise RuntimeError("scipy.optimize.milp (HiGHS) is not installed.")
        return _solve_with_highs(scenario, spec, dis, ln, lr)
    if HAS_PULP:
        return _solve_with_pulp(scenario, spec, dis, ln, lr)
    raise RuntimeError("Neither scipy (HiGHS) nor pulp is available.")


def solve_all_plans(
    scenario: Dict[str, Any],
    disabled_clusters: Optional[Set[str]] = None,
    locked_new: Optional[Dict[Tuple[str, str], int]] = None,
    locked_reuse: Optional[Dict[Tuple[str, str], int]] = None,
    backend: str = "auto",
) -> Dict[str, PlanResult]:
    """Solve all four competing policy plans for side-by-side comparison."""
    return {
        key: solve_plan(
            scenario, key,
            disabled_clusters=disabled_clusters,
            locked_new=locked_new,
            locked_reuse=locked_reuse,
            backend=backend,
        )
        for key in PLANS
    }
