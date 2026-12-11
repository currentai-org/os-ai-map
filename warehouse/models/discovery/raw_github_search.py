# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Raw GitHub search results for the discovery feed (layer 1, one API, no depends_on).

Topic and keyword searches for repos created in the last 7 days with at least STAR_FLOOR stars,
stored as the search API returned them: stars and metadata come from the search results, not
from a second lookup. One row per repo per as_of_date; matched_queries lists every query that
returned it. No ranking and no filtering beyond the search query itself.

as_of_date is the previous UTC day: the run reports on yesterday. Append-only history:
incremental by unique key (as_of_date, repo_key), so a rerun overwrites only that day.
Requests retry on HTTP 403/429/503 with exponential backoff, honoring Retry-After, and searches
are spaced about 2.2 seconds apart (search allows 30 requests a minute with a token).
Uses GITHUB_TOKEN from the Default environment.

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

SOURCE_NAME = "github_search"
STATUS_KEY = "__fetch_status__"


SEARCH = "https://api.github.com/search/repositories"
STAR_FLOOR = 10
TOPICS = [
    "llm", "large-language-models", "machine-learning", "deep-learning", "artificial-intelligence",
    "generative-ai", "ai-agents", "ai", "rag", "mcp", "mcp-server", "transformers", "diffusion",
    "pytorch", "langchain", "nlp", "computer-vision", "llama", "agents", "vector-database",
    "prompt-engineering", "fine-tuning", "text-to-image", "speech-recognition", "reinforcement-learning",
]
KEYWORDS = ["LLM", "AI agent", "RAG", "MCP server", "machine learning", "language model", "diffusion model"]
MAX_PAGES = 3
SPACING_SECONDS = 2.2
DEADLINE_SECONDS = 260.0


def headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "currentai-discovery",
    }


def to_ts(s: Any) -> datetime | None:
    if not isinstance(s, str) or not s:
        return None
    return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")


async def get_items(context: oso.AsyncContext, token: str, url: str, retries: int = 5) -> list[dict[str, Any]]:
    last = ""
    for attempt in range(retries):
        try:
            res = await context.fetch(url, headers=headers(token), timeout=60)
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
            await asyncio.sleep(5 + attempt * 5)
            continue
        if res.status == 200:
            body: Any = res.json()
            items = body.get("items") if isinstance(body, dict) else None
            return [i for i in (items or []) if isinstance(i, dict)]
        last = f"HTTP {res.status}"
        if res.status in (403, 429, 503):
            # Rate limited or busy: back off exponentially (5, 10, 20, 40, 80 s) and honor Retry-After.
            wait = 5 * 2 ** attempt
            retry_after = {k.lower(): v for k, v in res.headers.items()}.get("retry-after", "").strip()
            if retry_after.isdigit():
                wait = max(wait, int(retry_after))
            await asyncio.sleep(min(wait, 120))
        else:
            break
    raise RuntimeError(f"GitHub search failed: {last} for {url}")


def base_schema() -> pa.Schema:
    return pa.schema([
            ("as_of_date", pa.date32()), ("repo_key", pa.string()), ("repo", pa.string()), ("url", pa.string()),
            ("description", pa.string()), ("created_at", pa.timestamp("us")), ("pushed_at", pa.timestamp("us")),
            ("stars", pa.int64()), ("forks", pa.int64()), ("language", pa.string()), ("license_spdx", pa.string()),
            ("topics", pa.string()), ("is_archived", pa.bool_()), ("is_fork", pa.bool_()),
            ("matched_queries", pa.string()), ("fetched_at", pa.timestamp("us")),
    ])


