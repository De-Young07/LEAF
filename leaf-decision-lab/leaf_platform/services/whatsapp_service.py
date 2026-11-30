"""WhatsApp briefing service. Preview is safe by default; real sending requires explicit config."""
from __future__ import annotations

from typing import Any

from leaf_platform.config import settings


class WhatsAppService:
    def status(self) -> dict[str, Any]:
        return {
            "configured": settings.has_whatsapp,
            "live_send_enabled": settings.whatsapp_live_send_enabled,
            "mode": "live" if settings.has_whatsapp and settings.whatsapp_live_send_enabled else "preview_only",
            "guardrail": "No message is sent from LEAF unless a pilot owner configures Meta credentials and explicitly enables live sending.",
        }

    def receipt_brief(self, run: dict[str, Any], recipient_role: str = "field coordinator") -> dict[str, Any]:
        s = run["summary"]
        message = (
            f"*LEAF Decision Brief*\n\n"
            f"For: {recipient_role.title()}\n"
            f"Policy: *{run['plan_name']}*\n"
            f"Resource units planned: *{s['resource_units_supplied']}*\n"
            f"Reusable units: *{s['reusable_units_deployed']}*\n"
            f"Planned spend: *{run.get('currency_symbol', '₦')}{s['total_spend']:,}*\n"
            f"Unmet requests: *{s['unmet_demand_units']}*\n\n"
            f"Next action: verify stock condition, destination eligibility, and receipt before dispatch.\n\n"
            f"_Demo scenario only. This message is not an authorisation to allocate public resources._"
        )
        return {
            "channel": "WhatsApp",
            "mode": self.status()["mode"],
            "recipient_role": recipient_role,
            "message": message,
            "template_variables": {"plan": run["plan_name"], "spend": s["total_spend"], "units": s["resource_units_supplied"]},
        }
