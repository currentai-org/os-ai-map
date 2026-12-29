"""Read back what a Neon publish actually landed, as a markdown report.

The verification half of `build/publish_neon.py`. A publish that returns 0 has swapped a
schema into place; this connects independently and asks the database what is there — every
table in the schema with its row count, and the `publish_runs` log. Written for
`$GITHUB_STEP_SUMMARY`, so the output is markdown and carries no part of the DSN.

Row counts come through `query_to_xml`, which runs a real `count(*)` per table inside one
statement. The alternative, `pg_class.reltuples`, is an estimate maintained by ANALYZE and
reads as `-1` on a table that has just been created — precisely the state every table is in
after a swap.

That query contains Postgres's own `format('... %I.%I', ...)`, and `%` is also psycopg's
client-side placeholder marker. psycopg scans the whole query for placeholders whenever
parameters are passed, and rejects `%I` before the statement ever leaves the process — which
is how the first CI run of this module failed. Doubling it to `%%I` would work, but only while
parameters keep being passed: drop them and psycopg stops unescaping, so `%%I` reaches
Postgres and `format()` reads it as a literal `%` followed by `I`. So the schema is composed
into the query as a literal with `psycopg.sql` and no parameters are passed at all. With
`params=None` psycopg does not scan for placeholders, so `%I` reaches the server as written.

That holds only as long as no caller passes parameters. `counts_sql` and `constraints_sql`
compose the one value each query needs, so there is nothing left to parameterize — but adding
a `params` argument at either `execute` below would reintroduce the failure, and no test pins
that property of the call site.

Environment:
    NEON_DATABASE_URL   required

Usage:
    uv run python -m build.neon_status                 # markdown to stdout
    uv run python -m build.neon_status >> "$GITHUB_STEP_SUMMARY"
    uv run python -m build.neon_status --require-daily # exit 1 if the day has no publish
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, date, datetime, timedelta

from build.publish_neon import (
    DEFAULT_SCHEMA,
    DSN_ENV,
    RUN_TABLE,
    quote_schema,
    require_ssl,
    scrub,
)

# `{schema}` is filled by `counts_sql`, not by a query parameter. See the module docstring:
# the `%I` below is Postgres's, and passing parameters would make psycopg claim it.
COUNTS_SQL = """
SELECT table_name,
       (xpath('/row/c/text()',
              query_to_xml(
                  format('select count(*) as c from %I.%I', table_schema, table_name),
                  false, true, '')))[1]::text::int AS rows
FROM information_schema.tables
WHERE table_schema = {schema}
ORDER BY 1
"""

RUNS_SQL = """
SELECT run_id, published_at, schema_version, built_at, released_at, version,
       source_git_sha, declaration_version_id, table_count, row_counts
FROM {schema}.{table}
ORDER BY published_at DESC
"""

# Constraints as the database actually holds them, not as the DDL asked for them. The map
# group's keys and foreign keys are the load's integrity gate, so a swap that quietly created
# tables without them is the thing worth catching — and `information_schema` is the reader's
# own view of it. CHECK is excluded: Postgres materializes one per NOT NULL column, which
# would swamp the count with something already visible in the column list.
CONSTRAINTS_SQL = """
SELECT constraint_type, count(*) AS n
FROM information_schema.table_constraints
WHERE constraint_schema = {schema}
  AND constraint_type <> 'CHECK'
