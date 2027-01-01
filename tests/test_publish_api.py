"""The public API's load: what it refuses, what a reader sees while it runs, and what it leaves alone.

The load runs against a real Postgres, with a stand-in for the warehouse that answers from rows in
the marts' own shape."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

import pytest

from build import api_shape, publish_api
from build.publish_api import NotLoadable, publish

NOON = datetime(2027, 1, 2, 16, 30, tzinfo=UTC)
LATEST = '{"github_stars":{"as_of_date":"2026-12-27","value":300.0}}'


def axis(**extra) -> str:
    return json.dumps(
        {
            "score": 3.0, "confidence": "high", "last_verified": "2026-12-11", "revision_id": "rev_1",
            "note": "why", "sources": [{"url": "https://x.org", "shows": "it", "accessed_date": "2026-12-11"}],
            "based_on": [
                {"kind": "signal", "signal_id": "sig_2", "role": "adoption_measurement"},
                {
                    "kind": "cited_source",
                    "source": {"url": "https://x.org", "shows": "it", "accessed": "2026-12-11",
                               "admitted": "true", "content_sha256": "abc", "claims": None},
                },
            ],
            **extra,
        }
    )


def signal(key: str, entity: str, metric: str, value: float, **extra) -> dict:
    return {
        "signal_id": key, "entity_type": "artifact", "entity_id": entity, "metric_id": metric,
        "as_of_date": "2026-12-27", "value": value, "value_text": None, "scoring_method": None,
        "revision_id": None, "rules_version": None, "settings": "{}", "reported_by": "github",
        "evaluator": None, "source_url": None,
        "based_on": '[{"kind":"screening_reading","list":"internal.table"}]', **extra,
    }


def artifact(key: str, kind: str, source: str, url: str, products: list[str], **extra) -> dict:
    return {
        "artifact_id": key, "artifact_type": kind, "artifact_source": source, "artifact_url": url,
        "name": url.split("/", 3)[-1], "release_date": None, "publisher_organization_id": None,
        "product_id": products[0] if products else None, "product_ids": json.dumps(products),
        "listing_status": "on_map" if products else "discovered", "latest_signals": LATEST, **extra,
    }


def product(key: str, artifacts: list[str], **extra) -> dict:
    return {
        "product_id": key, "slug": key, "aliases": "[]", "name": key.title(), "description": "d",
        "product_type": "software", "category_id": "storage", "organization_id": "acme",
        "organizations": "[]", "artifact_ids": json.dumps(artifacts), "main_artifact_id": None,
        "checklist_id": None, "language_codes": None, "tags": None, "score_status": "scored",
        "scoring_method": "gap_map_v1", "overall_score": 3.4, "tier": None, "latest_signals": LATEST,
        "openness": axis(**{"class": "open_source", "components": [], "rules_version": "openness/none_published"}),
        "adoption": axis(reach=">10M", signal_type="usage_volume", rules_version="adoption/3"),
        "capability": None, "end_of_life": None, "lineage": "[]", "version_note": None, **extra,
    }


def marts() -> dict[str, list[dict]]:
    return {
        "artifacts": [
            artifact("art_1", "repo", "github", "https://github.com/Acme/Tool", ["tool"]),
            artifact("art_2", "repo", "github", "https://github.com/acme/found", []),
        ],
        "products": [product("tool", ["art_1"]), product("bare", [])],
        "organizations": [
            {
                "organization_id": "acme", "slug": "acme", "aliases": '["old-acme"]', "name": "Acme",
                "organization_type": "company", "homepage_url": None, "country": None,
                "account_urls": "[]", "product_count": 2.0,
                "products": '[{"product_id":"tool","role":"owner","start_date":null,"end_date":null}]',
            }
        ],
        "categories": [
            {
                "category_id": "storage", "name": "Storage", "description": "d", "layer": "infra",
                "group": "data", "sort_order": 1.0, "stage": '{"name":"Viable Alternatives","stage":3}',
                "gaps": '["adoption"]', "weights": '{"adoption":0.6,"capability":0.4}',
                "assessment": '{"note":"n","revision_id":null,"rules_version":null}',
                "preferred_signals": None, "product_count": 2.0, "products_with_any_score": 2.0,
                "products_with_all_scores": 0.0, "products_without_artifacts": 1.0,
            }
        ],
        "metrics": [
            {
                "metric_id": "openness", "name": "Openness", "description": "d", "source": "os_ai_map_repo",
                "unit": "score 1-5", "aggregation": "score", "entity_types": '["product"]',
                "product_rollup": None, "higher_is_better": True, "attribution": None, "license_url": None,
            }
        ],
        "artifact_types": [
            {
                "artifact_type": "repo", "name": "Repository", "description": "d",
                "sources": '[{"artifact_source":"github","url_format":null}]',
                "metric_ids": '["github_stars"]', "artifact_count": 2.0,
            }
        ],
        "id_redirects": [{"old_artifact_id": "art_0", "current_artifact_id": "art_1"}],
        "signals": [
            signal("sig_1", "art_1", "github_stars", 300.0),
            signal(
                "sig_2", "tool", "openness", 3.0, entity_type="product", value_text="open_source",
                scoring_method="gap_map_v1", reported_by="os_ai_map_repo",
                based_on=json.dumps(json.loads(axis())["based_on"]),
            ),
        ],
        "artifact_lookup": [
            {
                "artifact_id": "art_8", "status": "not_reviewed", "artifact_type": "repo",
                "artifact_source": "github", "artifact_url": "https://github.com/some/small",
                "name": "some/small", "latest_signals": LATEST,
            },
            {
                "artifact_id": "art_9", "status": "excluded", "artifact_type": None,
                "artifact_source": None, "artifact_url": "https://github.com/some/rejected",
                "name": None, "latest_signals": None,
            },
        ],
    }


class Warehouse:
    """Answers the loader's queries from one day's marts."""

    def __init__(self, tables=None, day="2027-01-02"):
        self.tables = tables or marts()
        self.day = day
        self.run = self.lookup_run = f"osai_v0:{day}"
        self.counts = {name: len(rows) for name, rows in self.tables.items()}
        self.mismatched: set[str] = set()

    def __call__(self, sql: str) -> list[dict]:
        if "snapshot_tables" in sql:
            return [
                {"table_name": name, "row_count": n, "counts_match": name not in self.mismatched}
                for name, n in self.counts.items() if name != "artifact_lookup"
            ]
        if ".snapshots " in sql:
            return [
                {
                    "snapshot_id": f"snap_{self.day}", "run_day": self.day, "repo_commit": "c0ffee",
                    "published_at": f"{self.day} 12:51:44.776000+00:00", "osai_v0_run_id": self.run,
                }
            ]
        if "run_record" in sql:
            counts = json.dumps({"artifact_lookup": self.counts["artifact_lookup"]})
            return [{"run_id": self.lookup_run, "output_counts": counts}]
        if "signal_first_published" in sql:
            return [
                {"signal_id": "sig_1", "first_published_at": "2027-01-01 12:51:44.776000+00:00"},
                {"signal_id": "sig_2", "first_published_at": float("nan")},
            ]
        if "artifact_lookup" in sql:
            return self.tables["artifact_lookup"]
        return self.tables[re.search(r"table_name = '(\w+)'", sql)[1]]


@pytest.fixture
def db(dsn):
    """The shared server, with none of this publisher's schemas on it."""
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as connection:
        for (name,) in connection.execute(
            "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'osai%' OR nspname = 'os-ai-map'"
        ).fetchall():
            connection.execute(f'DROP SCHEMA "{name}" CASCADE')
        yield connection


