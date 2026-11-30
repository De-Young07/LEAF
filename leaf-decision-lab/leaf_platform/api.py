from __future__ import annotations

import asyncio
import logging
import os
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

logger = logging.getLogger("leaf")

from leaf_platform.services.ai_service import EvidenceAIService
from leaf_platform.services.command_service import CommandService
from leaf_platform.services.field_node_service import FieldNodeService
from leaf_platform.services.event_hub import EventHub
from leaf_platform.services.runtime_store import RuntimeStore
from leaf_platform.services.whatsapp_service import WhatsAppService
from leaf_platform.config import settings

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"


class RunRequest(BaseModel):
    plan_key: str = Field(pattern="^(procurement_baseline|coverage_first|equity_first|circularity_first)$")
    reviewer_name: str = Field(default="Pending human approval", max_length=120)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class ApprovalRequest(BaseModel):
    approval_status: str = Field(pattern="^(PENDING_REVIEW|APPROVED_FOR_PILOT|REQUIRES_REVISION)$")
    reviewer_name: str = Field(min_length=2, max_length=120)
    plan_key: str | None = Field(default=None, pattern="^(procurement_baseline|coverage_first|equity_first|circularity_first)$")


class ScanRequest(BaseModel):
    asset_id: str = Field(min_length=2, max_length=120)
    event_type: str = Field(pattern="^(source_scan|dispatch|receipt|condition_check)$")
    operator: str = Field(default="Demo operator", max_length=120)
    location: str = Field(default="Illustrative location", max_length=160)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)


class ScenarioSelectRequest(BaseModel):
    preset_id: str = Field(pattern="^(global_highest_need|global_retention_cliff|nigeria_state|demo_3x3)$")
    state_name: str = Field(default="Oyo", max_length=80)
    budget: int | None = Field(default=None, ge=0)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)


class ScenarioCsvUploadRequest(BaseModel):
    csv_text: str = Field(min_length=10, max_length=200000)
    budget: int = Field(ge=0)
    currency_symbol: str = Field(default="₦", max_length=8)
    title: str = Field(default="Custom Uploaded Scenario", max_length=120)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)


class CustomContingencyRequest(BaseModel):
    plan_key: str = Field(pattern="^(procurement_baseline|coverage_first|equity_first|circularity_first)$")
    budget_multiplier: float = Field(default=1.0, ge=0.0, le=5.0)
    stock_multiplier: float = Field(default=1.0, ge=0.0, le=5.0)
    reuse_cost_multiplier: float = Field(default=1.0, ge=0.0, le=5.0)
    demand_multiplier: float = Field(default=1.0, ge=0.1, le=5.0)
    disabled_clusters: list[str] = Field(default_factory=list)
    locked_fraction: float = Field(default=0.0, ge=0.0, le=1.0)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)


class MonteCarloRequest(BaseModel):
    n_runs: int = Field(default=30, ge=5, le=100)
    case_id: str = Field(default="LEAF-DEC-0001", max_length=60)


class WhatsAppPreviewRequest(BaseModel):
    plan_key: str = Field(pattern="^(procurement_baseline|coverage_first|equity_first|circularity_first)$")
    recipient_role: str = Field(default="field coordinator", max_length=80)


def create_app() -> FastAPI:
    command = CommandService(ROOT / "data" / "demo_scenario.json", ROOT / "data" / "evidence_sources.json")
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
    app.state.command = command
    app.state.ai = ai
    app.state.field_node = field_node
    app.state.event_hub = event_hub
    app.state.runtime = runtime
    app.state.whatsapp = whatsapp
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    router = APIRouter(prefix="/api")

    @app.get("/")
    def index():
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "0.2.0"}

    @router.get("/command")
    def command_summary():
        return command.summary()

    @router.get("/scenarios/catalog")
    def scenario_catalog():
        return command.catalog()

    @router.post("/scenarios/select")
    async def select_scenario(request: ScenarioSelectRequest):
        try:
            summary = command.select_scenario(
                preset_id=request.preset_id,
                state_name=request.state_name,
                budget=request.budget,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        event = runtime.append(
            "scenario_selected",
            {"scenario_id": summary["scenario"]["scenario_id"], "title": summary["scenario"]["title"]},
            case_id=request.case_id,
        )
        await event_hub.broadcast("scenario_selected", event)
        return {**summary, "ledger_event": event}

    @router.post("/scenarios/upload-csv")
    async def upload_csv_scenario(request: ScenarioCsvUploadRequest):
        try:
            summary = command.upload_csv_scenario(
                csv_text=request.csv_text,
                budget=request.budget,
                currency_symbol=request.currency_symbol,
                title=request.title,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        event = runtime.append(
            "scenario_uploaded",
            {"scenario_id": summary["scenario"]["scenario_id"], "clusters": len(summary["scenario"]["clusters"])},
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
    def map_layers():
        return command.map_layers()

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

    @router.post("/runs")
    async def execute_run(request: RunRequest):
        run = command.run(request.plan_key, request.reviewer_name)
        event = runtime.append(
            "allocation_run",
            {"plan_key": request.plan_key, "summary": run.get("summary", {})},
            case_id=request.case_id,
        )
        await event_hub.broadcast("allocation_run", event)
        return {**run, "case_id": request.case_id, "ledger_event": event}

    @router.post("/stress-test")
    async def run_stress_test(request: RunRequest):
        try:
            stress = command.stress_test(request.plan_key)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        event = runtime.append(
            "stress_test",
            {"plan_key": request.plan_key, "shocks_tested": len(stress.get("results", []))},
            case_id=request.case_id,
        )
        await event_hub.broadcast("stress_test", event)
        return {**stress, "case_id": request.case_id, "ledger_event": event}

    @router.post("/stress-test/custom")
    async def run_custom_stress(request: CustomContingencyRequest):
        try:
            res = command.custom_contingency(
                plan_key=request.plan_key,
                budget_multiplier=request.budget_multiplier,
                stock_multiplier=request.stock_multiplier,
                reuse_cost_multiplier=request.reuse_cost_multiplier,
                demand_multiplier=request.demand_multiplier,
                disabled_clusters=request.disabled_clusters,
                locked_fraction=request.locked_fraction,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        event = runtime.append(
            "contingency_recovery",
            {"plan_key": request.plan_key, "is_optimal": res.get("is_optimal", False)},
            case_id=request.case_id,
        )
        await event_hub.broadcast("contingency_recovery", event)
        return {**res, "case_id": request.case_id, "ledger_event": event}

    @router.post("/stress-test/monte-carlo")
    async def run_monte_carlo(request: MonteCarloRequest):
        res = command.monte_carlo(n_runs=request.n_runs)
        event = runtime.append(
            "monte_carlo_robustness",
            {"n_runs": request.n_runs},
            case_id=request.case_id,
        )
        await event_hub.broadcast("monte_carlo_robustness", event)
        return {**res, "case_id": request.case_id, "ledger_event": event}

    @router.post("/runs/{plan_key}/explain")
    def explain_run(plan_key: str):
        try:
            run = command.run(plan_key)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return ai.explain_run(run)

    @router.post("/runs/{plan_key}/ask")
    def ask_copilot(plan_key: str, request: AskRequest):
        try:
            run = command.run(plan_key)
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
            run = command.run(request.plan_key)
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
