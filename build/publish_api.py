"""Load the newest complete `osai_v0` snapshot into Postgres, for the public API to serve.

The marts are built and snapshotted on Artio once a day. This copies the newest complete snapshot
into the site's Postgres, as response-ready rows (`build/api_shape.py`). It decides nothing about
the data, and it writes nothing to Artio.

## One schema per load, and one pointer

Each load goes into a new schema of its own, `osai_v0_s<day>_<id>`, which is never edited once it
is live. `osai_v0.snapshots` says which schema is current. A reader asks it first, so moving one
row moves every endpoint at once, and a load that fails anywhere before that leaves the last good
snapshot live.

The API's page cursors name a snapshot and last 24 hours, so a replaced schema stays for that long
and is dropped by a later run. Nothing here uses CASCADE: the tables are dropped by name, and if
another schema on this shared instance has come to depend on one, the drop fails and says so.

The website's own tables live in `os-ai-map`, loaded by `build/publish_neon.py`. Neither publisher
names the other's schemas.

## What it refuses to load

A snapshot that isn't marked complete, or any of whose tables has a count that doesn't match; rows
that don't add up to the recorded counts; a list of unreviewed links from a different run of the
marts than the snapshot; and any load that would bring the database near its size limit, because
the website stops when that is reached.

Environment:
    OSO_API_KEY         reads the marts
    NEON_DATABASE_URL   the database to load

Usage:
    uv run python -m build.publish_api --check   # report the snapshot and the room, load nothing
    uv run python -m build.publish_api
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tomllib
import uuid
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from build import api_shape as shape
from build.publish_neon import (
    DSN_ENV,
    LOCK_TIMEOUT,
    READ_ROLE_ENV,
    grant_sql,
    is_retryable,
    quote_ident,
    quote_schema,
    require_ssl,
    scrub,
)

ROOT = Path(__file__).resolve().parents[1]
MARTS = "currentai.osai_v0"
SNAPSHOTS = "currentai.osai_v0_snapshots"

POINTER_SCHEMA = "osai_v0"
POINTER_TABLE = "snapshots"
LOAD_SCHEMA = re.compile(r"osai_v0_s\d{8}_[0-9a-f]{8}")
# Raise when a table, a column or the shape of a body changes, so the next run reloads a snapshot
# that is already live in the old shape.
SHAPE_VERSION = 1
# The life of a page cursor, so the longest a reader can still need a replaced snapshot.
KEEP_REPLACED = timedelta(hours=24)
# The website shares this database and stops with it, so a load keeps well clear of the limit.
MAX_FILL = 0.8

Query = Callable[[str], list[dict]]


@dataclass(frozen=True)
class Table:
    columns: tuple[tuple[str, str], ...]
    indexes: tuple[str, ...] = ()
    # Columns Postgres fills in itself, so the load doesn't write them.
    generated: tuple[tuple[str, str], ...] = ()


URL_KEY = (("url_key", "TEXT GENERATED ALWAYS AS ({schema}.url_key(artifact_url)) STORED"),)

TABLES: dict[str, Table] = {
    "artifacts": Table(
        (
            ("id", "TEXT PRIMARY KEY"),
            ("artifact_type", "TEXT NOT NULL"),
            ("artifact_source", "TEXT NOT NULL"),
            ("artifact_url", "TEXT"),
            ("publisher_organization_id", "TEXT"),
            ("product_ids", "TEXT[] NOT NULL"),
            ("category_ids", "TEXT[] NOT NULL"),
            ("metric_ids", "TEXT[] NOT NULL"),
            ("body", "JSON NOT NULL"),
        ),
        ("(url_key)",),
        URL_KEY,
    ),
    "artifact_lookup": Table(
        (("artifact_url", "TEXT"), ("status", "TEXT NOT NULL"), ("body", "JSON")),
        ("(url_key)",),
        URL_KEY,
    ),
    "products": Table(
        (
            ("id", "TEXT PRIMARY KEY"),
            ("slug", "TEXT NOT NULL"),
            ("aliases", "TEXT[] NOT NULL"),
            ("category_id", "TEXT"),
            ("organization_id", "TEXT"),
            ("product_type", "TEXT"),
            ("score_status", "TEXT"),
            ("openness_class", "TEXT"),
            ("language_codes", "TEXT[] NOT NULL"),
            ("tags", "TEXT[] NOT NULL"),
            ("sort_values", "JSONB NOT NULL"),
            ("body", "JSON NOT NULL"),
            ("detail", "JSON NOT NULL"),
        ),
    ),
    "organizations": Table(
        (
            ("id", "TEXT PRIMARY KEY"),
            ("slug", "TEXT NOT NULL"),
            ("aliases", "TEXT[] NOT NULL"),
            ("organization_type", "TEXT"),
            ("country", "TEXT"),
            ("body", "JSON NOT NULL"),
            ("detail", "JSON NOT NULL"),
        ),
    ),
    "categories": Table(
        (("id", "TEXT PRIMARY KEY"), ("layer", "TEXT"), ("body", "JSON NOT NULL")),
    ),
    "signals": Table(
        (
            ("id", "TEXT PRIMARY KEY"),
            ("entity_type", "TEXT NOT NULL"),
            ("entity_id", "TEXT NOT NULL"),
            ("metric_id", "TEXT NOT NULL"),
            ("as_of_date", "DATE"),
            ("scoring_method", "TEXT"),
            ("reported_by", "TEXT"),
            ("body", "JSON NOT NULL"),
        ),
        (
            "(metric_id, as_of_date DESC NULLS LAST, id)",
            "(entity_type, entity_id, as_of_date DESC NULLS LAST, id)",
        ),
    ),
    "metrics": Table(
        (
            ("id", "TEXT PRIMARY KEY"),
            ("source", "TEXT"),
            ("entity_types", "TEXT[] NOT NULL"),
            ("body", "JSON NOT NULL"),
        ),
    ),
    "artifact_types": Table((("id", "TEXT PRIMARY KEY"), ("body", "JSON NOT NULL"))),
    "id_redirects": Table((("old_id", "TEXT PRIMARY KEY"), ("id", "TEXT NOT NULL"))),
}
# The tables a snapshot holds. The lookup of unreviewed links is the one the marts don't snapshot.
SNAPSHOT_TABLES = tuple(name for name in TABLES if name != "artifact_lookup")

# One spelling per link, so a pasted one finds its artifact: case, scheme, `www.`, a trailing
# slash, `.git`, a fragment, the short Hugging Face host, and an arXiv PDF or version all fold.
# A function of each load's schema, so the stored keys and the API's lookup can't drift apart.
URL_KEY_FUNCTION = r"""
CREATE FUNCTION {schema}.url_key(link TEXT) RETURNS TEXT LANGUAGE SQL IMMUTABLE PARALLEL SAFE AS $$
  SELECT regexp_replace(regexp_replace(regexp_replace(regexp_replace(
    lower(btrim(link)),
    '^(https?://)?(www\.)?|#.*$', '', 'g'),
    '(\.git)?/*$', ''),
    '^hf\.co/', 'huggingface.co/'),
    '^arxiv\.org/(abs|pdf)/(.+?)(v[0-9]+)?(\.pdf)?$', 'arxiv.org/abs/\2')
