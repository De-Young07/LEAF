"""LEAF Decision Laboratory — Streamlit Decision Room & Auditable Receipt."""

from pathlib import Path
import json
import plotly.graph_objects as go
import pandas as pd
import streamlit as st

from leaf.objectives import PLANS
from leaf.optimizer import load_scenario, solve_all_plans
from leaf.receipt import (
    build_decision_receipt,
    receipt_to_csv,
    receipt_to_html,
    receipt_to_json,
)

BASE_DIR = Path(__file__).resolve().parent
SCENARIO_PATH = BASE_DIR / "data" / "demo_scenario.json"
EVIDENCE_PATH = BASE_DIR / "data" / "evidence_sources.json"

st.set_page_config(
    page_title="LEAF Decision Laboratory",
    page_icon="🌿",
    layout="wide",
)


@st.cache_data
def get_scenario_and_evidence():
    scenario = load_scenario(SCENARIO_PATH)
    with open(EVIDENCE_PATH, "r", encoding="utf-8") as f:
        evidence = json.load(f)
    return scenario, evidence


@st.cache_data
def get_all_plans(scenario_json_str: str):
    scenario = json.loads(scenario_json_str)
    return solve_all_plans(scenario)


def badge(label: str) -> str:
    colors = {
        "Illustrative": "#FEF3C7; color:#92400E",
        "Sourced": "#DBEAFE; color:#1E40AF",
        "Derived": "#D1FAE5; color:#065F46",
    }
    style = colors.get(label, "#E5E7EB; color:#111827")
    return (
        f'<span style="background:{style}; padding:2px 8px; border-radius:4px; '
        f'font-size:12px; font-weight:600; margin-left:6px;">{label}</span>'
    )


scenario, evidence = get_scenario_and_evidence()
cur = scenario.get("currency_symbol", "₦")

# --- 1. HEADER & SCENARIO INTRO ---
st.markdown(
    f"<h1>LEAF Decision Laboratory {badge('Illustrative')}</h1>",
    unsafe_allow_html=True,
)
st.markdown(
    "**A ₦30m planning budget, three school clusters, and surplus learning resources. "
    "What should change first?**"
)
st.caption(
    "Operations-research policy simulator. School-cluster inputs below are illustrative; "
    "no outcomes or Oyo-specific allocations are predicted."
)

col_b, col_s = st.columns([1, 3])
with col_b:
    st.metric(
        label="Available Planning Budget (Illustrative)",
        value=f"{cur}{scenario['budget']:,}",
    )
    st.caption(f"Scenario ID: `{scenario['scenario_id']}`")

with col_s:
    with st.expander("Inspect Illustrative Scenario Inputs (3 Clusters × 3 SKUs)", expanded=False):
        c_rows = []
        for c_id, c_info in scenario["clusters"].items():
            c_rows.append(
                {
                    "Cluster": c_info["name"],
                    "Reading Kits Needed": c_info["demand"]["reading_kit"],
                    "Science Kits Needed": c_info["demand"]["science_kit"],
                    "Device Kits Needed": c_info["demand"]["device_kit"],
                    "Note": c_info["priority_note"],
                }
            )
        st.dataframe(pd.DataFrame(c_rows), use_container_width=True, hide_index=True)

        sku_rows = []
        for s_id, s_info in scenario["skus"].items():
            sku_rows.append(
                {
                    "SKU": s_info["name"],
                    "New Cost": f"{cur}{s_info['new_cost']:,}",
                    "Reuse/Transfer Cost": f"{cur}{s_info['reuse_cost']:,}",
                    "Reusable Stock": s_info["reusable_stock"],
                    "Eligible Clusters": ", ".join(s_info["eligible_clusters"]),
                }
            )
        st.dataframe(pd.DataFrame(sku_rows), use_container_width=True, hide_index=True)

st.divider()

# --- 2. POLICY TRADE-OFF SELECTOR & DUEL BUTTON ---
st.subheader("Choose a Planning Priority")
st.caption(
    "Policy priorities are explicit value judgements (lexicographic objectives), not AI predictions."
)

policy_options = {
    "equity_first": "Equity First — Prioritise the least-served school cluster (maximin floor)",
    "coverage_first": "Coverage First — Maximise average request fulfilment across all 9 cells",
    "circularity_first": "Circularity First — Deploy all eligible reusable inventory first",
}

