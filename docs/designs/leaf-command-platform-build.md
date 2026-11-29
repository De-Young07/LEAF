# LEAF Command Platform: Build Programme

Status: active build direction  
Date: 2026-11-29  
Foundation: the existing `leaf-decision-lab` optimiser, receipt engine, scenario, and provenance rules

## Product Shape

LEAF becomes an education-resource **command platform**, not a dashboard. Its core loop is:

```text
observe → qualify evidence → simulate options → allocate → mobilise assets → verify delivery → learn
```

The existing Decision Laboratory remains the mathematical truth layer. Every AI, map, simulation, or device interaction ultimately produces a traceable allocation scenario and a signed Decision Receipt.

## Stack: Adapted from Lafiya

| Layer | LEAF choice | Lafiya precedent |
| --- | --- | --- |
| API / orchestration | FastAPI + Pydantic settings + routers | `lafiya/app/main.py`, `app/api/*` |
| Runtime services | explicit singleton services created in FastAPI lifespan | Lafiya service graph and `app.state` |
| Data | SQLite for local demo, PostgreSQL/PostGIS for a pilot | Lafiya dual SQLite/Postgres model |
| Live UX | WebSockets for simulation/session events | Lafiya `WSManager` |
| Intelligence | deterministic optimisation first; LLM only as cited explanation | Lafiya `GroqService` rule: LLM never becomes source of truth |
| Map | GeoJSON layer + vector map client; points only when source coordinates permit | Lafiya Nigeria GeoJSON + point-in-polygon approach |
| Reporting | Decision Receipt plus printable PDF/HTML report | Lafiya reports service |
| Offline field intake | encrypted, signed sync bundles | Lafiya relay pattern |

Do not copy Lafiya's disease-domain modules. Reuse its service boundaries, runtime persistence, explainability discipline, real-time events, and offline design.

## Build Modules

### 1. Decision Core (already present)

`leaf/optimizer.py`, `leaf/objectives.py`, `leaf/validation.py`, and `leaf/receipt.py` remain the allocation source of truth.

Upgrade path:

- scenario versioning and immutable run IDs;
- persisted decision receipts and input hashes;
- custom constraints supplied through validated schemas;
- comparison across time, not just across four policy presets.

### 2. Spatial Equity Map

The map is a decision surface, not decorative GIS.

- **Layer 1:** sourced macro indicators by country/region, with year and confidence.
- **Layer 2:** pilot geography, using school/LGA coordinates only after approved data access.
- **Layer 3:** assets, requests, delivery paths, and gaps from field syncs.
- **Layer 4:** uncertainty mask. Areas without current granular data stay visually muted and cannot receive an automated recommendation.

Clicking a geography opens an evidence card, runs a constrained scenario, and shows the receipt's route from source → assumption → allocation.

### 3. Interactive Simulation and 3D Digital Twin

Use 3D only for the material-flow moment, not the whole app:

- a low-poly school-cluster scene shows kits leaving surplus stock, moving across a route, being refurbished where required, and arriving at eligible demand;
- a timeline moves between `requested`, `validated`, `approved`, `in_transit`, `received`, and `verified`;
- changing the policy preset replays a different asset-flow simulation;
- a 2D accessible fallback is mandatory.

Implementation: Three.js on the client, fed by a deterministic simulation-event API. Do not make 3D a data store or a decision engine.

### 4. Evidence and AI Layer

AI has four constrained jobs:

1. **Source extraction:** parse approved documents into claims, source metadata, and quoted evidence.
2. **Scenario explainer:** convert a completed receipt into plain English without modifying any calculation.
3. **Data-quality sentinel:** identify missing required fields, stale data, incompatible units, and unsupported inference attempts.
4. **Planner copilot:** translate a question into a validated scenario request, then show the resulting receipt and cited limits.

Never delegate priority scores, costs, effectiveness coefficients, beneficiary counts, or allocation approval to an LLM.

### 5. LEAF Field Node: Physical-Device Proposal

**Purpose:** an offline-first inventory and delivery-verification kit for a school or LGEA, not a magical IoT device.

