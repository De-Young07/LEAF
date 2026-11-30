"""The scenario builder turns a country's evidence into a solver-ready scenario."""

import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leaf import solve_all_plans
from leaf.scenario_builder import ScenarioBuildError, build_country_scenario, can_build
from leaf.validation import validate_scenario

DATA = Path(__file__).resolve().parents[1] / "data"
TEMPLATE = json.loads((DATA / "country_scenario_template.json").read_text(encoding="utf-8"))

MOZAMBIQUE = {
    "code": "MOZ", "name": "Mozambique", "lays": 4.47, "lays_year": 2020,
    "primary_net_pct": 93.9, "secondary_net_pct": 19.3, "retention_cliff_pp": 74.7,
    "out_of_school": 2148321, "out_of_school_year": 2019, "need_score": 0.603, "pressures": ["retention_cliff"],
}
NIGER = {**MOZAMBIQUE, "code": "NER", "name": "Niger", "lays": 2.68, "retention_cliff_pp": 45.0,
         "primary_net_pct": 63.9, "secondary_net_pct": 18.9}


def _total(scenario, sku_id):
    return sum(c["demand"][sku_id] for c in scenario["clusters"].values())


def test_country_scenario_is_valid_and_solvable():
    scenario = build_country_scenario(MOZAMBIQUE, TEMPLATE)
    assert scenario["scenario_id"] == "country-MOZ"
    assert validate_scenario(scenario) == []
    results = solve_all_plans(scenario)
    assert all(r.is_optimal and r.constraint_checks["all_passed"] for r in results.values())


def test_kit_requests_follow_the_documented_rules():
    scenario = build_country_scenario(MOZAMBIQUE, TEMPLATE)
    learners = TEMPLATE["pilot_learners"]
    # Reading kits: LAYS shortfall against the benchmark. Transition kits: the enrolment drop.
    assert _total(scenario, "reading_kit") == pytest.approx(learners * (1 - 4.47 / 12), abs=3)
    assert _total(scenario, "transition_kit") == pytest.approx(learners * 0.747, abs=3)
    # A class module is shared, so it counts for the learners it serves.
    assert scenario["skus"]["sustainability_module"]["learners_served"] == TEMPLATE["learners_per_module"]
    assert scenario["skus"]["reading_kit"]["learners_served"] == 1


def test_kit_mix_tracks_each_countrys_pressure():
    moz = build_country_scenario(MOZAMBIQUE, TEMPLATE)
    ner = build_country_scenario(NIGER, TEMPLATE)
    # Mozambique's bigger drop-off -> more transition kits; Niger's lower learning -> more reading kits.
    assert _total(moz, "transition_kit") > _total(ner, "transition_kit")
    assert _total(ner, "reading_kit") > _total(moz, "reading_kit")


def test_provenance_separates_sourced_from_illustrative():
    prov = build_country_scenario(MOZAMBIQUE, TEMPLATE)["provenance"]
    basis = {d["sku_id"]: d["basis"] for d in prov["derivation"]}
    assert basis["reading_kit"] == "Sourced indicator"
    assert basis["transition_kit"] == "Sourced indicator"
    assert basis["sustainability_module"] == "Illustrative"
    assert prov["country"]["code"] == "MOZ"
    assert prov["illustrative_inputs"]


def test_missing_indicators_are_refused_not_guessed():
    nigeria = {"code": "NGA", "name": "Nigeria", "lays": 5.04, "retention_cliff_pp": None}
    assert not can_build(nigeria)
    with pytest.raises(ScenarioBuildError, match="Nigeria"):
        build_country_scenario(nigeria, TEMPLATE)


def test_shared_kits_are_weighted_by_learners_served():
    scenario = build_country_scenario(MOZAMBIQUE, TEMPLATE)
    result = solve_all_plans(scenario)["equity_first"]
    df = result.allocation_df
    for c_id, pct in result.summary["cluster_fulfilment_pct"].items():
        rows = df[df["cluster_id"] == c_id]
        assert pct == pytest.approx(rows["needs_met"].sum() / rows["needs_requested"].sum() * 100.0, abs=0.01)
