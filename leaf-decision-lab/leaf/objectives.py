"""Policy plan definitions and lexicographic objective specifications."""

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class PlanSpec:
    key: str
    name: str
    short_label: str
    primary_objective: str
    secondary_objective: str
    allow_reuse: bool
    description: str


PLANS: Dict[str, PlanSpec] = {
    "procurement_baseline": PlanSpec(
        key="procurement_baseline",
        name="New-Procurement Baseline",
        short_label="Procurement Baseline",
        primary_objective="Maximise requests met, buying new only (no reuse)",
        secondary_objective="Minimise total spending",
        allow_reuse=False,
        description="Conventional procurement-only benchmark; reusable inventory is left unused.",
    ),
    "coverage_first": PlanSpec(
        key="coverage_first",
        name="Coverage First",
        short_label="Coverage",
        primary_objective="Maximise requests met across all clusters",
        secondary_objective="Minimise total spending",
        allow_reuse=True,
        description="Maximises overall request fulfilment using both new purchases and compatible reusable stock.",
    ),
    "equity_first": PlanSpec(
        key="equity_first",
        name="Equity First",
        short_label="Equity",
        primary_objective="Maximise the lowest cluster's share of requests met (maximin fairness)",
        secondary_objective="Maximise requests met overall",
        allow_reuse=True,
        description="Raises the floor for the least-served school cluster before optimising overall fulfilment.",
    ),
    "circularity_first": PlanSpec(
        key="circularity_first",
        name="Circularity First",
        short_label="Circularity",
        primary_objective="Maximise proportion of eligible reusable inventory deployed",
        secondary_objective="Maximise requests met overall with the remaining budget",
        allow_reuse=True,
        description="Deploys all feasible reusable stock first, then spends what is left of the budget on new kits.",
    ),
}