Hardware:

- Android phone or Raspberry Pi/ESP32 gateway;
- QR/NFC or barcode scanner for asset IDs;
- optional BLE tags for bulk-kit movement;
- solar power bank and offline encrypted storage;
- signed sync queue that uploads when connectivity returns.

Operator flow:

1. scan a kit at source and record condition/photo;
2. scan handover at dispatch and receipt at school;
3. capture count, recipient, GPS accuracy, and exception reason;
4. queue a signed event offline;
5. sync to LEAF when online and update the Decision Receipt's verification state.

For the hackathon, render this as a working **digital twin/device console** with QR test payloads. Do not pretend physical hardware has been deployed.

## Available Data and Its Legal Use

| Dataset | What is available now | Permitted platform use | Must not be used for |
| --- | --- | --- | --- |
| `learning_adjusted_years.csv` | country snapshots: 2010, 2017, 2018, 2020 | macro context and source-confidence display | school or LGA ranking |
| `gender_edu_gap.csv` | historical enrolment observations | country-level trend context | current local gender diagnosis |
| `out_of_school_children.csv` | regional/national records, no Nigeria entry | global/SSA context and gap display | Nigerian targeting |
| `basic_edu_share.csv` | population education share | macro background | dropout or school-age enrolment inference |
| `demo_scenario.json` | fictional clusters, stock, costs, eligibility | optimiser, simulation, 3D replay, receipt | claims about Oyo or public budgets |
| `evidence_sources.json` | sourced macro claims and limitations | evidence cards | causal outcome forecasting |

## Additional Data Contract: What Is Needed and Where To Get It

| Decision capability | Required fields | Authority / access route | Quality gate |
| --- | --- | --- | --- |
| Pilot school map | school ID, LGA, latitude/longitude, type, grades served, enrolment by sex | Oyo SUBEB / State EMIS / Annual School Census; validate against UBEC school records where permitted | signed data-sharing approval; coordinate precision; source year |
| Retention analysis | anonymised cohort ID, attendance, promotion, transfer, completion, withdrawal reason | Oyo SUBEB EMIS, LGEA records, BESDA programme M&E | longitudinal coverage and missingness report; no learner-level model without governance approval |
| Allocation planning | budget line, grant rules, unit cost, capacity, approval status, delivery window | UBEC/SUBEB grant and work-plan teams | financial owner signs off; versioned cost catalogue |
| Resource exchange | asset ID, SKU/edition, condition, grade/curriculum fit, origin, destination, quantity | school inventory audit via Field Node; SUBEB stores | barcode/QR scan plus periodic physical reconciliation |
| Route and delivery feasibility | source/destination coordinates, transport mode/cost, road/seasonal restrictions | field survey, approved logistics partner; OpenStreetMap only as supplemental context | route assumptions labelled and timestamped |
| Intervention evidence | intervention, setting, outcomes, study design, cost, conditions | UNESCO UIS, World Bank EdStats, UNICEF, peer-reviewed evaluations, national policy documents | citation and applicability review; never silently convert study results to local coefficients |
| Sustainability curriculum | curriculum version, grade, learning outcomes, materials | Nigerian Educational Research and Development Council; State curriculum unit | curriculum-version matching |

## Delivery Order

1. Preserve and expose the current optimiser via a FastAPI API.
2. Add run persistence, WebSocket simulation events, and printable receipts.
3. Add the map with sourced/illustrative/derived layer separation.
4. Add the 2D asset-flow timeline, then the contained 3D replay.
5. Add AI explanation behind strict schema validation and citations.
6. Add Field Node simulator, then a real hardware proof only if the team has a device and consented pilot data.

## Non-Negotiable Guardrails

- Every data point, map feature, and simulation event carries `Sourced`, `Illustrative`, or `Derived` provenance.
- The optimiser and validation rules make decisions. AI explains them.
- No individual student data enters the hackathon build.
- No raw school data, facility coordinates, or field photos are exposed outside authorised roles.
- “3D” earns its place by replaying a real allocation path; it is not a decorative landing page.
