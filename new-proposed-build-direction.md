

Here is how I would now position LEAF.

# **1. The unified product**

# **LEAF**

## Learning Equity & Asset Flow
**An evidence-grounded education resource intelligence, allocation and accountability platform.**

LEAF helps education planners understand where resource inequalities exist, determine how limited resources should be allocated, compare competing policy priorities, stress-test decisions, coordinate implementation and verify what was delivered.

The central idea:

> LEAF connects educational evidence to resource allocation, and resource allocation to verifiable action.

This is considerably stronger than presenting LEAF as an allocation calculator or an education dashboard.

# **2. The merged architecture: seven integrated capabilities**

I would preserve the original modules, but reorganise them around one decision lifecycle.

## **LEAF Intelligence & Decision Architecture**

## **LEAF Lens**

**Evidence and education intelligence**

Geographic context · Indicators · Data quality · Education needs

**STEP-UP**

Transition pressures, access inequalities and retention analysis where data supports it.

**RE:LEARN**

Resource inventory, compatibility, reuse and redistribution opportunities.

Core decision engine

# **IMPACTOS + Decision Laboratory**

**Optimisation, competing allocation policies and scenario comparison**

Coverage · Equity · Circularity · Procurement baseline

## **Decision Stress Testing**

**Uncertainty, sensitivity and resilience analysis**

Funding changes · Inventory shortages · Demand changes · Logistics shocks

## **Decision Receipt**

**Evidence, assumptions, constraints and human approval**

**Mobilise**

Implementation briefs, handover and coordination.

**Field Node**

Resource dispatch, receipt, QR/NFC scans and condition verification.

## **Impact Ledger**

**Delivery accountability and outcome monitoring**

Planned versus delivered · Verification history · Observed indicators · Lessons

Conceptual product architecture. Evidence Copilot operates across the workflow rather than as a separate product module.

Here is what each capability should actually do.

| Capability                            | Primary responsibility                                                                  |
| ------------------------------------- | --------------------------------------------------------------------------------------- |
| LEAF Lens                             | Understand educational conditions and the quality of available evidence.                |
| STEP-UP                               | Identify transition and retention pressures where appropriate longitudinal data exists. |
| RE:LEARN                              | Find opportunities to redistribute compatible resources before buying new ones.         |
| IMPACTOS                              | Determine feasible resource allocations under competing priorities.                     |
| Decision Stress Testing               | Examine how allocations change when assumptions or conditions change.                   |
| Decision Receipt                      | Make every decision explainable, auditable and reviewable.                              |
| Mobilise + Field Node + Impact Ledger | Connect approved plans to actual implementation and subsequent monitoring.              |

**Evidence Copilot** supports these modules by explaining findings, retrieving relevant evidence and interpreting decision outputs. It does not independently determine allocations or invent evidence.

# **3. One connected workflow, not seven separate products**

This is where the architecture becomes important.

I would introduce a central object called a **Decision Case**.

Every planning exercise creates one Decision Case with a unique identifier. All subsequent activities attach to that same case.

For example:

**Decision Case**

Illustrative

# **LEAF-DEC-0001**

Education resource allocation · Example scenario

1. **Evidence assembled**

   Nigeria education indicators and illustrative cluster information.
2. **Needs examined**

   Resource requests and eligible reusable inventory.
3. **Allocation calculated**

   Four alternative policy scenarios.
4. **Decision stress-tested**

   Budget reduction and inventory shortage scenarios.
5. **Decision reviewed**

   Decision Receipt produced; human approval recorded or pending.
6. **Implementation tracked**

   Dispatch and receipt events attached to the Decision Case.
7. **Results reviewed**

   Verified deliveries and subsequently observed outcomes.

The same decision record carries the history, assumptions and evidence throughout its lifecycle.

This is an essential improvement over disconnected dashboards.

For instance, a planner should be able to open a past decision and understand which evidence supported it, what assumptions were used, which policy was selected, what was approved, what actually arrived, and what changed afterwards.

That is a genuine accountability capability.

# **4. The most important addition: a proper decision intelligence layer**

I would go beyond four independent allocation presets.

LEAF should have three related decision mechanisms:

### **A. Allocation optimisation**

This is IMPACTOS.

The planner can compare:

- Procurement-first baseline.
- Coverage-first.
- Equity-first.
- Circularity-first.

The optimiser must account for demand by resource category, compatibility, inventory, transport/refurbishment costs, budget limits and allocation capacity.

Do not collapse different resource types into one misleading learner-coverage measure.

### **B. Scenario stress testing**

