"""Decision Stress Testing engine: re-solves MILP under scenario shocks."""

import copy
from typing import Any, Dict, List, Optional

from leaf.optimizer import solve_plan


DEFAULT_SHOCKS: List[Dict[str, Any]] = [
    {
        "shock_id": "budget_cut_20",
        "label": "Budget -20% (₦24M)",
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