$$
"""

CREATE_POINTER = f"""
CREATE SCHEMA IF NOT EXISTS {POINTER_SCHEMA};
CREATE TABLE IF NOT EXISTS {POINTER_SCHEMA}.{POINTER_TABLE} (
  schema_name TEXT PRIMARY KEY,
  snapshot_id TEXT NOT NULL,
  run_day DATE NOT NULL,
  published_at TIMESTAMPTZ NOT NULL,
  release TEXT NOT NULL,
  shape_version INTEGER NOT NULL,
  marts_run_id TEXT NOT NULL,
  repo_commit TEXT,
  row_counts JSONB NOT NULL,
  loaded_at TIMESTAMPTZ NOT NULL,
  replaced_at TIMESTAMPTZ
);
CREATE UNIQUE INDEX IF NOT EXISTS one_current_snapshot
  ON {POINTER_SCHEMA}.{POINTER_TABLE} ((replaced_at IS NULL)) WHERE replaced_at IS NULL;
"""


class NotLoadable(RuntimeError):
    """The marts or the database are not in a state this may load from or into."""


def literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def cleaned(rows: Iterable[dict]) -> list[dict]:
    """Rows with pandas' missing values as None. An integer column with a gap arrives as floats."""
    return [
        {
            key: None if isinstance(value, float) and math.isnan(value) else shape.plain(value)
            for key, value in row.items()
        }
        for row in rows
    ]


