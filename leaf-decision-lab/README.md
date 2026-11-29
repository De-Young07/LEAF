# LEAF Decision Laboratory

**Learning Equity & Asset Flow (LEAF)** is an operations-research decision-support platform for **Track 3 (Education & SDG 12: Responsible Consumption and Production)**.

Given a constrained **₦30,000,000** illustrative planning budget, three school clusters requesting **1,400** learning kits, and **560** refurbishable kits in storage, LEAF solves four competing integer-programming plans, stress-tests them against real-world shocks, and attaches every run, approval, and delivery check-in to an auditable **Decision Case (`LEAF-DEC-0001`)**.

---

## Core Capabilities

1. **4-Policy Lexicographic MILP Optimiser (`leaf/`)**
   - **Buy Everything New (`procurement_baseline`):** Conventional procurement-only benchmark (0 reused units).
   - **Fill the Most Requests (`coverage_first`):** Maximises average request fulfilment across all 9 cluster-SKU pairs, then minimises spend.
   - **Protect Underserved First (`equity_first`):** Maximin fairness—maximises the lowest cluster-level fulfilment score before optimising overall fulfilment.
   - **Reuse Before Buying New (`circularity_first`):** Maximises deployment of eligible reusable stock before new procurement.
   - Enforces hard budget, demand, stock, destination-eligibility, and integer constraints, with post-solve verification in `leaf/validation.py`.

2. **Decision Stress Testing (`leaf/stress_test.py`)**
   - Re-solves the MILP under four deterministic shocks:
     - **Budget -20%** (`₦24M`)
     - **Reusable Stock -50%**
     - **Reuse / Transport Cost +40%**
     - **Cluster Demand +25%**
   - Reports exact unit, fulfilment, and spend deltas against the baseline run.

3. **Unified Decision Case & Audit Receipt (`leaf/receipt.py`, `leaf_platform/services/runtime_store.py`)**
   - SQLite-backed `decision_cases` and `ledger_events` tables (`runtime/leaf_command.db`) linking allocation runs, stress tests, human approvals, and Field Node scans to `LEAF-DEC-0001`.
   - Exportable **Decision Receipts** (JSON, CSV, printable HTML) with provenance labels (`Illustrative`, `Sourced`, `Derived`), constraint checks, and explicit limitations.

4. **Plain-English Command Workspace (`leaf_platform/`)**
   - FastAPI modular monolith (`leaf_platform/api.py`) serving a single-screen non-technical UI (`leaf_platform/static/index.html`) with:
     - **Who Gets What** cluster progress bars and SKU breakdown
     - **Compare All 4 Options** side-by-side table
     - **What-If Stress Tests** shock table
     - **Audit Receipt** human-readable checklist
     - **Nigeria Context Map** rendering local LGA boundaries (`data/geospatial/nigeria_lga_boundaries.geojson`) and education facility anchors (`data/geospatial/nigeria_education_anchors.json`) on LGA click
     - **Evidence Copilot (`leaf_platform/services/ai_service.py`):** Optional Groq LLM (`llama-3.3-70b-versatile`) strictly grounded on the Decision Receipt JSON with deterministic fallback—read-only, cannot alter allocations
     - **WhatsApp Field Brief Preview & Field Node QR/NFC Twin:** Preview-only coordinator brief (`leaf_platform/services/whatsapp_service.py`) and SHA-256 hashed scan events (`leaf_platform/services/field_node_service.py`)

5. **Streamlit Decision Room (`app.py`)**
   - Standalone Streamlit interface for interactive 4-plan comparison, Plotly charts, and downloadable JSON/CSV/HTML Decision Receipts.

---

## Project Structure

```text
leaf-decision-lab/
├── app.py                              # Streamlit Decision Room
├── requirements.txt
├── .env.example                        # Optional GROQ_API_KEY & WhatsApp config
├── data/
│   ├── demo_scenario.json              # Illustrative ₦30M scenario (3 clusters × 3 SKUs)
│   ├── evidence_sources.json           # Sourced macro indicators & limitations
│   └── geospatial/                     # Nigeria LGA boundaries & sourced facility anchors
├── leaf/
│   ├── optimizer.py                    # 2-stage lexicographic PuLP (CBC) MILP solver
│   ├── objectives.py                   # Four policy plan definitions
│   ├── stress_test.py                  # 4-shock MILP resilience engine
│   ├── metrics.py                      # Derived unit, fulfilment, and spend metrics
│   ├── validation.py                   # Input & post-solve constraint checks
│   └── receipt.py                      # JSON, CSV, and printable HTML receipt builder
├── leaf_platform/
│   ├── main.py                         # FastAPI ASGI entrypoint
│   ├── api.py                          # REST & WebSocket endpoints
│   ├── config.py                       # Pydantic settings (.env)
│   ├── static/index.html               # Plain-English Command Workspace UI
│   └── services/
│       ├── command_service.py          # Scenario runs, stress tests, geospatial context
│       ├── runtime_store.py            # SQLite Decision Case & ledger store
│       ├── ai_service.py               # Groq + deterministic receipt-grounded Q&A
│       ├── whatsapp_service.py         # Preview-only coordinator brief
│       ├── field_node_service.py       # Offline QR/NFC scan digital twin
│       └── event_hub.py                # WebSocket event broadcaster
├── scripts/
│   └── prepare_dsn_geospatial_artifacts.py
└── tests/
    ├── test_constraints.py             # Hard MILP constraint & edge-case tests
    ├── test_objectives.py              # Policy ordering & differentiation tests
    ├── test_receipt.py                 # Decision Receipt & export tests
    ├── test_stress_test.py             # 4-shock stress test validation
    ├── test_platform.py                # FastAPI Decision Case, stress test & Copilot tests
    └── test_app.py                     # Streamlit AppTest end-to-end journey
```

---

## Setup & Run Locally

### 1. Install Dependencies
```powershell
cd "c:\Users\HomePC\Projects\Education Track\leaf-decision-lab"
python -m pip install -r requirements.txt
```

### 2. Optional: Configure Groq for Evidence Copilot
Copy `.env.example` to `.env` and add your Groq API key (optional—without it, LEAF uses its deterministic receipt-based explainer):
```env
GROQ_API_KEY=your_groq_api_key_here
```

### 3. Run the Test Suite
```powershell
pytest tests -v -W ignore::DeprecationWarning
```

### 4. Launch the FastAPI Command Platform (Recommended)
```powershell
uvicorn leaf_platform.main:app --reload --port 8011
```
Open `http://127.0.0.1:8011`.

### 5. Launch the Streamlit Decision Room (Alternative)
```powershell
streamlit run app.py
```

---

## Data Provenance & Limitations

- **Illustrative:** School-cluster requests, unit costs, reusable stock, and the ₦30,000,000 budget are fictional demonstration inputs.
- **Sourced:** Nigeria LGA boundaries, facility anchors, and macro education indicators are sourced context only and do not measure actual school-level needs or eligibility.
- **Derived:** Allocations, fulfilment percentages, savings, and stress-test deltas are computed deterministically by the PuLP solver.
- **Guardrail:** Resource units supplied are not equated with unique learners covered, and LEAF does not predict learning outcomes or prescribe real Oyo State allocations.
