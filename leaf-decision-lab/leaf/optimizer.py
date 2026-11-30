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
from leaf.validation import reuse_limit, validate_scenario, verify_solution_constraints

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


# What each plan optimises, most important first. Later entries only break ties
# left by earlier ones, so the headline numbers (needs met, lowest cluster,
# reuse, spend) do not depend on which solver or solver version runs.
LEXICOGRAPHIC_ORDER: Dict[str, Tuple[str, ...]] = {
    "procurement_baseline": ("needs_met", "low_spend", "floor"),
    "coverage_first": ("needs_met", "low_spend", "floor"),
    "equity_first": ("floor", "needs_met", "low_spend"),
    "circularity_first": ("reuse", "needs_met", "floor"),
}
LOCK_TOLERANCE = 1e-6


def _lock_tolerance(coefficients) -> float:
    """Slack when holding an objective at its best value.

    With whole-number coefficients the objective is a whole number, so half a
    unit is exact and numerically safe. Otherwise fall back to a relative slack.
    """
    values = [abs(float(v)) for v in coefficients]
    if all(v.is_integer() for v in values):
        return 0.5
    return LOCK_TOLERANCE * max(1.0, max(values, default=1.0))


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
    time_limit: float = 2.0,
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

        limit = reuse_limit(s_info, c_id)
        eligible = spec.allow_reuse and limit > 0
        lb[K + idx] = lr
        if is_dis:
            ub[K + idx] = lr
        elif eligible:
            ub[K + idx] = max(lr, min(dem, limit))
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

    # Fulfilment = needs met / needs requested. Each kit counts for the learners
    # it serves ("learners_served", default 1, i.e. kits delivered / kits requested).
    # Averaging percentages across kit types would let a small device request
    # outweigh a large reading-kit request and hide the biggest unmet need.
    weight = {s_id: float(skus[s_id].get("learners_served", 1)) for s_id in s_ids}
    total_need = sum(weight[s] * int(clusters[c]["demand"][s]) for c in c_ids for s in s_ids)
    # Objectives are kept in whole units (needs, kits, currency) rather than
    # shares: integer-valued rows are far easier for the solvers to lock exactly.
    needs_vec = np.zeros(n_vars, dtype=float)
    for idx, (c_id, s_id) in enumerate(pairs):
        needs_vec[idx] = weight[s_id]
        needs_vec[K + idx] = weight[s_id]

    # Equity: z <= needs-met share of every active cluster (z - share_c <= 0)
    active_c_ids = [c for c in c_ids if c not in disabled_clusters] or c_ids
    for c_id in active_c_ids:
        c_need = sum(weight[s] * int(clusters[c_id]["demand"][s]) for s in s_ids)
        if c_need <= 0:
            continue  # nothing requested, so it cannot be under-served
        row = np.zeros(n_vars, dtype=float)
        row[z_idx] = 1.0
        for idx, (pc_id, ps_id) in enumerate(pairs):
            if pc_id == c_id:
                row[idx] = -weight[ps_id] / c_need
                row[K + idx] = -weight[ps_id] / c_need
        rows_A.append(row)
        rows_ub.append(0.0)

    total_stock = sum(int(s["reusable_stock"]) for s in skus.values())
    reuse_vec = np.zeros(n_vars, dtype=float)
    reuse_vec[K:2 * K] = 1.0

    A_cur = np.vstack(rows_A)
    ub_cur = np.array(rows_ub, dtype=float)
    bounds = Bounds(lb=lb, ub=ub)

    floor_vec = np.zeros(n_vars, dtype=float)
    floor_vec[z_idx] = 1.0
    # name -> (vector to maximise, tolerance when locking it, scale for reporting)
    targets = {
        "needs_met": (needs_vec, _lock_tolerance(weight.values()), total_need),
        "floor": (floor_vec, LOCK_TOLERANCE, 1.0),
        "reuse": (reuse_vec, 0.5, float(total_stock)),
        "low_spend": (-spend_vec, _lock_tolerance(spend_vec), 1.0),
    }

    x_best = None
    values: List[float] = []
    for stage, name in enumerate(LEXICOGRAPHIC_ORDER[spec.key]):
        vec, tol, scale = targets[name]
        res = scipy_milp(
            c=-vec,  # milp minimises
            integrality=integrality,
            bounds=bounds,
            constraints=LinearConstraint(A_cur, -np.inf, ub_cur),
            options={"mip_rel_gap": 1e-5, "time_limit": float(time_limit)},
        )
        if res.x is None or res.status not in (0, 1):
            if stage == 0:
                diag = _diagnose_infeasibility(scenario, spec.allow_reuse, disabled_clusters, locked_new, locked_reuse)
                return PlanResult(
                    plan=spec, status="Infeasible", is_optimal=False,
                    primary_value=0.0, secondary_value=0.0,
                    allocation_df=pd.DataFrame(), summary={},
                    constraint_checks={"all_passed": False},
                    solver_backend="highs", error_message=diag,
                )
            break  # later stages only break ties: keep the last good solution
        x_best = res.x
        best = float(np.dot(vec, res.x))
        values.append(best / scale if scale > 0 else 1.0)
        # Keep this objective at its best value while the next one is optimised.
        A_cur = np.vstack([A_cur, -vec])
        ub_cur = np.append(ub_cur, -(best - tol))

    x = np.round(x_best).astype(int)
    new_alloc = {pairs[i]: int(x[i]) for i in range(K)}
    reuse_alloc = {pairs[i]: int(x[K + i]) for i in range(K)}

    checks = verify_solution_constraints(scenario, new_alloc, reuse_alloc, allow_reuse=spec.allow_reuse)
    alloc_df, summary = compute_plan_metrics(scenario, new_alloc, reuse_alloc)
    primary_value = round(values[0], 6)
    secondary_value = round(values[1], 6) if len(values) > 1 else 0.0

    if not checks["all_passed"]:
        return PlanResult(
            plan=spec, status="ConstraintViolation", is_optimal=False,
            primary_value=primary_value, secondary_value=secondary_value,
            allocation_df=alloc_df, summary=summary,
            constraint_checks=checks, solver_backend="highs",
            error_message="Post-solve constraint verification failed.",
        )

    return PlanResult(
        plan=spec,
        status="Optimal",
        is_optimal=True,
        primary_value=primary_value,
        secondary_value=secondary_value,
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
    time_limit: float = 2.0,
) -> PlanResult:
    clusters = scenario["clusters"]
    skus = scenario["skus"]
    budget = float(scenario["budget"])
    # CBC is slower than HiGHS on the tie-break stages, so it gets a longer cap.
    solver = pulp.PULP_CBC_CMD(msg=False, timeLimit=max(5, int(round(time_limit * 5))))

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
                limit = reuse_limit(s_info, c_id)
                eligible = spec.allow_reuse and limit > 0
                up_r = lr if is_dis else (max(lr, min(dem, limit)) if eligible else lr)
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

        # Same definition as the HiGHS path: needs met / needs requested,
        # each kit weighted by the learners it serves.
        weight = {s_id: float(s_info.get("learners_served", 1)) for s_id, s_info in skus.items()}
        cluster_exprs = {}
        total_need = 0.0
        served_terms = []
        for c_id, c_info in clusters.items():
            c_need = sum(weight[s_id] * int(c_info["demand"][s_id]) for s_id in skus)
            total_need += c_need
            c_served = pulp.lpSum(weight[s_id] * (nv[(c_id, s_id)] + rv[(c_id, s_id)]) for s_id in skus)
            served_terms.append(c_served)
            cluster_exprs[c_id] = (c_served / c_need) if c_need > 0 else None

        needs_met_expr = pulp.lpSum(served_terms)
        total_stock = sum(int(s["reusable_stock"]) for s in skus.values())
        return prob, nv, rv, {
            "total_spend": total_spend_expr,
            "needs_met": needs_met_expr,
            "cluster_fulfil": cluster_exprs,
            "reuse": pulp.lpSum(rv.values()),
            "scale": {"needs_met": total_need, "reuse": float(total_stock), "floor": 1.0, "low_spend": 1.0},
            "tolerance": {
                "needs_met": _lock_tolerance(weight.values()),
                "reuse": 0.5,
                "floor": LOCK_TOLERANCE,
                "low_spend": _lock_tolerance(
                    [float(k[f]) for k in skus.values() for f in ("new_cost", "reuse_cost")]
                ),
            },
        }

    active_c = [c for c in clusters if c not in disabled_clusters] or list(clusters.keys())
    locks: List[Tuple[str, float]] = []
    values: List[float] = []
    new_alloc: Dict[Tuple[str, str], int] = {}
    reuse_alloc: Dict[Tuple[str, str], int] = {}
    for stage, name in enumerate(LEXICOGRAPHIC_ORDER[spec.key]):
        prob, nv, rv, expr = _build(pulp.LpMaximize, f"{spec.key}_s{stage + 1}")
        z = pulp.LpVariable("min_cluster_fulfil", lowBound=0.0, upBound=1.0, cat="Continuous")
        for c_id in active_c:
            if expr["cluster_fulfil"][c_id] is not None:
                prob += (z <= expr["cluster_fulfil"][c_id], f"eq_{c_id}")
        targets = {
            "needs_met": expr["needs_met"],
            "floor": z,
            "reuse": expr["reuse"],
            "low_spend": -expr["total_spend"],
        }
        for locked_name, locked_best in locks:
            prob += (targets[locked_name] >= locked_best - expr["tolerance"][locked_name], f"lock_{locked_name}")
        prob += targets[name]

        if pulp.LpStatus[prob.solve(solver)] != "Optimal":
            if stage == 0:
                diag = _diagnose_infeasibility(scenario, spec.allow_reuse, disabled_clusters, locked_new, locked_reuse)
                return PlanResult(
                    plan=spec, status="Infeasible", is_optimal=False,
                    primary_value=0.0, secondary_value=0.0,
                    allocation_df=pd.DataFrame(), summary={},
                    constraint_checks={"all_passed": False},
                    solver_backend="pulp", error_message=diag,
                )
            break  # later stages only break ties: keep the last good solution

        best = float(pulp.value(targets[name]) or 0.0)
        scale = expr["scale"][name]
        values.append(best / scale if scale > 0 else 1.0)
        locks.append((name, best))
        new_alloc = {k: int(round(pulp.value(v) or 0.0)) for k, v in nv.items()}
        reuse_alloc = {k: int(round(pulp.value(v) or 0.0)) for k, v in rv.items()}

    checks = verify_solution_constraints(scenario, new_alloc, reuse_alloc, allow_reuse=spec.allow_reuse)
    alloc_df, summary = compute_plan_metrics(scenario, new_alloc, reuse_alloc)
    return PlanResult(
        plan=spec, status="Optimal" if checks["all_passed"] else "ConstraintViolation",
        is_optimal=bool(checks["all_passed"]),
        primary_value=round(values[0], 6),
        secondary_value=round(values[1], 6) if len(values) > 1 else 0.0,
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
    time_limit: float = 2.0,
) -> PlanResult:
    """Solve a single policy plan using 2-stage lexicographic MILP.

    time_limit caps each HiGHS stage in seconds (bulk runs pass a smaller value).
    """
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
        return _solve_with_highs(scenario, spec, dis, ln, lr, time_limit=time_limit)
    if HAS_PULP:
        return _solve_with_pulp(scenario, spec, dis, ln, lr, time_limit=time_limit)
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
