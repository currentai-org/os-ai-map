# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Raw Hugging Face Daily Papers for the discovery feed (layer 1, one API, no depends_on).

The Daily Papers lists for the last 8 UTC days (weekends are empty), so upvotes can be tracked
as they grow. Each paper carries its linked GitHub repo and that repo's stars as Hugging Face
reports them. One row per paper per as_of_date; daily_date is the newest list the paper was on.
No ranking and no filtering.

as_of_date is the previous UTC day. Append-only history: incremental by unique key
(as_of_date, arxiv_id). Requests retry on HTTP 429 and 503 with exponential backoff, honoring
Retry-After. Fails only if all 8 lists are empty, which means something is broken.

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
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import oso
import pyarrow as pa

SOURCE_NAME = "hf_daily_papers"
STATUS_KEY = "__fetch_status__"

HF = "https://huggingface.co/api/daily_papers"
DAYS = 8
GH_PATTERN = r"https?://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})"


def to_ts(s: Any) -> datetime | None:
    if not isinstance(s, str) or not s:
        return None
    return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")


def first_repo(text: str) -> str | None:
    for m in re.finditer(GH_PATTERN, text, re.IGNORECASE):
        repo = re.sub(r"\.git$", "", m.group(2)).rstrip(".-_,)")
        if m.group(1).lower() not in ("topics", "orgs", "sponsors") and repo:
            return f"{m.group(1)}/{repo}"
    return None


async def fetch_text(context: oso.AsyncContext, url: str, retries: int = 5) -> str:
    last = ""
    for attempt in range(retries):
        try:
            res = await context.fetch(url, headers={"User-Agent": "currentai-discovery"}, timeout=90)
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
            await asyncio.sleep(5 + attempt * 5)
            continue
        if res.status == 200:
            return res.text()
        last = f"HTTP {res.status}"
        if res.status in (429, 503):
            # Rate limited or busy: back off exponentially (5, 10, 20, 40, 80 s) and honor Retry-After.
            wait = 5 * 2 ** attempt
            retry_after = {k.lower(): v for k, v in res.headers.items()}.get("retry-after", "").strip()
            if retry_after.isdigit():
                wait = max(wait, int(retry_after))
            await asyncio.sleep(min(wait, 300))
        else:
            await asyncio.sleep(5 + attempt * 10)
    raise RuntimeError(f"request failed: {last} for {url}")


def base_schema() -> pa.Schema:
    return pa.schema([
            ("as_of_date", pa.date32()), ("arxiv_id", pa.string()), ("daily_date", pa.date32()),
            ("title", pa.string()), ("summary", pa.string()), ("published_at", pa.timestamp("us")),
            ("upvotes", pa.int64()), ("num_comments", pa.int64()), ("github_repo", pa.string()),
            ("github_stars", pa.int64()), ("fetched_at", pa.timestamp("us")),
    ])


async def fetch_source(context: oso.AsyncContext) -> pa.Table:
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    w_start = now.replace(hour=0, minute=0, second=0) - timedelta(days=1)
    as_of = w_start.date()
    rows: dict[str, dict[str, Any]] = {}
    total = 0
    # Newest list first, so a paper keeps the values of the newest list it is on.
    for i in range(DAYS):
        d = (w_start - timedelta(days=i)).date()
        body: Any = json.loads(await fetch_text(context, f"{HF}?date={d.isoformat()}&limit=100"))
        for item in body if isinstance(body, list) else []:
            p = item.get("paper") if isinstance(item, dict) else None
            if not isinstance(p, dict) or not p.get("id"):
                continue
            total += 1
            pid = str(p["id"])
            if pid in rows:
                continue
            gh = p.get("githubRepo")
            rows[pid] = {
                "as_of_date": as_of,
                "arxiv_id": pid,
                "daily_date": d,
                "title": p.get("title"),
                "summary": p.get("summary"),
                "published_at": to_ts(p.get("publishedAt")),
                "upvotes": int(p.get("upvotes") or 0),
                "num_comments": int(item.get("numComments") or 0),
                "github_repo": first_repo(str(gh)) if gh else None,
                "github_stars": int(p["githubStars"]) if p.get("githubStars") is not None else None,
                "fetched_at": now,
            }
    print(f"as_of {as_of}: {total} list entries, {len(rows)} papers")
    if total == 0:
        raise RuntimeError(f"Hugging Face Daily Papers returned no papers in {DAYS} days")
    schema = base_schema()
    return pa.Table.from_pylist(list(rows.values()), schema=schema)


def redact(text: str) -> str:
    text = re.sub(r"(?i)\bbearer\s+\S+", "Bearer [redacted]", text)
    text = re.sub(r"(?i)\b(token|access_token|authorization|api[_-]?key)(\s*[=:]\s*)\S+", r"\1\2[redacted]", text)
    text = re.sub(r"\b(gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{8,}", "[redacted]", text)
    return " ".join(text.split())[:300]


@oso.model(
    external_origins=["https://huggingface.co"],
    capabilities=oso.Capabilities(fetch=True),
    columns=[
        oso.Column(name="as_of_date", type="date"),
        oso.Column(name="arxiv_id", type="varchar"),
        oso.Column(name="daily_date", type="date"),
        oso.Column(name="title", type="varchar"),
        oso.Column(name="summary", type="varchar"),
        oso.Column(name="published_at", type="timestamp"),
        oso.Column(name="upvotes", type="bigint"),
        oso.Column(name="num_comments", type="bigint"),
        oso.Column(name="github_repo", type="varchar"),
        oso.Column(name="github_stars", type="bigint"),
        oso.Column(name="fetched_at", type="timestamp"),
        oso.Column(name="fetch_status", type="varchar"),
        oso.Column(name="error_class", type="varchar"),
        oso.Column(name="http_status", type="bigint"),
        oso.Column(name="error_message", type="varchar"),
        oso.Column(name="error_at", type="timestamp"),
    ],
)
async def raw_hf_daily_papers(context: oso.AsyncContext) -> oso.DataFrame:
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
        "arxiv_id": STATUS_KEY,
        **status})
    schema = base_schema()
    for f in [pa.field("fetch_status", pa.string()), pa.field("error_class", pa.string()),
              pa.field("http_status", pa.int64()), pa.field("error_message", pa.string()),
              pa.field("error_at", pa.timestamp("us"))]:
        schema = schema.append(f)
    return pa.Table.from_pylist(rows, schema=schema)
