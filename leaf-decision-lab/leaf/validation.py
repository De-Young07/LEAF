"""Input validation and post-solve constraint verification."""

from typing import Any, Dict, List, Tuple


def validate_scenario(scenario: Dict[str, Any]) -> List[str]:
    """Validate scenario structure and non-negative numeric parameters."""
    errors: List[str] = []
    if scenario.get("budget", -1) < 0:
        errors.append("Budget must be non-negative.")
    clusters = scenario.get("clusters", {})
    skus = scenario.get("skus", {})
    if not clusters or not skus:
        errors.append("Scenario must define at least one cluster and one SKU.")
        return errors

    for s_id, s_info in skus.items():
        if s_info["new_cost"] < 0 or s_info["reuse_cost"] < 0:
            errors.append(f"SKU {s_id} has negative unit cost.")
        if s_info["reusable_stock"] < 0:
            errors.append(f"SKU {s_id} has negative reusable stock.")

    for c_id, c_info in clusters.items():
        for s_id in skus:
            if s_id not in c_info.get("demand", {}):
                errors.append(f"Cluster {c_id} missing demand for SKU {s_id}.")
            elif c_info["demand"][s_id] < 0:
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
            if not allow_reuse and r_u > 0:
                reuse_policy_respected = False

            total_spend += n_u * float(s_info["new_cost"]) + r_u * float(s_info["reuse_cost"])

    stock_respected = True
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
