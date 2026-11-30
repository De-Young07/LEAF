"""Derived allocation metrics (strictly units & requests, never conflated with unique learners)."""

from typing import Any, Dict, List, Tuple
import pandas as pd


def compute_plan_metrics(
    scenario: Dict[str, Any],
    new_alloc: Dict[Tuple[str, str], int],
    reuse_alloc: Dict[Tuple[str, str], int],
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Compute per-(cluster, sku) table and summary KPIs from integer allocations."""
    clusters = scenario["clusters"]
    skus = scenario["skus"]

    rows: List[Dict[str, Any]] = []
    for c_id, c_info in clusters.items():
        for s_id, s_info in skus.items():
            demand = int(c_info["demand"][s_id])
            n_u = int(new_alloc.get((c_id, s_id), 0))
            r_u = int(reuse_alloc.get((c_id, s_id), 0))
            tot_u = n_u + r_u
            unmet = max(0, demand - tot_u)
            fulfil_pct = (tot_u / demand * 100.0) if demand > 0 else 100.0

            n_cost = n_u * int(s_info["new_cost"])
            r_cost = r_u * int(s_info["reuse_cost"])
            avoided = r_u * (int(s_info["new_cost"]) - int(s_info["reuse_cost"]))

            served_each = float(s_info.get("learners_served", 1))

            rows.append(
                {
                    "cluster_id": c_id,
                    "cluster_name": c_info["short_name"],
                    "sku_id": s_id,
                    "sku_name": s_info["name"],
                    "demand": demand,
                    "new_units": n_u,
                    "reuse_units": r_u,
                    "total_units": tot_u,
                    "unmet_units": unmet,
                    "fulfilment_pct": round(fulfil_pct, 2),
                    "new_cost": n_cost,
                    "reuse_cost": r_cost,
                    "total_cost": n_cost + r_cost,
                    "avoided_new_spend": avoided,
                    "needs_requested": demand * served_each,
                    "needs_met": tot_u * served_each,
                }
            )

    df = pd.DataFrame(rows)

    budget = float(scenario["budget"])
    total_demand = int(df["demand"].sum())
    total_supplied = int(df["total_units"].sum())
    total_reuse = int(df["reuse_units"].sum())
    total_new = int(df["new_units"].sum())
    total_stock = sum(int(s["reusable_stock"]) for s in skus.values())

    # Cluster-level fulfilment: learner needs met / learner needs requested.
    # Each kit counts for the learners it serves ("learners_served", default 1),
    # so with the default this is kits delivered / kits requested. (A plain mean
    # of per-kit-type percentages would let a small device request outweigh a
    # large reading-kit request.)
    by_cluster = df.groupby("cluster_id")[["needs_met", "needs_requested"]].sum()
    cluster_scores = {
        c_id: (float(row["needs_met"]) / float(row["needs_requested"]) * 100.0)
        if row["needs_requested"] > 0 else 100.0
        for c_id, row in by_cluster.iterrows()
    }
    needs_requested = float(df["needs_requested"].sum())
    needs_met = float(df["needs_met"].sum())
    min_cluster_fulfil = min(cluster_scores.values()) if cluster_scores else 0.0

    new_cost_sum = int(df["new_cost"].sum())
    reuse_cost_sum = int(df["reuse_cost"].sum())
    total_spend = new_cost_sum + reuse_cost_sum

    summary = {
        "classification": "Derived",
        "total_demand_units": total_demand,
        "resource_units_supplied": total_supplied,
        "new_units_supplied": total_new,
        "reusable_units_deployed": total_reuse,
        "unmet_demand_units": int(df["unmet_units"].sum()),
        "avg_cell_fulfilment_pct": round(float(df["fulfilment_pct"].mean()), 2),
        "learner_needs_requested": round(needs_requested, 2),
        "learner_needs_met": round(needs_met, 2),
        "overall_fulfilment_pct": round((needs_met / needs_requested * 100.0) if needs_requested > 0 else 100.0, 2),
        "min_cluster_fulfilment_pct": round(float(min_cluster_fulfil), 2),
        "cluster_fulfilment_pct": {k: round(float(v), 2) for k, v in cluster_scores.items()},
        "total_reusable_stock": total_stock,
        "reuse_stock_utilization_pct": round((total_reuse / total_stock * 100.0) if total_stock > 0 else 0.0, 2),
        "reuse_share_of_supply_pct": round((total_reuse / total_supplied * 100.0) if total_supplied > 0 else 0.0, 2),
        "new_procurement_cost": new_cost_sum,
        "reuse_transfer_cost": reuse_cost_sum,
        "total_spend": total_spend,
        "remaining_budget": int(budget - total_spend),
        "avoided_procurement_cost": int(df["avoided_new_spend"].sum()),
    }
    return df, summary
