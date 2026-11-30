"""Build data/country_profiles.json from the four hackathon datasets.

Reproduces the country-level master table from education_eda_forecast_opt.ipynb
(section 3) so the app can show WHERE resource waste is concentrated:

  - retention cliff   = primary net enrolment - secondary net enrolment (pp)
  - learning gap      = LAYS minus the LAYS expected at that secondary enrolment
  - out-of-school     = latest 2015-2019 count, with female share
  - gender gap        = secondary net enrolment, female - male (pp)

Usage (from leaf-decision-lab/):
    python scripts/build_country_profiles.py
    python scripts/build_country_profiles.py --data-dir data/base --out data/country_profiles.json
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import optimize

ROOT = Path(__file__).resolve().parents[1]

REGIONS = {
    "World": "World",
    "Sub-Saharan Africa (WB)": "Sub-Saharan Africa",
    "South Asia (WB)": "South Asia",
    "East Asia and the Pacific (WB)": "East Asia & Pacific",
    "Middle East and North Africa (WB)": "Middle East & North Africa",
    "Latin America and Caribbean (WB)": "Latin America & Caribbean",
}

# Thresholds for the plain-language "main pressure" tag. Rule-based, not a model.
CLIFF_PP = 40.0          # primary-to-secondary drop of 40+ points
LEARNING_GAP_YEARS = -1.0  # a year or more below the LAYS expected at that enrolment
OOS_VOLUME = 1_000_000   # a million or more children out of school


def countries_only(df: pd.DataFrame) -> pd.DataFrame:
    """Drop regional / income aggregates (no ISO code) and the World row."""
    return df[df["Code"].notna() & (df["Code"] != "OWID_WRL")].copy()


def num(value, digits: int = 2):
    """JSON-safe number: None for missing values."""
    if value is None or (isinstance(value, float) and np.isnan(value)) or pd.isna(value):
        return None
    return round(float(value), digits)


# --- 2030 outlook: the notebook's damped-trend method, reproduced exactly ------

OUTLOOK_REGIONS = ["World", "Sub-Saharan Africa (WB)", "South Asia (WB)", "East Asia and the Pacific (WB)"]


def _holt_damped(y, h, alpha, beta, phi):
    """Damped Holt linear trend: fitted values and an h-step forecast."""
    y = np.asarray(y, dtype=float)
    n = len(y)
    level, trend, fitted = np.zeros(n), np.zeros(n), np.zeros(n)
    level[0] = y[0]
    trend[0] = y[1] - y[0] if n > 1 else 0.0
    fitted[0] = y[0]
    for t in range(1, n):
        fitted[t] = level[t - 1] + phi * trend[t - 1]
        level[t] = alpha * y[t] + (1 - alpha) * (level[t - 1] + phi * trend[t - 1])
        trend[t] = beta * (level[t] - level[t - 1]) + (1 - beta) * phi * trend[t - 1]
    forecast = np.array([level[-1] + sum(phi**i for i in range(1, m + 1)) * trend[-1] for m in range(1, h + 1)])
    return fitted, forecast


def _fit_holt(y):
    y = np.asarray(y, dtype=float)

    def loss(params):
        fitted, _ = _holt_damped(y, 1, *params)
        return np.mean((y[2:] - fitted[2:]) ** 2)

    return optimize.minimize(
        loss, x0=[0.6, 0.2, 0.9], bounds=[(0.05, 0.99), (0.01, 0.99), (0.5, 0.99)], method="L-BFGS-B"
    ).x


def build_outlook(oos: pd.DataFrame) -> dict:
    """Out-of-school outlook to 2030 with an honest backtest.

    Same method, seed and region order as section 4 of the notebook, so the
    figures match its table.
    """
    o = oos.copy()
    o["total_m"] = (o.iloc[:, 3] + o.iloc[:, 4]) / 1e6
    rng_state = np.random.RandomState(42)
    horizon = 11  # 2020..2030
    regions, backtest = {}, {}
    for entity in OUTLOOK_REGIONS:
        sub = o[o["Entity"] == entity].sort_values("Year")
        y, years = sub["total_m"].values, sub["Year"].values
        label = REGIONS.get(entity, entity.replace(" (WB)", ""))

        # Backtest: train to 2009, test 2010-2019
        y_train, y_test = y[years <= 2009], y[years > 2009]
        rmse = lambda fc: float(np.sqrt(np.mean((y_test - fc) ** 2)))
        slope, intercept = np.polyfit(np.arange(len(y_train))[-15:], y_train[-15:], 1)
        _, holt_bt = _holt_damped(y_train, len(y_test), *_fit_holt(y_train))
        backtest[label] = {
            "no_change": num(rmse(np.repeat(y_train[-1], len(y_test)))),
            "linear_trend": num(rmse(intercept + slope * np.arange(len(y_train), len(y_train) + len(y_test)))),
            "damped_trend": num(rmse(holt_bt)),
        }

        # Forecast 2020-2030 with bootstrap intervals
        fitted, fc = _holt_damped(y, horizon, *_fit_holt(y))
        resid = y[2:] - fitted[2:]
        paths = np.array([
            np.maximum(0, fc + np.cumsum(rng_state.choice(resid, size=horizon, replace=True)) * 0.65)
            for _ in range(1000)
        ])
        lo80, hi80 = np.percentile(paths, [10, 90], axis=0)
        fc = np.maximum(0, fc)
        regions[label] = {
            "actual_2019_millions": num(y[-1]),
            "forecast_2025_millions": num(fc[5]),
            "forecast_2030_millions": num(fc[-1]),
            "interval80_2030_millions": [num(lo80[-1], 1), num(hi80[-1], 1)],
        }

    ssa, world = regions["Sub-Saharan Africa"], regions["World"]
    bt = backtest["Sub-Saharan Africa"]
    return {
        "method": "Damped trend (Holt) fitted on 1970-2019, with bootstrap 80% intervals.",
        "regions": regions,
        "ssa_share_of_world_2030_pct": num(ssa["forecast_2030_millions"] / world["forecast_2030_millions"] * 100.0, 1),
        "backtest": {
            "design": "Trained on data to 2009, tested on 2010-2019. Error (RMSE) in millions of children.",
            "rmse_millions": backtest,
        },
        "caveat": (
            "This is a what-if-the-trend-continues outlook, not a prediction. In the backtest for "
            f"Sub-Saharan Africa the damped trend had a typical error (RMSE) of {bt['damped_trend']}M, no better than "
            f"assuming no change ({bt['no_change']}M). The data ends in 2019, before COVID-19 school closures."
        ),
    }


def build(data_dir: Path) -> dict:
    basic = pd.read_csv(data_dir / "basic_edu_share.csv")
    gender = pd.read_csv(data_dir / "gender_edu_gap.csv")
    lays = pd.read_csv(data_dir / "learning_adjusted_years.csv")
    oos = pd.read_csv(data_dir / "out_of_school_children.csv")

    # --- Learning-adjusted years: latest value per country
    lc = countries_only(lays).sort_values("Year").groupby("Code").last().reset_index()
    lc = lc.rename(columns={"Learning-Adjusted Years of School": "lays", "Year": "lays_year"})

    # --- Enrolment by sex: last valid 2015-2020 observation per column
    g_cols = list(gender.columns[3:9])
    gc = countries_only(gender)
    gc = gc[gc["Year"].between(2015, 2020)].sort_values("Year")
    g = gc.groupby("Code")[g_cols].last().reset_index()
    g.columns = ["Code", "ter_f", "ter_m", "sec_m", "sec_f", "pri_f", "pri_m"]

    # --- Out-of-school: latest 2015-2019 count
    oc = countries_only(oos)
    oc = oc[oc["Year"].between(2015, 2019)].sort_values("Year").groupby("Code").last().reset_index()
    oc["oos_m"] = oc.iloc[:, 3]
    oc["oos_f"] = oc.iloc[:, 4]
    oc["oos_total"] = oc["oos_m"] + oc["oos_f"]
    oc["oos_fem_share"] = oc["oos_f"] / oc["oos_total"].replace(0, np.nan) * 100.0
    oc = oc.rename(columns={"Year": "oos_year"})

    # --- Share with some formal education: latest value
    bc = countries_only(basic).sort_values("Year").groupby("Code").last().reset_index()
    bc["some_formal_edu"] = bc.iloc[:, 4]

    m = (
        lc[["Code", "Entity", "lays", "lays_year"]]
        .merge(g, on="Code", how="left")
        .merge(oc[["Code", "oos_year", "oos_total", "oos_fem_share"]], on="Code", how="left")
        .merge(bc[["Code", "some_formal_edu"]], on="Code", how="left")
    )
    m["pri_avg"] = m[["pri_f", "pri_m"]].mean(axis=1)
    m["sec_avg"] = m[["sec_f", "sec_m"]].mean(axis=1)
    m["retention_cliff"] = m["pri_avg"] - m["sec_avg"]
    m["sec_gender_gap"] = m["sec_f"] - m["sec_m"]

    # --- Learning gap: residual of LAYS on secondary net enrolment
    reg = m.dropna(subset=["sec_avg", "lays"])
    slope, intercept = np.polyfit(reg["sec_avg"], reg["lays"], 1)
    r2 = float(np.corrcoef(reg["sec_avg"], reg["lays"])[0, 1] ** 2)
    m["learning_gap"] = m["lays"] - (intercept + slope * m["sec_avg"])

    # --- Composite need score (same weights as the notebook, section 5)
    full = m.dropna(subset=["oos_total", "retention_cliff", "lays"]).copy()
    lays_deficit = np.maximum(0, 12.0 - full["lays"])
    full["need_score"] = (
        0.45 * (full["oos_total"] / full["oos_total"].max())
        + 0.35 * (full["retention_cliff"].clip(lower=0) / full["retention_cliff"].max())
        + 0.20 * (lays_deficit / lays_deficit.max())
    )
    m = m.merge(full[["Code", "need_score"]], on="Code", how="left")

    def pressures(row) -> list[str]:
        tags = []
        if pd.notna(row["retention_cliff"]) and row["retention_cliff"] >= CLIFF_PP:
            tags.append("retention_cliff")
        if pd.notna(row["learning_gap"]) and row["learning_gap"] <= LEARNING_GAP_YEARS:
            tags.append("schooling_without_learning")
        if pd.notna(row["oos_total"]) and row["oos_total"] >= OOS_VOLUME:
            tags.append("out_of_school_volume")
        return tags

    countries = []
    for _, r in m.sort_values("Entity").iterrows():
        countries.append(
            {
                "code": r["Code"],
                "name": r["Entity"],
                "lays": num(r["lays"]),
                "lays_year": int(r["lays_year"]),
                "primary_net_pct": num(r["pri_avg"], 1),
                "secondary_net_pct": num(r["sec_avg"], 1),
                "retention_cliff_pp": num(r["retention_cliff"], 1),
                "secondary_gender_gap_pp": num(r["sec_gender_gap"], 1),
                "learning_gap_years": num(r["learning_gap"]),
                "out_of_school": None if pd.isna(r["oos_total"]) else int(r["oos_total"]),
                "out_of_school_year": None if pd.isna(r["oos_year"]) else int(r["oos_year"]),
                "out_of_school_female_pct": num(r["oos_fem_share"], 1),
                "some_formal_education_pct": num(r["some_formal_edu"], 1),
                "need_score": num(r["need_score"], 3),
                "pressures": pressures(r),
            }
        )

    # --- Regional out-of-school series (millions), 2000-2019
    o = oos.copy()
    o["total_m"] = (o.iloc[:, 3] + o.iloc[:, 4]) / 1e6
    o["female_pct"] = o.iloc[:, 4] / (o.iloc[:, 3] + o.iloc[:, 4]) * 100.0
    regional = {}
    for entity, label in REGIONS.items():
        sub = o[(o["Entity"] == entity) & (o["Year"] >= 2000)].sort_values("Year")
        regional[label] = [
            {"year": int(y), "millions": num(v), "female_pct": num(f, 1)}
            for y, v, f in zip(sub["Year"], sub["total_m"], sub["female_pct"])
        ]

    def at(label: str, year: int) -> dict:
        return next(p for p in regional[label] if p["year"] == year)

    world_2000, world_2019 = at("World", 2000), at("World", 2019)
    ssa_2000, ssa_2019 = at("Sub-Saharan Africa", 2000), at("Sub-Saharan Africa", 2019)
    worst_cliff = m.dropna(subset=["retention_cliff"]).sort_values("retention_cliff", ascending=False).iloc[0]

    return {
        "classification": "Sourced / Derived",
        "sources": {
            "out_of_school_children.csv": "UNESCO UIS via Our World in Data",
            "gender_edu_gap.csv": "UNESCO UIS via Our World in Data (net enrolment by sex)",
            "learning_adjusted_years.csv": "World Bank Human Capital Project via Our World in Data",
            "basic_edu_share.csv": "Our World in Data (share with some formal education)",
        },
        "method": {
            "country_filter": "Rows with an ISO code, excluding the World aggregate.",
            "enrolment_window": "Last valid 2015-2020 observation per indicator.",
            "out_of_school_window": "Latest 2015-2019 observation.",
            "retention_cliff_pp": "Primary net enrolment minus secondary net enrolment (average of female and male).",
            "learning_gap_years": (
                f"LAYS minus the value expected from secondary net enrolment "
                f"(LAYS = {intercept:.3f} + {slope:.4f} x secondary %, R2 = {r2:.3f}, n = {len(reg)}). "
                "Negative = fewer learning-adjusted years than peers at the same enrolment."
            ),
            "need_score": "0.45 x out-of-school (scaled) + 0.35 x retention cliff (scaled) + 0.20 x LAYS deficit vs 12 years (scaled). Only for countries with all three.",
            "pressure_thresholds": {
                "retention_cliff": f">= {CLIFF_PP:.0f} pp",
                "schooling_without_learning": f"learning gap <= {LEARNING_GAP_YEARS:.0f} year",
                "out_of_school_volume": f">= {OOS_VOLUME:,} children",
            },
        },
        "limitations": [
            "National averages only; they cannot identify schools, districts or individual learners.",
            "Indicators come from different years per country; out-of-school data stops at 2019.",
            "Many countries lack one or more indicators (for example, Nigeria has no out-of-school or secondary net enrolment rows in these files).",
            "The learning gap and need score are descriptive rankings, not causal estimates.",
        ],
        "headlines": {
            "world_out_of_school_millions": {"2000": world_2000["millions"], "2019": world_2019["millions"]},
            "ssa_out_of_school_millions": {"2000": ssa_2000["millions"], "2019": ssa_2019["millions"]},
            "ssa_share_of_world_2019_pct": num(ssa_2019["millions"] / world_2019["millions"] * 100.0, 1),
            "ssa_female_share_2019_pct": ssa_2019["female_pct"],
            "largest_retention_cliff": {
                "name": worst_cliff["Entity"],
                "primary_net_pct": num(worst_cliff["pri_avg"], 1),
                "secondary_net_pct": num(worst_cliff["sec_avg"], 1),
            },
            "countries_with_retention_cliff_40pp_plus": int((m["retention_cliff"] >= CLIFF_PP).sum()),
        },
        "coverage": {
            "countries": len(m),
            "with_retention_cliff": int(m["retention_cliff"].notna().sum()),
            "with_out_of_school": int(m["oos_total"].notna().sum()),
            "with_need_score": int(m["need_score"].notna().sum()),
        },
        "outlook_2030": build_outlook(oos),
        "regional_out_of_school": regional,
        "countries": countries,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    default_data = ROOT / "data" / "base"
    parser.add_argument(
        "--data-dir", type=Path, default=default_data if default_data.exists() else ROOT.parent / "Base Data"
    )
    parser.add_argument("--out", type=Path, default=ROOT / "data" / "country_profiles.json")
    args = parser.parse_args()

    profiles = build(args.data_dir)
    args.out.write_text(json.dumps(profiles, indent=1, ensure_ascii=False), encoding="utf-8")
    c = profiles["coverage"]
    print(f"Wrote {args.out} - {c['countries']} countries, {c['with_need_score']} with a need score.")


if __name__ == "__main__":
    main()
