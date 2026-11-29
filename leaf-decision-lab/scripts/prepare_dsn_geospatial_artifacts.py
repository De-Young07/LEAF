"""Prepare safe, contextual Nigeria map assets from the local DSN Bootcamp project.

This importer deliberately does not import DSN's electoral scores, connectivity
ratings, facility-health records, or planning logic. It imports only:

* geoBoundaries-derived Nigerian LGA display polygons; and
* HOTOSM-derived education-facility anchors.

They are contextual map layers. Neither dataset establishes school enrolment,
condition, need, allocation eligibility, or LEAF intervention priority.

Run from leaf-decision-lab:
    python scripts/prepare_dsn_geospatial_artifacts.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PROJECT_ROOT = ROOT.parent
DSN_ROOT = PROJECT_ROOT / "DSN Bootcamp Hackathon"
DSN_DATA = DSN_ROOT / "data"
OUT = ROOT / "data" / "geospatial"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    boundaries_path = DSN_DATA / "sentinel_boundaries.json"
    evidence_path = DSN_DATA / "sentinel_evidence.csv"
    facilities_path = DSN_DATA / "facilities.csv"
    catalog_path = DSN_DATA / "source_catalog.json"
    required = [boundaries_path, evidence_path, facilities_path, catalog_path]
    missing = [str(path) for path in required if not path.exists()]
    if missing:
        raise SystemExit("Missing DSN artifacts: " + ", ".join(missing))

    OUT.mkdir(parents=True, exist_ok=True)
    with evidence_path.open(encoding="utf-8", newline="") as fh:
        evidence_by_shape = {row["shapeID"]: row for row in csv.DictReader(fh)}

    boundaries = read_json(boundaries_path)
    for feature in boundaries.get("features", []):
        properties = feature.setdefault("properties", {})
        shape_id = str(properties.get("shapeID", ""))
        evidence = evidence_by_shape.get(shape_id, {})
        properties.clear()
        properties.update({
            "shapeID": shape_id,
            "shapeName": evidence.get("shapeName", "Unnamed LGA"),
            "state_name": evidence.get("state_name", "Unknown state"),
            "classification": "Sourced contextual geography",
            "leaf_status": "Not scored for LEAF",
            "limitation": "Boundary supports geographic navigation only. It is not a school-need or allocation score.",
        })

    (OUT / "nigeria_lga_boundaries.geojson").write_text(
        json.dumps(boundaries, separators=(",", ":")), encoding="utf-8"
    )

    anchors = []
    with facilities_path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("kind") != "education":
                continue
            try:
                latitude, longitude = float(row["latitude"]), float(row["longitude"])
            except (KeyError, TypeError, ValueError):
                continue
            anchors.append({
                "site_id": row.get("site_id", ""),
                "name": row.get("name", "Unnamed facility"),
                "latitude": latitude,
                "longitude": longitude,
                "shapeID": row.get("shapeID", ""),
                "shapeName": row.get("shapeName", ""),
                "facility_type": row.get("facility_type", ""),
                "source": "HOTOSM Nigeria Education Facilities Extract",
                "classification": "Sourced contextual anchor",
                "limitation": "Crowdsourced education location. Not a verified school registry, enrolment record, inventory, or beneficiary list.",
            })
    (OUT / "nigeria_education_anchors.json").write_text(
        json.dumps(anchors, separators=(",", ":")), encoding="utf-8"
    )

    source_catalog = read_json(catalog_path)
    allowed = {"geoboundaries-adm2-nga", "hotosm-nga-education"}
    sources = [source for source in source_catalog.get("sources", []) if source.get("source_id") in allowed]
    lineage = {
        "artifact_version": "1.0",
        "imported_from": "Local DSN Bootcamp Hackathon workspace",
        "boundary_features": len(boundaries.get("features", [])),
        "education_anchor_count": len(anchors),
        "use": "Contextual navigation and inspection only",
        "prohibited": [
            "Do not use as an education need score.",
            "Do not use as verified school registry, inventory, enrolment, or allocation eligibility.",
            "Do not combine with illustrative LEAF scenario coordinates to make a real-world claim.",
        ],
        "sources": sources,
    }
    (OUT / "dsn_geospatial_lineage.json").write_text(json.dumps(lineage, indent=2), encoding="utf-8")
    print(f"Prepared {len(boundaries.get('features', []))} LGA boundaries and {len(anchors)} education anchors in {OUT}")


if __name__ == "__main__":
    main()
