# LEAF: Learning Equity & Asset Flow

LEAF is a decision-support tool for education planners, built for the **Education track (SDG 12: Responsible
Consumption and Production)** of the **10Alytics Global Data Hackathon 2026**.

It uses the hackathon datasets to show **where school resources are being lost** (children who leave before
secondary school, or who attend without learning), then lets a planner test **how a fixed budget should be
spent there**: four competing plans, solved exactly, compared side by side, stress-tested, and recorded on an
auditable receipt.

- **Live demo:** https://leaf-5dvb.onrender.com/
- **App, setup and architecture:** [`leaf-decision-lab/README.md`](leaf-decision-lab/README.md)
- **Analysis notebook:** [`education_eda_forecast_opt.ipynb`](education_eda_forecast_opt.ipynb)
- **Design notes:** [`docs/designs/scenario-layer.md`](docs/designs/scenario-layer.md)

## Who it is for

A planner at a state education board, or an NGO programme manager, who decides where learning kits go and has to
justify that decision to someone else.

## What is different

Dashboards show the problem and optimisers hide the trade-off. LEAF puts the evidence, four competing plans, a
stress test and an auditable receipt on one page, and a person approves every plan.

## Headline findings

- Out-of-school children worldwide fell from 375M (2000) to 257M (2019), but Sub-Saharan Africa rose from 96M to 102M.
- In Mozambique, 93.9% of children are in primary school and 19.3% in secondary.
- 17 of the 87 countries with data lose 40 points or more between primary and secondary school.
- On the same budget, reusing stored kits lifts delivery from 2,735 to 3,623 kits (+32%) across the eight highest-need countries.

## Pilot plan

- **Where:** one state education board (or one NGO programme) for one school term.
- **What the board supplies:** requests by school cluster, reusable stock in storage, and unit costs. These go in
  as a CSV through "Load my own data"; nothing else needs to change.
- **What is tracked:** kits delivered per unit of budget, the share of needs met in the least-served cluster, and
  the share of stored stock that is reused.
- **What is not claimed:** learning gains. LEAF plans the delivery of resources; it does not measure outcomes.

## Quick start

```bash
cd leaf-decision-lab
pip install -r requirements.txt
pytest tests -q
uvicorn leaf_platform.main:app --reload --port 8011
```

Open http://127.0.0.1:8011.

## Repository layout

| Path | What it is |
|---|---|
| `Base Data/` | The four hackathon CSVs |
| `education_eda_forecast_opt.ipynb` | Exploratory analysis, forecasting and optimisation notebook |
| `leaf-decision-lab/` | The application (optimiser, API, UI, tests) |
| `docs/` | Design and research notes |

## What is real and what is assumed

Enrolment, learning and out-of-school figures come from UNESCO UIS and the World Bank via Our World in Data.
Unit costs, reusable stock, pilot sizes and budgets are planning assumptions, and every scenario lists its own.
LEAF does not predict learning outcomes, and a person approves every plan.
