# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Raw Hugging Face model lists for the discovery feed (layer 1, one API, no depends_on).

Two lists from the models API, merged by model id: models created in the last 7 days
(sort=createdAt, newest first, paged until the 7-day edge or the page cap) and the trending
list (sort=trendingScore). Stored as the API returned them, with likes, trailing-30-day
downloads and trending score. No like or download floor here: discovery_feed applies it.
Models from the new list created before the 7-day edge (the tail of the last page) are dropped,
because they are outside the query window.

as_of_date is the previous UTC day. Append-only history: incremental by unique key
(as_of_date, model_id). Requests retry on HTTP 429 and 503 with exponential backoff, honoring
Retry-After. Uses HUGGING_FACE_TOKEN from the Default environment.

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
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import oso
import pyarrow as pa

SOURCE_NAME = "hf_models"
STATUS_KEY = "__fetch_status__"


API = "https://huggingface.co/api/models"
EXPAND = (
    "expand%5B%5D=downloads&expand%5B%5D=likes&expand%5B%5D=pipeline_tag&expand%5B%5D=createdAt"
    "&expand%5B%5D=trendingScore&expand%5B%5D=tags&expand%5B%5D=library_name"
)
NEW_PAGE_LIMIT = 1000
NEW_PAGE_CAP = 40
TRENDING_LIMIT = 500
DEADLINE_SECONDS = 250.0
ARXIV_PATTERN = r"^arxiv:(\d{4}\.\d{4,5})$"


def to_ts(s: Any) -> datetime | None:
    if not isinstance(s, str) or not s:
        return None
    return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")


async def get(context: oso.AsyncContext, url: str, token: str, retries: int = 5) -> tuple[list[dict[str, Any]], str | None]:
    last = ""
    for attempt in range(retries):
        try:
            res = await context.fetch(url, headers={"Authorization": f"Bearer {token}", "User-Agent": "currentai-discovery"}, timeout=120)
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
            await asyncio.sleep(5 + attempt * 5)
            continue
        if res.status == 200:
            body: Any = res.json()
            link = ""
            for k, v in res.headers.items():
                if k.lower() == "link":
                    link = str(v)
            m = re.search(r'<([^>]+)>;\s*rel="next"', link)
            return [x for x in body if isinstance(x, dict)] if isinstance(body, list) else [], (m.group(1) if m else None)
        last = f"HTTP {res.status}"
        if res.status in (429, 503):
            # Rate limited or busy: back off exponentially (5, 10, 20, 40, 80 s) and honor Retry-After.
            wait = 5 * 2 ** attempt
            retry_after = {k.lower(): v for k, v in res.headers.items()}.get("retry-after", "").strip()
            if retry_after.isdigit():
                wait = max(wait, int(retry_after))
            await asyncio.sleep(min(wait, 310))
        else:
            await asyncio.sleep(5 + attempt * 10)
    raise RuntimeError(f"Hugging Face request failed: {last}")


def base_schema() -> pa.Schema:
    return pa.schema([
            ("as_of_date", pa.date32()), ("model_id", pa.string()), ("author", pa.string()),
            ("created_at", pa.timestamp("us")), ("downloads_30d", pa.int64()), ("likes", pa.int64()),
            ("trending_score", pa.float64()), ("pipeline_tag", pa.string()), ("library_name", pa.string()),
            ("license", pa.string()), ("arxiv_id", pa.string()), ("base_model", pa.string()),
            ("found_new", pa.bool_()), ("found_trending", pa.bool_()),
            ("oldest_new_seen", pa.timestamp("us")), ("fetched_at", pa.timestamp("us")),
    ])


