# **LEAF Decision Laboratory: recommended build approach**

My recommendation is to treat this as an **operations research product with a polished interface**, not an AI product. The part that must work is the optimisation: a judge changes the policy priority, LEAF generates a feasible alternative, and the Decision Receipt explains exactly why the allocation changed.

For this hackathon, I would prioritise five things: a defensible mathematical model, reliable scenario data, a simple interface, an auditable receipt, and a rehearsed demonstration.

## **1. Recommended technology stack**

[GitHub - thevkrant/Login-form-using-python-tkinter](https://images.openai.com/static-rsc-4/urfnHK6zfHhc4B3R1e0oqA7y8Vz4MVLbH4OkbEzp4ebiLf4GTPEzcrMq0g_u9dOKD9WtiCsX1xicbi1zCOCmsU7j0U2CpN8O76md71nd7cu1RcWbDdn6SDRiXMKinT5IfvrkoqB5kmNDq66qlVhyACf4H_8owV3q1znxDE3C7JE?purpose=inline)

**Python — core logic**

Data preparation, calculations, validation and optimisation.

Core

[Master Linear Programming in Python with PuLP - AI-Powered Course](https://images.openai.com/static-rsc-4/LoVTDMjspP6H3guUtrc76_Zfxrkto64UGmOEWGX9l18eWe7nPicNC_tluKG1JwqDX6gRoHYhBEmg_l98JRz0mh16zM3dGZ_nFgMgHBLkBiIYIyFAV4y_VBSVJ1UpT33vjW5cJkS73HFqazm4OeHArjZ7uMmdv_gzIi9HdhhdvoU?purpose=inline)

**PuLP — optimisation engine**

Define allocation variables, budget constraints and competing objectives.

Core

[Streamlit Logo Png | Streamlit Logo Vector  - freepng](https://images.openai.com/static-rsc-4/tnNFGi0IbbHO9lNQrdtu62l_tELhx4iPT-eXtgC1XIBhvRGWlARS4EBBxTYUT79U4twbQxoq9oCWatD9vVPZUD4o4NJpDZgKZbYC5I9r4A-JRBT_8R_qkbEa7vBRB4rm5Kd7eQmHtKCn-S_4bDFXp3Y4dgFSzlr-8SJHi-ObKl8?purpose=inline)

**Streamlit — decision-room interface**

Fastest route to an interactive, usable Python-first demonstrator.

Recommended

[Библиотеки Python: большая подборка с описанием](https://images.openai.com/static-rsc-4/x6X2DuynJseY9usyTDs4H22ZzcZVQ9c32i6WpyDYTddKMXrJdwXpyhRx5EzjvaHSkMeSaB2Sjr0myY65FkgRWlEPCA9fDIzlStSVyshWzMZgxLHI6FMHgLg8GLIrUMMkT20zIdGmNLkzYvF0ONzZwsUQlpX-D0Mu0HOUfMy0Yfs?purpose=inline)

**Pandas — scenario data**

Organise school-cluster requests, stock, costs and allocation outputs.

Core

[Plotly Announces Dash Enterprise 5.7: Building Smarter,](https://images.openai.com/static-rsc-4/18vZIX3qOtdM3zdFdQhwWgL3JHDrWbD068Yjh54qSLrxo07udwnP_gAo6YTKHyPbD64ApG99WrdtHvxmf1EbxTvpuRAQFSFRsFeTrpdfcppTc2qje0Qvyd4extt19Fb1uu5E1scFScD_HV1gZTrkXoBp07vd-OkTJj-j6y8rCsM?purpose=inline)

**Plotly — visual comparison**

Compare allocation plans, fulfilment rates and spending.

Useful

[Microsoft to acquire GitHub - AfterDawn](https://images.openai.com/static-rsc-4/-lb_iogiq5zXHpBnKDc8Lb24rsScaXiGkVPIhVqUjQLdgxvGSpw0LfxuG6m40ULo4Sw34iEPG3NhT0rLde4Nu301igEbmVt05UxDGMXCRON1uH7CZlh5oyG5qUhVJte8wnHKTNXHRw5gC9Apys_o0H9sBkJA7teAuSAAtkxZktY?purpose=inline)

**GitHub — version control**

Code collaboration, issue tracking and a stable submission version.

Core

**Why Streamlit instead of Next.js + FastAPI?** The deliverable is a short-lived demonstrator, not a production platform. Streamlit lets you build the interface and connect it directly to Python optimisation logic without spending time maintaining a separate frontend and backend. You can use Next.js later if visual requirements genuinely exceed what Streamlit can deliver.

I would not introduce an LLM, RAG, Supabase, authentication, or a database for this version. They do not improve the core demonstration.

## **2. The skill sets you need**

You do not need a large team. You need people who can cover four responsibilities.

| Responsibility             | Required skills                                                         | Main deliverable                              |
| -------------------------- | ----------------------------------------------------------------------- | --------------------------------------------- |
| Optimisation and modelling | Linear/integer programming, Python, constraints, objective functions    | Working allocation engine                     |
| Data and validation        | Pandas, data structures, data quality, unit testing                     | Reliable scenario inputs and verified outputs |
| Frontend and visualisation | Streamlit, Plotly, UI design, data presentation                         | Decision Room and allocation comparison       |
| Product and presentation   | Problem framing, user experience, storytelling, technical communication | Decision Receipt and judge demonstration      |

For a three-person team, I would divide it this way:

- **Person 1 — Optimisation lead:** builds and validates the mathematical model.
- **Person 2 — Application lead:** builds the Streamlit interface and connects the model.
- **Person 3 — Product/QA lead:** prepares the scenario data, checks results independently, designs the receipt, and rehearses the pitch.

One person can cover multiple responsibilities. Do not make the optimisation lead responsible for building charts before the model is validated.

## **3. Start with the mathematics, not the interface**

This is the most important part of the project.

There is a weakness in the current design that you should resolve before implementation: **you cannot automatically equate the number of resource kits supplied with the number of unique learners covered.**

A learner might receive a reading kit and a science kit. Counting both as two learners would inflate the impact figure.

For this demonstrator, report:

- Resource units supplied.
- Percentage of requests fulfilled.
- Unmet demand by cluster and resource type.
- Reusable inventory deployed.
- New procurement and transfer costs.

Do not report unique learners covered unless the scenario defines non-overlapping beneficiaries or a valid learner-level allocation method.

### **Define the allocation variables**

For each school cluster and resource type, define:

- `new_allocation`: units purchased.
- `reuse_allocation`: units refurbished and transferred.

The model must enforce:

1. Total expenditure cannot exceed ₦30 million.
2. Supply cannot exceed declared demand.
3. Reuse allocations cannot exceed available stock.
4. Reused items can only go to eligible destinations.
5. All allocations must be non-negative integers.

The budget calculation should include both procurement and reuse/transfer costs.

### **Define the four plans properly**

I recommend refining the existing objective definitions as follows:

| Plan                     | Primary objective                                                                 | Secondary objective         |
| ------------------------ | --------------------------------------------------------------------------------- | --------------------------- |
| New-procurement baseline | Maximise request fulfilment without reuse                                         | Minimise spending           |
| Coverage-first           | Maximise average request fulfilment across the nine cluster-resource combinations | Minimise spending           |
| Equity-first             | Maximise the lowest cluster-level fulfilment score                                | Maximise overall fulfilment |
| Circularity-first        | Maximise the proportion of eligible reusable inventory deployed                   | Maximise overall fulfilment |

This makes the comparison fairer than simply maximising the number of kits. Otherwise, the optimiser could favour cheaper reading kits over other categories simply because more units fit within the budget.

For equity, start without the arbitrary 1.5, 1.2 and 1.0 multipliers. Use the minimum cluster fulfilment score as the primary objective. That demonstrates a transparent fairness principle without pretending those multipliers are evidence-based.

Use **lexicographic optimisation**: solve the primary objective, preserve its best result, then optimise the secondary objective. This is clearer than combining unrelated objectives using arbitrary large multipliers.

The national education statistics should provide background context, not automatically determine how much each illustrative cluster receives.

## **4. Build the project in this order**

1. **Stage 1 — Set up the repository and environment**

   Create a GitHub repository named `leaf-decision-lab`.

   Suggested Windows setup:

   ```
   py -3.12 -m venv .venv
   .venv\Scripts\activate
   python -m pip install --upgrade pip
   python -m pip install "pulp[cbc]" streamlit pandas plotly pytest
   ```

   Important: current PuLP 4.3.1 documentation specifies Python 3.12 or newer. CBC is no longer bundled automatically, so installing the `cbc` extra matters. Older tutorials may use the removed `PULP_CBC_CMD` interface; use the current `COIN_CMD` interface instead.&#x20;

   [image](https://www.google.com/s2/favicons?domain=https://pypi.org\&sz=32)

   PyPI+1

   Before doing anything else, run a tiny optimisation problem and confirm the solver works on your machine.

2. **Stage 2 — Prepare the scenario data**

   Store the fixed scenario in JSON or CSV. Do not hardcode the values throughout the application.

   For every input, record its classification:

   - `Illustrative`: clusters, costs, needs, stock and budget.
   - `Sourced`: external education statistics and programme evidence.
   - `Derived`: optimiser outputs and calculated metrics.

   Include source name, year, units and limitations for sourced indicators.

   The scenario must be reproducible: the same inputs and policy settings should produce the same result.

3. **Stage 3 — Build the optimisation engine independently**

   Create the four plans before building the interface.

   The engine should return structured results containing the allocation by cluster and resource, total expenditure, remaining budget, reuse quantities, procurement quantities, fulfilment measures and solver status.

   It must also return a clear failure when a plan is infeasible. Never silently substitute a fabricated or previously computed answer.

4. **Stage 4 — Validate the model**

   Test at least these cases:

   - Zero budget produces zero allocations.
   - No reusable stock produces no reuse allocations.
   - No eligible destination means no transfer.
   - No cluster receives more than its declared demand.
   - No plan exceeds the budget.
   - A sufficiently large budget can satisfy all declared demand.
   - All four plans obey the same hard constraints.

   Independently calculate a few small examples by hand. A solver returning an optimal result does not prove that your model represents the intended policy correctly.

5. **Stage 5 — Build the Decision Room**

   Create one main Streamlit page.

   [Selected Work — 10XData](https://images.openai.com/static-rsc-4/nfz-fAwq_Y41Gr2zWAO2d_0Oi4-9bGO3a8OU4IiYq8LUGuRqNzeL7g4y1QyYKoGN1UAEX8eCxOyOsqTUpsplji1WH7zcj8JbNH4k_sMVHildeMME3KXF0x96zMLw5TI8lkFs9iDXV4DVoGTkq9v_hi7GoIA4Bl_DAa6x_cJX1VI?purpose=inline)

   [10xdata.org](https://10xdata.org/selected-work/?utm_source=chatgpt.com)

   The screen should contain:

   - A clear ₦30 million scenario introduction.
   - Three illustrative school clusters and their resource requests.
   - A policy selector: Equity, Coverage or Circularity.
   - A prominent **Run Allocation Duel** button.
   - Results comparing the selected plan with the procurement baseline and other alternatives.
   - An evidence and limitations section.

   Show the most important figures first. Avoid filling the screen with charts that do not help explain a decision.

6. **Stage 6 — Build the Decision Receipt**

   This is a major differentiator. Make it downloadable as JSON and CSV; add a clean, printable PDF or HTML version if time allows.

   It should record:

   - Scenario identifier and generation timestamp.
   - Budget and scenario inputs.
   - Policy objective and its ordering.
   - Allocation by cluster and resource type.
   - Spending, inventory usage and unmet demand.
   - Comparison against alternative plans.
   - Constraint checks and solver status.
   - Sourced, illustrative and derived data labels.
   - Limitations and a human-approval field.

   A judge should be able to inspect the receipt and understand the decision without asking you to explain the underlying Python code.

7. **Stage 7 — Test the complete user journey**

   Test this exact sequence:

   1. Open the Decision Room.
   2. Select Equity First.
   3. Run the allocation.
   4. Inspect the resulting plan.
   5. Switch to Circularity First.
   6. Identify what changed.
   7. Open and download the Decision Receipt.

   Streamlit provides an `AppTest` framework that can simulate interactions and verify application output; it can be used alongside pytest.&#x20;

   [image](https://www.google.com/s2/favicons?domain=https://docs.streamlit.io\&sz=32)

   Streamlit Docs+1

8. **Stage 8 — Deploy and freeze**

   Push the tested version to GitHub and deploy through Streamlit Community Cloud.&#x20;

   [image](https://www.google.com/s2/favicons?domain=https://docs.streamlit.io\&sz=32)

   docs.streamlit.io

   Check the deployed application, solver availability, download functions, layout and loading behaviour. Keep a local working copy and precomputed demo results as a contingency, but clearly distinguish fallback results from freshly calculated outputs.

   Once everything works, freeze the build. Do not introduce new features just before submission.

## **5. Suggested project structure**

Keep the code organised, even though the application is small.

```
leaf-decision-lab/
│
├── app.py
├── requirements.txt
├── README.md
│
├── data/
│   ├── demo_scenario.json
│   └── evidence_sources.json
│
├── leaf/
│   ├── optimizer.py
│   ├── objectives.py
│   ├── metrics.py
│   ├── validation.py
│   └── receipt.py
│
├── tests/
│   ├── test_constraints.py
│   ├── test_objectives.py
│   └── test_receipt.py
│
└── assets/
    └── logo.png
```

Each module has one responsibility:

- `optimizer.py`: builds and solves the allocation model.
- `objectives.py`: defines the four competing plans.
- `metrics.py`: calculates fulfilment, spending and reuse measures.
- `validation.py`: checks feasibility and output consistency.
- `receipt.py`: generates the audit record.
- `app.py`: connects everything to Streamlit.

This structure will make debugging considerably easier than putting all the logic in one Python file.

## **6. How to use AI development tools**

Use your coding assistants to accelerate implementation, not to make the important modelling decisions.

| Tool                | Best use                                                                           |
| ------------------- | ---------------------------------------------------------------------------------- |
| VS Code             | Main development environment                                                       |
| Claude Code         | Scaffold modules, implement agreed specifications, refactor and debug              |
| ChatGPT             | Challenge mathematical assumptions, review objective functions and test edge cases |
| GitHub              | Version control, collaboration and deployment                                      |
| Excel/Google Sheets | Independently verify scenario calculations                                         |

Give Claude Code one task at a time. For example:

> Build the LEAF allocation optimisation engine using the supplied scenario JSON. Implement the four specified objective functions using lexicographic optimisation. Enforce all budget, inventory, demand and compatibility constraints. Return structured allocation results. Include tests for infeasibility and constraint violations. Do not build the frontend or introduce additional features.

Then review the mathematics before asking it to build the interface.

## **7. What the final interface should look like**

I would use a single-screen experience with four distinct sections:

Illustrative scenario

# **LEAF Decision Laboratory**

Compare resource allocation strategies under competing priorities.

# **₦30,000,000**

Available planning budget

**Choose a planning priority**

**Equity**

Prioritise the least-served cluster.

**Coverage**

Improve overall request fulfilment.

**Circularity**

Prioritise reusable inventory.

**Allocation comparison**

Illustrative layout — actual figures must come from the optimiser.

Request fulfilment

**Derived percentage**

Reusable units deployed

**Derived units**

New procurement

**Derived cost**

Unmet requests

**Derived units**

**Decision Receipt**

Constraint checks passed

Policy objectives · allocations · costs · assumptions · limitations

Conceptual layout, not an actual application output.

The interface should make one thing immediately obvious: changing the policy changes the allocation. The receipt then explains why.

## **8. The final demonstration**

Your 90-second demonstration should follow this sequence:

**Opening:** Introduce the fictional planning problem. State that the budget, clusters, needs and inventory are illustrative.

**Decision:** Select Equity First. Run the allocation and explain how the optimiser distributes resources under that policy.

**Challenge:** Switch to Circularity First. Show which allocations change, how much reusable inventory gets deployed, and what happens to other fulfilment measures.

**Evidence:** Open the Decision Receipt. Show the inputs, optimisation objectives, expenditure, constraint checks and limitations.

**Closing:**

> LEAF does not claim to know what every school needs. It makes competing allocation priorities, resource constraints and their consequences visible. It gives decision-makers a way to examine the trade-offs before committing resources.

## **9. What I would do first, starting now**

Do these in order:

1. Freeze the scenario data and objective definitions. Resolve the coverage-versus-unique-learners issue before coding.
2. Create the GitHub repository and Python environment.
3. Build the optimiser independently of Streamlit.
4. Test all four plans against the same constraints.
5. Build the Decision Room around the verified outputs.
6. Generate the Decision Receipt.
7. Test the complete user journey, deploy, and rehearse.

**My strongest recommendation:** Spend your first implementation effort proving that the allocation engine produces four meaningfully different, mathematically valid plans. A beautiful interface cannot compensate for an optimiser that produces misleading results.

You already have relevant experience with Python, Streamlit, PuLP and product development. Use that existing foundation rather than introducing an unfamiliar architecture under hackathon pressure.&#x20;

The standard for completion should be straightforward: a judge can change one policy priority, see a different feasible allocation, understand the trade-off, and inspect the evidence behind the result.