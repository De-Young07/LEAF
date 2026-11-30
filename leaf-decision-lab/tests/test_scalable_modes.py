import asyncio
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leaf import (
    build_global_crisis_scenario,
    build_nigeria_state_scenario,
    load_scenario,
    parse_csv_scenario,
    run_custom_contingency,
    run_monte_carlo_robustness,
    solve_all_plans,
)
from leaf_platform.api import (
    CustomContingencyRequest,
    MonteCarloRequest,
    ScenarioCsvUploadRequest,
    ScenarioSelectRequest,
    create_app,
)
from leaf_platform.config import settings

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
# The Nigeria state mode needs the optional map data in data/geospatial.
HAS_NIGERIA_MAP = (DATA_DIR / "geospatial" / "nigeria_lga_boundaries.geojson").exists()
needs_nigeria_map = pytest.mark.skipif(not HAS_NIGERIA_MAP, reason="data/geospatial is not present")


def _run_coro(coro):
    """Run an async endpoint to completion (solves are offloaded to a worker thread)."""
    return asyncio.run(coro)


def _route_endpoint(app, path: str, method: str):
    def _iter_routes(routes):
        for r in routes:
            orig = getattr(r, "original_router", None)
            if orig is not None:
                yield from _iter_routes(orig.routes)
            else:
                yield r

    for route in _iter_routes(app.routes):
        methods = getattr(route, "methods", None) or set()
        if getattr(route, "path", None) == path and method in methods:
            return route.endpoint
    raise AssertionError(f"Route {method} {path} not found")


def test_highs_pulp_exact_parity():
    """Both solvers must agree on every headline number, for every plan.

    Each plan optimises an ordered list of objectives, so these values are
    fixed by the model and cannot depend on the solver's tie-breaking.
    """
    sc = load_scenario(DATA_DIR / "demo_scenario.json")
    h = solve_all_plans(sc, backend="highs")
    p = solve_all_plans(sc, backend="pulp")
    for k in h:
        assert h[k].is_optimal and p[k].is_optimal
        for field in ("resource_units_supplied", "overall_fulfilment_pct", "reusable_units_deployed"):
            assert h[k].summary[field] == p[k].summary[field], (k, field)
        assert abs(h[k].summary["min_cluster_fulfilment_pct"] - p[k].summary["min_cluster_fulfilment_pct"]) < 0.01, k


def test_global_crisis_mode():
    sc_global = build_global_crisis_scenario(DATA_DIR, focus="highest_need", top_n=8)
    assert len(sc_global["clusters"]) == 8
    res_g = solve_all_plans(sc_global)
    assert all(r.is_optimal for r in res_g.values())


@needs_nigeria_map
def test_nigeria_state_mode():
    sc_oyo = build_nigeria_state_scenario(DATA_DIR, state_name="Oyo", max_lgas=8)
    assert len(sc_oyo["clusters"]) == 8
    res_o = solve_all_plans(sc_oyo)
    assert all(r.is_optimal for r in res_o.values())


def test_csv_upload_midcycle_contingency_and_monte_carlo():
    csv_text = (
        "cluster_id,cluster_name,sku_id,sku_name,demand,new_cost,reuse_cost,reusable_stock,eligible\n"
        "D1,North,books,Reading,400,25000,7000,300,true\n"
        "D1,North,kits,STEM,100,80000,25000,90,true\n"
        "D2,South,books,Reading,350,25000,7000,300,true\n"
        "D2,South,kits,STEM,120,80000,25000,90,true\n"
        "D3,East,books,Reading,250,25000,7000,300,true\n"
        "D3,East,kits,STEM,80,80000,25000,90,true\n"
    )
    sc = parse_csv_scenario(csv_text, budget=25_000_000)
    assert len(sc["clusters"]) == 3 and len(sc["skus"]) == 2

    rec = run_custom_contingency(
        sc, "equity_first",
        budget_multiplier=0.80,
        stock_multiplier=0.60,
        disabled_clusters=["D3"],
        locked_fraction=0.25,
    )
    assert rec["is_optimal"]

    # Impossible budget under locked commitments -> clear diagnosis
    bad = run_custom_contingency(sc, "equity_first", budget_multiplier=0.05, locked_fraction=0.50)
    assert not bad["is_optimal"]
    assert "Locked mid-cycle commitments" in bad["error"]

    mc = run_monte_carlo_robustness(sc, n_runs=12, seed=7)
    assert len(mc["policies"]) == 4
    assert all(p["trials"] == 12 for p in mc["policies"].values())


def test_platform_scalable_endpoints(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "runtime_db_path", str(tmp_path / "scale.db"))
    app = create_app()

    cat = _route_endpoint(app, "/api/scenarios/catalog", "GET")()
    sel_ep = _route_endpoint(app, "/api/scenarios/select", "POST")
    if HAS_NIGERIA_MAP:
        assert "Oyo" in cat["nigeria_states"]
        s_ng = _run_coro(sel_ep(ScenarioSelectRequest(preset_id="nigeria_state", state_name="Kano")))
        assert "Kano" in s_ng["scenario"]["title"]
    else:
        assert cat["nigeria_states"] == []
        assert all(p["mode"] != "nigeria" for p in cat["presets"])

    chosen = _run_coro(sel_ep(ScenarioSelectRequest(preset_id="global_retention_cliff")))
    sid = chosen["scenario_id"]
    assert sid == "global_retention_cliff"

    mc_ep = _route_endpoint(app, "/api/stress-test/monte-carlo", "POST")
    mc = _run_coro(mc_ep(MonteCarloRequest(n_runs=10, scenario_id=sid)))
    assert len(mc["policies"]) == 4

    cust_ep = _route_endpoint(app, "/api/stress-test/custom", "POST")
    first_cid = next(iter(chosen["scenario"]["clusters"].keys()))
    c_res = _run_coro(
        cust_ep(
            CustomContingencyRequest(
                plan_key="equity_first", disabled_clusters=[first_cid], locked_fraction=0.2, scenario_id=sid
            )
        )
    )
    assert c_res["is_optimal"]

    up_ep = _route_endpoint(app, "/api/scenarios/upload-csv", "POST")
    up_res = _run_coro(
        up_ep(
            ScenarioCsvUploadRequest(
                csv_text="cluster_id,sku_id,demand,new_cost,reuse_cost,reusable_stock\nA,k1,100,1000,300,50\nB,k1,100,1000,300,50\n",
                budget=50000,
            )
        )
    )
    # Uploads are content-addressed, never one shared slot.
    assert up_res["scenario_id"].startswith("upload-")
    assert up_res["scenario"]["scenario_id"] == up_res["scenario_id"]
