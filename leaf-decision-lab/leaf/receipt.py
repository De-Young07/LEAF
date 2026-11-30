"""Auditable Decision Receipt generator (JSON, CSV, and printable HTML)."""

from datetime import datetime, timezone
import html
import json
from typing import Any, Dict, Optional

from leaf.optimizer import PlanResult


def build_decision_receipt(
    scenario: Dict[str, Any],
    selected_plan_key: str,
    all_results: Dict[str, PlanResult],
    evidence: Optional[Dict[str, Any]] = None,
    reviewer_name: str = "Pending human approval",
    approval_status: str = "PENDING_REVIEW",
) -> Dict[str, Any]:
    """Assemble an auditable Decision Receipt comparing the selected plan against alternatives."""
    if selected_plan_key not in all_results:
        raise ValueError(f"Selected plan '{selected_plan_key}' not found in results.")
    chosen = all_results[selected_plan_key]
    if not chosen.is_optimal:
        raise ValueError(f"Cannot issue receipt for non-optimal plan: {chosen.error_message}")

    provenance = scenario.get("provenance") or {}

    comparisons = {}
    for k, res in all_results.items():
        if not res.is_optimal:
            comparisons[k] = {"status": res.status, "error": res.error_message}
            continue
        comparisons[k] = {
            "plan_name": res.plan.name,
            "delta_vs_selected": {
                "overall_fulfilment_pct": round(
                    res.summary["overall_fulfilment_pct"] - chosen.summary["overall_fulfilment_pct"], 2
                ),
                "min_cluster_fulfilment_pct": round(
                    res.summary["min_cluster_fulfilment_pct"] - chosen.summary["min_cluster_fulfilment_pct"], 2
                ),
                "reusable_units_deployed": (
                    res.summary["reusable_units_deployed"] - chosen.summary["reusable_units_deployed"]
                ),
                "total_spend": res.summary["total_spend"] - chosen.summary["total_spend"],
                "unmet_demand_units": (
                    res.summary["unmet_demand_units"] - chosen.summary["unmet_demand_units"]
                ),
            },
            "summary": res.summary,
        }

    return {
        "receipt_version": "1.0",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "scenario_id": scenario["scenario_id"],
        "scenario_title": scenario.get("title", scenario["scenario_id"]),
        "scenario_classification": scenario.get("classification", "Illustrative"),
        "budget": {
            "amount": scenario["budget"],
            "currency": scenario.get("currency", "NGN"),
            "currency_symbol": scenario.get("currency_symbol", "₦"),
            "classification": "Illustrative",
        },
        "selected_policy": {
            "key": chosen.plan.key,
            "name": chosen.plan.name,
            "primary_objective": chosen.plan.primary_objective,
            "secondary_objective": chosen.plan.secondary_objective,
            "allow_reuse": chosen.plan.allow_reuse,
            "solver_status": chosen.status,
        },
        "derived_summary": chosen.summary,
        "allocation_plan": chosen.allocation_df.to_dict(orient="records"),
        "constraint_checks": chosen.constraint_checks,
        "alternative_plan_comparison": comparisons,
        "data_provenance": {
            "illustrative_inputs": (
                "; ".join(provenance["illustrative_inputs"])
                if provenance.get("illustrative_inputs")
                else "Clusters, unit demands, unit costs, reusable stock, eligibility rules, and budget."
            ),
            "scenario_derivation": provenance.get("derivation", []),
            "scenario_country": provenance.get("country"),
            "sourced_context": evidence.get("indicators", []) if evidence else [],
            "derived_outputs": "Optimiser allocations, fulfilment percentages, spending, reuse utilisation, and unmet demand.",
        },
        "known_limitations": [
            *provenance.get("limitations", []),
            "School-cluster inputs are planning assumptions, not verified school records.",
            "Resource units supplied are not equated with unique learners covered because a learner may receive multiple SKUs.",
            "No causal learning-outcome or dropout-reduction effect is predicted by this optimiser.",
            "Requires local budget authority and physical stock verification before any real-world commitment.",
        ],
        "human_governance": {
            "approval_status": approval_status,
            "reviewer_name": reviewer_name,
            "note": "Human sign-off required before acting on any allocation scenario.",
        },
    }


