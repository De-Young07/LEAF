from __future__ import annotations

import asyncio
import json
import logging
import os
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

logger = logging.getLogger("leaf")

from leaf_platform.services.ai_service import EvidenceAIService
from leaf_platform.services.command_service import CommandService
from leaf_platform.services.field_node_service import FieldNodeService
from leaf_platform.services.event_hub import EventHub
from leaf_platform.services.runtime_store import RuntimeStore
from leaf_platform.services.scenario_registry import (
    InvalidScenario,
    ScenarioBuildError,
    ScenarioNotFound,
    ScenarioRegistry,
)
from leaf.scenarios import parse_csv_scenario
from leaf_platform.services.whatsapp_service import WhatsAppService
from leaf_platform.config import settings

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
DATA_DIR = ROOT / "data"
COUNTRY_PROFILES_PATH = DATA_DIR / "country_profiles.json"

PLAN_KEY_PATTERN = "^(procurement_baseline|coverage_first|equity_first|circularity_first)$"
# Every request names the scenario it is about; see services/scenario_registry.py.
SCENARIO_ID_PATTERN = (
    "^(demo|global_highest_need|global_retention_cliff|country-[A-Za-z_]{3,10}"
    "|nigeria-[A-Za-z_ -]{2,40}|upload-[0-9a-f]{12})$"
)


def _read_json(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


@lru_cache(maxsize=1)
def _country_profiles() -> dict | None:
    """Evidence built from the four hackathon datasets (scripts/build_country_profiles.py)."""
    return _read_json(COUNTRY_PROFILES_PATH)


def build_registry() -> ScenarioRegistry:
    return ScenarioRegistry(
        data_dir=DATA_DIR,
        country_profiles=_country_profiles(),
        country_template=_read_json(DATA_DIR / "country_scenario_template.json"),
        default_id=settings.default_scenario_id,
        max_uploads=settings.max_uploaded_scenarios,
    )


class RunRequest(BaseModel):
    plan_key: str = Field(pattern=PLAN_KEY_PATTERN)
    reviewer_name: str = Field(default="Pending human approval", max_length=120)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)
    scenario_id: str | None = Field(default=None, pattern=SCENARIO_ID_PATTERN)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    scenario_id: str | None = Field(default=None, pattern=SCENARIO_ID_PATTERN)


class ApprovalRequest(BaseModel):
    approval_status: str = Field(pattern="^(PENDING_REVIEW|APPROVED_FOR_PILOT|REQUIRES_REVISION)$")
    reviewer_name: str = Field(min_length=2, max_length=120)
    plan_key: str | None = Field(default=None, pattern=PLAN_KEY_PATTERN)


class ScanRequest(BaseModel):
    asset_id: str = Field(min_length=2, max_length=120)
    event_type: str = Field(pattern="^(source_scan|dispatch|receipt|condition_check)$")
    operator: str = Field(default="Demo operator", max_length=120)
    location: str = Field(default="Illustrative location", max_length=160)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)


class ScenarioSelectRequest(BaseModel):
    preset_id: str = Field(
        pattern="^(country_profile|global_highest_need|global_retention_cliff|nigeria_state|demo_3x3|demo)$"
    )
    state_name: str = Field(default="Oyo", max_length=40, pattern="^[A-Za-z _-]+$")
    country_code: str | None = Field(default=None, pattern="^[A-Za-z_]{3,10}$")
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)


class ScenarioCsvUploadRequest(BaseModel):
    csv_text: str = Field(min_length=10, max_length=200000)
    budget: int = Field(ge=0)
    currency_symbol: str = Field(default="₦", max_length=8)
    title: str = Field(default="Custom Uploaded Scenario", max_length=120)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)


class CustomContingencyRequest(BaseModel):
    plan_key: str = Field(pattern=PLAN_KEY_PATTERN)
    budget_multiplier: float = Field(default=1.0, ge=0.0, le=5.0)
    stock_multiplier: float = Field(default=1.0, ge=0.0, le=5.0)
    reuse_cost_multiplier: float = Field(default=1.0, ge=0.0, le=5.0)
    demand_multiplier: float = Field(default=1.0, ge=0.1, le=5.0)
    disabled_clusters: list[str] = Field(default_factory=list, max_length=30)
    locked_fraction: float = Field(default=0.0, ge=0.0, le=1.0)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)
    scenario_id: str | None = Field(default=None, pattern=SCENARIO_ID_PATTERN)


