"""Turn rows from the `osai_v0` marts into the rows the public API serves.

Pure functions, no connection. Each `*_row` takes one mart row (JSON columns still text, as the
warehouse returns them) and gives the columns of one table in `build/publish_api.py`: a few to
filter and sort on, and the finished response object as `body` (plus `detail`, where the
single-record path says more). The website only filters, pages and wraps what is built here, so a
field of the API is added, renamed or dropped in this file and nowhere else.

Three rules the marts don't apply, because they are about what the public contract says:

- Evidence is listed as `{"type", ...}`, and the bookkeeping the marts carry on each entry
  (hashes, admission flags, claim checks) stays out. Evidence belongs to scores, so `based_on`
  is null on every other signal.
- A rules version the marts only hold a stand-in for is null. Those strings say that no version
  was published, and a client would read one as a version.
- A whole number is written as one: the warehouse returns every number as a double.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

Row = Mapping[str, Any]

SCORE_METRICS = frozenset({"openness", "adoption", "capability", "overall_score"})
NO_RULES_VERSION = frozenset({"openness/none_published", "capability/unpublished"})
# The name the metrics list uses for the map itself, and the name the API gives it.
SOURCE_NAMES = {"os_ai_map_repo": "gap_map"}

# Who ran a benchmark. The marts name the source of every other signal here too, which the metric's
# own `source` already says.
BENCHMARK_REPORTERS = frozenset({"independent", "maker"})

AXIS_LIST_FIELDS = {
    "openness": ("score", "class", "confidence", "last_verified", "revision_id", "rules_version"),
    "adoption": (
        "score", "reach", "signal_type", "confidence", "last_verified", "revision_id", "rules_version",
    ),
    "capability": ("score", "basis", "confidence", "last_verified", "revision_id", "rules_version"),
}
AXIS_DETAIL_FIELDS = {"openness": ("components",), "adoption": (), "capability": ("value",)}


def plain(value: Any) -> Any:
    """`value` with every whole float written as an integer, at any depth."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {key: plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [plain(item) for item in value]
    return value


def parsed(text: str | None, empty: Any = None) -> Any:
    """A JSON column's value, or `empty` where the mart has none."""
    return empty if text in (None, "") else plain(json.loads(text))