def bodies(db, schema: str, table: str, column: str = "body") -> list:
    return [b for (b,) in db.execute(f"SELECT {column} FROM {schema}.{table} ORDER BY 1::text").fetchall()]


def live(db) -> tuple:
    return db.execute(
        "SELECT schema_name, snapshot_id FROM osai_v0.snapshots WHERE replaced_at IS NULL"
    ).fetchone()


def loads(db) -> list[str]:
    rows = db.execute("SELECT nspname FROM pg_namespace WHERE nspname LIKE 'osai\\_v0\\_s%'").fetchall()
    return sorted(name for (name,) in rows)


# --- what is served --------------------------------------------------------------------


def test_bookkeeping_and_stand_in_versions_stay_out_of_the_public_rows():
    row = api_shape.product_row(product("tool", ["art_1"]))
    detail, body = json.loads(row["detail"]), json.loads(row["body"])
    assert detail["openness"]["based_on"] == [
        {"type": "signal", "id": "sig_2", "role": "adoption_measurement"},
        {"type": "cited_source", "url": "https://x.org", "shows": "it", "accessed_date": "2026-12-11"},
    ]
    assert detail["openness"]["rules_version"] is None
    assert detail["adoption"]["rules_version"] == "adoption/3"
    assert "based_on" not in body["openness"] and "note" not in body["openness"]
    assert body["capability"] is None and body["tags"] == []
    assert json.loads(row["sort_values"]) == {
        "github_stars": 300, "openness": 3, "adoption": 3, "overall_score": 3.4
    }


