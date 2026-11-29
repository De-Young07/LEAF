from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from leaf.optimizer import load_scenario, solve_all_plans
from leaf.receipt import build_decision_receipt
from leaf.stress_test import run_stress_tests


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
        self.scenario = load_scenario(scenario_path)
        self.evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        self._results = None
        self._stress_cache: dict[str, dict[str, Any]] = {}
        self.geospatial_dir = scenario_path.parent / "geospatial"

    def all_plans(self):
        if self._results is None:
            self._results = solve_all_plans(self.scenario)
        return self._results

    def summary(self) -> dict[str, Any]:
        return {
            "scenario": self.scenario,
            "provenance": "Illustrative",
            "warning": "Coordinates, school clusters, assets, costs, and routes are fictional demonstration inputs.",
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
        for cluster_id, cluster in self.scenario["clusters"].items():
            lon, lat = self.DEMO_COORDINATES[cluster_id]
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
