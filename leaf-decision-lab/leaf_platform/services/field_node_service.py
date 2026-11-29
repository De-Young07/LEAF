from __future__ import annotations

from datetime import datetime, timezone
from hashlib import sha256
from typing import Any


class FieldNodeService:
    """Digital twin for QR/NFC inventory and handover evidence; demo-only, no real device claim."""

    def __init__(self):
        self.events: list[dict[str, Any]] = []

    def scan(self, asset_id: str, event_type: str, operator: str, location: str) -> dict[str, Any]:
        payload = {
            "asset_id": asset_id.strip(),
            "event_type": event_type.strip().lower(),
            "operator": operator.strip() or "Demo operator",
            "location": location.strip() or "Illustrative location",
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "classification": "Illustrative device event",
        }
        canonical = "|".join(str(payload[key]) for key in ("asset_id", "event_type", "operator", "location", "recorded_at"))
        payload["integrity_hash"] = sha256(canonical.encode("utf-8")).hexdigest()
        payload["sync_state"] = "QUEUED_OFFLINE"
        self.events.append(payload)
        return payload

    def status(self) -> dict[str, Any]:
        return {
            "device_name": "LEAF Field Node digital twin",
            "classification": "Illustrative",
            "queued_events": len(self.events),
            "hardware_claim": "No physical device is deployed in this demo.",
        }
