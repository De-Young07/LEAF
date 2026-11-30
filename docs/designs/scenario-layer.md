# Scenario layer and solver design

Notes on the changes made on 30 November after review: what was wrong, what the
design is now, and why.

## 1. Scenarios are addressed by id; the server holds no "current scenario"

**Problem.** `CommandService` kept one scenario for the whole server. A visitor who
switched or uploaded a scenario changed it for every other visitor.

**Design.** `ScenarioRegistry` is the only source of scenarios. Every endpoint takes a
`scenario_id` (omitted = the default) and results are cached per id.

```
data/base/*.csv ── scripts/build_country_profiles.py ──► data/country_profiles.json
                                                              │ (evidence + 2030 outlook)
leaf/scenarios.py        global / Nigeria / CSV builders      │
leaf/scenario_builder.py country profile builder  ◄───────────┘
            │
            ▼
leaf_platform/services/scenario_registry.py   id ─► scenario (validated, cached)
            │
            ▼
leaf_platform/services/command_service.py     solve / stress / Monte Carlo, cached per id
            │
            ▼
leaf_platform/api.py ─► static/index.html     the page keeps the id and sends it every time
```

| Id | Source |
|---|---|
| `global_highest_need`, `global_retention_cliff` | built from the hackathon CSVs |
| `country-<ISO3>` | built from one country's indicators and a template |
| `nigeria-<State>` | built from LGA boundaries and facility counts |
| `demo` | `data/demo_scenario.json` |
| `upload-<sha256[:12]>` | a visitor's CSV, kept in memory (last 50), content-addressed |

Built-in scenarios are derived on demand, never stored, so they cannot drift from
the data. Uploads are validated (`leaf.validation.validate_scenario`), size-limited,
and every error names the row to fix. The page escapes all scenario text.

## 2. Each plan is an ordered list of goals

**Problem.** Plans were two-stage with ad-hoc tie-breaks, so two solvers (or two
versions of one) could return different allocations with the same objective.
"Reuse First" minimised spend after reusing stock, so it left most of the budget
unspent and could deliver fewer kits than buying everything new.

**Design.** `LEXICOGRAPHIC_ORDER` in `leaf/optimizer.py`:

| Plan | Goals, in order |
|---|---|
| Buy New Only, Most Requests | needs met → low spend → floor |
| Protect Lowest | floor → needs met → low spend |
| Reuse First | reuse → needs met → floor |

Each goal is solved, then held at its best value while the next is optimised.
Objectives are kept in whole units (kits, currency) so locks are exact. HiGHS and
PuLP/CBC now agree on every headline number, and a test checks it.

## 3. Fairness is measured on kits

**Problem.** Fulfilment was an average of percentages across kit types, so 20 device
kits counted as much as 500 reading kits. "Protect Lowest" reported an 81% floor
while one cluster received 53% of its kits.

**Design.** Fulfilment = needs met ÷ needs requested, per cluster and overall. A kit
counts for the learners it serves (`learners_served`, default 1).

## 4. Stock can be held per cluster

The global scenario gives each country its own reusable stock (`stock_by_cluster`),
so nothing is shipped across a border. Scenarios without it keep one shared pool
limited by `eligible_clusters`. Both solver paths, validation, post-solve checks and
shocks honour it.

## 5. Requests are explained

Every data-driven scenario carries a `provenance` block: which requests come from a
sourced indicator and by what rule, which inputs are assumptions, and its limits.
The scales that turn indicators into requests are named constants at the top of
`leaf/scenarios.py` and in `data/country_scenario_template.json`.

## 6. Long runs are bounded and off the event loop

Solves run in worker threads (`asyncio.to_thread`). The Monte Carlo run solves trial
by trial across all four plans, caps each solver stage, and stops at a wall-clock
budget (`MONTE_CARLO_TIME_BUDGET_S`, default 20 s), reporting how many trials
finished. Twelve trials take about 2 seconds locally.

## 7. Evidence is generated, not typed

`scripts/build_country_profiles.py` produces `data/country_profiles.json`: country
table, headline numbers and the 2030 outlook, using the notebook's method, seed and
region order so the figures match its table. The outlook includes its own backtest
and says when it did not beat a no-change baseline.

## Known limits

- Uploads live in memory and are lost on restart.
- The time-limited solver accepts the best plan found if a stage hits its cap; at
  the supported sizes (30 clusters × 8 kit types) stages finish well inside it.
- Country scenarios use national averages, so all clusters share the same rates.
