import copy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leaf import load_scenario, solve_all_plans, solve_plan

SCENARIO_PATH = Path(__file__).resolve().parents[1] / "data" / "demo_scenario.json"


def test_zero_budget_produces_zero_allocations():
    sc = copy.deepcopy(load_scenario(SCENARIO_PATH))
    sc["budget"] = 0
    for key, res in solve_all_plans(sc).items():
        assert res.is_optimal, f"{key} failed on zero budget"
        assert res.summary["resource_units_supplied"] == 0
        assert res.summary["total_spend"] == 0
        assert res.constraint_checks["all_passed"]


def test_no_reusable_stock_produces_no_reuse():
    sc = copy.deepcopy(load_scenario(SCENARIO_PATH))
    for sku in sc["skus"].values():
        sku["reusable_stock"] = 0
    for key, res in solve_all_plans(sc).items():
        assert res.is_optimal, f"{key} failed with zero stock"
        assert res.summary["reusable_units_deployed"] == 0
        assert res.constraint_checks["all_passed"]


def test_no_eligible_destination_means_no_transfer():
    sc = copy.deepcopy(load_scenario(SCENARIO_PATH))
    for sku in sc["skus"].values():
        sku["eligible_clusters"] = []
    for key, res in solve_all_plans(sc).items():
        assert res.is_optimal
        assert res.summary["reusable_units_deployed"] == 0
        assert res.constraint_checks["eligible_destinations_only"]


def test_large_budget_satisfies_all_demand():
    sc = copy.deepcopy(load_scenario(SCENARIO_PATH))
    sc["budget"] = 500_000_000
    # Coverage, equity, and baseline should fully satisfy demand with this budget
    for key in ("procurement_baseline", "coverage_first", "equity_first"):
        res = solve_plan(sc, key)
        assert res.is_optimal
        assert res.summary["unmet_demand_units"] == 0
        assert res.summary["avg_cell_fulfilment_pct"] == 100.0
        assert res.constraint_checks["all_passed"]
    # Circularity minimizes spend as secondary, so it may not buy all new units
    circ = solve_plan(sc, "circularity_first")
    assert circ.is_optimal
    assert circ.constraint_checks["all_passed"]


def test_all_plans_obey_hard_constraints():
    sc = load_scenario(SCENARIO_PATH)
    for key, res in solve_all_plans(sc).items():
        assert res.is_optimal, f"{key} not optimal"
        assert res.constraint_checks["all_passed"], f"{key} violated constraints: {res.constraint_checks}"
        assert res.summary["total_spend"] <= sc["budget"]
        assert (res.allocation_df["total_units"] <= res.allocation_df["demand"]).all()


def test_negative_budget_fails_visibly():
    sc = copy.deepcopy(load_scenario(SCENARIO_PATH))
    sc["budget"] = -1000
    res = solve_plan(sc, "coverage_first")
    assert not res.is_optimal
    assert res.status == "InvalidInput"
    assert res.error_message
