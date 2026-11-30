"""Regression tests for the issues found in the 30 Nov review."""

import copy
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leaf import load_scenario, parse_csv_scenario, run_monte_carlo_robustness, solve_all_plans, solve_plan
from leaf.scenarios import build_global_crisis_scenario, build_nigeria_state_scenario
from leaf.validation import validate_scenario
from leaf_platform.api import create_app
from leaf_platform.config import settings

DATA_DIR = Path(__file__).resolve().parents[1] / "data"

CSV = (
    "cluster_id,cluster_name,sku_id,sku_name,demand,new_cost,reuse_cost,reusable_stock,eligible\n"
    "D1,North,books,Reading,400,25000,7000,300,true\n"
    "D2,South,books,Reading,350,25000,7000,300,true\n"
)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "runtime_db_path", str(tmp_path / "fixes.db"))
    monkeypatch.setattr(settings, "groq_api_key", "")
    monkeypatch.setattr(settings, "default_scenario_id", "country-MOZ")
    return TestClient(create_app())


# --- 1. "Reuse First" must not leave money unspent -----------------------------

# The Nigeria state mode needs the optional map data in data/geospatial.
HAS_NIGERIA_MAP = (DATA_DIR / "geospatial" / "nigeria_lga_boundaries.geojson").exists()


@pytest.mark.parametrize(
    "build",
    [
        lambda: load_scenario(DATA_DIR / "demo_scenario.json"),
        lambda: build_global_crisis_scenario(DATA_DIR),
        pytest.param(
            lambda: build_nigeria_state_scenario(DATA_DIR),
            marks=pytest.mark.skipif(not HAS_NIGERIA_MAP, reason="data/geospatial is not present"),
        ),
    ],
    ids=["demo", "global", "nigeria"],
)
def test_reuse_first_spends_the_budget_and_beats_buying_new(build):
    scenario = build()
    plans = solve_all_plans(scenario)
    reuse, baseline = plans["circularity_first"].summary, plans["procurement_baseline"].summary
    cheapest = min(k["reuse_cost"] if k["reusable_stock"] else k["new_cost"] for k in scenario["skus"].values())
    assert reuse["resource_units_supplied"] > baseline["resource_units_supplied"]
    assert reuse["remaining_budget"] < max(k["new_cost"] for k in scenario["skus"].values())
    assert reuse["remaining_budget"] >= 0 and cheapest > 0
    # It still reuses at least as much as any other plan.
    assert reuse["reusable_units_deployed"] == max(p.summary["reusable_units_deployed"] for p in plans.values())


# --- 2. Fairness is measured on kits, not on an average of percentages ---------

def test_lowest_cluster_is_its_real_share_of_kits():
    plans = solve_all_plans(load_scenario(DATA_DIR / "demo_scenario.json"))
    for plan in plans.values():
        df = plan.allocation_df
        shares = {
            c: g["total_units"].sum() / g["demand"].sum() * 100.0 for c, g in df.groupby("cluster_id")
        }
        assert plan.summary["min_cluster_fulfilment_pct"] == pytest.approx(min(shares.values()), abs=0.01)
    equity = plans["equity_first"].summary
    # Every cluster, including the rural one, is within a point of the floor.
    assert max(equity["cluster_fulfilment_pct"].values()) - equity["min_cluster_fulfilment_pct"] < 1.0
    assert equity["min_cluster_fulfilment_pct"] >= plans["coverage_first"].summary["min_cluster_fulfilment_pct"]


def test_demo_inputs_are_the_documented_ones():
    demo = load_scenario(DATA_DIR / "demo_scenario.json")
    assert sum(k["reusable_stock"] for k in demo["skus"].values()) == 560


# --- 3. Visitors do not share a scenario; uploads are validated ----------------

def test_one_visitor_cannot_change_what_another_sees(client):
    other = TestClient(client.app)
    before = other.get("/api/command").json()["scenario_id"]
    uploaded = client.post("/api/scenarios/upload-csv", json={"csv_text": CSV, "budget": 9_000_000}).json()
    client.post("/api/scenarios/select", json={"preset_id": "global_highest_need"})
    assert uploaded["scenario_id"].startswith("upload-")
    assert other.get("/api/command").json()["scenario_id"] == before == "country-MOZ"
    # The uploader reaches their scenario by id.
    run = client.post("/api/runs", json={"plan_key": "equity_first", "scenario_id": uploaded["scenario_id"]}).json()
    assert run["scenario_id"] == uploaded["scenario_id"] and run["summary"]["total_spend"] <= 9_000_000


def test_same_upload_gets_the_same_id():
    assert parse_csv_scenario(CSV, 1000)["scenario_id"] == parse_csv_scenario(CSV, 1000)["scenario_id"]
    assert parse_csv_scenario(CSV, 1000)["scenario_id"] != parse_csv_scenario(CSV, 2000)["scenario_id"]


