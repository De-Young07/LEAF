# LEAF Decision Laboratory

**Learning Equity & Asset Flow (LEAF)** is a decision-support tool for education planners, built for the
**Education track (SDG 12: Responsible Consumption and Production)** of the **10Alytics Global Data Hackathon 2026**.

It answers two questions with the hackathon datasets:

1. **Where are school resources being lost?** Children who enrol and then leave before secondary school, or who sit in class without learning.
2. **How should a fixed budget be spent there?** Four competing plans, solved exactly, compared side by side, stress-tested, and recorded on an auditable receipt.

---

## What the data shows

Everything on the Evidence screen is computed from the four hackathon CSVs by `scripts/build_country_profiles.py`.

- Out-of-school children worldwide fell from **375M (2000) to 257M (2019)**, but Sub-Saharan Africa rose from **96M to 102M** (39.8% of the world total, 53.1% girls).
- **Mozambique: 93.9% of children in primary school, 19.3% in secondary.** 17 of 87 countries with data lose 40 points or more.
- **2030 outlook:** if the trend continues, Sub-Saharan Africa reaches about **116M** (80% range 114–120M). This is a trend scenario, not a prediction: in a 2010–2019 backtest it was no more accurate for this region than assuming no change, and the page says so.

## The four plans

Each plan optimises an ordered list of goals. Later goals only break ties left by earlier ones, so the headline numbers do not depend on the solver.

| Plan | 1st goal | 2nd goal | 3rd goal |
|---|---|---|---|
| **Buy New Only** | Most needs met (no reuse) | Lowest spend | Highest floor |
| **Most Requests** | Most needs met | Lowest spend | Highest floor |
| **Protect Lowest** | Highest floor (least-served cluster) | Most needs met | Lowest spend |
| **Reuse First** | Most stored kits reused | Most needs met with the remaining budget | Highest floor |

"Needs met" is kits delivered ÷ kits requested (a kit shared by a class counts for the learners it serves).
"Floor" is the least-served cluster's share of its own request.

### Default scenario: top 8 highest-need countries, US$18M

| Plan | Kits | Needs met | Lowest country | Reused |
|---|---|---|---|---|
| Buy New Only | 2,735 | 57.5% | 53.0% | 0 |
| Most Requests | 3,623 | 76.1% | 74.1% | 1,963 |
| Protect Lowest | 3,584 | 75.3% | 75.2% | 1,931 |
| Reuse First | 3,623 | 76.1% | 74.1% | 1,963 |

Reuse lifts delivery by 32% on the same budget. Protecting the least-served country costs 39 kits.
"Reuse First" and "Most Requests" coincide here, and the app says so: reusing everything is also how you meet the most needs.

### Benchmark scenario: 3 clusters, ₦30M, 560 kits in storage

| Plan | Kits | Needs met | Lowest cluster | Reused |
|---|---|---|---|---|
| Buy New Only | 857 | 61.2% | 58.8% | 0 |
| Most Requests | 1,137 | 81.2% | 79.6% | 537 |
| Protect Lowest | 1,129 | 80.6% | 80.6% | 545 |
| Reuse First | 1,114 | 79.6% | 79.5% | 560 |

---

## Scenarios

Every request names the scenario it is about, so visitors never affect each other.

| Scenario | Id | Built from | Assumptions |
|---|---|---|---|
| **Global: highest need** (default) | `global_highest_need` | Top 8 countries by out-of-school numbers, enrolment drop and learning shortfall | Scales, costs, budget; stock held in-country |
| **Global: enrolment drop** | `global_retention_cliff` | Top 8 countries by primary-to-secondary drop | Same |
| **Country profile** | `country-<ISO3>` | One country's learning-adjusted years and enrolment drop (87 countries) | Pilot size, cluster split, costs, stock, budget |
| **Nigeria state** (optional) | `nigeria-<State>` | LGA boundaries and mapped facility counts in `data/geospatial/` | Kits per facility, costs, grant per facility |
| **Benchmark** | `demo` | Illustrative 3-cluster example | Everything |
| **Your own data** | `upload-<hash>` | CSV you upload | Not verified |

