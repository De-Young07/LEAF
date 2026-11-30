"""Scenario registry: the single place the platform gets scenarios from.

Every scenario is addressed by an id, and every request names the id it wants.
The server keeps no "current scenario", so one visitor switching or uploading a
scenario can never change what another visitor sees.

  country-<ISO3>          kit mix derived from one country's data (default)
  global_highest_need     top countries by composite need, in-country stock
  global_retention_cliff  top countries by primary-to-secondary drop
  nigeria-<State>         multi-LGA scenario for one Nigerian state
  demo                    the illustrative 3-cluster benchmark
  upload-<hash>           a planner's own CSV, kept in memory, content-addressed
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Mapping

from leaf.optimizer import load_scenario
from leaf.scenario_builder import ScenarioBuildError, build_country_scenario, can_build, scenario_id_for
from leaf.scenarios import (
    build_global_crisis_scenario,
    build_nigeria_state_scenario,
    list_nigeria_states,
    list_scenario_catalog,
)
from leaf.validation import validate_scenario

DEMO_ID = "demo"
COUNTRY_PREFIX = "country-"
NIGERIA_PREFIX = "nigeria-"
UPLOAD_PREFIX = "upload-"
GLOBAL_FOCUS = {"global_highest_need": "highest_need", "global_retention_cliff": "retention_cliff"}

__all__ = ["ScenarioRegistry", "ScenarioNotFound", "InvalidScenario", "ScenarioBuildError", "DEMO_ID"]


class ScenarioNotFound(KeyError):
    """No scenario with that id (unknown, or an upload that has expired)."""


class InvalidScenario(ValueError):
    """The scenario failed validation; .errors lists why in plain language."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


class ScenarioRegistry:
    def __init__(
        self,
        data_dir: Path,
        country_profiles: Mapping[str, Any] | None = None,
        country_template: Mapping[str, Any] | None = None,
        default_id: str = DEMO_ID,
        max_uploads: int = 50,
    ):
        self.data_dir = data_dir
        self._countries = {c["code"]: c for c in (country_profiles or {}).get("countries", [])}
        self._template = country_template
        self._states = {s.lower(): s for s in list_nigeria_states(data_dir)}
        self._built: dict[str, dict[str, Any]] = {}
        self._uploads: OrderedDict[str, dict[str, Any]] = OrderedDict()
        self._max_uploads = max_uploads
        self._lock = threading.Lock()
        # Fall back to the demo if the configured default cannot be built
        # (for example the evidence file has not been generated yet).
        self.default_id = default_id if self._resolvable(default_id) else DEMO_ID

    # --- lookup -------------------------------------------------------------

    def resolve_id(self, scenario_id: str | None) -> str:
        return scenario_id or self.default_id

    def get(self, scenario_id: str | None = None) -> dict[str, Any]:
        sid = self.resolve_id(scenario_id)
        if sid.startswith(UPLOAD_PREFIX):
            with self._lock:
                if sid in self._uploads:
                    self._uploads.move_to_end(sid)
                    return self._uploads[sid]
            raise ScenarioNotFound(
                "That uploaded scenario is no longer in memory (uploads are not kept after a restart). Upload the file again."
            )
        return self._build_once(sid)

    def _build_once(self, sid: str) -> dict[str, Any]:
        with self._lock:
            if sid in self._built:
                return self._built[sid]
        scenario = self._builder_for(sid)()
        self._validate(scenario)
        with self._lock:
            self._built[sid] = scenario
        return scenario

    def _builder_for(self, sid: str) -> Callable[[], dict[str, Any]]:
        if sid == DEMO_ID:
            return lambda: {"kind": "demo", **load_scenario(self.data_dir / "demo_scenario.json")}
        if sid in GLOBAL_FOCUS:
            return lambda: build_global_crisis_scenario(self.data_dir, focus=GLOBAL_FOCUS[sid], top_n=8)
        if sid.startswith(COUNTRY_PREFIX):
            code = sid[len(COUNTRY_PREFIX):].upper()
            if not self._template or code not in self._countries:
                raise ScenarioNotFound(f"No country profile for '{code}' in the hackathon data.")
            return lambda: build_country_scenario(self._countries[code], self._template)
        if sid.startswith(NIGERIA_PREFIX):
            state = self._states.get(sid[len(NIGERIA_PREFIX):].replace("_", " ").lower())
            if state is None:
                raise ScenarioNotFound(f"No Nigerian state matches '{sid[len(NIGERIA_PREFIX):]}'.")
            return lambda: build_nigeria_state_scenario(self.data_dir, state_name=state, max_lgas=10)
        raise ScenarioNotFound(f"Unknown scenario '{sid}'.")

    def _resolvable(self, scenario_id: str) -> bool:
        try:
            self.get(scenario_id)
            return True
        except (ScenarioNotFound, ScenarioBuildError, InvalidScenario, FileNotFoundError):
            return False

    # --- choosing a preset --------------------------------------------------

    def id_for_preset(self, preset_id: str, state_name: str = "Oyo", country_code: str | None = None) -> str:
        """Translate the UI's preset choice into a scenario id."""
        if preset_id == "country_profile":
            return scenario_id_for(country_code or "MOZ")
        if preset_id in GLOBAL_FOCUS:
            return preset_id
        if preset_id == "nigeria_state":
            return NIGERIA_PREFIX + state_name.strip().replace(" ", "_")
        if preset_id in ("demo_3x3", DEMO_ID):
            return DEMO_ID
        raise ScenarioNotFound(f"Unknown scenario preset '{preset_id}'.")

    # --- uploads ------------------------------------------------------------

    def register_upload(self, scenario: dict[str, Any]) -> str:
        self._validate(scenario)
        sid = scenario["scenario_id"]
        with self._lock:
            self._uploads[sid] = scenario
            self._uploads.move_to_end(sid)
            while len(self._uploads) > self._max_uploads:
                self._uploads.popitem(last=False)
        return sid

    @staticmethod
    def _validate(scenario: Mapping[str, Any]) -> None:
        errors = validate_scenario(dict(scenario))
        if errors:
            raise InvalidScenario(errors)

    # --- catalogue ----------------------------------------------------------

    def catalog(self) -> dict[str, Any]:
        countries = [
            {"code": code, "name": c["name"], "need_score": c.get("need_score")}
            for code, c in sorted(self._countries.items(), key=lambda kv: kv[1]["name"])
            if self._template and can_build(c)
        ]
        presets = [
            p for p in list_scenario_catalog(self.data_dir)["presets"]
            if (p["mode"] != "country" or countries) and (p["mode"] != "nigeria" or self._states)
        ]
        return {
            "default_id": self.default_id,
            "presets": presets,
            "countries": countries,
            "nigeria_states": sorted(self._states.values()),
        }