def receipt_to_json(receipt: Dict[str, Any]) -> str:
    return json.dumps(receipt, indent=2, ensure_ascii=False)


def receipt_to_csv(chosen: PlanResult) -> str:
    df = chosen.allocation_df.copy()
    df.insert(0, "plan_key", chosen.plan.key)
    df.insert(1, "plan_name", chosen.plan.name)
    df["data_classification"] = "Derived"
    return df.to_csv(index=False)


def receipt_to_html(receipt: Dict[str, Any]) -> str:
    s = receipt["derived_summary"]
    pol = receipt["selected_policy"]
    cur = receipt["budget"].get("currency_symbol") or (
        "₦" if receipt["budget"]["currency"] == "NGN" else receipt["budget"]["currency"] + " "
    )
    rows_html = ""
    for r in receipt["allocation_plan"]:
        rows_html += (
            f"<tr><td>{html.escape(r['cluster_name'])}</td>"
            f"<td>{html.escape(r['sku_name'])}</td>"
            f"<td>{r['demand']}</td><td>{r['new_units']}</td>"
            f"<td>{r['reuse_units']}</td><td>{r['total_units']}</td>"
            f"<td>{r['unmet_units']}</td><td>{r['fulfilment_pct']:.1f}%</td>"
            f"<td>{cur}{r['total_cost']:,}</td></tr>"
        )
    checks_html = "".join(
        f"<li><strong>{html.escape(k)}</strong>: {'PASS' if v else 'FAIL'}</li>"
        for k, v in receipt["constraint_checks"].items()
    )
    lims_html = "".join(f"<li>{html.escape(x)}</li>" for x in receipt["known_limitations"])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>LEAF Decision Receipt</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 920px; margin: 24px auto; color: #111; line-height: 1.45; }}
table {{ border-collapse: collapse; width: 100%; margin: 14px 0; font-size: 13px; }}
th, td {{ border: 1px solid #d1d5db; padding: 6px 8px; text-align: right; }}
th:first-child, td:first-child, th:nth-child(2), td:nth-child(2) {{ text-align: left; }}
th {{ background: #f3f4f6; }}
.badge {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 12px; background: #e5e7eb; }}
</style></head><body>
<h1>LEAF Decision Receipt <span class="badge">{html.escape(receipt['scenario_classification'])}</span></h1>
<p><strong>Scenario:</strong> {html.escape(receipt['scenario_id'])} | <strong>Generated (UTC):</strong> {html.escape(receipt['generated_at_utc'])}</p>
<p><strong>Selected Policy:</strong> {html.escape(pol['name'])}<br>
<em>Primary:</em> {html.escape(pol['primary_objective'])}<br>
<em>Secondary:</em> {html.escape(pol['secondary_objective'])}</p>
<h2>Derived Summary</h2>
<ul>
<li>Resource units supplied: <strong>{s['resource_units_supplied']} / {s['total_demand_units']}</strong> ({s['overall_fulfilment_pct']}%)</li>
<li>Lowest cluster (kits delivered / kits requested): <strong>{s['min_cluster_fulfilment_pct']}%</strong></li>
<li>Reusable units deployed: <strong>{s['reusable_units_deployed']} / {s['total_reusable_stock']}</strong> ({s['reuse_stock_utilization_pct']}%)</li>
<li>Total spend: <strong>{cur}{s['total_spend']:,}</strong> (New: {cur}{s['new_procurement_cost']:,} | Reuse: {cur}{s['reuse_transfer_cost']:,} | Avoided procurement: {cur}{s['avoided_procurement_cost']:,})</li>
</ul>
<h2>Allocation Plan (Derived)</h2>
<table><thead><tr><th>Cluster</th><th>SKU</th><th>Demand</th><th>New</th><th>Reuse</th><th>Supplied</th><th>Unmet</th><th>Fulfilment</th><th>Cost</th></tr></thead>
<tbody>{rows_html}</tbody></table>
<h2>Constraint Verification</h2><ul>{checks_html}</ul>
<h2>Known Limitations & Governance</h2><ul>{lims_html}</ul>
<p><strong>Approval Status:</strong> {html.escape(receipt['human_governance']['approval_status'])} | <strong>Reviewer:</strong> {html.escape(receipt['human_governance']['reviewer_name'])}</p>
</body></html>"""
