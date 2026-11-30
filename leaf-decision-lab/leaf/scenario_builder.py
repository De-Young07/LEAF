"""Build an allocation scenario from a country's evidence profile.

This is the link between the evidence (data/country_profiles.json, built from
the four hackathon datasets) and the Decision Laboratory. It is a pure
function: country indicators + a template in, a scenario dict out. Nothing
here touches the solver, the network or the filesystem.

What is derived from data and what is not:

  Derived from sourced indicators
    - reading kits      <- learning-adjusted years (LAYS) shortfall
    - transition kits   <- primary-to-secondary enrolment drop
  Illustrative (set in the template, never presented as real)
    - pilot size, cluster split, unit costs, reusable stock, budget,
      which clusters each kind of reusable stock can reach.

National averages cannot say anything about individual schools, so every
cluster in a country scenario gets the same per-learner rates.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, Mapping, NamedTuple

REQUIRED_INDICATORS = ("lays", "retention_cliff_pp")


class ScenarioBuildError(ValueError):
    """The country profile lacks the indicators a scenario needs."""


def can_build(country: Mapping[str, Any]) -> bool:
    return all(country.get(key) is not None for key in REQUIRED_INDICATORS)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


# --- Demand rules -----------------------------------------------------------
# A rule turns a country profile into a request for one kit type. To add a kit
# type, add a rule here and reference it from the template; nothing else needs
# to change.

class KitDemand(NamedTuple):
    rate_per_learner: float   # kits requested per pilot learner
    learners_served: int      # learners one kit serves (1 unless shared by a class)
    why: str                  # plain-language explanation shown to the planner


def _lays_shortfall(country: Mapping[str, Any], template: Mapping[str, Any]) -> KitDemand:
    benchmark = float(template["lays_benchmark_years"])
    lays = float(country["lays"])
    rate = _clamp(1.0 - lays / benchmark)
    return KitDemand(rate, 1, (
        f"{country['name']} delivers {lays:g} learning-adjusted years against a "
        f"{benchmark:g}-year benchmark, a {rate:.0%} shortfall. One reading kit per learner in that share."
    ))


def _retention_cliff(country: Mapping[str, Any], template: Mapping[str, Any]) -> KitDemand:
    cliff = float(country["retention_cliff_pp"])
    rate = _clamp(cliff / 100.0)
    primary, secondary = country.get("primary_net_pct"), country.get("secondary_net_pct")
    detail = f" ({primary:g}% primary, {secondary:g}% secondary)" if primary is not None and secondary is not None else ""
    return KitDemand(rate, 1, (
        f"Net enrolment in {country['name']} drops {cliff:g} points between primary and secondary{detail}. "
        f"One transition kit per learner in that share."
    ))


def _per_class(country: Mapping[str, Any], template: Mapping[str, Any]) -> KitDemand:
    per_module = int(template["learners_per_module"])
    return KitDemand(1.0 / per_module, per_module, (
        f"One reusable class module per {per_module} learners, so each module counts for {per_module} learners. "
        "Not driven by a country indicator: every class gets the same sustainability curriculum (SDG 12)."
    ))


DEMAND_RULES: Dict[str, Callable[[Mapping[str, Any], Mapping[str, Any]], KitDemand]] = {
    "lays_shortfall": _lays_shortfall,
    "retention_cliff": _retention_cliff,
    "per_class": _per_class,
}

# Rules whose rate comes from a sourced country indicator.
DATA_DRIVEN_RULES = {"lays_shortfall", "retention_cliff"}


def scenario_id_for(country_code: str) -> str:
    return f"country-{country_code.upper()}"


def build_country_scenario(country: Mapping[str, Any], template: Mapping[str, Any]) -> Dict[str, Any]:
    """Return a solver-ready scenario for one country profile."""
    missing = [key for key in REQUIRED_INDICATORS if country.get(key) is None]
    if missing:
        raise ScenarioBuildError(
            f"{country.get('name', 'This country')} has no {', '.join(missing)} in the hackathon datasets, "
            "so a scenario cannot be derived. Load your own data instead."
        )

    name = country["name"]
    pilot_learners = int(template["pilot_learners"])

    learners = {
        c_id: int(round(pilot_learners * float(c_info["learner_share"])))
        for c_id, c_info in template["clusters"].items()
    }

    skus: Dict[str, Any] = {}
    derivation = []
    demand: Dict[str, Dict[str, int]] = {c_id: {} for c_id in learners}
    for s_id, s_tpl in template["skus"].items():
        rule_name = s_tpl["demand_rule"]
        if rule_name not in DEMAND_RULES:
            raise ScenarioBuildError(f"Unknown demand rule '{rule_name}' for kit '{s_id}'.")
        rate, learners_served, why = DEMAND_RULES[rule_name](country, template)

        for c_id, n_learners in learners.items():
            # Ceil so a non-zero rate never rounds a small cluster down to nothing.
            demand[c_id][s_id] = int(math.ceil(n_learners * rate - 1e-9))
        total = sum(demand[c_id][s_id] for c_id in learners)

        skus[s_id] = {
            "name": s_tpl["name"],
            "unit": "kit",
            "addresses": s_tpl["addresses"],
            "why": why,
            "learners_served": learners_served,
            "new_cost": s_tpl["new_cost"],
            "reuse_cost": s_tpl["reuse_cost"],
            "reusable_stock": int(round(total * float(s_tpl["reusable_stock_share"]))),
            "eligible_clusters": list(s_tpl["eligible_clusters"]),
        }
        derivation.append(
            {
                "sku_id": s_id,
                "rule": rule_name,
                "rate_per_learner": round(rate, 4),
                "learners_served": learners_served,
                "basis": "Sourced indicator" if rule_name in DATA_DRIVEN_RULES else "Illustrative",
                "explanation": why,
            }
        )

    clusters = {
        c_id: {
            "name": f"Cluster {c_id}: {c_info['label']} ({name} profile)",
            "short_name": f"Cluster {c_id} ({c_info['label']})",
            "priority_note": c_info.get("priority_note", ""),
            "pilot_learners": learners[c_id],
            "demand": demand[c_id],
        }
        for c_id, c_info in template["clusters"].items()
    }

    return {
        "scenario_id": scenario_id_for(country["code"]),
        "title": template["title"].format(country=name),
        "kind": "country_profile",
        "classification": "Derived from sourced indicators + illustrative assumptions",
        "currency": template["currency"],
        "currency_symbol": template["currency_symbol"],
        "budget": template["budget"],
        "description": template["description"].format(country=name),
        "clusters": clusters,
        "skus": skus,
        "provenance": {
            "template_id": template["template_id"],
            "country": {
                key: country.get(key)
                for key in (
                    "code", "name", "lays", "lays_year", "primary_net_pct", "secondary_net_pct",
                    "retention_cliff_pp", "out_of_school", "out_of_school_year", "need_score", "pressures",
                )
            },
            "derivation": derivation,
            "illustrative_inputs": [
                f"Pilot size ({pilot_learners:,} learners) and its split across clusters",
                "Unit costs, reusable stock and budget",
                "Which clusters each kind of reusable stock can reach",
            ],
            "limitations": [
                "National averages cannot identify schools, so every cluster uses the same per-learner rates.",
                "Kits requested are a planning assumption, not a measured need or a forecast of learning gains.",
            ],
        },
    }