def test_evidence_of_an_unknown_kind_is_refused_rather_than_published():
    with pytest.raises(ValueError, match="private_memo"):
        api_shape.evidence({"kind": "private_memo", "text": "x"})


def test_only_scores_carry_evidence_and_only_benchmarks_a_reporter():
    plain = json.loads(api_shape.signal_row(signal("s", "a", "github_stars", 3.0) | {"first_published_at": None})["body"])
    assert plain["based_on"] is None and plain["reported_by"] is None and plain["settings"] is None
    assert plain["value"] == 3 and isinstance(plain["value"], int)
    bench = signal("s", "a", "arena", 3.0, reported_by="independent") | {"first_published_at": None}
    assert json.loads(api_shape.signal_row(bench)["body"])["reported_by"] == "independent"


def test_a_rejected_link_is_stored_with_its_status_and_nothing_else(db, dsn):
    schema = publish(dsn, Warehouse(), now=NOON)["schema_name"]
    found = dict(db.execute(f"SELECT status, body FROM {schema}.artifact_lookup").fetchall())
    assert found["excluded"] is None
    assert found["not_reviewed"]["listing_status"] == "not_reviewed"
    listed = {b["artifact_id"] for b in bodies(db, schema, "artifacts")}
    assert listed == {"art_1", "art_2"}


def test_a_new_artifact_type_changes_rows_and_no_column_or_field(db, dsn):
    """The made-up type: a list entry, an artifact and its metric, and no change to the format."""

    def form(schema):
        columns = db.execute(
            "SELECT table_name, column_name, data_type FROM information_schema.columns "
            "WHERE table_schema = %s ORDER BY 1, 2", (schema,)
        ).fetchall()
        return columns, {
            table: {tuple(body) for body in bodies(db, schema, table)}
            for table in ("artifacts", "artifact_types", "metrics", "signals")
        }

    before = form(publish(dsn, Warehouse(), now=NOON)["schema_name"])
    tables = marts()
    tables["artifact_types"].append(
        tables["artifact_types"][0]
        | {"artifact_type": "mcp_server", "metric_ids": '["mcp_installs"]', "artifact_count": 1.0}
    )
    tables["artifacts"].append(
        artifact("art_3", "mcp_server", "mcp_registry", "https://registry.example/acme/server", ["tool"])
    )
    tables["metrics"].append(tables["metrics"][0] | {"metric_id": "mcp_installs", "source": "mcp_registry"})
    tables["signals"].append(signal("sig_3", "art_3", "mcp_installs", 12.0))
    schema = publish(dsn, Warehouse(tables, day="2027-01-03"), now=NOON + timedelta(days=1))["schema_name"]
    assert form(schema) == before
    served = db.execute(f"SELECT id FROM {schema}.artifacts WHERE artifact_type = 'mcp_server'").fetchall()
    assert served == [("art_3",)]


@pytest.mark.parametrize(
    ("pasted", "key"),
    [
        ("HTTPS://www.GitHub.com/Acme/Tool.git/", "github.com/acme/tool"),
        ("github.com/acme/tool#readme", "github.com/acme/tool"),
        ("https://hf.co/acme/model", "huggingface.co/acme/model"),
        ("https://arxiv.org/pdf/2301.00001v2.pdf", "arxiv.org/abs/2301.00001"),
        ("https://arxiv.org/abs/2301.00001", "arxiv.org/abs/2301.00001"),
    ],
)
def test_a_pasted_link_finds_the_artifact_however_it_is_written(db, dsn, pasted, key):
    schema = publish(dsn, Warehouse(), now=NOON)["schema_name"]
    assert db.execute(f"SELECT {schema}.url_key(%s)", (pasted,)).fetchone() == (key,)


# --- what is refused -------------------------------------------------------------------


def refuse_count(w):
    w.counts["signals"] += 1


def refuse_mismatch(w):
    w.mismatched.add("artifacts")


def refuse_missing(w):
    del w.counts["metrics"]


def refuse_other_run(w):
    w.lookup_run = "osai_v0:a later run"


def refuse_bad_row(w):
    w.tables["signals"][1]["based_on"] = '[{"kind":"private_memo"}]'


