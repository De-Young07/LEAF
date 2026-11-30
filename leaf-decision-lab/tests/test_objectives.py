from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leaf import load_scenario, solve_all_plans

SCENARIO_PATH = Path(__file__).resolve().parents[1] / "data" / "demo_scenario.json"


def test_baseline_uses_no_reuse():
    sc = load_scenario(SCENARIO_PATH)
    res = solve_all_plans(sc)
    base = res["procurement_baseline"]
    assert base.summary["reusable_units_deployed"] == 0
    assert base.summary["avoided_procurement_cost"] == 0


def test_coverage_beats_baseline_on_fulfilment():
    sc = load_scenario(SCENARIO_PATH)
    res = solve_all_plans(sc)
    assert res["coverage_first"].summary["overall_fulfilment_pct"] > res["procurement_baseline"].summary["overall_fulfilment_pct"]


def test_equity_raises_minimum_cluster_floor():
    sc = load_scenario(SCENARIO_PATH)
    res = solve_all_plans(sc)
    eq = res["equity_first"].summary["min_cluster_fulfilment_pct"]
    cov = res["coverage_first"].summary["min_cluster_fulfilment_pct"]
    base = res["procurement_baseline"].summary["min_cluster_fulfilment_pct"]
    assert eq >= cov
    assert eq > base


def test_circularity_maximises_reusable_stock_deployment():
    sc = load_scenario(SCENARIO_PATH)
    res = solve_all_plans(sc)
    circ = res["circularity_first"].summary
    assert circ["reusable_units_deployed"] == circ["total_reusable_stock"]
    assert circ["reuse_stock_utilization_pct"] == 100.0


def test_cluster_fulfilment_is_unit_weighted():
    sc = load_scenario(SCENARIO_PATH)
    res = solve_all_plans(sc)
    for result in res.values():
        df = result.allocation_df
        for c_id, pct in result.summary["cluster_fulfilment_pct"].items():
            rows = df[df["cluster_id"] == c_id]
            expected = rows["total_units"].sum() / rows["demand"].sum() * 100.0
            assert abs(pct - expected) < 0.01


def test_reuse_plans_are_distinct_trade_offs():
    sc = load_scenario(SCENARIO_PATH)
    res = solve_all_plans(sc)
    cov, eq, circ = (res[k].summary for k in ("coverage_first", "equity_first", "circularity_first"))
    # Coverage delivers the most kits, equity has the highest floor, circularity reuses the most.
    assert cov["resource_units_supplied"] >= max(eq["resource_units_supplied"], circ["resource_units_supplied"])
    assert eq["min_cluster_fulfilment_pct"] > cov["min_cluster_fulfilment_pct"]
    assert circ["reusable_units_deployed"] > cov["reusable_units_deployed"]