# --- what to load ----------------------------------------------------------------------


def newest_snapshot(query: Query) -> dict:
    """The newest complete snapshot, refused if any of its tables is missing or miscounted."""
    found = cleaned(
        query(
            "SELECT snapshot_id, run_day, published_at, osai_v0_run_id, repo_commit "
            f"FROM {SNAPSHOTS}.snapshots WHERE complete ORDER BY run_day DESC LIMIT 1"
        )
    )
    if not found:
        raise NotLoadable("there is no complete snapshot to load")
    snapshot = found[0]
    tables = query(
        f"SELECT table_name, row_count, counts_match FROM {SNAPSHOTS}.snapshot_tables "
        f"WHERE snapshot_id = {literal(snapshot['snapshot_id'])}"
    )
    counts = {row["table_name"]: int(row["row_count"]) for row in tables if row["counts_match"]}
    if missing := sorted(set(SNAPSHOT_TABLES) - set(counts)):
        raise NotLoadable(
            f"{snapshot['snapshot_id']}: no matching row count for {', '.join(missing)}"
        )
    return snapshot | {"row_counts": {name: counts[name] for name in SNAPSHOT_TABLES}}


def check_lookup_is_from(query: Query, snapshot: dict) -> int:
    """The row count of the unreviewed-link list, refused unless the snapshot's run wrote it.

    The list is a live table, so after a rerun of the marts it describes other data than the
    snapshot does: a link could be missing from both, or be in both with different answers."""
    newest = query(
        f"SELECT run_id, output_counts FROM {MARTS}.run_record ORDER BY finished_at DESC LIMIT 1"
    )
    if not newest or newest[0]["run_id"] != snapshot["osai_v0_run_id"]:
        ran = newest[0]["run_id"] if newest else "none"
        raise NotLoadable(
            f"the marts last ran as {ran!r}, and {snapshot['snapshot_id']} is from "
            f"{snapshot['osai_v0_run_id']!r}"
        )
    return int(json.loads(newest[0]["output_counts"])["artifact_lookup"])


def read_marts(query: Query, snapshot: dict) -> dict[str, list[dict]]:
    """Every row the load needs, counted against what the marts recorded."""
    where = f"snapshot_id = {literal(snapshot['snapshot_id'])}"
    lookup_count = check_lookup_is_from(query, snapshot)
    expected = snapshot["row_counts"] | {"artifact_lookup": lookup_count}
    marts = {
        name: cleaned(
            query(
                f"SELECT * FROM {SNAPSHOTS}.snapshot_rows "
                f"WHERE {where} AND table_name = {literal(name)}"
            )
        )
        for name in SNAPSHOT_TABLES
    }
    marts["artifact_lookup"] = cleaned(query(f"SELECT * FROM {MARTS}.artifact_lookup"))
    check_lookup_is_from(query, snapshot)  # the marts may have rerun while this was reading
    for name, rows in marts.items():
        if len(rows) != expected[name]:
            raise NotLoadable(f"{name}: read {len(rows)} rows, and {expected[name]} were recorded")
    first = {
        row["signal_id"]: row["first_published_at"]
        for row in cleaned(
            query(f"SELECT signal_id, first_published_at FROM {SNAPSHOTS}.signal_first_published")
        )
    }
    for row in marts["signals"]:
        row["first_published_at"] = first.get(row["signal_id"])
    return marts


