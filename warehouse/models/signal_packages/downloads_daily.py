# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Daily download history from the package registries this map has to fetch.

Covers npm and crates.io. PyPI is deliberately absent: `oso.pypi_downloads` already
holds every package on PyPI at day grain, so the PyPI leg of
`signal_packages.downloads` windows a table the warehouse has, and there is
nothing to fetch. There is no equivalent global dataset for npm or crates, which is
the whole reason this model exists.

Roster comes from `currentai.registry.product_artifacts`, filtered to those two
kinds — the repo's own declaration, pushed out by CI, so coverage tracks the map
rather than a hand-maintained package list. 18 artifacts across 17 products on
2026-09-13: 17 npm (`mastra` declares both `@mastra/core` and `mastra`) and one
crate (`yomo`). About 84 npm and 12 crates by 2026-12-31. One request per distinct
scoped npm name and per crate; unscoped npm names share bulk requests (below).

Grain: one row per (product, artifact_kind, package, day). `artifact_kind` uses the
registry's own vocabulary and is the discriminator `sources/signal_routing.yaml`
filters each route on, the way it already filters `signal_huggingface.hub_state`
into its model and dataset routes.

## Why a series and not a trailing total

A point read cannot tell a collapse from a step change that happened months ago,
and that defect is already filed as issue #163 against the PyPI side. `lmdeploy`
is the case: two point reads looked like a 165K -> 50K collapse, and the daily
series showed 171,750 in May, then 57,776, 54,993 and 50,402 — one step change
that had held for three months, with the earlier trailing window having simply been
measuring May. The two reads never disagreed. `llama-factory` is still in
`sources/verification_queue.yaml` for the same reason: "settling it needs the
download history rather than two point reads."

## What the two APIs actually do, measured 2026-08-14 and re-confirmed 2026-09-13

npm, `https://api.npmjs.org/downloads/range/<start>:<end>/<package>`:

  * Serves at most 18 months and **silently clips a longer request rather than
    erroring**. The 2026-09-13 run asked for 547 days and got exactly 547, starting
    2025-03-15. So a requested window is not evidence of a served window, and every
    date here comes from the response.
  * A scoped name goes through unencoded: `range/.../@mastra/core` answers, and
    percent-encoding the slash returns 404.
  * The `last-month` and `last-year` aliases lag about five days behind today and an
    explicit end date does not. That is the second reason to ask for a range: it is
    fresher, not only longer.
  * Zero is a value npm reports for a day it has no data for, and those zeros are
    inside the totals it publishes: `n8n` has two in a 30-day window, both Sundays.
    They are kept as rows, so a total depressed by a gap can be told from a total
    depressed by a fall in installs.

crates.io, `https://crates.io/api/v1/crates/<crate>/downloads`:

  * Serves **90 days and no more**. `before_date` does not page further back, so
    crates history is three months, full stop.
  * Downloads arrive per version, plus a `meta.extra_downloads` roll-up for versions
    the response does not enumerate. Both are summed; reading only
    `version_downloads` undercounts any crate old enough to have retired a version.
  * Days with no downloads are omitted rather than reported as zero, which is the
    opposite of npm's habit. A missing day here is a real zero — the 2026-09-13 run
    returned 27 rows for `yomo` inside its 90-day ceiling.
  * `/api/v1/crates/<crate>` is NOT fetched. Its `recent_downloads` covers 90 days
    while looking like a monthly figure — `yomo` reports 347 there, and its series
    sums to exactly 347 across 90 days against 96 in the trailing 30 — so banding it
    monthly would overstate the crate by 3.6x.

Both APIs are unauthenticated. crates.io asks for a descriptive User-Agent and gets
one; npm asks for nothing.

## Fetching politely, measured 2026-12-31