@pytest.mark.parametrize(
    "bad_csv, message",
    [
        (CSV.replace("400", "abc"), "Row 2"),
        (CSV.replace("400", "-5"), "Row 2"),
        (CSV + "D1,North,books,Reading,1,1,1,1,true\n", "already has a row"),
        ("cluster_id,sku_id\nA,k\n", "missing required columns"),
        ("cluster_id,sku_id,demand,new_cost,reuse_cost,reusable_stock\n", "no usable rows"),
    ],
)
def test_bad_uploads_explain_what_to_fix(client, bad_csv, message):
    r = client.post("/api/scenarios/upload-csv", json={"csv_text": bad_csv, "budget": 1000})
    assert r.status_code == 422
    assert message in r.json()["detail"]


def test_unknown_or_expired_scenario_is_a_clear_404(client):
    r = client.post("/api/runs", json={"plan_key": "equity_first", "scenario_id": "upload-0123456789ab"})
    assert r.status_code == 404 and "Upload the file again" in r.json()["detail"]
    assert client.post("/api/scenarios/select", json={"preset_id": "country_profile", "country_code": "NGA"}).status_code == 422


def test_oversized_upload_is_rejected(client):
    big = CSV + "x" * (settings.max_upload_bytes + 10)
    assert client.post("/api/scenarios/upload-csv", json={"csv_text": big, "budget": 1}).status_code in (413, 422)


# --- 4. The robustness run is bounded -----------------------------------------

def test_monte_carlo_stops_at_its_time_budget_and_says_so():
    scenario = build_global_crisis_scenario(DATA_DIR)
    result = run_monte_carlo_robustness(scenario, n_runs=12, time_budget_s=0.0)
    assert result["stopped_early"] and result["trials_requested"] == 12
    assert 3 <= result["n_runs"] < 12
    # Every policy faced the same completed trials.
    assert {p["trials"] for p in result["policies"].values()} == {result["n_runs"]}


def test_monte_carlo_endpoint_caps_runs(client):
    assert client.post("/api/stress-test/monte-carlo", json={"n_runs": 100}).status_code == 422
    ok = client.post("/api/stress-test/monte-carlo", json={"n_runs": 5, "scenario_id": "demo"}).json()
    assert ok["scenario_id"] == "demo" and len(ok["policies"]) == 4


# --- 6. Evidence is computed from the data ------------------------------------

def test_evidence_matches_the_hackathon_data(client):
    ev = client.get("/api/evidence").json()
    assert ev["headlines"]["ssa_out_of_school_millions"]["2019"] == pytest.approx(102.4, abs=0.05)
    assert ev["headlines"]["largest_retention_cliff"]["name"] == "Mozambique"
    outlook = ev["outlook_2030"]
    assert outlook["regions"]["Sub-Saharan Africa"]["forecast_2030_millions"] == pytest.approx(116.08, abs=0.1)
    # The outlook carries its own backtest and says when it did not beat "no change".
    bt = outlook["backtest"]["rmse_millions"]["Sub-Saharan Africa"]
    assert bt["no_change"] < bt["damped_trend"] and "not a prediction" in outlook["caveat"]


def test_default_scenario_comes_from_a_country_in_the_evidence(client):
    body = client.get("/api/command").json()
    assert body["scenario"]["provenance"]["country"]["name"] == "Mozambique"
    codes = {c["code"] for c in client.get("/api/scenarios/catalog").json()["countries"]}
    assert "MOZ" in codes and "NGA" not in codes  # Nigeria lacks enrolment rows in the data


# --- 7. Global scenario: stock stays in its own country ------------------------

def test_global_stock_never_crosses_a_border():
    scenario = build_global_crisis_scenario(DATA_DIR)
    assert validate_scenario(scenario) == []
    for plan in solve_all_plans(scenario).values():
        for row in plan.allocation_df.to_dict(orient="records"):
            held = scenario["skus"][row["sku_id"]]["stock_by_cluster"][row["cluster_id"]]
            assert row["reuse_units"] <= held
    explained = {d["sku_id"] for d in scenario["provenance"]["derivation"]}
    assert explained == set(scenario["skus"])


def test_plan_rejects_reuse_beyond_a_clusters_own_stock():
    scenario = build_global_crisis_scenario(DATA_DIR)
    tampered = copy.deepcopy(scenario)
    first = next(iter(tampered["clusters"]))
    for sku in tampered["skus"].values():
        sku["stock_by_cluster"][first] = 0
        sku["reusable_stock"] = sum(sku["stock_by_cluster"].values())
    plan = solve_plan(tampered, "circularity_first")
    used = plan.allocation_df[plan.allocation_df["cluster_id"] == first]["reuse_units"].sum()
    assert plan.is_optimal and used == 0
