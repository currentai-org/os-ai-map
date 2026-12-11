# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Raw Reddit repo mentions for the discovery feed (layer 1, one API, no depends_on).

GitHub repos linked in AI and open source subreddits on the previous full UTC day (as_of_date),
one row per repo. Same API, subreddit list and link extraction as reddit_repo_scan, narrowed to
one day so it finishes inside one run. Usernames are not stored (posters are counted by a salted
hash). Source: Arctic Shift (https://arctic-shift.photon-reddit.com).

Append-only history: incremental by unique key (as_of_date, repo_key). Requests retry on
transient HTTP errors with backoff, honoring Retry-After on 429 and 503. units_done and
units_total record how many subreddit sweeps finished inside the time budget.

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
import hashlib
import json
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import oso
import pyarrow as pa

SOURCE_NAME = "reddit"
STATUS_KEY = "__fetch_status__"

API = "https://arctic-shift.photon-reddit.com/api"
SUBREDDITS = [
    "LocalLLaMA", "LocalLLM", "MachineLearning", "LLMDevs", "ollama", "StableDiffusion",
    "comfyui", "AI_Agents", "LangChain", "ClaudeAI", "ChatGPTCoding", "singularity",
    "artificial", "OpenSourceAI", "learnmachinelearning", "computervision",
    "LanguageTechnology", "deeplearning", "datascience", "MLOps", "Rag", "mcp",
    "vibecoding", "cursor", "huggingface",
    "selfhosted", "opensource", "coolgithubprojects", "github", "SideProject",
    "Python", "rust", "golang", "programming", "commandline", "homelab",
]
POST_FIELDS = "id,subreddit,author,created_utc,title,selftext,url,score,num_comments"
COMMENT_FIELDS = "id,link_id,subreddit,author,created_utc,body,score"
CONCURRENCY = 3
MIN_SPLIT_SECONDS = 3600
BUDGET_SECONDS = 235.0
HARD_DEADLINE_SECONDS = 280.0
RESERVED = [
    "about", "apps", "blog", "codespaces", "collections", "contact", "customer-stories",
    "enterprise", "events", "explore", "features", "issues", "login", "marketplace",
    "new", "notifications", "orgs", "pricing", "pulls", "readme", "search", "security",
    "settings", "site", "sponsors", "team", "topics", "trending", "users", "copilot",
    "solutions", "resources", "join", "signup", "github", "account", "dashboard", "mobile",
    "premium-support", "git-guides", "education", "home",
]
REPO_PATTERN = r"github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9._-]{1,100})"


def extract(text: str) -> list[tuple[str, str]]:
    if not text:
        return []
    t = text.replace("\\_", "_").replace("\\-", "-")
    seen: dict[str, tuple[str, str]] = {}
    for m in re.finditer(REPO_PATTERN, t, re.IGNORECASE):
        owner, repo = m.group(1), m.group(2)
        repo = re.sub(r"\.git$", "", repo).rstrip(".-_")
        if not repo or owner.lower() in RESERVED or repo.lower() in {"", ".", ".."}:
            continue
        seen.setdefault(f"{owner}/{repo}".lower(), (owner, repo))
    return list(seen.values())


def ahash(author: str) -> str | None:
    if not author or author in ("[deleted]", "AutoModerator"):
        return None
    return hashlib.sha256(f"discovery:{author.lower()}".encode()).hexdigest()[:16]


async def get_json(context: oso.AsyncContext, url: str, started: float) -> list[dict[str, Any]]:
    last = ""
    for attempt in range(5):
        if time.monotonic() - started > HARD_DEADLINE_SECONDS:
            raise TimeoutError("deadline")
        try:
            res = await context.fetch(url, headers={"User-Agent": "currentai-discovery"}, timeout=120)
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
            await asyncio.sleep(min(3 + attempt * 4, 15))
            continue
        if res.status == 200:
            body: Any = json.loads(res.text())
            if isinstance(body, dict) and body.get("error"):
                raise RuntimeError(f"Arctic Shift error: {body.get('error')}")
            data = body.get("data") if isinstance(body, dict) else None
            return [x for x in (data or []) if isinstance(x, dict)]
        last = f"HTTP {res.status}: {res.text()[:160]}"
        if res.status == 422 and "Timeout" in last and attempt >= 1:
            raise RuntimeError("SLOW " + last)
        if res.status in (408, 422, 425, 429, 500, 502, 503, 504, 522, 524):
            wait = min(4 + attempt * 6, 20)
            retry_after = {k.lower(): v for k, v in res.headers.items()}.get("retry-after", "").strip()
            if res.status in (429, 503) and retry_after.isdigit():
                wait = max(wait, min(int(retry_after), 60))
            await asyncio.sleep(wait)
            continue
        break
    raise RuntimeError(f"Arctic Shift failed: {last}")


async def sweep(context: oso.AsyncContext, kind: str, sub: str, start: int, end: int, started: float) -> list[dict[str, Any]]:
    fields = POST_FIELDS if kind == "posts" else COMMENT_FIELDS
    out: dict[str, dict[str, Any]] = {}
    cursor = start - 1
    for _ in range(200):
        if cursor + 1 >= end:
            break
        url = f"{API}/{kind}/search?subreddit={sub}&after={cursor}&before={end}&sort=asc&limit=100&fields={fields}"
        if kind == "comments":
            url += "&body=github.com"
        try:
            rows = await get_json(context, url, started)
        except RuntimeError as e:
            if not str(e).startswith("SLOW ") or end - (cursor + 1) < MIN_SPLIT_SECONDS:
                raise
            mid = (cursor + 1 + end) // 2
            for part in (await sweep(context, kind, sub, cursor + 1, mid, started)
                         + await sweep(context, kind, sub, mid, end, started)):
                out[str(part.get("id"))] = part
            break
        if not rows:
            break
        for r in rows:
            out[str(r.get("id"))] = r
        top = max(int(r.get("created_utc") or 0) for r in rows)
        if len(rows) < 100:
            break
        cursor = max(top - 1, cursor + 1)
    return list(out.values())


def base_schema() -> pa.Schema:
    return pa.schema([
            ("as_of_date", pa.date32()), ("repo_key", pa.string()), ("repo", pa.string()),
            ("mention_count", pa.int64()), ("post_count", pa.int64()), ("comment_count", pa.int64()),
            ("distinct_posters", pa.int64()), ("subreddits", pa.string()), ("top_score", pa.int64()),
            ("top_permalink", pa.string()), ("owner_self_posted", pa.bool_()),
            ("units_done", pa.int64()), ("units_total", pa.int64()), ("fetched_at", pa.timestamp("us")),
    ])


async def fetch_source(context: oso.AsyncContext) -> pa.Table:
    started = time.monotonic()
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    w_end = now.replace(hour=0, minute=0, second=0)
    w_start = w_end - timedelta(days=1)
    a = int(w_start.replace(tzinfo=timezone.utc).timestamp())
    b = int(w_end.replace(tzinfo=timezone.utc).timestamp())
    queue = [(sub, kind) for sub in SUBREDDITS for kind in ("posts", "comments")]
    total = len(queue)
    mentions: list[dict[str, Any]] = []
    done = 0
    last_error: list[str] = []
    lock = asyncio.Lock()

    async def worker() -> None:
        nonlocal done
        while True:
            async with lock:
                if not queue or time.monotonic() - started > BUDGET_SECONDS:
                    return
                sub, kind = queue.pop(0)
            try:
                items = await sweep(context, kind, sub, a, b, started)
            except Exception as e:
                last_error[:] = [f"{type(e).__name__}: {e}"]
                continue
            found: list[dict[str, Any]] = []
            for r in items:
                author = str(r.get("author") or "")
                if author == "AutoModerator":
                    continue
                if kind == "posts":
                    text = f"{r.get('title') or ''}\n{r.get('selftext') or ''}\n{r.get('url') or ''}"
                    pl = f"https://www.reddit.com/r/{r.get('subreddit') or sub}/comments/{r.get('id')}/"
                else:
                    text = str(r.get("body") or "")
                    tid = str(r.get("link_id") or "").removeprefix("t3_")
                    pl = f"https://www.reddit.com/r/{r.get('subreddit') or sub}/comments/{tid}/_/{r.get('id')}/"
                for owner, repo in extract(text):
                    found.append({
                        "kind": kind, "item": str(r.get("id")), "sub": str(r.get("subreddit") or sub),
                        "score": int(r.get("score") or 0), "permalink": pl, "owner": owner, "repo": repo,
                        "author": ahash(author), "self": bool(author) and author.lower() == owner.lower(),
                    })
            async with lock:
                mentions.extend(found)
                done += 1

    await asyncio.gather(*(worker() for _ in range(CONCURRENCY)))
    if done == 0:
        raise RuntimeError(f"no Reddit unit completed; Arctic Shift unreachable. Last error: {last_error[0] if last_error else None}")

    groups: dict[str, list[dict[str, Any]]] = {}
    for m in mentions:
        groups.setdefault(f"{m['owner']}/{m['repo']}".lower(), []).append(m)
    rows: list[dict[str, Any]] = []
    for key, ms in groups.items():
        top = max(ms, key=lambda x: x["score"])
        rows.append({
            "as_of_date": w_start.date(),
            "repo_key": key,
            "repo": f"{ms[0]['owner']}/{ms[0]['repo']}",
            "mention_count": len({(x["kind"], x["item"]) for x in ms}),
            "post_count": len({x["item"] for x in ms if x["kind"] == "posts"}),
            "comment_count": len({x["item"] for x in ms if x["kind"] == "comments"}),
            "distinct_posters": len({x["author"] for x in ms if x["author"]}),
            "subreddits": ",".join(sorted({x["sub"] for x in ms})),
            "top_score": top["score"],
            "top_permalink": top["permalink"],
            "owner_self_posted": any(x["self"] for x in ms),
            "units_done": done,
            "units_total": total,
            "fetched_at": now,
        })
    print(f"as_of {w_start.date()}: {done} of {total} units, {len(rows)} repos")
    schema = base_schema()
    return pa.Table.from_pylist(rows, schema=schema)


def redact(text: str) -> str:
    text = re.sub(r"(?i)\bbearer\s+\S+", "Bearer [redacted]", text)
    text = re.sub(r"(?i)\b(token|access_token|authorization|api[_-]?key)(\s*[=:]\s*)\S+", r"\1\2[redacted]", text)
    text = re.sub(r"\b(gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{8,}", "[redacted]", text)
    return " ".join(text.split())[:300]


@oso.model(
    environment_name="Default",
    external_origins=["https://arctic-shift.photon-reddit.com"],
    capabilities=oso.Capabilities(fetch=True),
    columns=[
        oso.Column(name="as_of_date", type="date"),
        oso.Column(name="repo_key", type="varchar"),
        oso.Column(name="repo", type="varchar"),
        oso.Column(name="mention_count", type="bigint"),
        oso.Column(name="post_count", type="bigint"),
        oso.Column(name="comment_count", type="bigint"),
        oso.Column(name="distinct_posters", type="bigint"),
        oso.Column(name="subreddits", type="varchar"),
        oso.Column(name="top_score", type="bigint"),
        oso.Column(name="top_permalink", type="varchar"),
        oso.Column(name="owner_self_posted", type="boolean"),
        oso.Column(name="units_done", type="bigint"),
        oso.Column(name="units_total", type="bigint"),
        oso.Column(name="fetched_at", type="timestamp"),
        oso.Column(name="fetch_status", type="varchar"),
        oso.Column(name="error_class", type="varchar"),
        oso.Column(name="http_status", type="bigint"),
        oso.Column(name="error_message", type="varchar"),
        oso.Column(name="error_at", type="timestamp"),
    ],
)
async def raw_reddit_mentions(context: oso.AsyncContext) -> oso.DataFrame:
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