def shaped(marts: dict[str, list[dict]]) -> dict[str, Iterator[dict]]:
    """The rows of every table in `TABLES`, built as they are written."""
    category_of = {row["product_id"]: row["category_id"] for row in marts["products"]}
    return {
        "artifacts": (shape.artifact_row(row, category_of) for row in marts["artifacts"]),
        "artifact_lookup": map(shape.lookup_row, marts["artifact_lookup"]),
        "products": map(shape.product_row, marts["products"]),
        "organizations": map(shape.organization_row, marts["organizations"]),
        "categories": map(shape.category_row, marts["categories"]),
        "signals": map(shape.signal_row, marts["signals"]),
        "metrics": map(shape.metric_row, marts["metrics"]),
        "artifact_types": map(shape.artifact_type_row, marts["artifact_types"]),
        "id_redirects": map(shape.redirect_row, marts["id_redirects"]),
    }


# --- the database ----------------------------------------------------------------------


def room(cursor) -> tuple[int, int | None]:
    """(bytes the database uses, the host's limit in bytes, or None where it states none)."""
    cursor.execute("SELECT pg_database_size(current_database())")
    used = cursor.fetchone()[0]
    cursor.execute("SELECT current_setting('neon.max_cluster_size', true)")
    found = re.fullmatch(r"(\d+)\s*(MB|GB|TB)", cursor.fetchone()[0] or "")
    if not found or found[1] == "0":
        return used, None
    return used, int(found[1]) * {"MB": 2**20, "GB": 2**30, "TB": 2**40}[found[2]]


def describe_room(used: int, limit: int | None) -> str:
    cap = f"of {limit / 2**20:,.0f} MB" if limit else "with no limit stated"
    return f"the database holds {used / 2**20:,.0f} MB {cap}"


def check_room(cursor, needed: int) -> None:
    used, limit = room(cursor)
    if limit and used + needed > MAX_FILL * limit:
        raise NotLoadable(
            f"{describe_room(used, limit)}, and this load needs about {needed / 2**20:,.0f} MB. "
            f"It stays under {MAX_FILL:.0%} because the website stops when the limit is reached."
        )


def current(cursor) -> dict | None:
    """The pointer row every endpoint reads, or None before the first load."""
    cursor.execute("SELECT to_regclass(%s)", (f"{POINTER_SCHEMA}.{POINTER_TABLE}",))
    if cursor.fetchone()[0] is None:
        return None
    cursor.execute(
        "SELECT schema_name, snapshot_id, run_day, marts_run_id, shape_version, published_at "
        f"FROM {POINTER_SCHEMA}.{POINTER_TABLE} WHERE replaced_at IS NULL"
    )
    row = cursor.fetchone()
    names = ("schema_name", "snapshot_id", "run_day", "marts_run_id", "shape_version", "published_at")
    return dict(zip(names, row, strict=True)) if row else None


def drop_load(connection, schema: str) -> None:
    """Drop one load's schema by naming what is in it, so nothing outside can go with it."""
    if not LOAD_SCHEMA.fullmatch(schema):
        raise ValueError(f"not a schema this publisher made: {schema!r}")
    quoted = quote_schema(schema)
    tables = ", ".join(f"{quoted}.{quote_ident(name)}" for name in TABLES)
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(f"DROP TABLE IF EXISTS {tables} RESTRICT")
        cursor.execute(f"DROP FUNCTION IF EXISTS {quoted}.url_key(TEXT) RESTRICT")
        cursor.execute(f"DROP SCHEMA {quoted} RESTRICT")
        cursor.execute(
            f"DELETE FROM {POINTER_SCHEMA}.{POINTER_TABLE} WHERE schema_name = %s", (schema,)
        )


