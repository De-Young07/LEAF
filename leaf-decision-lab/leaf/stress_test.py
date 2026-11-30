"""Decision Stress Testing, Mid-Cycle Contingency Recovery, and Monte Carlo Robustness."""

import copy
import time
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
        if s_info.get("stock_by_cluster") is not None:
            s_info["stock_by_cluster"] = {
                c_id: int(round(int(units) * stock_multiplier)) for c_id, units in s_info["stock_by_cluster"].items()
            }
            s_info["reusable_stock"] = sum(s_info["stock_by_cluster"].values())
        else:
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
                "shocked_budget": shocked_sc["budget"],
                "summary": rs,
                "deltas": {
                    "units_supplied": rs["resource_units_supplied"] - base_s["resource_units_supplied"],
                    "overall_fulfilment_pp": round(
                        rs["overall_fulfilment_pct"] - base_s["overall_fulfilment_pct"], 2
                    ),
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
            "overall_fulfilment_pp": round(rs["overall_fulfilment_pct"] - base_s["overall_fulfilment_pct"], 2),
            "avg_cell_fulfilment_pp": round(rs["avg_cell_fulfilment_pct"] - base_s["avg_cell_fulfilment_pct"], 2),
            "min_cluster_fulfilment_pp": round(
                rs["min_cluster_fulfilment_pct"] - base_s["min_cluster_fulfilment_pct"], 2
            ),
            "reusable_units_deployed": rs["reusable_units_deployed"] - base_s["reusable_units_deployed"],
            "total_spend": rs["total_spend"] - base_s["total_spend"],
        },
    }


# Bulk runs cap each solver stage tightly and always finish a few trials.
BULK_STAGE_TIME_LIMIT = 0.5
MIN_TRIALS_BEFORE_STOPPING = 3


def run_monte_carlo_robustness(
    scenario: Dict[str, Any],
    n_runs: int = 12,
    seed: int = 42,
    equity_floor_pct: float = 40.0,
    time_budget_s: Optional[float] = None,
) -> Dict[str, Any]:
    """Evaluate all 4 policies against the same N random shock combinations.

    Trials are solved one at a time across every policy, so if time_budget_s
    runs out, each policy has still faced exactly the same completed trials.
    The result says how many trials finished ("trials") out of those requested.
    """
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

    stats = {
        p_key: {"fulfil": [], "floor": [], "reuse": [], "infeasible": 0, "survived": 0} for p_key in PLANS
    }
    started = time.monotonic()
    completed = 0
    for sc_t, dis in trials:
        out_of_time = time_budget_s is not None and (time.monotonic() - started) > time_budget_s
        if out_of_time and completed >= MIN_TRIALS_BEFORE_STOPPING:
            break
        for p_key in PLANS:
            res = solve_plan(sc_t, p_key, disabled_clusters=dis, time_limit=BULK_STAGE_TIME_LIMIT)
            st = stats[p_key]
            if not res.is_optimal:
                st["infeasible"] += 1
                continue
            # Floor among the clusters that can still be reached
            active_scores = [
                v for cid, v in res.summary["cluster_fulfilment_pct"].items() if cid not in dis
            ] or list(res.summary["cluster_fulfilment_pct"].values())
            min_c = min(active_scores)
            st["fulfil"].append(res.summary["overall_fulfilment_pct"])
            st["floor"].append(min_c)
            st["reuse"].append(res.summary["reusable_units_deployed"])
            if min_c >= equity_floor_pct:
                st["survived"] += 1
        completed += 1

    policy_stats: Dict[str, Any] = {}
    for p_key, spec in PLANS.items():
        st = stats[p_key]
        fulfil = st["fulfil"]
        policy_stats[p_key] = {
            "plan_name": spec.name,
            "trials": completed,
            "feasible_count": len(fulfil),
            "infeasible_count": st["infeasible"],
            "survival_rate_pct": round(st["survived"] / completed * 100.0, 1) if completed else 0.0,
            "mean_fulfilment_pct": round(float(np.mean(fulfil)), 2) if fulfil else 0.0,
            "p10_fulfilment_pct": round(float(np.percentile(fulfil, 10)), 2) if fulfil else 0.0,
            "p50_fulfilment_pct": round(float(np.percentile(fulfil, 50)), 2) if fulfil else 0.0,
            "p90_fulfilment_pct": round(float(np.percentile(fulfil, 90)), 2) if fulfil else 0.0,
            "mean_min_cluster_pct": round(float(np.mean(st["floor"])), 2) if st["floor"] else 0.0,
            "mean_reuse_units": round(float(np.mean(st["reuse"])), 1) if st["reuse"] else 0.0,
        }

    return {
        "classification": "Derived",
        "n_runs": completed,
        "trials_requested": n_runs,
        "stopped_early": completed < n_runs,
        "equity_floor_pct": equity_floor_pct,
        "policies": policy_stats,
    }
