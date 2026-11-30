"""Real-data & Bring-Your-Own-Data scenario builders for LEAF.

Supports three operational modes:
1. Global Crisis Mode (sourced from Base Data/*.csv)
2. Nigeria State / LGA Mode (sourced from 774 LGA boundaries + 6,329 facility anchors)
3. Custom CSV Upload (arbitrary N clusters x M SKUs)
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd


def _find_base_data_dir(data_dir: Path) -> Path:
    local = data_dir / "base"
    if local.exists():
        return local
    parent_base = data_dir.parent.parent / "Base Data"
    if parent_base.exists():
        return parent_base
    raise FileNotFoundError("Base Data CSVs not found in data/base or ../Base Data.")


def build_global_crisis_scenario(
    data_dir: Path,
    focus: str = "highest_need",
    top_n: int = 8,
    budget_usd: int = 30_000_000,
) -> Dict[str, Any]:
    """Build a multi-country scenario directly from the supplied Base Data CSVs."""
    bdir = _find_base_data_dir(data_dir)

    lays = pd.read_csv(bdir / "learning_adjusted_years.csv")
    gender = pd.read_csv(bdir / "gender_edu_gap.csv")
    oos = pd.read_csv(bdir / "out_of_school_children.csv")

    def _countries(df: pd.DataFrame) -> pd.DataFrame:
        return df[df["Code"].notna() & (df["Code"] != "OWID_WRL")].copy()

    lc = _countries(lays).sort_values("Year").groupby("Code").last().reset_index()
    lc = lc.rename(columns={"Learning-Adjusted Years of School": "lays"})

    gc = _countries(gender)
    gc = gc[gc["Year"].between(2015, 2020)].sort_values("Year")
    g_cols = list(gender.columns[3:9])
    gc_agg = gc.groupby("Code")[g_cols].last().reset_index()
    gc_agg.columns = ["Code", "ter_f", "ter_m", "sec_m", "sec_f", "pri_f", "pri_m"]

    oc = _countries(oos)
    oc = oc[oc["Year"].between(2015, 2019)].sort_values("Year").groupby("Code").last().reset_index()
    oc["oos_total"] = oc.iloc[:, 3].fillna(0) + oc.iloc[:, 4].fillna(0)

    m = (
        lc[["Code", "Entity", "lays"]]
        .merge(gc_agg, on="Code", how="inner")
        .merge(oc[["Code", "oos_total"]], on="Code", how="inner")
    )
    m["pri_avg"] = m[["pri_f", "pri_m"]].mean(axis=1)
    m["sec_avg"] = m[["sec_f", "sec_m"]].mean(axis=1)
    m["retention_cliff"] = (m["pri_avg"] - m["sec_avg"]).clip(lower=0)
    m["lays_deficit"] = (12.0 - m["lays"]).clip(lower=0)
    m = m.dropna(subset=["oos_total", "retention_cliff", "lays"]).copy()

    m["need_score"] = (
        0.45 * (m["oos_total"] / max(m["oos_total"].max(), 1.0))
        + 0.35 * (m["retention_cliff"] / max(m["retention_cliff"].max(), 1.0))
        + 0.20 * (m["lays_deficit"] / max(m["lays_deficit"].max(), 1.0))
    )

    if focus == "retention_cliff":
        picked = m.sort_values("retention_cliff", ascending=False).head(top_n)
        sc_id = "LEAF-GLOBAL-CLIFF-01"
        title = f"Global Primary-to-Secondary Retention Cliff (Top {top_n} Countries)"
    else:
        picked = m.sort_values("need_score", ascending=False).head(top_n)
        sc_id = "LEAF-GLOBAL-NEED-01"
        title = f"Global Highest-Need Education Crisis (Top {top_n} Countries)"

    clusters: Dict[str, Any] = {}
    for _, row in picked.iterrows():
        cid = str(row["Code"])
        oos_k = max(1, int(round(row["oos_total"] / 1000.0)))
        cliff = float(row["retention_cliff"])
        # Transparent deterministic demand scaling (1 unit = 100-learner cohort pack)
        lit_dem = max(40, int(round(oos_k * 0.08)))
        sec_dem = max(25, int(round(cliff * 4.5)))
        dev_dem = max(15, int(round(row["lays_deficit"] * 12.0)))

        clusters[cid] = {
            "name": f"{row['Entity']} ({cid})",
            "short_name": str(row["Entity"]),
            "priority_note": (
                f"Sourced: {row['oos_total']/1e6:.2f}M OOS | "
                f"Cliff: {cliff:.1f}pp | LAYS: {row['lays']:.2f}"
            ),
            "demand": {
                "literacy_pack": lit_dem,
                "retention_kit": sec_dem,
                "solar_tablet": dev_dem,
            },
        }

    # Reusable stock: limited availability — only subset of countries have prior programme stock
    all_codes = list(clusters.keys())
    tot_lit = sum(c["demand"]["literacy_pack"] for c in clusters.values())
    tot_sec = sum(c["demand"]["retention_kit"] for c in clusters.values())
    tot_dev = sum(c["demand"]["solar_tablet"] for c in clusters.values())

    # Only subset of countries have reusable stock from prior programme cycles
    # Narrower eligibility forces circularity_first to make different choices than coverage_first
    eligible_lit = all_codes[: max(2, len(all_codes) // 2)]
    eligible_ret = all_codes[: max(3, len(all_codes) * 2 // 3)]
    eligible_dev = all_codes[2:] if len(all_codes) > 3 else all_codes[1:]

    return {
        "scenario_id": sc_id,
        "title": title,
        "classification": "Sourced + Parameterized",
        "currency": "USD",
        "currency_symbol": "$",
        "budget": int(budget_usd),
        "description": (
            f"Derived directly from UNESCO/World Bank Base Data CSVs for the top {len(clusters)} "
            "countries by composite OOS, retention-cliff, and LAYS deficit. Unit costs are parameterized cohort packs."
        ),
        "clusters": clusters,
        "skus": {
            "literacy_pack": {
                "name": "Foundational Literacy Cohort Pack",
                "unit": "pack",
                "new_cost": 4500,
                "reuse_cost": 1200,
                "reusable_stock": int(round(tot_lit * 0.55)),
                "eligible_clusters": eligible_lit,
            },
            "retention_kit": {
                "name": "Secondary Bridge & STEM Kit",
                "unit": "kit",
                "new_cost": 12000,
                "reuse_cost": 3600,
                "reusable_stock": int(round(tot_sec * 0.50)),
                "eligible_clusters": eligible_ret,
            },
            "solar_tablet": {
                "name": "Refurbishable Offline Learning Hub",
                "unit": "hub",
                "new_cost": 28000,
                "reuse_cost": 8500,
                "reusable_stock": int(round(tot_dev * 0.60)),
                "eligible_clusters": eligible_dev,
            },
        },
    }


def list_nigeria_states(data_dir: Path) -> List[str]:
    geo_path = data_dir / "geospatial" / "nigeria_lga_boundaries.geojson"
    if not geo_path.exists():
        return []
    gj = json.loads(geo_path.read_text(encoding="utf-8"))
    states = sorted({f["properties"]["state_name"] for f in gj["features"] if f["properties"].get("state_name")})
    return states


def build_nigeria_state_scenario(
    data_dir: Path,
    state_name: str = "Oyo",
    max_lgas: int = 10,
    budget_ngn: int = 120_000_000,
) -> Dict[str, Any]:
    """Build a multi-LGA scenario using real LGA boundaries & sourced facility anchor counts."""
    geo_dir = data_dir / "geospatial"
    gj = json.loads((geo_dir / "nigeria_lga_boundaries.geojson").read_text(encoding="utf-8"))
    anchors = json.loads((geo_dir / "nigeria_education_anchors.json").read_text(encoding="utf-8"))

    anchor_counts: Dict[str, int] = {}
    for a in anchors:
        sid = a.get("shapeID", "")
        anchor_counts[sid] = anchor_counts.get(sid, 0) + 1

    state_lgas = [
        f["properties"] for f in gj["features"]
        if f["properties"].get("state_name", "").lower() == state_name.lower()
    ]
    if not state_lgas:
        raise ValueError(f"State '{state_name}' not found in Nigeria LGA boundaries.")

    # Sort by facility anchor count descending and pick up to max_lgas for clean decision room display
    for p in state_lgas:
        p["_anchors"] = anchor_counts.get(p["shapeID"], 0)
    state_lgas.sort(key=lambda x: (-x["_anchors"], x["shapeName"]))
    selected = state_lgas[:max_lgas]

    clusters: Dict[str, Any] = {}
    for p in selected:
        cid = str(p["shapeName"]).upper().replace(" ", "_")[:16]
        fac = max(3, int(p["_anchors"]))
        clusters[cid] = {
            "name": f"{p['shapeName']} LGA ({p['state_name']})",
            "short_name": p["shapeName"],
            "priority_note": f"Sourced geography · {p['_anchors']} OSM education anchors mapped",
            "demand": {
                "reading_kit": fac * 12,
                "science_kit": fac * 4,
                "device_kit": fac * 2,
            },
        }

    c_ids = list(clusters.keys())
    tot_r = sum(c["demand"]["reading_kit"] for c in clusters.values())
    tot_s = sum(c["demand"]["science_kit"] for c in clusters.values())
    tot_d = sum(c["demand"]["device_kit"] for c in clusters.values())

    return {
        "scenario_id": f"LEAF-NG-{state_name.upper().replace(' ', '')}-01",
        "title": f"Nigeria {state_name} State — Multi-LGA Resource Allocation ({len(clusters)} LGAs)",
        "classification": "Sourced Geography + Parameterized Costs",
        "currency": "NGN",
        "currency_symbol": "₦",
        "budget": int(budget_ngn),
        "description": (
            f"Built from {len(clusters)} real {state_name} State LGAs and their sourced HOTOSM education facility counts. "
            "Per-facility kit multipliers and unit costs are transparent planning parameters, not official state budgets."
        ),
        "clusters": clusters,
        "skus": {
            "reading_kit": {
                "name": "Reading Kit",
                "unit": "kit",
                "new_cost": 35000,
                "reuse_cost": 9000,
                "reusable_stock": int(round(tot_r * 0.40)),
                "eligible_clusters": c_ids,
            },
            "science_kit": {
                "name": "Science Kit",
                "unit": "kit",
                "new_cost": 90000,
                "reuse_cost": 28000,
                "reusable_stock": int(round(tot_s * 0.35)),
                "eligible_clusters": c_ids,
            },
            "device_kit": {
                "name": "Device Kit",
                "unit": "kit",
                "new_cost": 240000,
                "reuse_cost": 70000,
                "reusable_stock": int(round(tot_d * 0.40)),
                "eligible_clusters": c_ids[: max(2, len(c_ids) // 2 + 1)],
            },
        },
    }


def parse_csv_scenario(
    csv_text: str,
    budget: int,
    currency_symbol: str = "₦",
    title: str = "Custom Uploaded Scenario",
) -> Dict[str, Any]:
    """Parse an arbitrary N-cluster x M-SKU CSV into a validated LEAF scenario."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        raise ValueError("CSV is empty or missing a header row.")

    required = {"cluster_id", "sku_id", "demand", "new_cost", "reuse_cost", "reusable_stock"}
    cols = {c.strip().lower() for c in reader.fieldnames}
    missing = required - cols
    if missing:
        raise ValueError(f"CSV missing required columns: {sorted(missing)}")

    clusters: Dict[str, Any] = {}
    skus: Dict[str, Any] = {}

    for raw_row in reader:
        row = {k.strip().lower(): (v.strip() if v is not None else "") for k, v in raw_row.items()}
        c_id = row["cluster_id"]
        s_id = row["sku_id"]
        if not c_id or not s_id:
            continue

        if c_id not in clusters:
            c_name = row.get("cluster_name") or c_id
            clusters[c_id] = {
                "name": c_name,
                "short_name": c_name,
                "priority_note": row.get("note") or "User-supplied cluster",
                "demand": {},
            }
        clusters[c_id]["demand"][s_id] = int(float(row["demand"]))

        if s_id not in skus:
            skus[s_id] = {
                "name": row.get("sku_name") or s_id,
                "unit": row.get("unit") or "unit",
                "new_cost": int(float(row["new_cost"])),
                "reuse_cost": int(float(row["reuse_cost"])),
                "reusable_stock": int(float(row["reusable_stock"])),
                "eligible_clusters": [],
            }
        elig_raw = row.get("eligible", "true").lower()
        if elig_raw in ("1", "true", "yes", "y", ""):
            if c_id not in skus[s_id]["eligible_clusters"]:
                skus[s_id]["eligible_clusters"].append(c_id)

    # Ensure every cluster has a demand entry for every SKU
    for c_info in clusters.values():
        for s_id in skus:
            c_info["demand"].setdefault(s_id, 0)

    return {
        "scenario_id": "LEAF-CUSTOM-UPLOAD",
        "title": title,
        "classification": "User-Supplied Scenario",
        "currency": "NGN" if currency_symbol == "₦" else "USD",
        "currency_symbol": currency_symbol,
        "budget": int(budget),
        "description": f"Custom uploaded scenario with {len(clusters)} clusters and {len(skus)} resource SKUs.",
        "clusters": clusters,
        "skus": skus,
    }


def list_scenario_catalog(data_dir: Path) -> Dict[str, Any]:
    return {
        "presets": [
            {
                "id": "global_highest_need",
                "label": "Global Crisis: Top 8 Highest-Need Countries (Real UNESCO/WB Data)",
                "mode": "global",
            },
            {
                "id": "global_retention_cliff",
                "label": "Global Crisis: Top 8 Retention-Cliff Countries (Real UNESCO/WB Data)",
                "mode": "global",
            },
            {
                "id": "nigeria_state",
                "label": "Nigeria State Multi-LGA Pack (Real 774 LGAs + 6,329 Facility Anchors)",
                "mode": "nigeria",
            },
            {
                "id": "demo_3x3",
                "label": "3-Cluster Benchmark (₦30M Foundational Learning Scenario)",
                "mode": "demo",
            },
        ],
        "nigeria_states": list_nigeria_states(data_dir),
    }