selected_key = st.radio(
    "Planning posture",
    options=list(policy_options.keys()),
    format_func=lambda k: policy_options[k],
    horizontal=False,
    label_visibility="collapsed",
)

if "duel_run" not in st.session_state:
    st.session_state["duel_run"] = True

if st.button("Run Allocation Duel", type="primary"):
    st.session_state["duel_run"] = True

if st.session_state["duel_run"]:
    results = get_all_plans(json.dumps(scenario, sort_keys=True))
    chosen = results[selected_key]

    if not chosen.is_optimal:
        st.error(f"Optimisation failed ({chosen.status}): {chosen.error_message}")
        st.stop()

    s = chosen.summary

    # --- 3. ALLOCATION COMPARISON ---
    st.divider()
    st.markdown(
        f"<h3>Allocation Comparison: {chosen.plan.name} {badge('Derived')}</h3>",
        unsafe_allow_html=True,
    )
    st.caption(
        f"**Primary:** {chosen.plan.primary_objective} | "
        f"**Secondary:** {chosen.plan.secondary_objective}"
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric(
        "Avg Request Fulfilment",
        f"{s['avg_cell_fulfilment_pct']:.1f}%",
        help="Mean fulfilment across the 9 cluster-SKU combinations. Units supplied are not equated with unique learners.",
    )
    m2.metric(
        "Reusable Units Deployed",
        f"{s['reusable_units_deployed']} / {s['total_reusable_stock']}",
        f"{s['reuse_stock_utilization_pct']:.0f}% of stock",
    )
    m3.metric(
        "Total Spend (New + Reuse)",
        f"{cur}{s['total_spend']:,}",
        f"Avoided {cur}{s['avoided_procurement_cost']:,}",
    )
    m4.metric(
        "Unmet Requests",
        f"{s['unmet_demand_units']:,} units",
        f"Min cluster: {s['min_cluster_fulfilment_pct']:.1f}%",
    )

    # Side-by-side comparison table across all 4 plans
    comp_rows = []
    for k, res in results.items():
        if not res.is_optimal:
            continue
        rs = res.summary
        comp_rows.append(
            {
                "Plan": ("★ " if k == selected_key else "") + res.plan.name,
                "Units Supplied": rs["resource_units_supplied"],
                "Avg Cell Fulfilment (%)": rs["avg_cell_fulfilment_pct"],
                "Min Cluster Score (%)": rs["min_cluster_fulfilment_pct"],
                "Reusable Units": rs["reusable_units_deployed"],
                "Total Spend": f"{cur}{rs['total_spend']:,}",
                "Avoided Procurement": f"{cur}{rs['avoided_procurement_cost']:,}",
                "Unmet Units": rs["unmet_demand_units"],
            }
        )
    st.dataframe(pd.DataFrame(comp_rows), use_container_width=True, hide_index=True)

    # Visual comparison: Cluster fulfilment across the 4 plans
    c_left, c_right = st.columns(2)
    with c_left:
        fig_c = go.Figure()
        cluster_ids = list(scenario["clusters"].keys())
        for k, res in results.items():
            if not res.is_optimal:
                continue
            vals = [res.summary["cluster_fulfilment_pct"][cid] for cid in cluster_ids]
            fig_c.add_trace(
                go.Bar(
                    name=res.plan.short_label,
                    x=[scenario["clusters"][cid]["short_name"] for cid in cluster_ids],
                    y=vals,
                    opacity=1.0 if k == selected_key else 0.55,
                )
            )
        fig_c.update_layout(
            barmode="group",
            title="Cluster Fulfilment by Policy Plan (Derived %)",
            yaxis_title="Mean SKU Fulfilment (%)",
            yaxis_range=[0, 105],
            height=340,
            margin=dict(l=20, r=20, t=45, b=20),
            legend=dict(orientation="h", yanchor="bottom", y=-0.28),
        )
        st.plotly_chart(fig_c, use_container_width=True)

    with c_right:
        fig_s = go.Figure()
        plan_names = [res.plan.short_label for res in results.values() if res.is_optimal]
        new_u = [res.summary["new_units_supplied"] for res in results.values() if res.is_optimal]
        reuse_u = [res.summary["reusable_units_deployed"] for res in results.values() if res.is_optimal]
        fig_s.add_trace(go.Bar(name="Reusable Units Deployed", x=plan_names, y=reuse_u, marker_color="#10B981"))
        fig_s.add_trace(go.Bar(name="New Procurement Units", x=plan_names, y=new_u, marker_color="#3B82F6"))
        fig_s.update_layout(
            barmode="stack",
            title="Supply Mix: Reuse vs. New Procurement (Derived Units)",
            yaxis_title="Resource Units",
            height=340,
            margin=dict(l=20, r=20, t=45, b=20),
            legend=dict(orientation="h", yanchor="bottom", y=-0.28),
        )
        st.plotly_chart(fig_s, use_container_width=True)

    with st.expander(f"Detailed Cluster × SKU Allocation Table — {chosen.plan.name}", expanded=True):
        disp_df = chosen.allocation_df[
            [
                "cluster_name",
                "sku_name",
                "demand",
                "new_units",
                "reuse_units",
                "total_units",
                "unmet_units",
                "fulfilment_pct",
                "total_cost",
            ]
        ].copy()
        disp_df.columns = [
            "Cluster",
            "SKU",
            "Demand",
            "New Units",
            "Reuse Units",
            "Total Supplied",
            "Unmet",
            "Fulfilment (%)",
            "Total Cost",
        ]
        disp_df["Total Cost"] = disp_df["Total Cost"].map(lambda v: f"{cur}{v:,}")
        st.dataframe(disp_df, use_container_width=True, hide_index=True)

    # --- 4. DECISION RECEIPT ---
    st.divider()
    st.markdown(
        f"<h3>Decision Receipt {badge('Derived')}</h3>",
        unsafe_allow_html=True,
    )

    gov1, gov2 = st.columns([2, 1])
    with gov1:
        reviewer_name = st.text_input(
            "Human Reviewer / Approver Name",
            value="Pending human approval",
        )
    with gov2:
        approval_status = st.selectbox(
            "Approval Status",
            options=["PENDING_REVIEW", "APPROVED_FOR_PILOT", "REQUIRES_REVISION"],
        )

    receipt = build_decision_receipt(
        scenario=scenario,
        selected_plan_key=selected_key,
        all_results=results,
        evidence=evidence,
        reviewer_name=reviewer_name,
        approval_status=approval_status,
    )

    chk_cols = st.columns(3)
    check_items = [
        ("Budget within ₦30M limit", chosen.constraint_checks["budget_within_limit"]),
        ("Demand not exceeded", chosen.constraint_checks["demand_not_exceeded"]),
        ("Reusable stock not exceeded", chosen.constraint_checks["reusable_stock_not_exceeded"]),
        ("Eligible destinations only", chosen.constraint_checks["eligible_destinations_only"]),
        ("Non-negative integer units", chosen.constraint_checks["non_negative_integers"]),
        ("Reuse policy respected", chosen.constraint_checks["reuse_policy_respected"]),
    ]
    for i, (label, passed) in enumerate(check_items):
        chk_cols[i % 3].success(f"PASS: {label}") if passed else chk_cols[i % 3].error(f"FAIL: {label}")

    dl1, dl2, dl3 = st.columns(3)
    dl1.download_button(
        "Download Receipt (JSON)",
        data=receipt_to_json(receipt),
        file_name=f"leaf_receipt_{selected_key}.json",
        mime="application/json",
    )
    dl2.download_button(
        "Download Allocation (CSV)",
        data=receipt_to_csv(chosen),
        file_name=f"leaf_allocation_{selected_key}.csv",
        mime="text/csv",
    )
    dl3.download_button(
        "Download Printable Receipt (HTML)",
        data=receipt_to_html(receipt),
        file_name=f"leaf_receipt_{selected_key}.html",
        mime="text/html",
    )

# --- 5. EVIDENCE & LIMITATIONS ---
st.divider()
st.markdown(
    f"<h3>Macro Evidence Context & Limitations {badge('Sourced')}</h3>",
    unsafe_allow_html=True,
)
st.caption(evidence["note"])

ev_cols = st.columns(len(evidence["indicators"]))
for col, ind in zip(ev_cols, evidence["indicators"]):
    with col:
        st.markdown(f"**{ind['title']}**")
        st.write(ind["value_summary"])
        st.caption(f"Source: {ind['source']} ({ind['year']})")
        st.caption(f"Limitation: {ind['limitations']}")

with st.expander("Prohibited Inferences & Governance Rules"):
    for item in evidence["prohibited_inferences"]:
        st.markdown(f"- {item}")
