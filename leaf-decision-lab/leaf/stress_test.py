"""Decision Stress Testing, Mid-Cycle Contingency Recovery, and Monte Carlo Robustness."""

import copy
from typing import Any, Dict, List, Optional, Set, Tuple
import numpy as np

from leaf.objectives import PLANS
from leaf.optimizer import solve_plan


DEFAULT_SHOCKS: List[Dict[str, Any]] = [
    {
        "shock_id": "budget_cut_20",
        "label": "Budget -20%",
        "description": "Available planning budget drops by 20%.",
        "budget_multiplier": 0.80,
        "stock_multiplier": 1.0,
        "reuse_cost_multiplier": 1.0,
        "demand_multiplier": 1.0,
    },
    {
        "shock_id": "stock_shortage_50",
        "label": "Reusable Stock -50%",
        "description": "Half of refurbishable inventory is unavailable or fails inspection.",
        "budget_multiplier": 1.0,
        "stock_multiplier": 0.50,
        "reuse_cost_multiplier": 1.0,
        "demand_multiplier": 1.0,
    },
    {
        "shock_id": "transport_cost_surge_40",
        "label": "Reuse/Transport Cost +40%",
        "description": "Refurbishment and transfer logistics costs rise by 40%.",
        "budget_multiplier": 1.0,
        "stock_multiplier": 1.0,
        "reuse_cost_multiplier": 1.40,
        "demand_multiplier": 1.0,
    },
    {
        "shock_id": "demand_surge_25",
        "label": "Cluster Demand +25%",
        "description": "Declared resource requests increase by 25% across all clusters.",
        "budget_multiplier": 1.0,
        "stock_multiplier": 1.0,
        "reuse_cost_multiplier": 1.0,
        "demand_multiplier": 1.25,
    },
]


def apply_shock(
    scenario: Dict[str, Any],
    budget_multiplier: float = 1.0,
    stock_multiplier: float = 1.0,
    reuse_cost_multiplier: float = 1.0,
    demand_multiplier: float = 1.0,
) -> Dict[str, Any]:
    """Return a deep-copied scenario with deterministic shock multipliers applied."""
    shocked = copy.deepcopy(scenario)
    shocked["budget"] = int(round(float(scenario["budget"]) * budget_multiplier))
    for s_info in shocked["skus"].values():
        s_info["reusable_stock"] = int(round(int(s_info["reusable_stock"]) * stock_multiplier))
        s_info["reuse_cost"] = int(round(int(s_info["reuse_cost"]) * reuse_cost_multiplier))
    for c_info in shocked["clusters"].values():
        for s_id, dem in c_info["demand"].items():
            c_info["demand"][s_id] = int(round(int(dem) * demand_multiplier))
    return shocked


