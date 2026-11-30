from __future__ import annotations

import json
import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Hashable

from leaf.optimizer import solve_all_plans
from leaf.receipt import build_decision_receipt
from leaf.stress_test import (
    run_custom_contingency,
    run_monte_carlo_robustness,
    run_stress_tests,
)
from leaf_platform.services.scenario_registry import ScenarioRegistry


class _LruCache:
    """Small thread-safe cache so repeated requests do not re-solve the MILPs."""

    def __init__(self, max_items: int):
        self._items: OrderedDict[Hashable, Any] = OrderedDict()
        self._max_items = max_items
        self._lock = threading.Lock()

    def get_or_compute(self, key: Hashable, compute: Callable[[], Any]) -> Any:
        with self._lock:
            if key in self._items:
                self._items.move_to_end(key)
                return self._items[key]
        value = compute()  # solve outside the lock; a duplicate solve is harmless
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self._max_items:
                self._items.popitem(last=False)
        return value


class CommandService:
    """Owns deterministic scenario runs. No AI method can alter this output.

    Every method takes a scenario id and resolves it through the registry. The
    service holds no "current scenario", so visitors cannot affect each other.
    Omitting the id uses the registry's default scenario.
    """

    # Deliberately fictional coordinates for the demo world, never real locations.
    DEMO_COORDINATES = {
        "A": [3.35, 7.65],
        "B": [3.55, 7.82],
        "C": [3.78, 7.58],
        "HUB": [3.57, 7.70],
    }

    def __init__(self, registry: ScenarioRegistry, evidence_path: Path, cache_size: int = 32):
        self.registry = registry
        self.data_dir = registry.data_dir
        self.geospatial_dir = self.data_dir / "geospatial"
        self.evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        self._plans = _LruCache(cache_size)
        self._stress = _LruCache(cache_size * 4)
        self._monte_carlo = _LruCache(cache_size)

    def catalog(self) -> dict[str, Any]:
        return self.registry.catalog()

    def all_plans(self, scenario_id: str | None = None):
        sid = self.registry.resolve_id(scenario_id)
        scenario = self.registry.get(sid)
        return self._plans.get_or_compute(sid, lambda: solve_all_plans(scenario))

    def summary(self, scenario_id: str | None = None) -> dict[str, Any]:
        sid = self.registry.resolve_id(scenario_id)
        scenario = self.registry.get(sid)
        return {
            "scenario_id": sid,
            "scenario": scenario,
            "provenance": scenario.get("classification", "Sourced + Parameterized"),
            "warning": scenario.get("description", ""),
            "plans": {
                key: result.summary if result.is_optimal else {"status": result.status, "error": result.error_message}
                for key, result in self.all_plans(sid).items()
            },
        }

    def run(
        self,
        plan_key: str,
        reviewer_name: str = "Pending human approval",
        scenario_id: str | None = None,
    ) -> dict[str, Any]:
        sid = self.registry.resolve_id(scenario_id)
        scenario = self.registry.get(sid)
        results = self.all_plans(sid)
        if plan_key not in results:
            raise KeyError(f"Unknown plan: {plan_key}")
        chosen = results[plan_key]
        if not chosen.is_optimal:
            return {"status": chosen.status, "error": chosen.error_message, "scenario_id": sid}
        receipt = build_decision_receipt(
            scenario=scenario,
            selected_plan_key=plan_key,
            all_results=results,
            evidence=self.evidence,
            reviewer_name=reviewer_name,
            approval_status="PENDING_REVIEW",
        )
        return {
            "status": "optimal",
            "scenario_id": sid,
            "currency_symbol": scenario.get("currency_symbol", "₦"),
            "plan_key": plan_key,
            "plan_name": chosen.plan.name,
            "summary": chosen.summary,
            "allocation": chosen.allocation_df.to_dict(orient="records"),
            "receipt": receipt,
            "simulation": self.simulation_events(plan_key, sid),
        }

    def map_layers(self, scenario_id: str | None = None) -> dict[str, Any]:
        scenario = self.registry.get(scenario_id)
        features = []
        for idx, (cluster_id, cluster) in enumerate(scenario["clusters"].items()):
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

    def simulation_events(self, plan_key: str, scenario_id: str | None = None) -> list[dict[str, Any]]:
        result = self.all_plans(scenario_id)[plan_key]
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

    def _checked(self, plan_key: str, scenario_id: str | None) -> tuple[str, dict[str, Any]]:
        sid = self.registry.resolve_id(scenario_id)
        scenario = self.registry.get(sid)
        if plan_key not in self.all_plans(sid):
            raise KeyError(f"Unknown plan: {plan_key}")
        return sid, scenario

    def stress_test(self, plan_key: str, scenario_id: str | None = None) -> dict[str, Any]:
        sid, scenario = self._checked(plan_key, scenario_id)
        result = self._stress.get_or_compute((sid, plan_key), lambda: run_stress_tests(scenario, plan_key))
        return {**result, "scenario_id": sid, "currency_symbol": scenario.get("currency_symbol", "₦")}

    def custom_contingency(
        self,
        plan_key: str,
        budget_multiplier: float = 1.0,
        stock_multiplier: float = 1.0,
        reuse_cost_multiplier: float = 1.0,
        demand_multiplier: float = 1.0,
        disabled_clusters: list[str] | None = None,
        locked_fraction: float = 0.0,
        scenario_id: str | None = None,
    ) -> dict[str, Any]:
        sid, scenario = self._checked(plan_key, scenario_id)
        unknown = [c for c in (disabled_clusters or []) if c not in scenario["clusters"]]
        if unknown:
            raise KeyError(f"Unknown cluster(s) for this scenario: {', '.join(unknown)}")
        result = run_custom_contingency(
            scenario,
            plan_key=plan_key,
            budget_multiplier=budget_multiplier,
            stock_multiplier=stock_multiplier,
            reuse_cost_multiplier=reuse_cost_multiplier,
            demand_multiplier=demand_multiplier,
            disabled_clusters=disabled_clusters,
            locked_fraction=locked_fraction,
        )
        return {**result, "scenario_id": sid}

    def monte_carlo(
        self,
        n_runs: int = 12,
        scenario_id: str | None = None,
        time_budget_s: float | None = None,
    ) -> dict[str, Any]:
        sid = self.registry.resolve_id(scenario_id)
        scenario = self.registry.get(sid)
        result = self._monte_carlo.get_or_compute(
            (sid, n_runs),
            lambda: run_monte_carlo_robustness(scenario, n_runs=n_runs, time_budget_s=time_budget_s),
        )
        return {**result, "scenario_id": sid}