This is the new capability we discussed.

A planner should be able to test:

| Scenario shock                     | Decision question                                                         |
| ---------------------------------- | ------------------------------------------------------------------------- |
| Funding decreases                  | Which schools or resource categories experience the greatest reduction?   |
| Reusable stock becomes unavailable | How much new procurement becomes necessary?                               |
| Transport costs rise               | Which redistribution opportunities are no longer economically attractive? |
| Demand increases                   | Does the existing allocation policy still protect underserved clusters?   |
| Intervention capacity falls        | Which feasible alternatives remain?                                       |

The point is not to forecast the future. It is to evaluate the consequences of changed assumptions.

### **C. Decision comparison and explainability**

This is where the Decision Receipt and Evidence Copilot work together.

For example, the planner asks:

"Why did Equity First allocate fewer resources to Cluster C?"

LEAF should respond using actual model outputs:

"The equity objective prioritised the minimum cluster fulfilment rate. Consequently, Cluster A received a larger share of available resources. Total request fulfilment was lower than the coverage-first scenario."

The explanation should link back to the calculations and inputs supporting it.

This makes the AI useful without giving it authority over the mathematics.

# **5. The interface: one command workspace**

I agree with your proposed one-workspace experience. I would refine its layout.

[Shield by Baseline – Real-Time Operations Platform for Law Enforcement](https://images.openai.com/static-rsc-4/82e3ldEGEAFtsytoQtrLg2O2dvWBAR9xADa7RBTcPsThYlToxrPm_-jxZgkE48znEPEMpJNFa1s7hkhJUnsUthX1Ml2EVOHJpsWxr54Yll0hJbrue8jeF1AcVPCs_vKGnK3GYlybHHUHwJCb3npmjm3hiNWJ-7dkHU8VI56Z5dE?purpose=inline)

[baseline.io](https://baseline.io/shield?utm_source=chatgpt.com)

Rather than designing separate interfaces for Lens, IMPACTOS, RE:LEARN and the Impact Ledger, I would build one workspace with three contextual areas.

**LEAF Command Workspace**

Concept

**Left: Navigator**

Evidence

Needs

Resources

Allocation

Stress test

Verification

**Centre: Working canvas**

**Active decision**

# **Allocation scenario**

Map, charts, allocation tables, stress-test comparisons and Decision Receipt.

Primary decision action

**Run / Compare / Approve**

**Right: Intelligence**

Evidence provenance

Model assumptions

Constraint checks

Audit events

AI explanations

Illustrative workspace composition. The right panel changes according to the active workflow; it should not display artificial live events.

The map belongs in the evidence and geography stage. It should show sourced boundaries, education indicators and available data coverage. Selecting an LGA should not imply that LEAF has school-level needs data that it does not possess.

The right panel becomes the context inspector. During an allocation, it shows constraints and assumptions. During verification, it shows actual recorded events.

Use 3D only where it adds a genuine understanding of resource movement. It should not be a permanent feature of the interface.

# **6. The technical architecture behind this product**

I would use a modular architecture with one backend application, a relational database and a carefully controlled AI layer.

## **Proposed technical architecture**

**Next.js / TypeScript**

Command workspace · Map · Charts · Decision Receipt · Field interface

**FastAPI — application and orchestration layer**

Authentication · Decision Cases · APIs · Workflow state · Permissions

**Intelligence**

Lens · STEP-UP · indicators · evidence retrieval

**Optimisation**

PuLP · allocation · stress testing · metrics

**Circular resources**

RE:LEARN · inventory · compatibility · transfers

**Accountability**

Receipts · approval · Field Node · audit events

**PostgreSQL + PostGIS**

Evidence · Geographies · Demand · Inventory · Decisions · Transfers · Outcomes

**Supporting infrastructure**

Object storage · Background jobs · Audit logging · Optional pgvector · WebSockets for actual live events

Important architectural decisions:

- **FastAPI modular monolith:** one deployable backend with independently organised business modules.
- **PostgreSQL:** one authoritative store for the decision lifecycle.
- **PostGIS:** geographic queries, boundaries and location-linked resources.
- **PuLP:** deterministic, auditable optimisation.
- **Evidence Copilot:** retrieval-grounded explanations, not a second allocation engine.
- **WebSockets:** only for genuine event updates, such as verified field scans.
- **QR/NFC:** identifiers for actual resource assets, with signed or authenticated event submissions and traceable timestamps.

I would not implement a separate microservice for every capability. That would introduce operational overhead without improving the hackathon demonstration.

## **7. Data architecture: the part that determines whether LEAF can be trusted**

I would introduce explicit provenance and confidence metadata for every important input.

| Classification | Example                                      | Meaning                                   |
| -------------- | -------------------------------------------- | ----------------------------------------- |
| Sourced        | Published national education indicator       | Comes from an identified external source  |
| Observed       | Verified field inventory or delivery scan    | Recorded from an actual operational event |
| Illustrative   | Fictional school-cluster request             | Created for demonstration or simulation   |
| Derived        | Calculated fulfilment or equity score        | Computed from identified inputs           |
| Simulated      | Artificial delivery event in demo mode       | Not evidence of actual implementation     |
| Assumed        | Estimated transport cost or policy parameter | Requires validation                       |

This is especially important when LEAF eventually integrates school-level data, government databases, resource inventories and field reports.

Every important output should have a traceable chain:

`Source → Input → Transformation → Model → Result → Decision → Verification`

Without this, the sophisticated interface becomes a black box.

# **8. What should actually be built for the global hackathon?**

This is where I want us to be disciplined.

There are two versions of LEAF:

- **The product vision:** the complete education resource decision and accountability platform.
- **The hackathon demonstrator:** the smallest complete, working slice that proves its most distinctive capabilities.

Do not attempt to build every component at production level now.

## **Recommended hackathon delivery scope**

**Evidence map and data provenance**

Build

Sourced national indicators, geography selection, data quality and clear limitations.

**RE:LEARN inventory matching**

Build

Real compatibility checks and reusable stock matching using the illustrative scenario.

**IMPACTOS allocation engine**

Build

Four distinct policies, integer constraints and validated comparisons.

**Decision Stress Testing**

Build

At least three shocks with recalculated outcomes and transparent comparisons.

**Decision Receipt**

Build

A complete auditable record with provenance, assumptions, constraints and limitations.

**Evidence Copilot**

Limited

Explain verified model results and retrieve cited material. Never determine the allocation.

**Mobilise and Field Node**

Prototype

Show how an approved plan generates a coordinator brief and how verification events would attach to the Decision Case. Do not invent real scans or deliveries.

**Impact Ledger**

Prototype

Demonstrate planned-versus-observed tracking structure. Clearly separate simulated records from actual observations.

This gives judges a working, sophisticated core without sacrificing technical integrity.

# **9. The three things that could make the product genuinely stand out**

I would make these the hallmarks of LEAF:

**1. Policy-aware optimisation.** LEAF does not just allocate resources. It demonstrates how different definitions of fairness, coverage and circularity produce different outcomes.

**2. Decision resilience.** LEAF examines whether those choices remain feasible and defensible when budgets, demand, inventory or delivery costs change.

**3. End-to-end traceability.** LEAF connects evidence and assumptions to allocations, approvals, resource movements and observed results.

Together, these are a much stronger proposition than an AI education dashboard.

One qualification: we have not yet validated that an Oyo SUBEB or BESDA officer would adopt this workflow. The product should be presented as a technically demonstrable system with a defined institutional validation pathway, not as an already adopted government solution.

# **10. My proposed final product definition**

I would use this as the team's internal product north star:

Proposed product definition

# **LEAF — From Educational Evidence to Verified Impact**

LEAF is an intelligent education resource planning and accountability platform that helps education authorities identify resource inequalities, optimise allocation, evaluate competing policy priorities, stress-test decisions, coordinate redistribution of reusable materials and monitor implementation.

Its decision engine connects educational evidence, resource availability, budget constraints and policy objectives in a single auditable workflow. Its accountability layer connects approved decisions to verified delivery and observed outcomes.

**The objective is not to replace education planners. It is to give them better evidence, more defensible choices and greater visibility into what happens after a decision is made.**

## **What I would settle before the next development sprint**

There are four architectural decisions worth agreeing on as a team:

1. The Decision Case becomes the central record connecting every capability.
2. IMPACTOS and RE:LEARN share one resource-allocation model rather than operating as separate calculators.
3. Stress Testing becomes a native feature of the allocation workflow, not another dashboard.
4. Evidence Copilot, mobilisation and verification operate around the decision engine rather than competing with it.

**My overall recommendation:** merge the original LEAF vision with the Decision Laboratory, but make the decision lifecycle the organising principle. That is how you get a sophisticated product rather than a large feature list.

The most important next deliverable should be a single, detailed product requirements and system architecture specification that defines the modules, user journey, shared data model, API contracts, mathematical behaviour and hackathon implementation boundaries. That document should become the source of truth for the entire team.