def dumped(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def rules_version(value: str | None) -> str | None:
    return None if value in NO_RULES_VERSION else value


def evidence(entry: Row) -> dict[str, Any]:
    """One `based_on` entry as the API states it. An unknown kind is refused: its fields haven't
    been read by anyone deciding what is public."""
    kind = entry["kind"]
    if kind == "signal":
        return {"type": "signal", "id": entry["signal_id"], "role": entry.get("role")}
    if kind == "cited_source":
        source = entry["source"]
        return {
            "type": "cited_source",
            "url": source.get("url"),
            "shows": source.get("shows"),
            "accessed_date": source.get("accessed"),
        }
    if kind == "measurement":
        measured = entry["measurement"]
        return {
            "type": "measurement",
            "id": entry.get("signal_id"),
            "url": measured.get("url"),
            "as_of_date": measured.get("measurement_as_of"),
            "value": number(measured.get("raw_value")),
        }
    if kind == "compared_with":
        return {
            "type": "product",
            "id": entry["product"],
            "relation": entry.get("relation"),
            "signal_id": entry.get("signal_id"),
        }
    if kind == "decision":
        return {
            "type": "decision",
            "id": entry.get("decision_ref"),
            "status": entry.get("decision_status"),
        }
    if kind == "category_weight":
        return {"type": "category_weight", "role": entry.get("role"), "value": entry.get("value")}
    raise ValueError(f"based_on has a kind the API doesn't describe: {kind!r}")


def number(text: Any) -> Any:
    """A number the marts stored as text ("2.6015633E7"), or the value unchanged if it isn't one."""
    if not isinstance(text, str):
        return plain(text)
    try:
        return plain(float(text))
    except ValueError:
        return text


def based_on(entries: Iterable[Row] | None) -> list[dict[str, Any]]:
    return [evidence(entry) for entry in entries or ()]


def axis(name: str, text: str | None) -> tuple[dict | None, dict | None]:
    """(list form, single-record form) of one score."""
    value = parsed(text)
    if value is None:
        return None, None
    value["rules_version"] = rules_version(value.get("rules_version"))
    short = {field: value.get(field) for field in AXIS_LIST_FIELDS[name]}
    full = short | {field: value.get(field) for field in AXIS_DETAIL_FIELDS[name]}
    full |= {
        "note": value.get("note"),
        "based_on": based_on(value.get("based_on")),
        "sources": value.get("sources") or [],
    }
    return short, full


def end_of_life(value: Row | None) -> dict[str, Any] | None:
    """When a product ends or ended. `date` is null where its source gives no exact day."""
    if value is None:
        return None
    return {
        "date": value.get("end_date"),
        "status": value.get("status"),
        "source_url": value.get("ended_source_url") or value.get("source_url"),
    }


def product_row(row: Row) -> dict[str, Any]:
    axes = {name: axis(name, row[name]) for name in AXIS_LIST_FIELDS}
    signals = parsed(row["latest_signals"], {})
    body = {
        "product_id": row["product_id"],
        "slug": row["slug"],
        "aliases": parsed(row["aliases"], []),
        "name": row["name"],
        "description": row["description"],
        "product_type": row["product_type"],
        "category_id": row["category_id"],
        "organization_id": row["organization_id"],
        "organizations": parsed(row["organizations"], []),
        "artifact_ids": parsed(row["artifact_ids"], []),
        "main_artifact_id": row["main_artifact_id"],
        "checklist_id": row["checklist_id"],
        "language_codes": parsed(row["language_codes"], []),
        "tags": parsed(row["tags"], []),
        "score_status": row["score_status"],
        "scoring_method": row["scoring_method"],
        **{name: short for name, (short, _full) in axes.items()},
        "overall_score": plain(row["overall_score"]),
        "tier": row["tier"],
        "latest_signals": signals,
        "end_of_life": end_of_life(parsed(row["end_of_life"])),
    }
    detail = body | {name: full for name, (_short, full) in axes.items()}
    detail |= {"lineage": parsed(row["lineage"], []), "version_note": row["version_note"]}
    scores = {name: short["score"] for name, (short, _full) in axes.items() if short}
    return {
        "id": row["product_id"],
        "slug": row["slug"],
        "aliases": body["aliases"],
        "category_id": row["category_id"],
        "organization_id": row["organization_id"],
        "product_type": row["product_type"],
        "score_status": row["score_status"],
        "openness_class": (body["openness"] or {}).get("class"),
        "language_codes": body["language_codes"],
        "tags": body["tags"],
        # Everything `sort` accepts, by name: the scores and the metrics that are numbers.
        "sort_values": dumped(
            {
                metric: reading["value"]
                for metric, reading in signals.items()
                if isinstance(reading["value"], (int, float)) and not isinstance(reading["value"], bool)
            }
            | {name: score for name, score in scores.items() if score is not None}
            | ({"overall_score": body["overall_score"]} if body["overall_score"] is not None else {})
        ),
        "body": dumped(body),
        "detail": dumped(detail),
    }


def artifact_row(row: Row, category_of: Mapping[str, str | None]) -> dict[str, Any]:
    products = parsed(row["product_ids"], [])
    signals = parsed(row["latest_signals"], {})
    return {
        "id": row["artifact_id"],
        "artifact_type": row["artifact_type"],
        "artifact_source": row["artifact_source"],
        "artifact_url": row["artifact_url"],
        "publisher_organization_id": row["publisher_organization_id"],
        "product_ids": products,
        "category_ids": sorted({category_of[p] for p in products if category_of.get(p)}),
        "metric_ids": sorted(signals),
        "body": dumped(
            {
                "artifact_id": row["artifact_id"],
                "artifact_type": row["artifact_type"],
                "artifact_source": row["artifact_source"],
                "artifact_url": row["artifact_url"],
                "name": row["name"],
                "release_date": row["release_date"],
                "publisher_organization_id": row["publisher_organization_id"],
                "product_id": row["product_id"],
                "product_ids": products,
                "listing_status": row["listing_status"],
                "latest_signals": signals,
            }
        ),
    }


def lookup_row(row: Row) -> dict[str, Any]:
    """An artifact only an exact link finds. One a person or the limits rejected carries nothing
    but its status."""
    reviewed_out = row["status"] == "excluded"
    return {
        "artifact_url": row["artifact_url"],
        "status": row["status"],
        "body": None
        if reviewed_out
        else dumped(
            {
                "artifact_id": row["artifact_id"],
                "artifact_type": row["artifact_type"],
                "artifact_source": row["artifact_source"],
                "artifact_url": row["artifact_url"],
                "name": row["name"],
                "release_date": None,
                "publisher_organization_id": None,
                "product_id": None,
                "product_ids": [],
                "listing_status": row["status"],
                "latest_signals": parsed(row["latest_signals"], {}),
            }
        ),
    }


def organization_row(row: Row) -> dict[str, Any]:
    body = {
        "organization_id": row["organization_id"],
        "slug": row["slug"],
        "aliases": parsed(row["aliases"], []),
        "name": row["name"],
        "organization_type": row["organization_type"],
        "homepage_url": row["homepage_url"],
        "country": row["country"],
        "account_urls": parsed(row["account_urls"], []),
        "product_count": row["product_count"],
    }
    return {
        "id": row["organization_id"],
        "slug": row["slug"],
        "aliases": body["aliases"],
        "organization_type": row["organization_type"],
        "country": row["country"],
        "body": dumped(body),
        "detail": dumped(body | {"products": parsed(row["products"], [])}),
    }


def category_row(row: Row) -> dict[str, Any]:
    stage = parsed(row["stage"])
    assessment = parsed(row["assessment"])
    if assessment:
        assessment["rules_version"] = rules_version(assessment.get("rules_version"))
    return {
        "id": row["category_id"],
        "layer": row["layer"],
        "body": dumped(
            {
                "category_id": row["category_id"],
                "name": row["name"],
                "description": row["description"],
                "layer": row["layer"],
                "group": row["group"],
                "sort_order": row["sort_order"],
                "stage": {"number": stage["stage"], "name": stage["name"]} if stage else None,
                "gaps": parsed(row["gaps"], []),
                "assessment": assessment,
                "weights": parsed(row["weights"]),
                "preferred_signals": parsed(
                    row["preferred_signals"], {"adoption": [], "capability": []}
                ),
                "product_count": row["product_count"],
                "products_with_any_score": row["products_with_any_score"],
                "products_with_all_scores": row["products_with_all_scores"],
                "products_without_artifacts": row["products_without_artifacts"],
            }
        ),
    }


def signal_row(row: Row) -> dict[str, Any]:
    is_score = row["metric_id"] in SCORE_METRICS
    found = based_on(parsed(row["based_on"], [])) if is_score else []
    reporter = row["reported_by"] if row["reported_by"] in BENCHMARK_REPORTERS else None
    return {
        "id": row["signal_id"],
        "entity_type": row["entity_type"],
        "entity_id": row["entity_id"],
        "metric_id": row["metric_id"],
        "as_of_date": row["as_of_date"],
        "scoring_method": row["scoring_method"],
        "reported_by": reporter,
        "body": dumped(
            {
                "signal_id": row["signal_id"],
                "entity_type": row["entity_type"],
                "entity_id": row["entity_id"],
                "metric_id": row["metric_id"],
                "as_of_date": row["as_of_date"],
                "first_published_at": utc(row["first_published_at"]),
                "value": plain(row["value"]),
                "value_text": row["value_text"],
                "scoring_method": row["scoring_method"],
                "revision_id": row["revision_id"],
                "rules_version": rules_version(row["rules_version"]),
                "based_on": found or None,
                "settings": None if row["settings"] in (None, "", "{}") else row["settings"],
                "reported_by": reporter,
                "evaluator": row["evaluator"],
                "source_url": row["source_url"],
            }
        ),
    }


def metric_row(row: Row) -> dict[str, Any]:
    source = SOURCE_NAMES.get(row["source"], row["source"])
    entity_types = parsed(row["entity_types"], [])
    return {
        "id": row["metric_id"],
        "source": source,
        "entity_types": entity_types,
        "body": dumped(
            {
                "metric_id": row["metric_id"],
                "name": row["name"],
                "description": row["description"],
                "source": source,
                "unit": row["unit"],
                "aggregation": row["aggregation"],
                "entity_types": entity_types,
                "product_rollup": row["product_rollup"],
                "higher_is_better": row["higher_is_better"],
                "attribution": row["attribution"],
                "license_url": row["license_url"],
            }
        ),
    }


def artifact_type_row(row: Row) -> dict[str, Any]:
    return {
        "id": row["artifact_type"],
        "body": dumped(
            {
                "artifact_type": row["artifact_type"],
                "name": row["name"],
                "description": row["description"],
                "sources": parsed(row["sources"], []),
                "metric_ids": parsed(row["metric_ids"], []),
                "artifact_count": row["artifact_count"],
            }
        ),
    }


def redirect_row(row: Row) -> dict[str, Any]:
    return {"old_id": row["old_artifact_id"], "id": row["current_artifact_id"]}


def utc(text: str | None) -> str | None:
    """A warehouse timestamp ("2026-12-31 13:55:58.972000 UTC" or "+00:00") as the API writes it."""
    if text is None:
        return None
    day, clock = text.replace("T", " ").split(" ")[:2]
    return f"{day}T{clock.split('+')[0].split('.')[0].rstrip('Z')}Z"