Each scenario carries a `provenance` block that separates what comes from the data from what is assumed. The page (kit cards, “What is real, what is assumed”) and the receipt read it.

Nigeria cannot be chosen as a country profile: the hackathon files have no secondary enrolment rows for it. The app says so and points to the CSV upload.

---

## Architecture

```text
leaf-decision-lab/
├── leaf/                               # Domain: no web code
│   ├── optimizer.py                    # Lexicographic MILP (HiGHS primary, PuLP/CBC fallback)
│   ├── objectives.py                   # The four plans
│   ├── scenarios.py                    # Global, Nigeria and CSV scenario builders
│   ├── scenario_builder.py             # Country profile -> scenario (documented demand rules)
│   ├── stress_test.py                  # 4 shocks, mid-cycle recovery, time-bounded Monte Carlo
│   ├── metrics.py                      # Needs met, floor, reuse, spend
│   ├── validation.py                   # Input checks and post-solve verification
│   └── receipt.py                      # JSON / CSV / HTML Decision Receipt
├── leaf_platform/                      # FastAPI platform
│   ├── api.py                          # REST + WebSocket; solves run in worker threads
│   ├── config.py                       # Settings (.env)
│   ├── static/index.html               # Single-page UI
│   └── services/
│       ├── scenario_registry.py        # The only source of scenarios; resolves ids, keeps uploads
│       ├── command_service.py          # Solves and caches per scenario id; holds no shared state
│       ├── runtime_store.py            # SQLite Decision Case and audit ledger
│       └── ai_service.py               # Optional Groq explainer, read-only, receipt-grounded
├── scripts/build_country_profiles.py   # Hackathon CSVs -> data/country_profiles.json (evidence + outlook)
├── data/
│   ├── base/                           # The four hackathon CSVs
│   ├── country_profiles.json           # Generated evidence (174 countries, 2030 outlook, backtest)
│   ├── country_scenario_template.json  # Illustrative inputs for country profiles
│   ├── demo_scenario.json              # Benchmark scenario
│   └── geospatial/                     # Optional: Nigeria LGA boundaries and facility points (see below)
└── tests/                              # 47 tests
```

Design notes are in `../docs/designs/scenario-layer.md`.

---

## Run locally

```bash
cd leaf-decision-lab
pip install -r requirements.txt

pytest tests -q                                   # 47 tests
python scripts/build_country_profiles.py          # regenerate the evidence file (optional)

uvicorn leaf_platform.main:app --reload --port 8011
# open http://127.0.0.1:8011
```

Optional settings (`.env`): `GROQ_API_KEY` for the AI explainer, `DEFAULT_SCENARIO_ID` to change the first scenario shown.

## Deploy (Render)

- **Build:** `pip install -r requirements.txt`
- **Start:** `uvicorn leaf_platform.main:app --host 0.0.0.0 --port $PORT`
- **Python:** `PYTHON_VERSION=3.11.9`
- A self-ping every 10 minutes keeps the free tier awake (`RENDER_EXTERNAL_URL`).

---

## Data provenance and guardrails

- **Sourced:** out-of-school numbers, net enrolment and learning-adjusted years from UNESCO UIS and the World Bank via Our World in Data (the hackathon datasets).
- **Optional open map data:** Nigeria LGA boundaries from geoBoundaries and facility points from the Humanitarian OpenStreetMap Team. The copies in `data/geospatial/` were prepared for an earlier project and are reused here as map context and facility counts only. The Nigeria state mode and the map panel appear only when that folder is present; without it they switch themselves off and everything else works.
- **Assumed:** unit costs, scales, reusable stock, pilot sizes and budgets. Each scenario lists its own.
- **Derived:** allocations, needs met, savings and stress-test results, computed by the solver and verified after every solve.
- **Guardrails:** kits supplied are not unique learners; LEAF does not predict learning outcomes; a person approves every plan; the AI explainer can describe a plan but cannot change it.
