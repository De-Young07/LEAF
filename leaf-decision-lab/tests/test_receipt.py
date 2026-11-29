import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leaf import (
    load_scenario,
    solve_all_plans,
    build_decision_receipt,
    receipt_to_json,
    receipt_to_csv,
    receipt_to_html,
)

SCENARIO_PATH = Path(__file__).resolve().parents[1] / "data" / "demo_scenario.json"
EVIDENCE_PATH = Path(__file__).resolve().parents[1] / "data" / "evidence_sources.json"


def test_receipt_generation_and_exports():
    sc = load_scenario(SCENARIO_PATH)
    ev = load_scenario(EVIDENCE_PATH)
    results = solve_all_plans(sc)

    receipt = build_decision_receipt(sc, "equity_first", results, evidence=ev)
    assert receipt["scenario_id"] == sc["scenario_id"]
    assert receipt["selected_policy"]["key"] == "equity_first"
    assert receipt["constraint_checks"]["all_passed"] is True
    assert set(receipt["alternative_plan_comparison"].keys()) == set(results.keys())
    assert len(receipt["known_limitations"]) >= 3

    parsed = json.loads(receipt_to_json(receipt))
    assert parsed["selected_policy"]["key"] == "equity_first"

    csv_text = receipt_to_csv(results["equity_first"])
    assert "plan_key" in csv_text
    assert "equity_first" in csv_text

    html_text = receipt_to_html(receipt)
    assert "LEAF Decision Receipt" in html_text
    assert "Equity First" in html_text