@pytest.mark.parametrize(
    "spoil", [refuse_count, refuse_mismatch, refuse_missing, refuse_other_run, refuse_bad_row]
)
def test_a_load_that_fails_keeps_the_last_good_snapshot_live(db, dsn, spoil):
    good = publish(dsn, Warehouse(), now=NOON)
    bad = Warehouse(day="2027-01-03")
    spoil(bad)
    with pytest.raises((NotLoadable, ValueError)):
        publish(dsn, bad, now=NOON + timedelta(days=1))
    assert live(db) == (good["schema_name"], "snap_2027-01-02")
    assert loads(db) == [good["schema_name"]]
    assert len(bodies(db, good["schema_name"], "signals")) == 2


def test_a_load_that_would_crowd_the_website_is_refused_before_anything_is_written(db, dsn, monkeypatch):
    monkeypatch.setattr(publish_api, "room", lambda cursor: (400 * 2**20, 512 * 2**20))
    with pytest.raises(NotLoadable, match="website stops"):
        publish(dsn, Warehouse(), now=NOON)
    assert loads(db) == []


# --- moving from one snapshot to the next ----------------------------------------------


def test_a_snapshot_that_is_already_live_is_not_loaded_again(db, dsn):
    first = publish(dsn, Warehouse(), now=NOON)
    again = publish(dsn, Warehouse(), now=NOON + timedelta(hours=3))
    assert first["loaded"] and not again["loaded"]
    assert loads(db) == [first["schema_name"]]


def test_a_replaced_snapshot_outlives_every_cursor_and_is_then_dropped(db, dsn):
    day = timedelta(days=1)
    first = publish(dsn, Warehouse(), now=NOON)["schema_name"]
    second = publish(dsn, Warehouse(day="2027-01-03"), now=NOON + day)["schema_name"]
    # Read for another 23 hours by a cursor handed out just before the pointer moved.
    publish(dsn, Warehouse(day="2027-01-03"), now=NOON + day + timedelta(hours=23))
    assert loads(db) == sorted([first, second])
    done = publish(dsn, Warehouse(day="2027-01-03"), now=NOON + 2 * day + timedelta(minutes=1))
    assert done["dropped"] == [first] and loads(db) == [second]
    assert live(db) == (second, "snap_2027-01-03")


def test_dropping_a_snapshot_never_takes_another_schemas_view_with_it(db, dsn):
    import psycopg

    first = publish(dsn, Warehouse(), now=NOON)["schema_name"]
    db.execute("CREATE SCHEMA osai_other")
    db.execute(f"CREATE VIEW osai_other.mine AS SELECT id FROM {first}.products")
    publish(dsn, Warehouse(day="2027-01-03"), now=NOON + timedelta(days=1))
    with pytest.raises(psycopg.errors.DependentObjectsStillExist):
        publish(dsn, Warehouse(day="2027-01-05"), now=NOON + timedelta(days=3))
    assert db.execute("SELECT count(*) FROM osai_other.mine").fetchone() == (2,)


def test_the_websites_tables_are_untouched_by_an_api_load(db, dsn):
    db.execute('CREATE SCHEMA "os-ai-map"')
    db.execute('CREATE TABLE "os-ai-map".products (id INT PRIMARY KEY)')
    db.execute('INSERT INTO "os-ai-map".products VALUES (7)')
    state = (
        "SELECT c.relname, c.oid::bigint, c.relfilenode::bigint, c.relacl::text, c.xmin::text "
        "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname NOT LIKE 'osai%' AND n.nspname NOT LIKE 'pg\\_%' ORDER BY 1"
    )
    before = db.execute(state).fetchall()
    for day in range(4):
        publish(dsn, Warehouse(day=f"2027-01-0{day + 2}"), now=NOON + timedelta(days=day, minutes=day))
        assert db.execute(state).fetchall() == before
    assert db.execute('SELECT id FROM "os-ai-map".products').fetchall() == [(7,)]


def test_a_reader_with_no_grant_of_its_own_can_read_the_live_snapshot(db, dsn):
    schema = publish(dsn, Warehouse(), now=NOON)["schema_name"]
    db.execute("DROP ROLE IF EXISTS visitor")
    db.execute("CREATE ROLE visitor")
    db.execute("SET ROLE visitor")
    try:
        assert live(db)[0] == schema
        assert db.execute(f"SELECT count(*) FROM {schema}.products").fetchone() == (2,)
        assert db.execute(f"SELECT {schema}.url_key('x')").fetchone() == ("x",)
    finally:
        db.execute("RESET ROLE")