class MonteCarloRequest(BaseModel):
    n_runs: int = Field(default=12, ge=5, le=30)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)
    scenario_id: str | None = Field(default=None, pattern=SCENARIO_ID_PATTERN)


class WhatsAppPreviewRequest(BaseModel):
    plan_key: str = Field(pattern=PLAN_KEY_PATTERN)
    recipient_role: str = Field(default="field coordinator", max_length=80)
    scenario_id: str | None = Field(default=None, pattern=SCENARIO_ID_PATTERN)


def create_app() -> FastAPI:
    registry = build_registry()
    command = CommandService(registry, DATA_DIR / "evidence_sources.json")
    ai = EvidenceAIService()
    field_node = FieldNodeService()
    event_hub = EventHub()
    runtime = RuntimeStore(ROOT / settings.runtime_db_path)
    whatsapp = WhatsAppService()

    # Self-ping keep-alive for Render free tier (prevents 15-min sleep)
    async def _keep_alive():
        """Ping our own /health endpoint every 10 minutes to keep Render awake."""
        import httpx
        render_url = os.environ.get("RENDER_EXTERNAL_URL")
        if not render_url:
            logger.info("RENDER_EXTERNAL_URL not set — keep-alive disabled (local dev)")
            return
        url = f"{render_url}/health"
        logger.info("Keep-alive started: pinging %s every 10 min", url)
        async with httpx.AsyncClient(timeout=15) as client:
            while True:
                await asyncio.sleep(600)  # 10 minutes
                try:
                    r = await client.get(url)
                    logger.debug("Keep-alive ping: %s", r.status_code)
                except Exception as exc:
                    logger.warning("Keep-alive ping failed: %s", exc)

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(_keep_alive())
        yield
        task.cancel()

    app = FastAPI(title="LEAF Command Platform", version="0.2.0", lifespan=lifespan)
    app.state.registry = registry
    app.state.command = command
    app.state.ai = ai
    app.state.field_node = field_node
    app.state.event_hub = event_hub
    app.state.runtime = runtime
    app.state.whatsapp = whatsapp
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # --- Errors any scenario-aware endpoint can raise, mapped in one place ------
    @app.exception_handler(ScenarioNotFound)
    async def _scenario_not_found(_: Request, exc: ScenarioNotFound):
        return JSONResponse(status_code=404, content={"detail": str(exc.args[0]) if exc.args else "Scenario not found."})

    @app.exception_handler(ScenarioBuildError)
    async def _scenario_not_buildable(_: Request, exc: ScenarioBuildError):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.exception_handler(InvalidScenario)
    async def _scenario_invalid(_: Request, exc: InvalidScenario):
        return JSONResponse(status_code=422, content={"detail": " ".join(exc.errors), "errors": exc.errors})

    @app.middleware("http")
    async def _limit_upload_size(request: Request, call_next):
        # Reject oversized uploads before the body is read. (The CSV field has
        # its own length limit for clients that omit Content-Length.)
        if request.method == "POST" and request.url.path == "/api/scenarios/upload-csv":
            declared = request.headers.get("content-length", "0")
            if declared.isdigit() and int(declared) > settings.max_upload_bytes:
                return JSONResponse(
                    status_code=413,
                    content={"detail": f"Scenario file is too large (limit {settings.max_upload_bytes // 1000} KB)."},
                )
        return await call_next(request)

    router = APIRouter(prefix="/api")

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "0.2.0"}

    @router.get("/command")
    def command_summary(scenario_id: str | None = None):
        return command.summary(scenario_id)

    @router.get("/evidence")
    def evidence():
        """Country evidence and the 2030 outlook, computed from the hackathon CSVs."""
        profiles = _country_profiles()
        if profiles is None:
            raise HTTPException(
                status_code=503,
                detail="Evidence file missing. Run scripts/build_country_profiles.py.",
            )
        return profiles

    @router.get("/scenarios/catalog")
    def scenario_catalog():
        return command.catalog()

    @router.post("/scenarios/select")
    async def select_scenario(request: ScenarioSelectRequest):
        """Resolve a preset to a scenario id and return its summary.

        Nothing is stored on the server: the caller keeps the id and sends it
        with every later request.
        """
        sid = registry.id_for_preset(request.preset_id, request.state_name, request.country_code)
        summary = await asyncio.to_thread(command.summary, sid)
        event = runtime.append(
            "scenario_selected",
            {"scenario_id": sid, "title": summary["scenario"]["title"]},
            case_id=request.case_id,
        )
        await event_hub.broadcast("scenario_selected", event)
        return {**summary, "ledger_event": event}

    @router.post("/scenarios/upload-csv")
    async def upload_csv_scenario(request: ScenarioCsvUploadRequest):
        try:
            scenario = parse_csv_scenario(
                request.csv_text,
                budget=request.budget,
                currency_symbol=request.currency_symbol,
                title=request.title,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        sid = registry.register_upload(scenario)
        summary = await asyncio.to_thread(command.summary, sid)
        event = runtime.append(
            "scenario_uploaded",
            {"scenario_id": sid, "clusters": len(summary["scenario"]["clusters"])},
            case_id=request.case_id,
        )
        await event_hub.broadcast("scenario_uploaded", event)
        return {**summary, "ledger_event": event}

    @router.get("/workflow")
    def workflow():
        return {
            "steps": [
                {"id": "inspect", "title": "Inspect context", "outcome": "Select a geography and separate known evidence from unknowns."},
                {"id": "simulate", "title": "Compare options", "outcome": "Run a constrained allocation duel."},
                {"id": "approve", "title": "Approve receipt", "outcome": "Review the decision record before any action."},
                {"id": "mobilise", "title": "Mobilise", "outcome": "Share a previewable WhatsApp field brief."},
                {"id": "verify", "title": "Verify delivery", "outcome": "Scan the asset through Field Node and preserve its audit event."},
            ],
            "guardrail": "The current scenario is illustrative. A receipt is never an authorisation to spend public funds.",
        }

    @router.get("/map/layers")
    def map_layers(scenario_id: str | None = None):
        return command.map_layers(scenario_id)

    @router.get("/map/context")
    def map_context():
        return command.geospatial_context()

    @router.get("/map/boundaries")
    def map_boundaries():
        try:
            return command.lga_boundaries()
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @router.get("/map/education-anchors")
    def map_education_anchors(shape_id: str, limit: int = 150):
        if limit < 1 or limit > 500:
            raise HTTPException(status_code=422, detail="limit must be between 1 and 500")
        try:
            return command.education_anchors(shape_id, limit)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Solves run in a worker thread so one visitor's run never freezes the
    # server for everyone else.
    @router.post("/runs")
    async def execute_run(request: RunRequest):
        run = await asyncio.to_thread(command.run, request.plan_key, request.reviewer_name, request.scenario_id)
        event = runtime.append(
            "allocation_run",
            {"plan_key": request.plan_key, "scenario_id": run["scenario_id"], "summary": run.get("summary", {})},
            case_id=request.case_id,
        )
        await event_hub.broadcast("allocation_run", event)
        return {**run, "case_id": request.case_id, "ledger_event": event}

    @router.post("/stress-test")
    async def run_stress_test(request: RunRequest):
        stress = await asyncio.to_thread(command.stress_test, request.plan_key, request.scenario_id)
        event = runtime.append(
            "stress_test",
            {
                "plan_key": request.plan_key,
                "scenario_id": stress["scenario_id"],
                "shocks_tested": len(stress.get("results", [])),
            },
            case_id=request.case_id,
        )
        await event_hub.broadcast("stress_test", event)
        return {**stress, "case_id": request.case_id, "ledger_event": event}

    @router.post("/stress-test/custom")
    async def run_custom_stress(request: CustomContingencyRequest):
        try:
            res = await asyncio.to_thread(
                command.custom_contingency,
                plan_key=request.plan_key,
                budget_multiplier=request.budget_multiplier,
                stock_multiplier=request.stock_multiplier,
                reuse_cost_multiplier=request.reuse_cost_multiplier,
                demand_multiplier=request.demand_multiplier,
                disabled_clusters=request.disabled_clusters,
                locked_fraction=request.locked_fraction,
                scenario_id=request.scenario_id,
            )
        except ScenarioNotFound:
            raise
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc.args[0]) if exc.args else "Not found") from exc
        event = runtime.append(
            "contingency_recovery",
            {"plan_key": request.plan_key, "scenario_id": res["scenario_id"], "is_optimal": res.get("is_optimal", False)},
            case_id=request.case_id,
        )
        await event_hub.broadcast("contingency_recovery", event)
        return {**res, "case_id": request.case_id, "ledger_event": event}

    @router.post("/stress-test/monte-carlo")
    async def run_monte_carlo(request: MonteCarloRequest):
        res = await asyncio.to_thread(
            command.monte_carlo,
            n_runs=request.n_runs,
            scenario_id=request.scenario_id,
            time_budget_s=settings.monte_carlo_time_budget_s,
        )
        event = runtime.append(
            "monte_carlo_robustness",
            {"scenario_id": res["scenario_id"], "n_runs": res["n_runs"], "requested": request.n_runs},
            case_id=request.case_id,
        )
        await event_hub.broadcast("monte_carlo_robustness", event)
        return {**res, "case_id": request.case_id, "ledger_event": event}

    @router.post("/runs/{plan_key}/explain")
    def explain_run(plan_key: str, scenario_id: str | None = None):
        try:
            run = command.run(plan_key, scenario_id=scenario_id)
        except ScenarioNotFound:
            raise
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return ai.explain_run(run)

    @router.post("/runs/{plan_key}/ask")
    def ask_copilot(plan_key: str, request: AskRequest):
        try:
            run = command.run(plan_key, scenario_id=request.scenario_id)
        except ScenarioNotFound:
            raise
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return ai.answer_question(run, request.question)

    @router.get("/cases/{case_id}")
    def get_case(case_id: str):
        case = runtime.get_case(case_id)
        if not case:
            raise HTTPException(status_code=404, detail=f"Decision Case '{case_id}' not found")
        return case

    @router.post("/cases/{case_id}/approve")
    async def approve_case(case_id: str, request: ApprovalRequest):
        updated = runtime.approve_case(
            case_id=case_id,
            approval_status=request.approval_status,
            reviewer_name=request.reviewer_name,
            plan_key=request.plan_key,
        )
        if not updated:
            raise HTTPException(status_code=404, detail=f"Decision Case '{case_id}' not found")
        await event_hub.broadcast("approval_update", updated["events"][0])
        return updated

    @router.get("/ai/status")
    def ai_status():
        return ai.status()

    @router.get("/whatsapp/status")
    def whatsapp_status():
        return whatsapp.status()

    @router.post("/whatsapp/preview")
    def whatsapp_preview(request: WhatsAppPreviewRequest):
        try:
            run = command.run(request.plan_key, scenario_id=request.scenario_id)
        except ScenarioNotFound:
            raise
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return whatsapp.receipt_brief(run, request.recipient_role)

    @router.get("/field-node")
    def field_node_status():
        return {**field_node.status(), "events": field_node.events[-10:]}

    @router.post("/field-node/scan")
    async def field_node_scan(request: ScanRequest):
        payload = request.model_dump()
        case_id = payload.pop("case_id", "LEAF-DEC-0001")
        scan = field_node.scan(**payload)
        event = runtime.append("field_scan", scan, case_id=case_id)
        await event_hub.broadcast("field_scan", event)
        return {**scan, "case_id": case_id, "ledger_event": event}

    @router.get("/ledger")
    def ledger(limit: int = 30):
        return {"events": runtime.recent(max(1, min(limit, 100)))}

    app.include_router(router)

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        await event_hub.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            event_hub.disconnect(websocket)
    return app
