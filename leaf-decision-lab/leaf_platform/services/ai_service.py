from __future__ import annotations

import json
from typing import Any

import httpx

from leaf_platform.config import settings


SYSTEM_GUARDRAIL = (
    "You are LEAF Evidence Copilot, a strict read-only explainer for an operations-research "
    "education resource allocation platform. Rules: "
    "(1) Only cite numbers, cluster names, and constraints present in the provided Decision Receipt JSON. "
    "(2) Never invent statistics, school outcomes, or claims about real schools or places. "
    "(3) Never suggest overriding the MILP solver or changing allocations. "
    "(4) Keep answers concise (3-5 sentences) and explicitly note data limitations when relevant."
)


class EvidenceAIService:
    """Explanation guardrail: derives prose from a receipt, never allocation decisions."""

    def _call_groq(self, user_prompt: str) -> str | None:
        if not settings.has_groq:
            return None
        try:
            with httpx.Client(timeout=settings.groq_timeout_seconds) as client:
                resp = client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={
                        "Authorization": f"Bearer {settings.groq_api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": settings.groq_model,
                        "temperature": 0.1,
                        "max_tokens": 350,
                        "messages": [
                            {"role": "system", "content": SYSTEM_GUARDRAIL},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"].strip()
        except Exception:
            return None

    def _compact_receipt_context(self, run: dict[str, Any]) -> str:
        receipt = run["receipt"]
        compact = {
            "selected_policy": receipt.get("selected_policy", {}),
            "derived_summary": receipt.get("derived_summary", {}),
            "allocation_plan": receipt.get("allocation_plan", []),
            "alternative_plan_comparison": {
                k: {
                    "plan_name": v.get("plan_name"),
                    "delta_vs_selected": v.get("delta_vs_selected"),
                }
                for k, v in receipt.get("alternative_plan_comparison", {}).items()
            },
            "known_limitations": receipt.get("known_limitations", []),
        }
        return json.dumps(compact, ensure_ascii=False)

    def explain_run(self, run: dict[str, Any]) -> dict[str, Any]:
        summary = run["summary"]
        receipt = run["receipt"]
        limitations = receipt.get("known_limitations", [])

        cur = receipt.get("budget", {}).get("currency_symbol") or (
            "₦" if receipt.get("budget", {}).get("currency", "NGN") == "NGN" else "$"
        )
        fallback_text = (
            f"{run['plan_name']} supplied {summary['resource_units_supplied']} resource units "
            f"({summary['avg_cell_fulfilment_pct']}% avg cell fulfilment, {summary['min_cluster_fulfilment_pct']}% min cluster score), "
            f"deployed {summary['reusable_units_deployed']} reusable units, and spent {cur}{summary['total_spend']:,} "
            f"(avoiding {cur}{summary['avoided_procurement_cost']:,} in new procurement)."
        )

        llm_text = None
        if settings.has_groq:
            prompt = (
                "Explain why this selected policy produced these allocations and how it compares "
                "against the alternative plans, using only this Decision Receipt JSON:\n"
                + self._compact_receipt_context(run)
            )
            llm_text = self._call_groq(prompt)

        return {
            "classification": "Derived explanation",
            "model_status": (
                f"Groq ({settings.groq_model}) grounded on Decision Receipt"
                if llm_text
                else "deterministic fallback; optional LLM integration is not configured or unavailable"
            ),
            "summary": llm_text or fallback_text,
            "decision_basis": receipt.get("selected_policy", {}),
            "limitations": limitations,
            "guardrail": "This explanation cannot change the allocation, coefficients, provenance, or approval state.",
        }

    def answer_question(self, run: dict[str, Any], question: str) -> dict[str, Any]:
        receipt = run["receipt"]
        summary = run["summary"]
        limitations = receipt.get("known_limitations", [])
        q = question.strip()

        llm_text = None
        if settings.has_groq:
            prompt = (
                f"Planner question: {q}\n\n"
                "Answer strictly from this Decision Receipt JSON:\n"
                + self._compact_receipt_context(run)
            )
            llm_text = self._call_groq(prompt)

        cur = receipt.get("budget", {}).get("currency_symbol") or (
            "₦" if receipt.get("budget", {}).get("currency", "NGN") == "NGN" else "$"
        )
        fallback_answer = (
            f"Based on the {run['plan_name']} receipt: primary objective is "
            f"'{receipt['selected_policy']['primary_objective']}'. "
            f"Cluster fulfilment scores are {summary['cluster_fulfilment_pct']}, "
            f"total spend is {cur}{summary['total_spend']:,}, and reusable units deployed are {summary['reusable_units_deployed']}."
        )

        return {
            "classification": "Derived explanation",
            "question": q,
            "model_status": (
                f"Groq ({settings.groq_model}) grounded on Decision Receipt"
                if llm_text
                else "deterministic fallback; optional LLM integration is not configured or unavailable"
            ),
            "answer": llm_text or fallback_answer,
            "limitations": limitations,
            "guardrail": "Evidence Copilot is read-only and cannot alter allocations or invent external facts.",
        }

    def status(self) -> dict[str, Any]:
        return {
            "configured": settings.has_groq,
            "provider": "Groq" if settings.has_groq else "Deterministic receipt explainer",
            "model": settings.groq_model if settings.has_groq else None,
            "allowed": ["receipt explanation", "receipt-grounded Q&A", "data-quality warnings"],
            "prohibited": ["allocation changes", "priority scoring", "cost/effectiveness invention", "approval decisions"],
        }