def reclaim(connection, now: datetime) -> list[str]:
    """Drop loads no cursor can still name, and what a failed load left behind."""
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT schema_name FROM {POINTER_SCHEMA}.{POINTER_TABLE} "
            "WHERE replaced_at IS NULL OR replaced_at > %s",
            (now - KEEP_REPLACED,),
        )
        keep = {name for (name,) in cursor.fetchall()}
        cursor.execute("SELECT nspname FROM pg_namespace ORDER BY nspname")
        stale = [n for (n,) in cursor.fetchall() if LOAD_SCHEMA.fullmatch(n) and n not in keep]
    dropped = []
    for schema in stale:
        try:
            drop_load(connection, schema)
            dropped.append(schema)
        except Exception as error:
            if not is_retryable(error):
                raise
            print(f"  {schema} is being read; the next run drops it", file=sys.stderr)
    return dropped


def build_schema(connection, schema: str, rows: dict[str, Iterator[dict]], role: str | None) -> dict:
    """Create and fill one load's schema. Returns the rows written per table."""
    quoted = quote_schema(schema)
    written = {}
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(f"CREATE SCHEMA {quoted}")
        cursor.execute(URL_KEY_FUNCTION.replace("{schema}", quoted))
        for name, table in TABLES.items():
            target = f"{quoted}.{quote_ident(name)}"
            columns = ", ".join(
                f"{quote_ident(column)} {kind.replace('{schema}', quoted)}"
                for column, kind in table.columns + table.generated
            )
            cursor.execute(f"CREATE TABLE {target} ({columns})")
            names = [column for column, _kind in table.columns]
            listed = ", ".join(quote_ident(column) for column in names)
            written[name] = 0
            with cursor.copy(f"COPY {target} ({listed}) FROM STDIN") as copy:
                for row in rows[name]:
                    copy.write_row([row[column] for column in names])
                    written[name] += 1
            for index in table.indexes:
                cursor.execute(f"CREATE INDEX ON {target} {index}")
        for statement in grant_sql(schema, role):
            cursor.execute(statement)
    with connection.cursor() as cursor:
        for name in TABLES:
            cursor.execute(f"ANALYZE {quoted}.{quote_ident(name)}")
    return written


def go_live(connection, schema: str, snapshot: dict, counts: dict, release: str, now: datetime) -> None:
    """Move the pointer. Until this commits, every reader is on the last snapshot."""
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(
            f"UPDATE {POINTER_SCHEMA}.{POINTER_TABLE} SET replaced_at = %s WHERE replaced_at IS NULL",
            (now,),
        )
        cursor.execute(
            f"INSERT INTO {POINTER_SCHEMA}.{POINTER_TABLE} (schema_name, snapshot_id, run_day, "
            "published_at, release, shape_version, marts_run_id, repo_commit, row_counts, loaded_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                schema,
                snapshot["snapshot_id"],
                snapshot["run_day"],
                snapshot["published_at"],
                release,
                SHAPE_VERSION,
                snapshot["osai_v0_run_id"],
                snapshot["repo_commit"],
                json.dumps(counts),
                now,
            ),
        )


def map_version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


# Before any load there is nothing to measure. The first snapshot took 340 MB.
FIRST_LOAD_BYTES = 400 * 2**20


def load_size(cursor, schema: str | None) -> int:
    """Bytes the live load takes, as the estimate for the next one."""
    if schema is None:
        return FIRST_LOAD_BYTES
    cursor.execute(
        "SELECT coalesce(sum(pg_total_relation_size(c.oid)), 0)::bigint FROM pg_class c "
        "JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = %s AND c.relkind = 'r'",
        (schema,),
    )
    return cursor.fetchone()[0]