def run_stress_tests(
    scenario: Dict[str, Any],
    plan_key: str,
    shocks: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Run baseline + shock scenarios for a policy plan and compute resilience deltas."""
    baseline = solve_plan(scenario, plan_key)
    if not baseline.is_optimal:
        return {
            "plan_key": plan_key,
            "status": baseline.status,
            "error": baseline.error_message,
            "results": [],
        }

    base_s = baseline.summary
    shock_list = shocks if shocks is not None else DEFAULT_SHOCKS
    rows: List[Dict[str, Any]] = []

    for shock in shock_list:
        shocked_sc = apply_shock(
            scenario,
            budget_multiplier=shock.get("budget_multiplier", 1.0),
            stock_multiplier=shock.get("stock_multiplier", 1.0),
            reuse_cost_multiplier=shock.get("reuse_cost_multiplier", 1.0),
            demand_multiplier=shock.get("demand_multiplier", 1.0),
        )
        res = solve_plan(shocked_sc, plan_key)
        if not res.is_optimal:
            rows.append(
                {
                    "shock_id": shock["shock_id"],
                    "label": shock["label"],
                    "description": shock["description"],
                    "status": res.status,
                    "is_optimal": False,
                    "error": res.error_message,
                }
            )
            continue

        rs = res.summary
        rows.append(
            {
                "shock_id": shock["shock_id"],
                "label": shock["label"],
                "description": shock["description"],
                "status": res.status,
                "is_optimal": True,
                "classification": "Derived",
                "summary": rs,
                "deltas": {
                    "units_supplied": rs["resource_units_supplied"] - base_s["resource_units_supplied"],
                    "avg_cell_fulfilment_pp": round(
                        rs["avg_cell_fulfilment_pct"] - base_s["avg_cell_fulfilment_pct"], 2
                    ),
                    "min_cluster_fulfilment_pp": round(
                        rs["min_cluster_fulfilment_pct"] - base_s["min_cluster_fulfilment_pct"], 2
                    ),
                    "reusable_units_deployed": (
                        rs["reusable_units_deployed"] - base_s["reusable_units_deployed"]
                    ),
                    "new_procurement_cost": rs["new_procurement_cost"] - base_s["new_procurement_cost"],
                    "total_spend": rs["total_spend"] - base_s["total_spend"],
                },
            }
        )

    return {
        "plan_key": plan_key,
        "plan_name": baseline.plan.name,
        "classification": "Derived",
        "baseline_summary": base_s,
        "results": rows,
    }


def run_custom_contingency(
    scenario: Dict[str, Any],
    plan_key: str,
    budget_multiplier: float = 1.0,
    stock_multiplier: float = 1.0,
    reuse_cost_multiplier: float = 1.0,
    demand_multiplier: float = 1.0,
    disabled_clusters: Optional[List[str]] = None,
    locked_fraction: float = 0.0,
) -> Dict[str, Any]:
    """Mid-cycle recovery: lock already-dispatched fraction, disable unreachable clusters, re-solve."""
    baseline = solve_plan(scenario, plan_key)
    if not baseline.is_optimal:
        return {"status": baseline.status, "is_optimal": False, "error": baseline.error_message}

    locked_new: Dict[Tuple[str, str], int] = {}
    locked_reuse: Dict[Tuple[str, str], int] = {}
    frac = max(0.0, min(1.0, float(locked_fraction)))
    if frac > 0.0:
        for row in baseline.allocation_df.to_dict(orient="records"):
            key = (row["cluster_id"], row["sku_id"])
            locked_new[key] = int(row["new_units"] * frac)
            locked_reuse[key] = int(row["reuse_units"] * frac)

    shocked = apply_shock(
        scenario,
        budget_multiplier=budget_multiplier,
        stock_multiplier=stock_multiplier,
        reuse_cost_multiplier=reuse_cost_multiplier,
        demand_multiplier=demand_multiplier,
    )
    dis_set: Set[str] = set(disabled_clusters or ())
    res = solve_plan(
        shocked,
        plan_key,
        disabled_clusters=dis_set,
        locked_new=locked_new,
        locked_reuse=locked_reuse,
    )
    if not res.is_optimal:
        return {
            "status": res.status,
            "is_optimal": False,
            "plan_key": plan_key,
            "error": res.error_message,
            "disabled_clusters": sorted(dis_set),
            "locked_fraction": frac,
        }

    base_s = baseline.summary
    rs = res.summary
    return {
        "status": res.status,
        "is_optimal": True,
        "plan_key": plan_key,
        "plan_name": res.plan.name,
        "classification": "Derived",
        "disabled_clusters": sorted(dis_set),
        "locked_fraction": frac,
        "baseline_summary": base_s,
        "summary": rs,
        "allocation": res.allocation_df.to_dict(orient="records"),
        "deltas": {
            "units_supplied": rs["resource_units_supplied"] - base_s["resource_units_supplied"],
            "avg_cell_fulfilment_pp": round(rs["avg_cell_fulfilment_pct"] - base_s["avg_cell_fulfilment_pct"], 2),
            "min_cluster_fulfilment_pp": round(
                rs["min_cluster_fulfilment_pct"] - base_s["min_cluster_fulfilment_pct"], 2
            ),
            "reusable_units_deployed": rs["reusable_units_deployed"] - base_s["reusable_units_deployed"],
            "total_spend": rs["total_spend"] - base_s["total_spend"],
        },
    }


def run_monte_carlo_robustness(
    scenario: Dict[str, Any],
    n_runs: int = 30,
    seed: int = 42,
    equity_floor_pct: float = 40.0,
) -> Dict[str, Any]:
    """Evaluate all 4 policies across N randomized shock combinations (HiGHS speed)."""
    rng = np.random.default_rng(seed)
    c_ids = list(scenario["clusters"].keys())

    trials = []
    for _ in range(n_runs):
        b_m = float(rng.uniform(0.70, 1.05))
        s_m = float(rng.uniform(0.40, 1.00))
        r_m = float(rng.uniform(1.00, 1.60))
        d_m = float(rng.uniform(0.95, 1.30))
        dis = {str(rng.choice(c_ids))} if (len(c_ids) >= 3 and rng.random() < 0.25) else set()
        trials.append((apply_shock(scenario, b_m, s_m, r_m, d_m), dis))

    policy_stats: Dict[str, Any] = {}
    for p_key, spec in PLANS.items():
        avg_fulfils: List[float] = []
        min_clusters: List[float] = []
        reuses: List[int] = []
        infeasible = 0
        survived = 0

        for sc_t, dis in trials:
            res = solve_plan(sc_t, p_key, disabled_clusters=dis)
            if not res.is_optimal:
                infeasible += 1
                continue
            avg_f = res.summary["avg_cell_fulfilment_pct"]
            # Check active cluster floor
            active_scores = [
                v for cid, v in res.summary["cluster_fulfilment_pct"].items() if cid not in dis
            ] or list(res.summary["cluster_fulfilment_pct"].values())
            min_c = min(active_scores)
            avg_fulfils.append(avg_f)
            min_clusters.append(min_c)
            reuses.append(res.summary["reusable_units_deployed"])
            if min_c >= equity_floor_pct:
                survived += 1

        policy_stats[p_key] = {
            "plan_name": spec.name,
            "trials": n_runs,
            "feasible_count": len(avg_fulfils),
            "infeasible_count": infeasible,
            "survival_rate_pct": round(survived / n_runs * 100.0, 1),
            "mean_fulfilment_pct": round(float(np.mean(avg_fulfils)), 2) if avg_fulfils else 0.0,
            "p10_fulfilment_pct": round(float(np.percentile(avg_fulfils, 10)), 2) if avg_fulfils else 0.0,
            "p50_fulfilment_pct": round(float(np.percentile(avg_fulfils, 50)), 2) if avg_fulfils else 0.0,
            "p90_fulfilment_pct": round(float(np.percentile(avg_fulfils, 90)), 2) if avg_fulfils else 0.0,
            "mean_min_cluster_pct": round(float(np.mean(min_clusters)), 2) if min_clusters else 0.0,
            "mean_reuse_units": round(float(np.mean(reuses)), 1) if reuses else 0.0,
        }

    return {
        "classification": "Derived",
        "n_runs": n_runs,
        "equity_floor_pct": equity_floor_pct,
        "policies": policy_stats,
    }
