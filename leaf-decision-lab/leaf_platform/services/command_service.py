from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from leaf.optimizer import load_scenario, solve_all_plans
from leaf.receipt import build_decision_receipt
from leaf.scenarios import (
    build_global_crisis_scenario,
    build_nigeria_state_scenario,
    list_scenario_catalog,
    parse_csv_scenario,
)
from leaf.stress_test import (
    run_custom_contingency,
    run_monte_carlo_robustness,
    run_stress_tests,
)


class CommandService:
    """Owns deterministic scenario runs. No AI method can alter this output."""

    # Deliberately fictional coordinates for the demo world, never Oyo locations.
    DEMO_COORDINATES = {
        "A": [3.35, 7.65],
        "B": [3.55, 7.82],
        "C": [3.78, 7.58],
        "HUB": [3.57, 7.70],
    }

    def __init__(self, scenario_path: Path, evidence_path: Path):
        self.scenario_path = scenario_path
        self.evidence_path = evidence_path
        self.data_dir = scenario_path.parent
        self.geospatial_dir = self.data_dir / "geospatial"
        self.evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        # Default to real Global Highest-Need Crisis data; falls back to demo_scenario.json if base CSVs missing
        try:
            self.scenario = build_global_crisis_scenario(self.data_dir, focus="highest_need", top_n=8)
        except FileNotFoundError:
            self.scenario = load_scenario(scenario_path)
        self._results = None
        self._stress_cache: dict[str, dict[str, Any]] = {}
        self._mc_cache: dict[str, Any] | None = None

    def catalog(self) -> dict[str, Any]:
        return list_scenario_catalog(self.data_dir)

    def _set_scenario(self, new_scenario: dict[str, Any]) -> dict[str, Any]:
        self.scenario = new_scenario
        self._results = None
        self._stress_cache = {}
        self._mc_cache = None
        return self.summary()

    def select_scenario(
        self,
        preset_id: str,
        state_name: str = "Oyo",
        budget: int | None = None,
    ) -> dict[str, Any]:
        if preset_id == "global_highest_need":
            sc = build_global_crisis_scenario(
                self.data_dir, focus="highest_need", top_n=8, budget_usd=budget or 30_000_000
            )
        elif preset_id == "global_retention_cliff":
            sc = build_global_crisis_scenario(
                self.data_dir, focus="retention_cliff", top_n=8, budget_usd=budget or 30_000_000
            )
        elif preset_id == "nigeria_state":
            sc = build_nigeria_state_scenario(
                self.data_dir, state_name=state_name, max_lgas=10, budget_ngn=budget or 120_000_000
            )
        elif preset_id == "demo_3x3":
            sc = load_scenario(self.scenario_path)
            if budget is not None:
                sc["budget"] = int(budget)
        else:
            raise ValueError(f"Unknown scenario preset: {preset_id}")
        return self._set_scenario(sc)

    def upload_csv_scenario(
        self,
        csv_text: str,
        budget: int,
        currency_symbol: str = "₦",
        title: str = "Custom Uploaded Scenario",
    ) -> dict[str, Any]:
        sc = parse_csv_scenario(csv_text, budget=budget, currency_symbol=currency_symbol, title=title)
        return self._set_scenario(sc)

    def all_plans(self):
        if self._results is None:
            self._results = solve_all_plans(self.scenario)
        return self._results

    def summary(self) -> dict[str, Any]:
        return {
            "scenario": self.scenario,
            "provenance": self.scenario.get("classification", "Sourced + Parameterized"),
            "warning": self.scenario.get("description", ""),
            "plans": {
                key: result.summary if result.is_optimal else {"status": result.status, "error": result.error_message}
                for key, result in self.all_plans().items()
            },
        }

    def run(self, plan_key: str, reviewer_name: str = "Pending human approval") -> dict[str, Any]:
        results = self.all_plans()
        if plan_key not in results:
            raise KeyError(f"Unknown plan: {plan_key}")
        chosen = results[plan_key]
        if not chosen.is_optimal:
            return {"status": chosen.status, "error": chosen.error_message}
        receipt = build_decision_receipt(
            scenario=self.scenario,
            selected_plan_key=plan_key,
            all_results=results,
            evidence=self.evidence,
            reviewer_name=reviewer_name,
            approval_status="PENDING_REVIEW",
        )
        return {
            "status": "optimal",
            "plan_key": plan_key,
            "plan_name": chosen.plan.name,
            "summary": chosen.summary,
            "allocation": chosen.allocation_df.to_dict(orient="records"),
            "receipt": receipt,
            "simulation": self.simulation_events(plan_key),
        }

    def map_layers(self) -> dict[str, Any]:
        features = []
        for idx, (cluster_id, cluster) in enumerate(self.scenario["clusters"].items()):
            lon, lat = self.DEMO_COORDINATES.get(cluster_id, [3.4 + idx * 0.15, 7.6 + (idx % 3) * 0.1])
            features.append({
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": {
                    "id": cluster_id,
                    "name": cluster["name"],
                    "demand_units": sum(cluster["demand"].values()),
                    "classification": "Illustrative",
                },
            })
        hub_lon, hub_lat = self.DEMO_COORDINATES["HUB"]
        return {
            "type": "FeatureCollection",
            "features": features,
            "asset_hub": {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [hub_lon, hub_lat]},
                "properties": {"name": "LEAF Demonstration Reuse Hub", "classification": "Illustrative"},
            },
        }

    def geospatial_context(self) -> dict[str, Any]:
        lineage_path = self.geospatial_dir / "dsn_geospatial_lineage.json"
        if not lineage_path.exists():
            return {"available": False, "message": "Contextual Nigeria map artifacts have not been prepared."}
        lineage = json.loads(lineage_path.read_text(encoding="utf-8"))
        return {
            "available": True,
            "boundary_features": lineage["boundary_features"],
            "education_anchor_count": lineage["education_anchor_count"],
            "use": lineage["use"],
            "prohibited": lineage["prohibited"],
        }

    def lga_boundaries(self) -> dict[str, Any]:
        path = self.geospatial_dir / "nigeria_lga_boundaries.geojson"
        if not path.exists():
            raise FileNotFoundError("Run scripts/prepare_dsn_geospatial_artifacts.py first.")
        return json.loads(path.read_text(encoding="utf-8"))

    def education_anchors(self, shape_id: str, limit: int = 150) -> dict[str, Any]:
        path = self.geospatial_dir / "nigeria_education_anchors.json"
        if not path.exists():
            raise FileNotFoundError("Run scripts/prepare_dsn_geospatial_artifacts.py first.")
        all_anchors = json.loads(path.read_text(encoding="utf-8"))
        matched = [row for row in all_anchors if row["shapeID"] == shape_id]
        return {
            "shapeID": shape_id,
            "total": len(matched),
            "returned": min(len(matched), limit),
            "items": matched[:limit],
            "classification": "Sourced contextual anchor",
            "limitation": "These crowd-sourced facility anchors do not prove current school operation, enrolment, inventory, need, or allocation eligibility.",
        }

    def simulation_events(self, plan_key: str) -> list[dict[str, Any]]:
        result = self.all_plans()[plan_key]
        if not result.is_optimal:
            return []
        events = []
        for index, row in enumerate(result.allocation_df.to_dict(orient="records")):
            reused = int(row.get("reuse_units") or 0)
            new_units = int(row.get("new_units") or 0)
            if not (reused or new_units):
                continue
            events.append({
                "sequence": index + 1,
                "cluster_id": row["cluster_id"],
                "sku": row["sku_id"],
                "reused_units": reused,
                "new_units": new_units,
                "state_path": ["requested", "validated", "approved", "in_transit", "received", "verified"],
                "classification": "Derived",
            })
        return events

    def stress_test(self, plan_key: str) -> dict[str, Any]:
        if plan_key not in self.all_plans():
            raise KeyError(f"Unknown plan: {plan_key}")
        if plan_key not in self._stress_cache:
            self._stress_cache[plan_key] = run_stress_tests(self.scenario, plan_key)
        return self._stress_cache[plan_key]

    def custom_contingency(
        self,
        plan_key: str,
        budget_multiplier: float = 1.0,
        stock_multiplier: float = 1.0,
        reuse_cost_multiplier: float = 1.0,
        demand_multiplier: float = 1.0,
        disabled_clusters: list[str] | None = None,
        locked_fraction: float = 0.0,
    ) -> dict[str, Any]:
        if plan_key not in self.all_plans():
            raise KeyError(f"Unknown plan: {plan_key}")
        return run_custom_contingency(
            self.scenario,
            plan_key=plan_key,
            budget_multiplier=budget_multiplier,
            stock_multiplier=stock_multiplier,
            reuse_cost_multiplier=reuse_cost_multiplier,
            demand_multiplier=demand_multiplier,
            disabled_clusters=disabled_clusters,
            locked_fraction=locked_fraction,
        )

    def monte_carlo(self, n_runs: int = 30) -> dict[str, Any]:
        if self._mc_cache is None or self._mc_cache.get("n_runs") != n_runs:
            self._mc_cache = run_monte_carlo_robustness(self.scenario, n_runs=n_runs)
        return self._mc_cache
