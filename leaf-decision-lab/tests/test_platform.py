from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from leaf_platform.api import create_app, RunRequest, AskRequest, ApprovalRequest, ScanRequest
from leaf_platform.config import settings


def _run_coro(coro):
    try:
        coro.send(None)
    except StopIteration as exc:
        return exc.value
    raise AssertionError("Coroutine yielded unexpectedly without event loop")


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


def test_platform_decision_case_stress_test_and_copilot(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "runtime_db_path", str(tmp_path / "test_cmd.db"))
    monkeypatch.setattr(settings, "groq_api_key", "")

    app = create_app()

    cmd_data = _route_endpoint(app, "/api/command", "GET")()
    assert "equity_first" in cmd_data["plans"]

    run_ep = _route_endpoint(app, "/api/runs", "POST")
    r_run = _run_coro(run_ep(RunRequest(plan_key="equity_first")))
    assert r_run["case_id"] == "LEAF-DEC-0001"
    assert r_run["status"] == "optimal"

    stress_ep = _route_endpoint(app, "/api/stress-test", "POST")
    r_stress = _run_coro(stress_ep(RunRequest(plan_key="equity_first")))
    assert len(r_stress["results"]) == 4

    explain_ep = _route_endpoint(app, "/api/runs/{plan_key}/explain", "POST")
    r_exp = explain_ep("equity_first")
    assert "Equity First" in r_exp["summary"]

    ask_ep = _route_endpoint(app, "/api/runs/{plan_key}/ask", "POST")
    r_ask = ask_ep("equity_first", AskRequest(question="Why did Equity First prioritise Cluster A?"))
    assert "answer" in r_ask

    scan_ep = _route_endpoint(app, "/api/field-node/scan", "POST")
    r_scan = _run_coro(
        scan_ep(
            ScanRequest(
                asset_id="LEAF-READ-0041",
                event_type="dispatch",
                operator="Test custodian",
                location="Test hub",
            )
        )
    )
    assert r_scan["case_id"] == "LEAF-DEC-0001"

    approve_ep = _route_endpoint(app, "/api/cases/{case_id}/approve", "POST")
    case_data = _run_coro(
        approve_ep(
            "LEAF-DEC-0001",
            ApprovalRequest(
                approval_status="APPROVED_FOR_PILOT",
                reviewer_name="Test Reviewer",
                plan_key="equity_first",
            ),
        )
    )
    assert case_data["approval_status"] == "APPROVED_FOR_PILOT"
    event_types = {e["type"] for e in case_data["events"]}
    assert {"allocation_run", "stress_test", "field_scan", "approval_update"} <= event_types