async def fetch_source(context: oso.AsyncContext) -> pa.Table:
    started = time.monotonic()
    token = await context.secret("HUGGING_FACE_TOKEN")
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    as_of = (now - timedelta(days=1)).date()
    edge = now - timedelta(days=7)

    new_items: list[dict[str, Any]] = []
    url: str | None = f"{API}?sort=createdAt&direction=-1&limit={NEW_PAGE_LIMIT}&{EXPAND}"
    oldest: datetime | None = None
    for _ in range(NEW_PAGE_CAP):
        if url is None or time.monotonic() - started > DEADLINE_SECONDS - 60:
            break
        page, url = await get(context, url, token)
        if not page:
            break
        new_items.extend(page)
        last = to_ts(page[-1].get("createdAt"))
        oldest = last
        if last is not None and last < edge:
            break
    trending, _ = await get(context, f"{API}?sort=trendingScore&direction=-1&limit={TRENDING_LIMIT}&{EXPAND}", token)
    if not new_items or not trending:
        raise RuntimeError("Hugging Face returned an empty list")

    rows: dict[str, dict[str, Any]] = {}

    def add(item: dict[str, Any], is_new: bool, is_trending: bool) -> None:
        mid = str(item.get("id") or item.get("modelId") or "")
        if not mid:
            return
        created = to_ts(item.get("createdAt"))
        if is_new and (created is None or created < edge):
            return
        tags = [str(t) for t in (item.get("tags") or [])]
        lic = next((t.split(":", 1)[1] for t in tags if t.startswith("license:")), None)
        arx = next((m.group(1) for t in tags for m in [re.match(ARXIV_PATTERN, t, re.IGNORECASE)] if m), None)
        base = next((t.split(":", 1)[1] for t in tags if t.startswith("base_model:") and t.count(":") == 1), None)
        cur = rows.get(mid)
        rows[mid] = {
            "as_of_date": as_of,
            "model_id": mid,
            "author": mid.split("/", 1)[0] if "/" in mid else None,
            "created_at": created,
            "downloads_30d": int(item.get("downloads") or 0),
            "likes": int(item.get("likes") or 0),
            "trending_score": float(item["trendingScore"]) if item.get("trendingScore") is not None else None,
            "pipeline_tag": item.get("pipeline_tag"),
            "library_name": item.get("library_name"),
            "license": lic,
            "arxiv_id": arx,
            "base_model": base,
            "found_new": is_new or bool(cur and cur["found_new"]),
            "found_trending": is_trending or bool(cur and cur["found_trending"]),
            "oldest_new_seen": oldest,
            "fetched_at": now,
        }

    for it in new_items:
        add(it, True, False)
    for it in trending:
        add(it, False, True)
    print(f"as_of {as_of}: {len(new_items)} new-list items, {len(trending)} trending, {len(rows)} rows")

    schema = base_schema()
    return pa.Table.from_pylist(list(rows.values()), schema=schema)


def redact(text: str) -> str:
    text = re.sub(r"(?i)\bbearer\s+\S+", "Bearer [redacted]", text)
    text = re.sub(r"(?i)\b(token|access_token|authorization|api[_-]?key)(\s*[=:]\s*)\S+", r"\1\2[redacted]", text)
    text = re.sub(r"\b(gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{8,}", "[redacted]", text)
    return " ".join(text.split())[:300]


@oso.model(
    environment_name="Default",
    secrets=["HUGGING_FACE_TOKEN"],
    external_origins=["https://huggingface.co"],
    capabilities=oso.Capabilities(fetch=True),
    columns=[
        oso.Column(name="as_of_date", type="date"),
        oso.Column(name="model_id", type="varchar"),
        oso.Column(name="author", type="varchar"),
        oso.Column(name="created_at", type="timestamp"),
        oso.Column(name="downloads_30d", type="bigint"),
        oso.Column(name="likes", type="bigint"),
        oso.Column(name="trending_score", type="double"),
        oso.Column(name="pipeline_tag", type="varchar"),
        oso.Column(name="library_name", type="varchar"),
        oso.Column(name="license", type="varchar"),
        oso.Column(name="arxiv_id", type="varchar"),
        oso.Column(name="base_model", type="varchar"),
        oso.Column(name="found_new", type="boolean"),
        oso.Column(name="found_trending", type="boolean"),
        oso.Column(name="oldest_new_seen", type="timestamp"),
        oso.Column(name="fetched_at", type="timestamp"),
        oso.Column(name="fetch_status", type="varchar"),
        oso.Column(name="error_class", type="varchar"),
        oso.Column(name="http_status", type="bigint"),
        oso.Column(name="error_message", type="varchar"),
        oso.Column(name="error_at", type="timestamp"),
    ],
)
async def raw_hf_models(context: oso.AsyncContext) -> oso.DataFrame:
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
        "model_id": STATUS_KEY,
        **status})
    schema = base_schema()
    for f in [pa.field("fetch_status", pa.string()), pa.field("error_class", pa.string()),
              pa.field("http_status", pa.int64()), pa.field("error_message", pa.string()),
              pa.field("error_at", pa.timestamp("us"))]:
        schema = schema.append(f)
    return pa.Table.from_pylist(rows, schema=schema)
