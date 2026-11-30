"""LEAF Decision Laboratory optimisation and audit package."""

from leaf.objectives import PLANS, PlanSpec
from leaf.optimizer import load_scenario, solve_plan, solve_all_plans, PlanResult
from leaf.receipt import build_decision_receipt, receipt_to_json, receipt_to_csv, receipt_to_html
from leaf.stress_test import (
    run_stress_tests,
    run_custom_contingency,
    run_monte_carlo_robustness,
    apply_shock,
    DEFAULT_SHOCKS,
)
from leaf.scenarios import (
    build_global_crisis_scenario,
    build_nigeria_state_scenario,
    list_nigeria_states,
    list_scenario_catalog,
    parse_csv_scenario,
)

__all__ = [
    "PLANS",
    "PlanSpec",
    "PlanResult",
    "load_scenario",
    "solve_plan",
    "solve_all_plans",
    "build_decision_receipt",
    "receipt_to_json",
    "receipt_to_csv",
    "receipt_to_html",
    "run_stress_tests",
    "run_custom_contingency",
    "run_monte_carlo_robustness",
    "apply_shock",
    "DEFAULT_SHOCKS",
    "build_global_crisis_scenario",
    "build_nigeria_state_scenario",
    "list_nigeria_states",
    "list_scenario_catalog",
    "parse_csv_scenario",
]
