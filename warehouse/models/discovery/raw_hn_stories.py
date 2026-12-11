# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Raw Hacker News stories for the discovery feed (layer 1, one API, no depends_on).

Reads the Algolia HN Search API (search_by_date, tags=story) for the previous full UTC day in four
six-hour windows (each stays under the 1,000-hit page limit), keeps every story and extracts
github.com/owner/repo, huggingface.co/<model> and arxiv.org/abs/<id> links from the story URL and
story text. Top-level comments of stories with at least 20 points are scanned for the same links.
points and num_comments are read at run time, early on the next day.

as_of_date is the previous UTC day. Append-only history: incremental by unique key
(as_of_date, object_id). Requests retry on HTTP 429 and 503 with exponential backoff, honoring
Retry-After. Free API, about 70 requests per run.

Soft-fail: once the retries above are exhausted, the error is caught and logged with the source
name and HTTP status, and the run writes zero data rows instead of failing, so the rest of the
dataset still builds. Every run also writes one status row per as_of_date under the reserved key
__fetch_status__ (the five columns from fetch_status on): fetch_status is 'ok' or 'error', with
error_class, http_status, a short error_message (secrets redacted, 300 characters at most) and
error_at on failure. Data rows leave those columns null; readers filter on fetch_status IS NULL.
"""

from __future__ import annotations

import asyncio
import logging
import html
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import oso
import pyarrow as pa

SOURCE_NAME = "hackernews"
STATUS_KEY = "__fetch_status__"

API = "https://hn.algolia.com/api/v1/search_by_date"
COMMENT_POINTS_FLOOR = 20
CONCURRENCY = 6
GH_PATTERN = r"github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})"
HF_PATTERN = r"huggingface\.co/(?!datasets/|spaces/|papers/|collections/|docs/|blog/|models/?$)([A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*)"
ARXIV_PATTERN = r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})"
RESERVED = ["topics", "orgs", "sponsors", "features", "about", "marketplace", "settings", "login", "pricing", "blog", "collections", "trending", "explore"]


def links(text: str) -> tuple[set[str], set[str], set[str]]:
    t = html.unescape(text or "")
    repos: set[str] = set()
    for m in re.finditer(GH_PATTERN, t, re.IGNORECASE):
        repo = re.sub(r"\.git$", "", m.group(2)).rstrip(".-_,)")
        if repo and m.group(1).lower() not in RESERVED:
            repos.add(f"{m.group(1)}/{repo}")
    models = {m.group(1).rstrip(".-_,)") for m in re.finditer(HF_PATTERN, t, re.IGNORECASE)}
    papers = {m.group(1) for m in re.finditer(ARXIV_PATTERN, t, re.IGNORECASE)}
    return repos, models, papers


async def get_hits(context: oso.AsyncContext, query: str, retries: int = 5) -> list[dict[str, Any]]:
    last = ""
    for attempt in range(retries):
        try:
            res = await context.fetch(f"{API}?{query}", headers={"User-Agent": "currentai-discovery"}, timeout=60)
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
            await asyncio.sleep(3 + attempt * 4)
            continue
        if res.status == 200:
            body: Any = json.loads(res.text())
            hits = body.get("hits") if isinstance(body, dict) else None
            return [h for h in (hits or []) if isinstance(h, dict)]
        last = f"HTTP {res.status}"
        if res.status in (429, 503):
            # Rate limited or busy: back off exponentially (5, 10, 20, 40, 80 s) and honor Retry-After.
            wait = 5 * 2 ** attempt
            retry_after = {k.lower(): v for k, v in res.headers.items()}.get("retry-after", "").strip()
            if retry_after.isdigit():
                wait = max(wait, int(retry_after))
            await asyncio.sleep(min(wait, 120))
        else:
            await asyncio.sleep(3 + attempt * 6)
    raise RuntimeError(f"HN Algolia request failed: {last}")


def base_schema() -> pa.Schema:
    return pa.schema([
            ("as_of_date", pa.date32()), ("object_id", pa.string()), ("title", pa.string()), ("url", pa.string()),
            ("author", pa.string()), ("points", pa.int64()), ("num_comments", pa.int64()),
            ("created_at", pa.timestamp("us")), ("show_hn", pa.bool_()), ("github_repos", pa.string()),
            ("hf_models", pa.string()), ("arxiv_ids", pa.string()), ("link_origin", pa.string()),
            ("fetched_at", pa.timestamp("us")),
    ])


async def fetch_source(context: oso.AsyncContext) -> pa.Table:
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    w_end = now.replace(hour=0, minute=0, second=0)
    w_start = w_end - timedelta(days=1)
    start_i = int(w_start.replace(tzinfo=timezone.utc).timestamp())

    stories: dict[str, dict[str, Any]] = {}
    for i in range(4):
        a = start_i + i * 6 * 3600
        b = a + 6 * 3600
        for page in range(3):
            hits = await get_hits(
                context,
                f"tags=story&numericFilters=created_at_i%3E%3D{a},created_at_i%3C{b}&hitsPerPage=1000&page={page}",
            )
            for h in hits:
                stories[str(h.get("objectID"))] = h
            if len(hits) < 1000:
                break
    if not stories:
        raise RuntimeError("HN Algolia returned no stories for the previous UTC day")

    found: dict[str, dict[str, set[str]]] = {}
    for oid, h in stories.items():
        origins: dict[str, set[str]] = {"repos": set(), "models": set(), "papers": set(), "origin": set()}
        for field, tag in (("url", "url"), ("story_text", "text")):
            r, m, p = links(str(h.get(field) or ""))
            if r or m or p:
                origins["origin"].add(tag)
            origins["repos"] |= r
            origins["models"] |= m
            origins["papers"] |= p
        found[oid] = origins

    queue = [oid for oid, h in stories.items() if int(h.get("points") or 0) >= COMMENT_POINTS_FLOOR]
    lock = asyncio.Lock()

    async def worker() -> None:
        while True:
            async with lock:
                if not queue:
                    return
                oid = queue.pop(0)
            try:
                hits = await get_hits(context, f"tags=comment,story_{oid}&hitsPerPage=1000")
            except Exception:
                continue
            for c in hits:
                if str(c.get("parent_id")) != oid:
                    continue
                r, m, p = links(str(c.get("comment_text") or ""))
                if r or m or p:
                    async with lock:
                        found[oid]["origin"].add("comment")
                        found[oid]["repos"] |= r
                        found[oid]["models"] |= m
                        found[oid]["papers"] |= p

    await asyncio.gather(*(worker() for _ in range(CONCURRENCY)))

    rows: list[dict[str, Any]] = []
    for oid, h in stories.items():
        f = found[oid]
        created = datetime.fromtimestamp(int(h.get("created_at_i") or 0), timezone.utc).replace(tzinfo=None)
        rows.append({
            "as_of_date": w_start.date(),
            "object_id": oid,
            "title": h.get("title"),
            "url": h.get("url"),
            "author": h.get("author"),
            "points": int(h.get("points") or 0),
            "num_comments": int(h.get("num_comments") or 0),
            "created_at": created,
            "show_hn": "show_hn" in (h.get("_tags") or []) or str(h.get("title") or "").lower().startswith("show hn"),
            "github_repos": ",".join(sorted(f["repos"])) or None,
            "hf_models": ",".join(sorted(f["models"])) or None,
            "arxiv_ids": ",".join(sorted(f["papers"])) or None,
            "link_origin": ",".join(sorted(f["origin"])) or None,
            "fetched_at": now,
        })
    schema = base_schema()
    return pa.Table.from_pylist(rows, schema=schema)


def redact(text: str) -> str:
    text = re.sub(r"(?i)\bbearer\s+\S+", "Bearer [redacted]", text)
    text = re.sub(r"(?i)\b(token|access_token|authorization|api[_-]?key)(\s*[=:]\s*)\S+", r"\1\2[redacted]", text)
    text = re.sub(r"\b(gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{8,}", "[redacted]", text)
    return " ".join(text.split())[:300]


@oso.model(
    external_origins=["https://hn.algolia.com"],
    capabilities=oso.Capabilities(fetch=True),
    columns=[
        oso.Column(name="as_of_date", type="date"),
        oso.Column(name="object_id", type="varchar"),
        oso.Column(name="title", type="varchar"),
        oso.Column(name="url", type="varchar"),
        oso.Column(name="author", type="varchar"),
        oso.Column(name="points", type="bigint"),
        oso.Column(name="num_comments", type="bigint"),
        oso.Column(name="created_at", type="timestamp"),
        oso.Column(name="show_hn", type="boolean"),
        oso.Column(name="github_repos", type="varchar"),
        oso.Column(name="hf_models", type="varchar"),
        oso.Column(name="arxiv_ids", type="varchar"),
        oso.Column(name="link_origin", type="varchar"),
        oso.Column(name="fetched_at", type="timestamp"),
        oso.Column(name="fetch_status", type="varchar"),
        oso.Column(name="error_class", type="varchar"),
        oso.Column(name="http_status", type="bigint"),
        oso.Column(name="error_message", type="varchar"),
        oso.Column(name="error_at", type="timestamp"),
    ],
)
async def raw_hn_stories(context: oso.AsyncContext) -> oso.DataFrame:
    started_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    as_of = (started_at - timedelta(days=1)).date()
    status: dict[str, Any] = {"fetch_status": "ok", "error_class": None, "http_status": None,
                              "error_message": None, "error_at": None}
    try:
        rows = (await fetch_source(context)).to_pylist()
    except Exception as e:
        message = redact(str(e))
        found = re.search(r"HTTP (\d{3})", message)
        http_status = int(found.group(1)) if found else None
        logging.getLogger("discovery").warning(
            "%s failed after retries: %s http_status=%s: %s", SOURCE_NAME, type(e).__name__, http_status, message)
        print(f"{SOURCE_NAME} failed after retries: {type(e).__name__} http_status={http_status}: {message}")
        rows = []
        status = {"fetch_status": "error", "error_class": type(e).__name__, "http_status": http_status,
                  "error_message": message,
                  "error_at": datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)}
    for r in rows:
        r.update({"fetch_status": None, "error_class": None, "http_status": None, "error_message": None, "error_at": None})
    rows.append({"as_of_date": as_of,
        "object_id": STATUS_KEY,
        **status})
    schema = base_schema()
    for f in [pa.field("fetch_status", pa.string()), pa.field("error_class", pa.string()),
              pa.field("http_status", pa.int64()), pa.field("error_message", pa.string()),
              pa.field("error_at", pa.timestamp("us"))]:
        schema = schema.append(f)
    return pa.Table.from_pylist(rows, schema=schema)