GROUP BY constraint_type
ORDER BY 1
"""


def constraints_sql(schema: str):
    """The per-type constraint tally, with the schema composed in as a literal."""
    from psycopg import sql

    return sql.SQL(CONSTRAINTS_SQL).format(schema=sql.Literal(schema))


def counts_sql(schema: str):
    """The per-table `count(*)` query with the schema composed in as a literal.

    A literal rather than a parameter, so the statement carries no placeholders and psycopg
    leaves Postgres's `%I` alone. `sql.Literal` quotes and escapes the value, so this is not
    string interpolation into SQL.
    """
    from psycopg import sql

    return sql.SQL(COUNTS_SQL).format(schema=sql.Literal(schema))


def report(dsn: str, schema: str) -> str:
    import psycopg

    lines: list[str] = []
    with psycopg.connect(require_ssl(dsn)) as connection, connection.cursor() as cursor:
        cursor.execute(counts_sql(schema))
        rows = cursor.fetchall()
        lines.append(f"### `{schema}` tables after the load\n")
        lines.append("| table | rows |")
        lines.append("|---|---:|")
        for name, count in rows:
            lines.append(f"| `{name}` | {count:,} |")
        total = sum(count for name, count in rows if name != RUN_TABLE)
        lines.append(f"\n{len(rows)} tables, {total:,} rows outside `{RUN_TABLE}`.\n")

        cursor.execute(constraints_sql(schema))
        constraints = cursor.fetchall()
        total_constraints = sum(n for _type, n in constraints)
        lines.append(f"### Constraints in `{schema}` — {total_constraints} total\n")
        lines.append("| constraint | count |")
        lines.append("|---|---:|")
        for constraint_type, count in constraints:
            lines.append(f"| {constraint_type} | {count} |")
        lines.append("")

        cursor.execute(RUNS_SQL.format(schema=quote_schema(schema), table=f'"{RUN_TABLE}"'))
        runs = cursor.fetchall()
        lines.append(f"### `{schema}.{RUN_TABLE}` — {len(runs)} row(s), newest first\n")
        lines.append(
            "| published_at | run_id | schema_version | built_at | released_at | version "
            "| source_git_sha | tables |"
        )
        lines.append("|---|---|---:|---|---|---|---|---:|")
        for row in runs:
            (
                run_id,
                published_at,
                schema_version,
                built_at,
                released_at,
                version,
                git_sha,
                _version_id,
                table_count,
                _counts,
            ) = row
            lines.append(
                f"| {published_at:%Y-%m-%d %H:%M:%SZ} | `{run_id[:12]}` | {schema_version} "
                f"| {built_at or '-'} | {released_at or '-'} | {version or '-'} "
                f"| `{(git_sha or '-')[:12]}` | {table_count} |"
            )
    return "\n".join(lines) + "\n"


def day_owed(now: datetime) -> date:
    """The latest UTC date that should have a publish by `now`.

    The check runs in the evening, and scheduled runs start hours late, so one that slips past
    midnight still answers for the day it was meant to. Before noon the day owed is yesterday.
    """
    return (now.astimezone(UTC) - timedelta(hours=12)).date()


def missed_day(newest: datetime | None, now: datetime) -> str | None:
    """Why the daily publish counts as missed, or None when it does not."""
    owed = day_owed(now)
    if newest is None:
        return f"no publish is recorded; one was owed on {owed}"
    if newest.astimezone(UTC).date() < owed:
        return f"the last publish was {newest.astimezone(UTC):%Y-%m-%d %H:%M}Z; one was owed on {owed}"
    return None


def newest_publish(dsn: str, schema: str) -> datetime | None:
    import psycopg

    with psycopg.connect(require_ssl(dsn)) as connection, connection.cursor() as cursor:
        cursor.execute(f'SELECT max(published_at) FROM {quote_schema(schema)}."{RUN_TABLE}"')
        return cursor.fetchone()[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn-env", default=DSN_ENV)
    parser.add_argument("--schema", default=DEFAULT_SCHEMA)
    parser.add_argument(
        "--require-daily",
        action="store_true",
        help="print no report; exit 1 when the newest publish predates the day it was owed",
    )
    args = parser.parse_args()

    dsn = os.environ.get(args.dsn_env)
    if not dsn:
        print(f"{args.dsn_env} is not set; nothing to read", file=sys.stderr)
        return 2
    try:
        if args.require_daily:
            newest = newest_publish(dsn, args.schema)
            missed = missed_day(newest, datetime.now(UTC))
            if missed:
                print(f"daily publish missed: {missed}", file=sys.stderr)
                return 1
            print(f"published {newest.astimezone(UTC):%Y-%m-%d %H:%M}Z")
            return 0
        sys.stdout.write(report(dsn, args.schema))
    except Exception as error:  # noqa: BLE001 - scrubbed; the driver quotes the host
        print(f"could not read the schema back: {scrub(str(error), dsn)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
