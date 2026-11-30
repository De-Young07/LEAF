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
import hashlib
from typing import Any, Dict, List, Optional
import numpy as np
import pandas as pd

# --- Global scenario: how sourced indicators become kit requests ---------------
# The indicators are real (hackathon CSVs). The scales below are planning
# assumptions, named here so they are visible and easy to change.
LEARNERS_PER_PACK = 100          # one cohort pack serves 100 learners
OOS_REACH_SHARE = 0.008          # programme reaches 0.8% of out-of-school children
KITS_PER_CLIFF_POINT = 4.5       # bridge kits per point of primary-to-secondary drop
HUBS_PER_LAYS_YEAR = 12          # learning hubs per year of learning-adjusted shortfall
MIN_REQUEST = {"literacy_pack": 40, "retention_kit": 25, "solar_tablet": 15}
# Share of each country's request already held in that country from earlier
# programme cycles. Stock stays in its own country: nothing is shipped across borders.
IN_COUNTRY_STOCK_SHARE = {"literacy_pack": 0.45, "retention_kit": 0.40, "solar_tablet": 0.35}

# --- Uploaded scenarios: limits that keep every solve small and fast -----------
MAX_UPLOAD_CLUSTERS = 30
MAX_UPLOAD_SKUS = 8
MAX_UPLOAD_UNITS = 1_000_000
MAX_UPLOAD_MONEY = 10**12
MAX_NAME_LENGTH = 60