async def fetch_source(context: oso.AsyncContext) -> pa.Table:
    started = time.monotonic()
    token = await context.secret("GITHUB_TOKEN")
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    as_of = (now - timedelta(days=1)).date()
    since = (now - timedelta(days=7)).date().isoformat()

    queries = [f"topic:{t} created:>={since} stars:>={STAR_FLOOR}" for t in TOPICS]
    queries += [f'"{k}" in:name,description,topics created:>={since} stars:>={STAR_FLOOR}' for k in KEYWORDS]

    rows: dict[str, dict[str, Any]] = {}
    done = 0
    errors: list[str] = []
    for q in queries:
        for page in range(1, MAX_PAGES + 1):
            if time.monotonic() - started > DEADLINE_SECONDS:
                break
            url = f"{SEARCH}?q={q.replace(' ', '+')}&sort=stars&order=desc&per_page=100&page={page}"
            try:
                items = await get_items(context, token, url)
            except RuntimeError as e:
                errors.append(str(e))
                break
            await asyncio.sleep(SPACING_SECONDS)
            for r in items:
                full = str(r.get("full_name") or "")
                if not full:
                    continue
                key = full.lower()
                cur = rows.get(key)
                if cur is not None:
                    cur["matched"].add(q)
                    continue
                lic = r.get("license")
                topics = r.get("topics")
                rows[key] = {
                    "as_of_date": as_of,
                    "repo_key": key,
                    "repo": full,
                    "url": str(r.get("html_url") or f"https://github.com/{full}"),
                    "description": r.get("description"),
                    "created_at": to_ts(r.get("created_at")),
                    "pushed_at": to_ts(r.get("pushed_at")),
                    "stars": int(r.get("stargazers_count") or 0),
                    "forks": int(r.get("forks_count") or 0),
                    "language": r.get("language"),
                    "license_spdx": lic.get("spdx_id") if isinstance(lic, dict) else None,
                    "topics": ",".join(str(t) for t in topics) if isinstance(topics, list) and topics else None,
                    "is_archived": bool(r.get("archived")),
                    "is_fork": bool(r.get("fork")),
                    "matched": {q},
                    "fetched_at": now,
                }
            if len(items) < 100:
                break
        done += 1
    print(f"as_of {as_of}: {len(rows)} repos from {done} of {len(queries)} queries, {len(errors)} failed requests")
    if not rows:
        raise RuntimeError(f"GitHub search returned nothing; check the token and rate limit. Errors: {errors[:3]}")

    out = []
    for r in rows.values():
        r["matched_queries"] = " | ".join(sorted(r.pop("matched")))
        out.append(r)
    schema = base_schema()
    return pa.Table.from_pylist(out, schema=schema)


def redact(text: str) -> str:
    text = re.sub(r"(?i)\bbearer\s+\S+", "Bearer [redacted]", text)
    text = re.sub(r"(?i)\b(token|access_token|authorization|api[_-]?key)(\s*[=:]\s*)\S+", r"\1\2[redacted]", text)
    text = re.sub(r"\b(gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{8,}", "[redacted]", text)
    return " ".join(text.split())[:300]


@oso.model(
    environment_name="Default",
    secrets=["GITHUB_TOKEN"],
    external_origins=["https://api.github.com"],
    capabilities=oso.Capabilities(fetch=True),
    columns=[
        oso.Column(name="as_of_date", type="date"),
        oso.Column(name="repo_key", type="varchar"),
        oso.Column(name="repo", type="varchar"),
        oso.Column(name="url", type="varchar"),
        oso.Column(name="description", type="varchar"),
        oso.Column(name="created_at", type="timestamp"),
        oso.Column(name="pushed_at", type="timestamp"),
        oso.Column(name="stars", type="bigint"),
        oso.Column(name="forks", type="bigint"),
        oso.Column(name="language", type="varchar"),
        oso.Column(name="license_spdx", type="varchar"),
        oso.Column(name="topics", type="varchar"),
        oso.Column(name="is_archived", type="boolean"),
        oso.Column(name="is_fork", type="boolean"),
        oso.Column(name="matched_queries", type="varchar"),
        oso.Column(name="fetched_at", type="timestamp"),
        oso.Column(name="fetch_status", type="varchar"),
        oso.Column(name="error_class", type="varchar"),
        oso.Column(name="http_status", type="bigint"),
        oso.Column(name="error_message", type="varchar"),
        oso.Column(name="error_at", type="timestamp"),
    ],
)
async def raw_github_search(context: oso.AsyncContext) -> oso.DataFrame:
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
        "repo_key": STATUS_KEY,
        **status})
    schema = base_schema()
    for f in [pa.field("fetch_status", pa.string()), pa.field("error_class", pa.string()),
              pa.field("http_status", pa.int64()), pa.field("error_message", pa.string()),
              pa.field("error_at", pa.timestamp("us"))]:
        schema = schema.append(f)
    return pa.Table.from_pylist(rows, schema=schema)
