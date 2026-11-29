# DSN Bootcamp Hackathon Artifacts for LEAF

Reviewed: 2026-11-29

## What is Available Locally

The local `DSN Bootcamp Hackathon` project, branded INEC-SENTINEL, contains a
complete geospatial-evidence pipeline:

- 774 Nigeria LGA display boundaries based on geoBoundaries ADM2;
- 6,329 HOTOSM education-facility records with point coordinates and LGA links;
- stable `shapeID` identifiers for geography joins;
- a source catalog with transformations and known limitations;
- a spatial join pipeline, a FastAPI API, static map client, decision-brief
generator, monitoring model, and an evidence-first map UX.

## Reuse Decision

| Artifact | LEAF use | Do not reuse as |
| --- | --- | --- |
| `data/sentinel_boundaries.json` | national LGA navigation / contextual boundaries | education-performance or need geography |
| `data/facilities.csv`, HOT-education rows | contextual education anchors selectable by LGA | an approved school registry, inventory, enrolment count, or beneficiary list |
| `data/source_catalog.json` | provenance / limitation schema | proof that a source is current or pilot-authorised |
| `src/spatial_engine.py` | reference pattern for spatial joins and stable IDs | direct LEAF analytical logic |
| `src/web_api.py` | reference pattern for cached evidence, boundary and facility endpoints | direct copy of election scoring |
| `web/index.html` and `web/app.js` | map UX pattern: filter → choropleth → inspector → action/brief | LEAF visual identity or domain claims |
| electoral / Ookla evidence scores | none | any LEAF allocation or education score |

## How the DSN Map Is Structured

1. **Geometry:** one simplified GeoJSON polygon per LGA, identified by stable
   `shapeID`, not by fuzzy location names.
2. **Evidence join:** an evidence table joins by `shapeID` and provides the
   rendered status, source date, sample strength, and next action.
3. **Display:** the browser requests boundary geometry separately from the
   evidence table. It renders a choropleth, makes polygons selectable, and
   opens an inspector for the selected area.
4. **Context anchors:** facilities map to LGA polygons. They are presented as
   contextual candidates, not as verified operational sites.
5. **Lineage:** source, transformation, known limitations, and unmatched rows
   remain inspectable in the interface.

This structure is the right precedent for LEAF. LEAF should map **what is
known, what is illustrative, and what must be verified**, rather than paint
country-level education indicators onto local polygons.

## LEAF Adaptation

`leaf-decision-lab/scripts/prepare_dsn_geospatial_artifacts.py` imports only
the safe boundary and education-anchor layers into LEAF's `data/geospatial/`
folder and writes a local lineage record. The resulting map layer must use:

- muted LGA polygons labelled `Not scored for LEAF`;
- on-click LGA inspector with source and limitations;
- education-anchor count and selected facilities as contextual navigation;
- separate illustrative Decision Laboratory clusters, never placed on this
  real map as if they represent real schools;
- separate pilot data layer only after SUBEB/EMIS authorisation.

## Build Patterns Worth Carrying Forward

- Serve polygons, evidence, facilities, and source catalog through separate
  API endpoints.
- Use stable IDs and spatial joins. Never join by school/LGA names alone.
- Ship a readable 2D map and evidence table fallback before optional 3D.
- Preserve `unknown` as a first-class state rather than turning it into a
  negative score.
- Generate a printable, source-linked briefing from the selected geography.

## Non-Reusable Assumptions

The DSN project's electoral use case, connectivity heuristic, screening
thresholds, transport costs, and incident scores do not transfer to education.
LEAF needs separate pilot-authorised school, enrolment, inventory, budget,
route, and outcome data before it can score or recommend local decisions.
