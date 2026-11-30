# LEAF Decision Laboratory

**Learning Equity & Asset Flow (LEAF)** is a universal education resource allocation decision-support platform for **Track 3 (Education & SDG 12: Responsible Consumption & Production)** at the DSN Bootcamp Global Hackathon.

LEAF takes real UNESCO/World Bank education datasets, identifies where out-of-school children, retention cliffs, and learning gaps are most severe, and solves four competing MILP allocation policies to show *how different priorities lead to different outcomes* under the same budget constraint.

---

## What LEAF Does

**Input:** Real country-level education data (OOS children, enrolment rates, learning-adjusted years) + a budget constraint + reusable stock inventory.

**Output:** Four optimised allocation plans compared side-by-side, stress-tested against 30+ random shocks, with auditable Decision Receipts.

### The 4 Competing Policies

| Policy | Primary Objective | Secondary Objective | Key Insight |
|---|---|---|---|
| **Buy New Only** | Max avg fulfilment (no reuse) | Min spend | Baseline cost of ignoring circular economy |
| **Coverage First** | Max avg fulfilment (with reuse) | Min spend | Most total units delivered |
| **Equity First** | Max *lowest* cluster fulfilment | Max avg fulfilment | Raises the floor for most underserved |
| **Circularity First** | Max reuse stock deployed | Min spend | Lowest total cost; preserves budget for future cycles |

### Default Scenario Results (Global Crisis, $30M Budget, 8 Countries)

| Policy | Units | Avg % | Min Cluster | Reused | Spend |
|---|---|---|---|---|---|
| Buy New Only | 2,504 | 69.6% | 33.3% | 0 | $30.0M |
| Coverage First | 4,364 | 96.3% | 77.6% | 2,554 | $30.0M |
| **Equity First** | **4,440** | 95.5% | **95.5%** | 2,554 | $30.0M |
| Circularity First | 2,554 | 52.0% | 19.3% | **2,554** | **$8.8M** |

> Coverage delivers +74% more units than Buy-New by deploying reusable stock. Equity raises the worst-served country from 33% to 95%. Circularity saves 71% of budget for future cycles.

---

## Evidence from the Data

LEAF ties each resource SKU to a specific gap identified in the hackathon datasets:

- **Foundational Literacy Packs** → sized to out-of-school children counts per country (OOS)
- **Secondary Bridge & STEM Kits** → sized to the primary→secondary retention cliff (enrolment drop in pp)
- **Refurbishable Offline Learning Hubs** → sized to LAYS deficit (12 − actual learning-adjusted years)

Key findings surfaced from the base data:
- **Sub-Saharan Africa: 102.4M out-of-school children** (39.8% of global 257M, 53.1% female)
- **Mozambique retention cliff: 93.9% → 19.3%** (74.6pp drop from primary to secondary)
- **LAYS decoupling:** R² = 0.818; countries at similar enrolment differ by ±2.4 learning-adjusted years

---

## Core Architecture

```text
leaf-decision-lab/
├── leaf/                               # MILP Engine
│   ├── optimizer.py                    # 2-stage lexicographic MILP (HiGHS primary + PuLP fallback)
│   ├── objectives.py                   # 4 policy plan specifications
│   ├── scenarios.py                    # 3 scenario modes (Global Crisis, Nigeria LGA, Custom CSV)
│   ├── stress_test.py                  # 4-shock stress + custom contingency + Monte Carlo
│   ├── metrics.py                      # Per-(cluster, SKU) derived metrics
│   ├── validation.py                   # Input & post-solve constraint checks (6 checks)
│   └── receipt.py                      # JSON/CSV/HTML Decision Receipt builder
├── leaf_platform/                      # FastAPI Platform
│   ├── main.py                         # ASGI entrypoint
│   ├── api.py                          # REST + WebSocket endpoints + /health + keep-alive
│   ├── config.py                       # Pydantic settings (.env)
│   ├── static/index.html               # Single-page Decision Lab UI
│   └── services/
│       ├── command_service.py          # Scenario management, caching, geospatial context
│       ├── runtime_store.py            # SQLite Decision Case & audit ledger
│       ├── ai_service.py              # Groq LLM (optional) + deterministic receipt-grounded Q&A
│       ├── event_hub.py                # WebSocket broadcaster
│       ├── whatsapp_service.py         # Preview-only coordinator brief
│       └── field_node_service.py       # SHA-256 hashed scan events
├── data/
│   ├── base/                           # 4 UNESCO/World Bank CSVs (hackathon datasets)
│   ├── demo_scenario.json              # Illustrative ₦30M benchmark scenario
│   ├── evidence_sources.json           # Sourced macro indicators + limitations
│   └── geospatial/                     # Nigeria 774 LGA boundaries + 6,329 OSM anchors
├── tests/                              # 17+ passing tests
│   ├── test_constraints.py             # MILP constraint & edge-case tests
│   ├── test_objectives.py              # Policy differentiation tests
│   ├── test_scalable_modes.py          # HiGHS/PuLP parity, global+Nigeria+CSV modes, Monte Carlo
│   ├── test_platform.py                # FastAPI Decision Case lifecycle
│   ├── test_receipt.py                 # Receipt generation & exports
│   └── test_stress_test.py            # 4-shock delta validation
├── app.py                              # Streamlit Decision Room (alternative UI)
├── requirements.txt                    # Pinned dependencies (pulp==2.9.0, scipy>=1.11.0)
└── render.yaml                         # Render deployment config
```

---

## Scenario Modes

| Mode | Data Source | What it shows |
|---|---|---|
| **Global Crisis** (default) | 4 UNESCO/World Bank CSVs | Top 8 highest-need countries by composite OOS + retention cliff + LAYS deficit |
| **Global Retention Cliff** | Same CSVs | Top 8 countries by primary→secondary enrolment cliff |
| **Nigeria State** | 774 real LGA boundaries + 6,329 OSM anchors | Multi-LGA allocation for any Nigerian state |
| **Custom CSV Upload** | User-supplied | Arbitrary N clusters × M SKUs — proves scalability |

---

## Setup & Run Locally

```bash
cd leaf-decision-lab
pip install -r requirements.txt

# Run tests
pytest tests -v -k "not test_app"

# Launch the platform
uvicorn leaf_platform.main:app --reload --port 8011
# Open http://127.0.0.1:8011
```

**Optional:** Add `GROQ_API_KEY=...` to `.env` for the AI Copilot (without it, LEAF uses a deterministic receipt-based explainer).

---

## Deployment (Render)

The app is configured for Render free tier with automatic keep-alive:

- **Build:** `pip install -r requirements.txt`
- **Start:** `uvicorn leaf_platform.main:app --host 0.0.0.0 --port $PORT`
- **Keep-alive:** Built-in self-ping every 10 minutes (uses `RENDER_EXTERNAL_URL`)
- **Python:** Set `PYTHON_VERSION=3.11.9` environment variable

---

## Data Provenance & Guardrails

- **Sourced:** Country-level OOS, enrolment, and LAYS data from UNESCO UIS / World Bank via hackathon datasets
- **Parameterized:** Unit costs, reusable stock fractions, and budget are transparent planning parameters
- **Derived:** Allocations, fulfilment %, savings, and stress-test deltas are computed deterministically by the MILP solver
- **Guardrails:**
  - Units supplied ≠ unique learners covered
  - LEAF does not predict learning outcomes or prescribe real allocations
  - Decision Receipts require human sign-off before any action
  - The Evidence Copilot is read-only and cannot alter allocations