def publish(
    dsn: str, query: Query, *, role: str | None = None, now: datetime | None = None
) -> dict[str, Any]:
    """Load the newest snapshot unless it is already live. Returns what happened."""
    import psycopg

    now = now or datetime.now(UTC)
    snapshot = newest_snapshot(query)
    with psycopg.connect(require_ssl(dsn), autocommit=True) as connection:
        with connection.cursor() as cursor:
            cursor.execute(f"SET lock_timeout = '{LOCK_TIMEOUT}'")
            cursor.execute(CREATE_POINTER)
            grantee = quote_ident(role) if role else "PUBLIC"
            cursor.execute(f"GRANT USAGE ON SCHEMA {POINTER_SCHEMA} TO {grantee}")
            cursor.execute(f"GRANT SELECT ON {POINTER_SCHEMA}.{POINTER_TABLE} TO {grantee}")
        dropped = reclaim(connection, now)
        with connection.cursor() as cursor:
            live = current(cursor)
            wanted = (snapshot["snapshot_id"], snapshot["osai_v0_run_id"], SHAPE_VERSION)
            if live and (live["snapshot_id"], live["marts_run_id"], live["shape_version"]) == wanted:
                return {"loaded": False, "dropped": dropped, **live}
            check_room(cursor, load_size(cursor, live and live["schema_name"]))
        marts = read_marts(query, snapshot)
        schema = f"osai_v0_s{snapshot['run_day'].replace('-', '')}_{uuid.uuid4().hex[:8]}"
        counts = build_schema(connection, schema, shaped(marts), role)
        go_live(connection, schema, snapshot, counts, map_version(), now)
        with connection.cursor() as cursor:
            size = load_size(cursor, schema)
            used, limit = room(cursor)
    return {
        "loaded": True,
        "dropped": dropped,
        "schema_name": schema,
        "snapshot_id": snapshot["snapshot_id"],
        "run_day": snapshot["run_day"],
        "row_counts": counts,
        "load_bytes": size,
        "room": describe_room(used, limit),
    }


def check(dsn: str, query: Query) -> None:
    """Say what a load would do, from reads alone."""
    import psycopg

    snapshot = newest_snapshot(query)
    print(f"newest complete snapshot: {snapshot['snapshot_id']}, {snapshot['row_counts']}")
    print(f"unreviewed and rejected links: {check_lookup_is_from(query, snapshot)}")
    with psycopg.connect(require_ssl(dsn), autocommit=True) as connection, connection.cursor() as cursor:
        cursor.execute("SET default_transaction_read_only = on")
        live = current(cursor)
        print(f"live: {live['snapshot_id'] if live else 'nothing yet'}")
        print(describe_room(*room(cursor)))
        check_room(cursor, load_size(cursor, live and live["schema_name"]))


def main() -> int:
    from build.warehouse import query

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="report, and load nothing")
    parser.add_argument(
        "--require-today", action="store_true", help="fail if today's snapshot isn't live afterward"
    )
    args = parser.parse_args()
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        print(f"{DSN_ENV} is not set; there is no database to load", file=sys.stderr)
        return 2
    try:
        if args.check:
            check(dsn, query)
            return 0
        done = publish(dsn, query, role=os.environ.get(READ_ROLE_ENV) or None)
    except Exception as error:  # noqa: BLE001 - the driver quotes the host, so print it scrubbed
        print(f"not loaded: {scrub(str(error), dsn)}", file=sys.stderr)
        return 1
    for schema in done["dropped"]:
        print(f"dropped {schema}")
    if done["loaded"]:
        print(f"{done['snapshot_id']} is live in {done['schema_name']}: {done['row_counts']}")
        print(f"this load takes {done['load_bytes'] / 2**20:,.0f} MB; {done['room']}")
    else:
        print(f"{done['snapshot_id']} is already live")
    today = datetime.now(UTC).date().isoformat()
    if args.require_today and str(done["run_day"]) != today:
        print(f"no snapshot for {today}; the API still serves {done['run_day']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
