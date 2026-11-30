"""Input validation and post-solve constraint verification."""

from typing import Any, Dict, List, Tuple


def reuse_limit(s_info: Dict[str, Any], c_id: str) -> int:
    """Stored kits of one type that a cluster may draw on.

    With "stock_by_cluster" each cluster can only reuse what is stored in its
    own place (stock does not cross borders). Without it, the kit type has one
    shared pool open to the clusters in "eligible_clusters".
    """
    by_cluster = s_info.get("stock_by_cluster")
    if by_cluster is not None:
        return int(by_cluster.get(c_id, 0))
    return int(s_info["reusable_stock"]) if c_id in s_info["eligible_clusters"] else 0


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_scenario(scenario: Dict[str, Any]) -> List[str]:
    """Validate scenario structure and non-negative numeric parameters.

    Returns a list of plain-language errors (empty when the scenario is usable).
    Never raises on malformed input, so it is safe to call on uploaded data.
    """
    errors: List[str] = []
    budget = scenario.get("budget")
    if not _is_number(budget) or budget < 0:
        errors.append("Budget must be non-negative.")
    clusters = scenario.get("clusters")
    skus = scenario.get("skus")
    if not isinstance(clusters, dict) or not isinstance(skus, dict) or not clusters or not skus:
        errors.append("Scenario must define at least one cluster and one SKU.")
        return errors

    for s_id, s_info in skus.items():
        if not isinstance(s_info, dict):
            errors.append(f"SKU {s_id} must be an object.")
            continue
        for field in ("new_cost", "reuse_cost", "reusable_stock"):
            if not _is_number(s_info.get(field)):
                errors.append(f"SKU {s_id} is missing a numeric {field}.")
        if _is_number(s_info.get("new_cost")) and _is_number(s_info.get("reuse_cost")):
            if s_info["new_cost"] < 0 or s_info["reuse_cost"] < 0:
                errors.append(f"SKU {s_id} has negative unit cost.")
        if _is_number(s_info.get("reusable_stock")) and s_info["reusable_stock"] < 0:
            errors.append(f"SKU {s_id} has negative reusable stock.")
        eligible = s_info.get("eligible_clusters")
        if not isinstance(eligible, list):
            errors.append(f"SKU {s_id} must list eligible_clusters (use [] for none).")
        else:
            unknown = [c for c in eligible if c not in clusters]
            if unknown:
                errors.append(f"SKU {s_id} lists unknown clusters: {', '.join(map(str, unknown))}.")
        by_cluster = s_info.get("stock_by_cluster")
        if by_cluster is not None:
            if not isinstance(by_cluster, dict) or any(
                c not in clusters or not _is_number(v) or v < 0 for c, v in by_cluster.items()
            ):
                errors.append(f"SKU {s_id} stock_by_cluster must map known clusters to non-negative stock.")
            elif _is_number(s_info.get("reusable_stock")) and sum(by_cluster.values()) != s_info["reusable_stock"]:
                errors.append(f"SKU {s_id} stock_by_cluster must add up to reusable_stock.")
        served = s_info.get("learners_served", 1)
        if not _is_number(served) or served < 1:
            errors.append(f"SKU {s_id} learners_served must be 1 or more.")

    for c_id, c_info in clusters.items():
        demand = c_info.get("demand") if isinstance(c_info, dict) else None
        if not isinstance(demand, dict):
            errors.append(f"Cluster {c_id} must define demand per SKU.")
            continue
        for s_id in skus:
            if s_id not in demand:
                errors.append(f"Cluster {c_id} missing demand for SKU {s_id}.")
            elif not _is_number(demand[s_id]) or demand[s_id] < 0:
                errors.append(f"Cluster {c_id} has negative demand for SKU {s_id}.")
    return errors


def verify_solution_constraints(
    scenario: Dict[str, Any],
    new_alloc: Dict[Tuple[str, str], int],
    reuse_alloc: Dict[Tuple[str, str], int],
    allow_reuse: bool = True,
) -> Dict[str, bool]:
    """Independently verify all hard MILP constraints on the returned integer solution."""
    clusters = scenario["clusters"]
    skus = scenario["skus"]
    budget = float(scenario["budget"])

    total_spend = 0.0
    non_negative_int = True
    demand_respected = True
    eligibility_respected = True
    reuse_policy_respected = True
    stock_respected = True

    for c_id, c_info in clusters.items():
        for s_id, s_info in skus.items():
            n_u = new_alloc.get((c_id, s_id), 0)
            r_u = reuse_alloc.get((c_id, s_id), 0)

            if not (isinstance(n_u, int) and isinstance(r_u, int)) or n_u < 0 or r_u < 0:
                non_negative_int = False
            if n_u + r_u > int(c_info["demand"][s_id]):
                demand_respected = False
            if r_u > 0 and c_id not in s_info["eligible_clusters"]:
                eligibility_respected = False
            if r_u > reuse_limit(s_info, c_id) and c_id in s_info["eligible_clusters"]:
                stock_respected = False
            if not allow_reuse and r_u > 0:
                reuse_policy_respected = False

            total_spend += n_u * float(s_info["new_cost"]) + r_u * float(s_info["reuse_cost"])

    for s_id, s_info in skus.items():
        used = sum(reuse_alloc.get((c_id, s_id), 0) for c_id in clusters)
        if used > int(s_info["reusable_stock"]):
            stock_respected = False

    budget_respected = total_spend <= budget + 1e-6

    checks = {
        "budget_within_limit": budget_respected,
        "demand_not_exceeded": demand_respected,
        "reusable_stock_not_exceeded": stock_respected,
        "eligible_destinations_only": eligibility_respected,
        "non_negative_integers": non_negative_int,
        "reuse_policy_respected": reuse_policy_respected,
    }
    checks["all_passed"] = all(checks.values())
    return checks