# --- Nigeria state scenario (illustrative planning parameters) -----------------
NGN_GRANT_PER_FACILITY = 350_000   # buying every requested kit new costs about N1.26M per facility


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
    budget_usd: int = 18_000_000,
) -> Dict[str, Any]:
    """Build a multi-country scenario directly from the supplied Base Data CSVs.

    Each country is one cluster. Requests scale with that country's sourced
    indicators; reusable stock is held in-country ("stock_by_cluster").
    """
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
        cliff = float(row["retention_cliff"])
        demand = {
            "literacy_pack": max(
                MIN_REQUEST["literacy_pack"],
                int(round(row["oos_total"] * OOS_REACH_SHARE / LEARNERS_PER_PACK)),
            ),
            "retention_kit": max(MIN_REQUEST["retention_kit"], int(round(cliff * KITS_PER_CLIFF_POINT))),
            "solar_tablet": max(MIN_REQUEST["solar_tablet"], int(round(row["lays_deficit"] * HUBS_PER_LAYS_YEAR))),
        }
        clusters[cid] = {
            "name": f"{row['Entity']} ({cid})",
            "short_name": str(row["Entity"]),
            "priority_note": (
                f"Sourced: {row['oos_total']/1e6:.2f}M OOS | "
                f"Cliff: {cliff:.1f}pp | LAYS: {row['lays']:.2f}"
            ),
            "demand": demand,
        }

    def _sku(s_id: str, name: str, unit: str, new_cost: int, reuse_cost: int) -> Dict[str, Any]:
        by_country = {
            cid: int(round(c["demand"][s_id] * IN_COUNTRY_STOCK_SHARE[s_id])) for cid, c in clusters.items()
        }
        return {
            "name": name,
            "unit": unit,
            "new_cost": new_cost,
            "reuse_cost": reuse_cost,
            "reusable_stock": sum(by_country.values()),
            "stock_by_cluster": by_country,
            "eligible_clusters": [cid for cid, units in by_country.items() if units > 0],
        }

    return {
        "scenario_id": sc_id,
        "title": title,
        "kind": "global",
        "classification": "Sourced indicators x illustrative scales",
        "currency": "USD",
        "currency_symbol": "$",
        "budget": int(budget_usd),
        "description": (
            f"The top {len(clusters)} countries by out-of-school numbers, enrolment drop and learning shortfall "
            "in the hackathon data. Requests scale with each country's indicators; costs, scales and stock are assumptions."
        ),
        "clusters": clusters,
        "skus": {
            "literacy_pack": _sku("literacy_pack", "Foundational Literacy Cohort Pack", "pack", 4500, 1200),
            "retention_kit": _sku("retention_kit", "Secondary Bridge & STEM Kit", "kit", 12000, 3600),
            "solar_tablet": _sku("solar_tablet", "Refurbishable Offline Learning Hub", "hub", 28000, 8500),
        },
        "provenance": {
            "derivation": [
                {
                    "sku_id": "literacy_pack",
                    "basis": "Sourced indicator x illustrative scale",
                    "explanation": (
                        f"Out-of-school children x {OOS_REACH_SHARE:.1%} programme reach / "
                        f"{LEARNERS_PER_PACK} learners per pack (minimum {MIN_REQUEST['literacy_pack']})."
                    ),
                },
                {
                    "sku_id": "retention_kit",
                    "basis": "Sourced indicator x illustrative scale",
                    "explanation": (
                        f"{KITS_PER_CLIFF_POINT:g} kits per point of primary-to-secondary enrolment drop "
                        f"(minimum {MIN_REQUEST['retention_kit']})."
                    ),
                },
                {
                    "sku_id": "solar_tablet",
                    "basis": "Sourced indicator x illustrative scale",
                    "explanation": (
                        f"{HUBS_PER_LAYS_YEAR} hubs per year of learning-adjusted schooling below 12 "
                        f"(minimum {MIN_REQUEST['solar_tablet']})."
                    ),
                },
            ],
            "illustrative_inputs": [
                "Unit costs, the scales above and the budget",
                (
                    f"Reusable stock held in each country: {IN_COUNTRY_STOCK_SHARE['literacy_pack']:.0%} of its literacy-pack "
                    f"request, {IN_COUNTRY_STOCK_SHARE['retention_kit']:.0%} of its bridge-kit request and "
                    f"{IN_COUNTRY_STOCK_SHARE['solar_tablet']:.0%} of its learning-hub request"
                ),
            ],
            "limitations": [
                "Reusable stock stays in its own country; no kit is shipped across a border.",
                "National averages rank countries; they cannot identify schools or districts.",
            ],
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
    budget_ngn: Optional[int] = None,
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
    facilities = sum(max(3, int(p["_anchors"])) for p in selected)
    if budget_ngn is None:
        # A planning grant per mapped facility, so a large state is not starved
        # and a small one is not flooded by one fixed figure.
        budget_ngn = facilities * NGN_GRANT_PER_FACILITY
    tot_r = sum(c["demand"]["reading_kit"] for c in clusters.values())
    tot_s = sum(c["demand"]["science_kit"] for c in clusters.values())
    tot_d = sum(c["demand"]["device_kit"] for c in clusters.values())

    return {
        "scenario_id": f"LEAF-NG-{state_name.upper().replace(' ', '')}-01",
        "title": f"Nigeria {state_name} State — Multi-LGA Resource Allocation ({len(clusters)} LGAs)",
        "kind": "nigeria_state",
        "classification": "Sourced Geography + Parameterized Costs",
        "currency": "NGN",
        "currency_symbol": "₦",
        "budget": int(budget_ngn),
        "description": (
            f"Built from {len(clusters)} real {state_name} State LGAs and their sourced HOTOSM education facility counts. "
            "Per-facility kit multipliers, unit costs and the grant per facility are planning parameters, not official state budgets."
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


def _csv_int(row: Dict[str, str], column: str, line: int, upper: int) -> int:
    raw = row.get(column, "")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValueError(f"Row {line}: '{column}' must be a number, got '{raw}'.") from None
    if value != value or value < 0 or value > upper or not value.is_integer():
        raise ValueError(f"Row {line}: '{column}' must be a whole number between 0 and {upper:,}.")
    return int(value)


def parse_csv_scenario(
    csv_text: str,
    budget: int,
    currency_symbol: str = "₦",
    title: str = "Custom Uploaded Scenario",
) -> Dict[str, Any]:
    """Parse an N-cluster x M-SKU CSV into a LEAF scenario.

    One row per cluster-kit pair. Every problem is reported with its row
    number in plain language. The scenario id is a hash of the content, so the
    same upload always gets the same id and two visitors never share one.
    """
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        raise ValueError("CSV is empty or missing a header row.")

    required = {"cluster_id", "sku_id", "demand", "new_cost", "reuse_cost", "reusable_stock"}
    cols = {(c or "").strip().lower() for c in reader.fieldnames}
    missing = required - cols
    if missing:
        raise ValueError(f"CSV missing required columns: {sorted(missing)}")
    if not 0 <= int(budget) <= MAX_UPLOAD_MONEY:
        raise ValueError(f"Budget must be between 0 and {MAX_UPLOAD_MONEY:,}.")

    clusters: Dict[str, Any] = {}
    skus: Dict[str, Any] = {}

    for line, raw_row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v.strip() if isinstance(v, str) else "") for k, v in raw_row.items()}
        c_id = row["cluster_id"][:24]
        s_id = row["sku_id"][:24]
        if not c_id or not s_id:
            continue

        if c_id not in clusters:
            if len(clusters) >= MAX_UPLOAD_CLUSTERS:
                raise ValueError(f"Row {line}: at most {MAX_UPLOAD_CLUSTERS} clusters are supported.")
            c_name = (row.get("cluster_name") or c_id)[:MAX_NAME_LENGTH]
            clusters[c_id] = {
                "name": c_name,
                "short_name": c_name,
                "priority_note": (row.get("note") or "User-supplied cluster")[:200],
                "demand": {},
            }
        if s_id in clusters[c_id]["demand"]:
            raise ValueError(f"Row {line}: cluster '{c_id}' already has a row for kit '{s_id}'.")
        clusters[c_id]["demand"][s_id] = _csv_int(row, "demand", line, MAX_UPLOAD_UNITS)

        if s_id not in skus:
            if len(skus) >= MAX_UPLOAD_SKUS:
                raise ValueError(f"Row {line}: at most {MAX_UPLOAD_SKUS} kit types are supported.")
            skus[s_id] = {
                "name": (row.get("sku_name") or s_id)[:MAX_NAME_LENGTH],
                "unit": (row.get("unit") or "unit")[:20],
                "new_cost": _csv_int(row, "new_cost", line, MAX_UPLOAD_MONEY),
                "reuse_cost": _csv_int(row, "reuse_cost", line, MAX_UPLOAD_MONEY),
                "reusable_stock": _csv_int(row, "reusable_stock", line, MAX_UPLOAD_UNITS),
                "eligible_clusters": [],
            }
        elig_raw = row.get("eligible", "true").lower()
        if elig_raw in ("1", "true", "yes", "y", ""):
            if c_id not in skus[s_id]["eligible_clusters"]:
                skus[s_id]["eligible_clusters"].append(c_id)

    if not clusters or not skus:
        raise ValueError("CSV has a header but no usable rows.")

    # Ensure every cluster has a demand entry for every SKU
    for c_info in clusters.values():
        for s_id in skus:
            c_info["demand"].setdefault(s_id, 0)

    body = {
        "title": title[:120],
        "kind": "upload",
        "classification": "User-Supplied Scenario (not verified)",
        "currency": "NGN" if currency_symbol == "₦" else "USD",
        "currency_symbol": currency_symbol[:4],
        "budget": int(budget),
        "description": f"Custom uploaded scenario with {len(clusters)} clusters and {len(skus)} resource SKUs.",
        "clusters": clusters,
        "skus": skus,
        "provenance": {
            "illustrative_inputs": [],
            "limitations": ["All inputs were supplied by the user and have not been verified by LEAF."],
        },
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
    return {"scenario_id": f"upload-{digest[:12]}", **body}


def list_scenario_catalog(data_dir: Path) -> Dict[str, Any]:
    return {
        "presets": [
            {
                "id": "country_profile",
                "label": "Country Profile (kit mix from one country's data)",
                "mode": "country",
            },
            {
                "id": "global_highest_need",
                "label": "Global: Top 8 Highest-Need Countries (UNESCO / World Bank data)",
                "mode": "global",
            },
            {
                "id": "global_retention_cliff",
                "label": "Global: Top 8 Primary-to-Secondary Drop Countries",
                "mode": "global",
            },
            {
                "id": "nigeria_state",
                "label": "Nigeria State Multi-LGA Pack",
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