Until 2026-12-31 every call went out at once through `asyncio.gather` with no retry,
and npm answered most of them 429: 53 of 81 npm rows empty on 2026-12-27, 64 of 84
on 2026-12-31. Because the model is rebuilt in full, a 429 replaced a good count
with nothing. What npm does, measured with small probes:

  * The limit sits in front of api.npmjs.org (Cloudflare, body `error code: 1015`)
    and is about 20 requests in any 60 seconds: one request every 2.5 s was refused
    at the 21st, one every 5 s ran clean. A refusal blocks every request for roughly
    40-60 s, and the 429 carries `Retry-After: 0`, which is no advice at all.
  * The bulk form (`range/<period>/a,b,c`) takes unscoped names only ("scoped
    packages are not currently supported in bulk lookups"), at most 128 names and
    at most 365 days ("exceeded max days of 365 for bulk query"). Two bulk calls
    splitting the 547-day window returned the same 547 days and the same counts as
    the single form for `n8n` (7,138,667) and `mastra` (34,562,347), so unscoped
    names go in bulk, one call per 365-day slice. A name the bulk answer leaves out
    or nulls falls back to its own single request, so a 404 stays visible.

So npm is one request at a time, one start every NPM_MIN_INTERVAL_S, and crates.io
one at a time at no more than one request per second, as it asks; the two lanes run
side by side. A 429 or 5xx is retried up to MAX_ATTEMPTS times, waiting Retry-After
when it is positive and growing waits otherwise, and a 429 also slows the npm lane
for the rest of the run. Everything stops at FETCH_BUDGET_S, well inside the
platform's five-minute limit for a model that returns one frame. A package that
still fails keeps the old behaviour: one row with a null day and its real
http_status; a package the time limit never reached gets http_status 0.

The guard: if more than NPM_FAILURE_LIMIT of the distinct npm packages end on 429,
5xx or unreached, the run raises, so the last good table stays in place instead of
being replaced by a mostly empty one. A 404 is a real answer and does not count.

## Failure is a row, not an absence

Taken from `signal_github.repo_state`: an artifact that could not be read
contributes one row with a null `day` and its own `http_status`, so a 404 is visible
rather than missing. Both registries answer 404 with a JSON body for an unknown
name.

That distinction is load-bearing because the roster runs ahead of the signal between
runs, so "declared, not fetched yet" must not read the same as "fetched and gone".
The `playwright-mcp` record carried `@anthropic-ai/mcp-playwright` for weeks, which
api.npmjs.org answers 404 for, and nothing in the pipeline could say so.

Counts are raw registry requests: CI jobs, mirrors and container builds included.
Volume, not unique users. No band here — bands are declared in the repo and applied
in `signal_packages.product_adoption`.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping
from datetime import date, datetime, timedelta, timezone

import oso
import polars as pl

NPM_API = "https://api.npmjs.org"
CRATES_API = "https://crates.io/api/v1/crates"
USER_AGENT = "os-ai-map-signal-packages/1.0 (https://github.com/currentai-org/os-ai-map)"
ROSTER_SQL = (
    "SELECT product_slug, product_type, artifact_kind, artifact_id "
    'FROM "currentai"."registry"."product_artifacts" '
    "WHERE artifact_kind IN ('npm', 'crates')"
)
# 18 months is npm's own ceiling, and it clips rather than erroring, so asking for
# exactly the ceiling is how to learn where the data really starts.
NPM_HISTORY_DAYS = 547

# Pacing, retries and the guard; see "Fetching politely" above.
NPM_MIN_INTERVAL_S = 3.2  # about 19 a minute, under npm's ~20 in 60 s
NPM_MAX_INTERVAL_S = 6.0
NPM_BACKOFF_S = [20.0, 40.0, 60.0]  # npm's block lasts about 40-60 s
CRATES_MIN_INTERVAL_S = 1.1  # crates.io asks for at most one request a second
CRATES_BACKOFF_S = [2.0, 5.0, 10.0]
RETRY_AFTER_CAP_S = 60.0
MAX_ATTEMPTS = 4
FETCH_TIMEOUT_S = 20.0
FETCH_BUDGET_S = 220.0
NPM_BULK_MAX_NAMES = 128
NPM_BULK_MAX_DAYS = 365
NPM_FAILURE_LIMIT = 0.20
NOT_REACHED = 0


def _text(payload: object, key: str) -> str | None:
    if isinstance(payload, dict):
        value = payload.get(key)
        if isinstance(value, str):
            return value
    return None


def _number(payload: object, key: str) -> int | None:
    if isinstance(payload, dict):
        value = payload.get(key)
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
    return None


def _day(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _npm_series(payload: object) -> list[tuple[date, int]]:
    """npm serves one object per day, zeros included."""
    if not isinstance(payload, dict):
        return []
    rows = payload.get("downloads")
    if not isinstance(rows, list):
        return []
    out: list[tuple[date, int]] = []
    for row in rows:
        day = _day(_text(row, "day"))
        count = _number(row, "downloads")
        if day is not None and count is not None:
            out.append((day, count))
    return out


def _crates_series(payload: object) -> list[tuple[date, int]]:
    """crates.io serves per-version rows plus a roll-up, and omits empty days."""
    if not isinstance(payload, dict):
        return []
    blocks: list[object] = [payload.get("version_downloads")]
    meta = payload.get("meta")
    if isinstance(meta, dict):
        blocks.append(meta.get("extra_downloads"))

    totals: dict[date, int] = {}
    for block in blocks:
        if not isinstance(block, list):
            continue
        for row in block:
            day = _day(_text(row, "date"))
            count = _number(row, "downloads")
            if day is None or count is None:
                continue
            totals[day] = totals.get(day, 0) + count
    return sorted(totals.items())


def series_for(artifact_kind: str, payload: object) -> list[tuple[date, int]]:
    """Route the payload to its registry's parser. An unknown kind yields nothing."""
    if artifact_kind == "npm":
        return _npm_series(payload)
    if artifact_kind == "crates":
        return _crates_series(payload)
    return []


def request_url(artifact_kind: str, package: str, period: str) -> str | None:
    """The one call this artifact needs, or None if the kind is not one of ours."""
    if artifact_kind == "npm":
        return f"{NPM_API}/downloads/range/{period}/{package}"
    if artifact_kind == "crates":
        return f"{CRATES_API}/{package}/downloads"
    return None


def npm_period(today: date) -> str:
    """18 months ending yesterday: today is still accumulating."""
    end = today - timedelta(days=1)
    start = end - timedelta(days=NPM_HISTORY_DAYS - 1)
    return f"{start.isoformat()}:{end.isoformat()}"


def npm_bulk_periods(period: str) -> list[str]:
    """The same window cut into slices of at most 365 days, the bulk form's limit."""
    first, last = period.split(":")
    start, end = date.fromisoformat(first), date.fromisoformat(last)
    out: list[str] = []
    while start <= end:
        stop = min(start + timedelta(days=NPM_BULK_MAX_DAYS - 1), end)
        out.append(f"{start.isoformat()}:{stop.isoformat()}")
        start = stop + timedelta(days=1)
    return out


def _retryable(status: int) -> bool:
    return status == 429 or 500 <= status <= 599


def _retry_after(headers: object) -> float | None:
    """A positive Retry-After in seconds, or None. npm sends 0, which says nothing."""
    if not isinstance(headers, Mapping):
        return None
    value = headers.get("retry-after") or headers.get("Retry-After")
    if not isinstance(value, str):
        return None
    try:
        seconds = float(value)
    except ValueError:
        return None
    if seconds <= 0:
        return None
    return min(seconds, RETRY_AFTER_CAP_S)


def make_lane(
    context: oso.AsyncContext,
    headers: dict[str, str],
    interval: float,
    max_interval: float,
    backoff: list[float],
    deadline: float,
    stats: dict[str, int],
) -> Callable[[str], Awaitable[tuple[int, object]]]:
    """One registry's requests, one at a time, spaced, retried, under one deadline."""
    pace: dict[str, float] = {"interval": interval, "next_start": 0.0}

    async def get(url: str) -> tuple[int, object]:
        """(final status, parsed body on 200 else None). NOT_REACHED if out of time."""
        status = NOT_REACHED
        attempt = 0
        while attempt < MAX_ATTEMPTS:
            wait = max(pace["next_start"] - time.monotonic(), 0.0)
            if time.monotonic() + wait > deadline:
                return status, None
            if wait > 0:
                await asyncio.sleep(wait)
            pace["next_start"] = time.monotonic() + pace["interval"]
            attempt += 1
            stats["requests"] = stats.get("requests", 0) + 1
            try:
                response = await context.fetch(url, headers=headers, timeout=FETCH_TIMEOUT_S)
            except oso.FetchError:
                if attempt >= MAX_ATTEMPTS:
                    raise
                pause = backoff[min(attempt - 1, len(backoff) - 1)]
                pace["next_start"] = max(pace["next_start"], time.monotonic() + pause)
                stats["retries"] = stats.get("retries", 0) + 1
                continue
            status = response.status
            if not _retryable(status):
                return status, (response.json() if status == 200 else None)
            if attempt >= MAX_ATTEMPTS:
                break
            pause = _retry_after(response.headers)
            if pause is None:
                pause = backoff[min(attempt - 1, len(backoff) - 1)]
            if status == 429:
                pace["interval"] = min(pace["interval"] + 1.0, max_interval)
            pace["next_start"] = max(pace["next_start"], time.monotonic() + pause)
            stats["retries"] = stats.get("retries", 0) + 1
        return status, None

    return get


async def fetch_npm(
    lane: Callable[[str], Awaitable[tuple[int, object]]], packages: list[str], period: str
) -> dict[str, tuple[int, object]]:
    """Every npm package's (status, payload): unscoped names in bulk, the rest alone."""
    results: dict[str, tuple[int, object]] = {}
    unscoped = [name for name in packages if not name.startswith("@")]
    singles = [name for name in packages if name.startswith("@")]
    for offset in range(0, len(unscoped), NPM_BULK_MAX_NAMES):
        names = unscoped[offset : offset + NPM_BULK_MAX_NAMES]
        if len(names) < 2:  # npm answers one name in the single shape
            singles.extend(names)
            continue
        days: dict[str, list[object]] = {name: [] for name in names}
        missing: set[str] = set()
        failed: int | None = None
        for slice_period in npm_bulk_periods(period):
            status, payload = await lane(
                f"{NPM_API}/downloads/range/{slice_period}/{','.join(names)}"
            )
            if status != 200 or not isinstance(payload, dict):
                failed = status
                break
            for name in names:
                entry = payload.get(name)
                rows = entry.get("downloads") if isinstance(entry, dict) else None
                if isinstance(rows, list):
                    days[name].extend(rows)
                else:
                    missing.add(name)
        for name in names:
            if failed is not None:
                results[name] = (failed, None)
            elif name in missing:
                singles.append(name)
            else:
                results[name] = (200, {"downloads": days[name]})
    for name in singles:
        url = request_url("npm", name, period)
        if url is not None:
            results[name] = await lane(url)
    return results


async def fetch_crates(lane: Callable[[str], Awaitable[tuple[int, object]]], crates: list[str]) -> dict[str, tuple[int, object]]:
    results: dict[str, tuple[int, object]] = {}
    for name in crates:
        url = request_url("crates", name, "")
        if url is not None:
            results[name] = await lane(url)
    return results


def rows_for(
    product_slug: str,
    product_type: str,
    artifact_kind: str,
    package: str,
    payload: object,
    http_status: int,
    fetched_at: datetime,
) -> list[dict]:
    """The rows one artifact contributes: its served days, or one failure row."""
    series = series_for(artifact_kind, payload)
    if not series:
        return [
            {
                "product_slug": product_slug,
                "product_type": product_type,
                "artifact_kind": artifact_kind,
                "package": package,
                "day": None,
                "downloads": None,
                "http_status": http_status,
                "fetched_at": fetched_at,
            }
        ]
    return [
        {
            "product_slug": product_slug,
            "product_type": product_type,
            "artifact_kind": artifact_kind,
            "package": package,
            "day": day,
            "downloads": downloads,
            "http_status": http_status,
            "fetched_at": fetched_at,
        }
        for day, downloads in series
    ]


@oso.model(
    capabilities=oso.Capabilities(fetch=True),
    environment_name="Default",
    depends_on=["currentai.registry.product_artifacts"],
    external_origins=["https://api.npmjs.org", "https://crates.io"],
    # Declared so this model is schema-deterministic rather than a boundary sink:
    # signal_packages.downloads reads it from inside the same dataset, and without
    # this the whole chain resolves non-deterministic and nothing downstream of it
    # can be released. Order and types must match the returned frame exactly.
    columns=[
        oso.Column(name="product_slug", type="varchar"),
        oso.Column(name="product_type", type="varchar"),
        oso.Column(name="artifact_kind", type="varchar"),
        oso.Column(name="package", type="varchar"),
        oso.Column(name="day", type="date"),
        oso.Column(name="downloads", type="bigint"),
        oso.Column(name="http_status", type="bigint"),
        oso.Column(name="fetched_at", type="timestamp"),
    ],
)
async def package_downloads_daily(context: oso.AsyncContext) -> oso.DataFrame:
    headers: dict[str, str] = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    result = await context.query(ROSTER_SQL)
    roster = await result.as_pl()

    artifacts: list[tuple[str, str, str, str]] = []
    for row in roster.iter_rows(named=True):
        slug = row.get("product_slug")
        product_type = row.get("product_type")
        artifact_kind = row.get("artifact_kind")
        package = row.get("artifact_id")
        if not isinstance(slug, str) or not isinstance(package, str) or not package:
            continue
        if not isinstance(artifact_kind, str):
            continue
        artifacts.append(
            (
                slug,
                product_type if isinstance(product_type, str) else "",
                artifact_kind,
                package,
            )
        )
    if not artifacts:
        raise RuntimeError("roster query returned no npm or crates artifacts")

    fetched_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    period = npm_period(fetched_at.date())

    urls = [
        request_url(artifact_kind, package, period)
        for _, _, artifact_kind, package in artifacts
    ]
    if all(url is None for url in urls):
        raise RuntimeError("no declared artifact belongs to a registry this model reads")

    # Each distinct name is fetched once, even when two products declare it.
    npm_names: list[str] = []
    crate_names: list[str] = []
    for _, _, artifact_kind, package in artifacts:
        if artifact_kind == "npm" and package not in npm_names:
            npm_names.append(package)
        elif artifact_kind == "crates" and package not in crate_names:
            crate_names.append(package)

    started = time.monotonic()
    deadline = started + FETCH_BUDGET_S
    npm_stats: dict[str, int] = {"requests": 0, "retries": 0}
    crates_stats: dict[str, int] = {"requests": 0, "retries": 0}
    npm_lane = make_lane(
        context,
        headers,
        NPM_MIN_INTERVAL_S,
        NPM_MAX_INTERVAL_S,
        NPM_BACKOFF_S,
        deadline,
        npm_stats,
    )
    crates_lane = make_lane(
        context,
        headers,
        CRATES_MIN_INTERVAL_S,
        CRATES_MIN_INTERVAL_S,
        CRATES_BACKOFF_S,
        deadline,
        crates_stats,
    )
    npm_results, crates_results = await asyncio.gather(
        fetch_npm(npm_lane, npm_names, period),
        fetch_crates(crates_lane, crate_names),
    )
    elapsed = time.monotonic() - started
    fetched: dict[tuple[str, str], tuple[int, object]] = {}
    for name, outcome in npm_results.items():
        fetched[("npm", name)] = outcome
    for name, outcome in crates_results.items():
        fetched[("crates", name)] = outcome

    npm_statuses = [fetched.get(("npm", name), (NOT_REACHED, None))[0] for name in npm_names]
    rate_limited = sum(1 for status in npm_statuses if status == 429)
    server_errors = sum(1 for status in npm_statuses if 500 <= status <= 599)
    unreached = sum(1 for status in npm_statuses if status == NOT_REACHED)
    summary = (
        f"npm: {len(npm_names)} packages, {sum(1 for s in npm_statuses if s == 200)} ok, "
        f"{rate_limited} on 429, {server_errors} on 5xx, {unreached} not reached, "
        f"{sum(1 for s in npm_statuses if s == 404)} on 404; "
        f"{npm_stats['requests']} npm requests ({npm_stats['retries']} retries), "
        f"{crates_stats['requests']} crates requests; fetch took {elapsed:.0f}s"
    )
    print(summary)

    if not any(status == 200 for status, _ in fetched.values()):
        raise RuntimeError(f"every one of {len(artifacts)} registry calls failed")

    failures = rate_limited + server_errors + unreached
    if npm_names and failures > NPM_FAILURE_LIMIT * len(npm_names):
        raise RuntimeError(
            f"npm guard: {failures} of {len(npm_names)} npm packages failed after "
            f"retries, over the {NPM_FAILURE_LIMIT:.0%} limit; keeping the last good "
            f"table. {summary}"
        )

    # One row set per declared artifact, looked up by (kind, name), so an
    # unroutable kind still produces its own status-0 row and a name two products
    # declare yields rows for both.
    rows: list[dict] = []
    for index, (slug, product_type, artifact_kind, package) in enumerate(artifacts):
        if urls[index] is None:
            rows.extend(
                rows_for(slug, product_type, artifact_kind, package, None, 0, fetched_at)
            )
            continue
        status, payload = fetched.get((artifact_kind, package), (NOT_REACHED, None))
        rows.extend(
            rows_for(
                slug, product_type, artifact_kind, package, payload, status, fetched_at
            )
        )

    return pl.DataFrame(
        rows,
        schema={
            "product_slug": pl.Utf8,
            "product_type": pl.Utf8,
            "artifact_kind": pl.Utf8,
            "package": pl.Utf8,
            "day": pl.Date,
            "downloads": pl.Int64,
            "http_status": pl.Int64,
            "fetched_at": pl.Datetime("us"),
        },
    )
