from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leaf import load_scenario, run_stress_tests

SCENARIO_PATH = Path(__file__).resolve().parents[1] / "data" / "demo_scenario.json"


def test_stress_tests_produce_valid_shock_deltas():
    sc = load_scenario(SCENARIO_PATH)
    out = run_stress_tests(sc, "equity_first")
    assert out["plan_key"] == "equity_first"
    assert len(out["results"]) == 4

    by_id = {r["shock_id"]: r for r in out["results"]}
    assert by_id["budget_cut_20"]["is_optimal"]
    assert by_id["budget_cut_20"]["deltas"]["units_supplied"] < 0
    assert by_id["stock_shortage_50"]["deltas"]["reusable_units_deployed"] < 0
    assert by_id["demand_surge_25"]["deltas"]["avg_cell_fulfilment_pp"] < 0
