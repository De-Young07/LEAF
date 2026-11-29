"""SQLite-backed audit trail & Decision Case store for the LEAF Command Platform."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


DEFAULT_CASE_ID = "LEAF-DEC-0001"


class RuntimeStore:
    def __init__(self, database_path: Path):
        self.path = database_path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.row_factory = sqlite3.Row
        return connection

    def _init_db(self) -> None:
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS decision_cases (
                    case_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    scenario_id TEXT NOT NULL,
                    selected_plan_key TEXT,
                    approval_status TEXT NOT NULL DEFAULT 'PENDING_REVIEW',
                    reviewer_name TEXT NOT NULL DEFAULT 'Pending human approval',
                    created_at_utc TEXT NOT NULL,
                    updated_at_utc TEXT NOT NULL
                )
            """)
            db.execute("""
                CREATE TABLE IF NOT EXISTS ledger_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    case_id TEXT NOT NULL DEFAULT 'LEAF-DEC-0001',
                    event_type TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                )
            """)
            # Safe migration if ledger_events pre-existed without case_id
            cols = {row["name"] for row in db.execute("PRAGMA table_info(ledger_events)").fetchall()}
            if "case_id" not in cols:
                db.execute(
                    "ALTER TABLE ledger_events ADD COLUMN case_id TEXT NOT NULL DEFAULT 'LEAF-DEC-0001'"
                )
            now = datetime.now(timezone.utc).isoformat()
            db.execute(
                """
                INSERT OR IGNORE INTO decision_cases
                (case_id, title, scenario_id, selected_plan_key, approval_status, reviewer_name, created_at_utc, updated_at_utc)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    DEFAULT_CASE_ID,
                    "Education resource allocation · Illustrative scenario",
                    "LEAF-DEMO-2026-01",
                    "equity_first",
                    "PENDING_REVIEW",
                    "Pending human approval",
                    now,
                    now,
                ),
            )

    def append(
        self,
        event_type: str,
        payload: dict[str, Any],
        case_id: str = DEFAULT_CASE_ID,
    ) -> dict[str, Any]:
        created_at = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            cursor = db.execute(
                "INSERT INTO ledger_events (case_id, event_type, payload_json, created_at_utc) VALUES (?, ?, ?, ?)",
                (case_id, event_type, json.dumps(payload, ensure_ascii=False), created_at),
            )
            if event_type == "allocation_run" and "plan_key" in payload:
                db.execute(
                    "UPDATE decision_cases SET selected_plan_key = ?, updated_at_utc = ? WHERE case_id = ?",
                    (payload["plan_key"], created_at, case_id),
                )
        return {
            "id": cursor.lastrowid,
            "case_id": case_id,
            "type": event_type,
            "payload": payload,
            "at": created_at,
        }

    def recent(self, limit: int = 30, case_id: Optional[str] = None) -> list[dict[str, Any]]:
        with self._connect() as db:
            if case_id:
                rows = db.execute(
                    "SELECT id, case_id, event_type, payload_json, created_at_utc "
                    "FROM ledger_events WHERE case_id = ? ORDER BY id DESC LIMIT ?",
                    (case_id, limit),
                ).fetchall()
            else:
                rows = db.execute(
                    "SELECT id, case_id, event_type, payload_json, created_at_utc "
                    "FROM ledger_events ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [
            {
                "id": row["id"],
                "case_id": row["case_id"],
                "type": row["event_type"],
                "payload": json.loads(row["payload_json"]),
                "at": row["created_at_utc"],
            }
            for row in rows
        ]

    def get_case(self, case_id: str = DEFAULT_CASE_ID) -> Optional[dict[str, Any]]:
        with self._connect() as db:
            row = db.execute(
                "SELECT * FROM decision_cases WHERE case_id = ?",
                (case_id,),
            ).fetchone()
        if not row:
            return None
        return {
            **dict(row),
            "events": self.recent(limit=50, case_id=case_id),
        }

    def approve_case(
        self,
        case_id: str,
        approval_status: str,
        reviewer_name: str,
        plan_key: Optional[str] = None,
    ) -> Optional[dict[str, Any]]:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as db:
            existing = db.execute("SELECT case_id FROM decision_cases WHERE case_id = ?", (case_id,)).fetchone()
            if not existing:
                return None
            if plan_key:
                db.execute(
                    "UPDATE decision_cases SET approval_status = ?, reviewer_name = ?, selected_plan_key = ?, updated_at_utc = ? WHERE case_id = ?",
                    (approval_status, reviewer_name, plan_key, now, case_id),
                )
            else:
                db.execute(
                    "UPDATE decision_cases SET approval_status = ?, reviewer_name = ?, updated_at_utc = ? WHERE case_id = ?",
                    (approval_status, reviewer_name, now, case_id),
                )
        self.append(
            "approval_update",
            {"approval_status": approval_status, "reviewer_name": reviewer_name, "plan_key": plan_key},
            case_id=case_id,
        )
        return self.get_case(case_id)
