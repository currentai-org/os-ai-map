# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Current stats for linked artifacts in the discovery feed (layer 1b).

Reads one table, linked_artifact_candidates: the repos, models and papers linked from Hacker
News, Reddit or papers in the last 7 days that the day's source lists did not return. Their
current numbers are fetched here: stars and repo metadata through the GitHub GraphQL API (100
repos per request), likes and trailing-30-day downloads through the Hugging Face model API
(capped at MODEL_CAP), and title, abstract and links through the arXiv API for papers (capped at
PAPER_CAP, requests spaced about 3 seconds apart). linked_from lists the sources that linked
the artifact.

A Python model can only query tables in its depends_on, so the candidate list is built in SQL
upstream and this model depends on that one table. If this model fails, only linked-artifact
stats for that day are lost: no source model and nothing else reads it except discovery_feed,
which builds without it.

as_of_date is the previous UTC day. Append-only history: incremental by unique key
(as_of_date, artifact_type, artifact_key). Requests retry on HTTP 403/429/503 with exponential
backoff, honoring Retry-After. Uses GITHUB_TOKEN and HUGGING_FACE_TOKEN from the Default
environment.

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
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any

import oso
import pyarrow as pa

SOURCE_NAME = "linked_artifacts"
STATUS_KEY = "__fetch_status__"

GRAPHQL = "https://api.github.com/graphql"
HF_API = "https://huggingface.co/api/models"
ARXIV = "https://export.arxiv.org/api/query"
BATCH = 100
CONCURRENCY = 6
MODEL_CAP = 300
PAPER_CAP = 150
SPACING_SECONDS = 3.2
DEADLINE_SECONDS = 260.0
ARXIV_TAG_PATTERN = r"^arxiv:(\d{4}\.\d{4,5})$"
FIELDS = (
    "nameWithOwner url description createdAt pushedAt stargazerCount forkCount "
    "primaryLanguage{name} licenseInfo{spdxId} isArchived isFork"
)
NS = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
GH_PATTERN = r"https?://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})"
HF_PATTERN = r"https?://huggingface\.co/(?!datasets/|spaces/|papers/|collections/|docs/)([A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*)"
ID_PATTERN = r"arxiv\.org/abs/([^v]+?)(?:v\d+)?$"


def to_ts(s: Any) -> datetime | None:
    if not isinstance(s, str) or not s:
        return None
    return datetime.strptime(s[:19], "%Y-%m-%dT%H:%M:%S")


def backoff(res: Any, attempt: int, cap: int) -> float:
    wait = 5 * 2 ** attempt
    retry_after = {k.lower(): v for k, v in res.headers.items()}.get("retry-after", "").strip()
    if retry_after.isdigit():
        wait = max(wait, int(retry_after))
    return float(min(wait, cap))


def first_repo(text: str) -> str | None:
    for m in re.finditer(GH_PATTERN, text, re.IGNORECASE):
        repo = re.sub(r"\.git$", "", m.group(2)).rstrip(".-_,)")
        if m.group(1).lower() not in ("topics", "orgs", "sponsors") and repo:
            return f"{m.group(1)}/{repo}"
    return None


def first_model(text: str) -> str | None:
    for m in re.finditer(HF_PATTERN, text, re.IGNORECASE):
        return m.group(1).rstrip(".-_,)")
    return None


def graphql_query(names: list[str]) -> str:
    parts = []
    for i, n in enumerate(names):
        owner, name = n.split("/", 1)
        parts.append(f'r{i}: repository(owner: "{owner}", name: "{name}") {{ {FIELDS} }}')
    return "query {" + " ".join(parts) + "}"


async def fetch_batch(context: oso.AsyncContext, token: str, names: list[str], started: float) -> list[dict[str, Any]] | None:
    for attempt in range(5):
        if time.monotonic() - started > DEADLINE_SECONDS:
            return None
        try:
            res = await context.fetch(
                GRAPHQL, method="POST",
                headers={"Authorization": f"Bearer {token}", "User-Agent": "currentai-discovery", "Content-Type": "application/json"},
                body='{"query": ' + json.dumps(graphql_query(names)) + "}", timeout=90,
            )
        except Exception:
            await asyncio.sleep(5 + attempt * 5)
            continue
        if res.status == 200:
            body: Any = res.json()
            data = body.get("data") if isinstance(body, dict) else None
            if isinstance(data, dict):
                # Missing or renamed repos come back as null aliases; keep the rest.
                return [v for v in data.values() if isinstance(v, dict)]
        await asyncio.sleep(backoff(res, attempt, 120) if res.status in (403, 429, 503) else 5 + attempt * 10)
    return None


async def fetch_model(context: oso.AsyncContext, token: str, mid: str) -> dict[str, Any] | None:
    for attempt in range(5):
        try:
            res = await context.fetch(f"{HF_API}/{mid}", headers={"Authorization": f"Bearer {token}", "User-Agent": "currentai-discovery"}, timeout=60)
        except Exception:
            await asyncio.sleep(5 + attempt * 5)
            continue
        if res.status == 200:
            body: Any = res.json()
            return body if isinstance(body, dict) else None
        if res.status in (429, 503):
            await asyncio.sleep(backoff(res, attempt, 310))
            continue
        return None
    return None


async def fetch_arxiv(context: oso.AsyncContext, url: str) -> str | None:
    for attempt in range(5):
        try:
            res = await context.fetch(url, headers={"User-Agent": "currentai-discovery"}, timeout=90)
        except Exception:
            await asyncio.sleep(5 + attempt * 5)
            continue
        if res.status == 200:
            return res.text()
        await asyncio.sleep(backoff(res, attempt, 300) if res.status in (429, 503) else 5 + attempt * 10)
    return None


def blank(as_of: Any, kind: str, key: str, ident: str, linked_from: str | None, now: datetime) -> dict[str, Any]:
    return {
        "as_of_date": as_of, "artifact_type": kind, "artifact_key": key, "artifact_id": ident,
        "url": None, "description": None, "created_at": None, "pushed_at": None, "stars": None,
        "forks": None, "language": None, "license": None, "is_archived": None, "is_fork": None,
        "downloads_30d": None, "likes": None, "pipeline_tag": None, "library_name": None,
        "arxiv_id": None, "base_model": None, "linked_from": linked_from, "fetched_at": now,
        "title": None, "summary": None, "published_at": None, "primary_category": None,
        "github_repo": None, "hf_model": None,
    }


def base_schema() -> pa.Schema:
    return pa.schema([
            ("as_of_date", pa.date32()), ("artifact_type", pa.string()), ("artifact_key", pa.string()),
            ("artifact_id", pa.string()), ("url", pa.string()), ("description", pa.string()),
            ("created_at", pa.timestamp("us")), ("pushed_at", pa.timestamp("us")), ("stars", pa.int64()),
            ("forks", pa.int64()), ("language", pa.string()), ("license", pa.string()),
            ("is_archived", pa.bool_()), ("is_fork", pa.bool_()), ("downloads_30d", pa.int64()),
            ("likes", pa.int64()), ("pipeline_tag", pa.string()), ("library_name", pa.string()),
            ("arxiv_id", pa.string()), ("base_model", pa.string()), ("linked_from", pa.string()),
            ("fetched_at", pa.timestamp("us")), ("title", pa.string()), ("summary", pa.string()),
            ("published_at", pa.timestamp("us")), ("primary_category", pa.string()),
            ("github_repo", pa.string()), ("hf_model", pa.string()),
    ])


async def fetch_source(context: oso.AsyncContext) -> pa.Table:
    started = time.monotonic()
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    as_of = (now - timedelta(days=1)).date()
    cand = await (await context.query(
        'SELECT artifact_type, artifact_key, artifact_id, linked_from '
        'FROM "currentai"."discovery"."linked_artifact_candidates"'
    )).as_pd()
    repos: dict[str, tuple[str, str]] = {}
    models: dict[str, tuple[str, str]] = {}
    papers: dict[str, tuple[str, str]] = {}
    for kind, key, ident, src in cand[["artifact_type", "artifact_key", "artifact_id", "linked_from"]].itertuples(index=False):
        target = repos if kind == "repo" else models if kind == "model" else papers if kind == "paper" else None
        if target is not None:
            target[str(key)] = (str(ident), str(src))
    model_keys = sorted(models)[:MODEL_CAP]
    paper_keys = sorted(papers)[:PAPER_CAP]
    print(f"as_of {as_of}: {len(repos)} repos, {len(models)} models, {len(papers)} papers to look up")

    rows: list[dict[str, Any]] = []

    if repos:
        gh_token = await context.secret("GITHUB_TOKEN")
        names = [repos[k][0] for k in sorted(repos)]
        queue = [names[i:i + BATCH] for i in range(0, len(names), BATCH)]
        total = len(queue)
        results: list[dict[str, Any]] = []
        failed = 0
        lock = asyncio.Lock()

        async def repo_worker() -> None:
            nonlocal failed
            while True:
                async with lock:
                    if not queue:
                        return
                    b = queue.pop(0)
                got = await fetch_batch(context, gh_token, b, started)
                async with lock:
                    if got is None:
                        failed += 1
                    else:
                        results.extend(got)

        await asyncio.gather(*(repo_worker() for _ in range(CONCURRENCY)))
        if failed > max(2, total // 10):
            raise RuntimeError(f"{failed} of {total} GraphQL batches failed; refusing to write partial linked stats")
        for r in results:
            full = str(r.get("nameWithOwner") or "")
            if not full:
                continue
            lang = r.get("primaryLanguage")
            lic = r.get("licenseInfo")
            row = blank(as_of, "repo", full.lower(), full, repos[full.lower()][1] if full.lower() in repos else None, now)
            row.update({
                "url": str(r.get("url") or f"https://github.com/{full}"), "description": r.get("description"),
                "created_at": to_ts(r.get("createdAt")), "pushed_at": to_ts(r.get("pushedAt")),
                "stars": int(r.get("stargazerCount") or 0), "forks": int(r.get("forkCount") or 0),
                "language": lang.get("name") if isinstance(lang, dict) else None,
                "license": lic.get("spdxId") if isinstance(lic, dict) else None,
                "is_archived": bool(r.get("isArchived")), "is_fork": bool(r.get("isFork")),
            })
            rows.append(row)

    if model_keys:
        hf_token = await context.secret("HUGGING_FACE_TOKEN")
        mqueue = list(model_keys)
        items: list[dict[str, Any]] = []
        mlock = asyncio.Lock()

        async def model_worker() -> None:
            while True:
                async with mlock:
                    if not mqueue or time.monotonic() - started > DEADLINE_SECONDS:
                        return
                    key = mqueue.pop(0)
                body = await fetch_model(context, hf_token, models[key][0])
                if body is not None:
                    async with mlock:
                        items.append(body)

        await asyncio.gather(*(model_worker() for _ in range(CONCURRENCY)))
        for it in items:
            mid = str(it.get("id") or it.get("modelId") or "")
            if not mid:
                continue
            tags = [str(x) for x in (it.get("tags") or [])]
            row = blank(as_of, "model", mid.lower(), mid, models[mid.lower()][1] if mid.lower() in models else None, now)
            row.update({
                "url": f"https://huggingface.co/{mid}",
                "created_at": to_ts(it.get("createdAt")), "pushed_at": to_ts(it.get("lastModified")),
                "license": next((x.split(":", 1)[1] for x in tags if x.startswith("license:")), None),
                "downloads_30d": int(it.get("downloads") or 0), "likes": int(it.get("likes") or 0),
                "pipeline_tag": it.get("pipeline_tag"), "library_name": it.get("library_name"),
                "arxiv_id": next((m.group(1) for x in tags for m in [re.match(ARXIV_TAG_PATTERN, x, re.IGNORECASE)] if m), None),
                "base_model": next((x.split(":", 1)[1] for x in tags if x.startswith("base_model:") and x.count(":") == 1), None),
            })
            rows.append(row)

    for i in range(0, len(paper_keys), 50):
        if time.monotonic() - started > DEADLINE_SECONDS:
            break
        chunk = paper_keys[i:i + 50]
        text = await fetch_arxiv(context, f"{ARXIV}?id_list={','.join(chunk)}&max_results={len(chunk)}")
        await asyncio.sleep(SPACING_SECONDS)
        if text is None:
            continue
        for e in ET.fromstring(text).findall("a:entry", NS):
            m = re.search(ID_PATTERN, e.findtext("a:id", default="", namespaces=NS))
            pub = to_ts(e.findtext("a:published", default="", namespaces=NS))
            if not m or pub is None:
                continue
            pid = m.group(1)
            pc = e.find("x:primary_category", NS)
            links = " ".join([
                e.findtext("a:summary", default="", namespaces=NS),
                e.findtext("x:comment", default="", namespaces=NS),
                " ".join(l.get("href", "") for l in e.findall("a:link", NS)),
            ])
            row = blank(as_of, "paper", pid.lower(), pid, papers[pid][1] if pid in papers else None, now)
            row.update({
                "url": f"https://arxiv.org/abs/{pid}", "arxiv_id": pid,
                "title": " ".join(e.findtext("a:title", default="", namespaces=NS).split()),
                "summary": " ".join(e.findtext("a:summary", default="", namespaces=NS).split()),
                "published_at": pub,
                "primary_category": pc.get("term") if pc is not None else None,
                "github_repo": first_repo(links), "hf_model": first_model(links),
            })
            rows.append(row)

    # A renamed repo or model can resolve to a key twice; keep one row per key.
    dedup: dict[tuple[str, str], dict[str, Any]] = {}
    for r in rows:
        dedup.setdefault((r["artifact_type"], r["artifact_key"]), r)
    print(f"as_of {as_of}: {len(dedup)} rows")
    schema = base_schema()
    return pa.Table.from_pylist(list(dedup.values()), schema=schema)


def redact(text: str) -> str:
    text = re.sub(r"(?i)\bbearer\s+\S+", "Bearer [redacted]", text)
    text = re.sub(r"(?i)\b(token|access_token|authorization|api[_-]?key)(\s*[=:]\s*)\S+", r"\1\2[redacted]", text)
    text = re.sub(r"\b(gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{8,}", "[redacted]", text)
    return " ".join(text.split())[:300]


@oso.model(
    environment_name="Default",
    secrets=["GITHUB_TOKEN", "HUGGING_FACE_TOKEN"],
    depends_on=["currentai.discovery.linked_artifact_candidates"],
    external_origins=["https://api.github.com", "https://huggingface.co", "https://export.arxiv.org"],
    capabilities=oso.Capabilities(fetch=True),
    columns=[
        oso.Column(name="as_of_date", type="date"),
        oso.Column(name="artifact_type", type="varchar"),
        oso.Column(name="artifact_key", type="varchar"),
        oso.Column(name="artifact_id", type="varchar"),
        oso.Column(name="url", type="varchar"),
        oso.Column(name="description", type="varchar"),
        oso.Column(name="created_at", type="timestamp"),
        oso.Column(name="pushed_at", type="timestamp"),
        oso.Column(name="stars", type="bigint"),
        oso.Column(name="forks", type="bigint"),
        oso.Column(name="language", type="varchar"),
        oso.Column(name="license", type="varchar"),
        oso.Column(name="is_archived", type="boolean"),
        oso.Column(name="is_fork", type="boolean"),
        oso.Column(name="downloads_30d", type="bigint"),
        oso.Column(name="likes", type="bigint"),
        oso.Column(name="pipeline_tag", type="varchar"),
        oso.Column(name="library_name", type="varchar"),
        oso.Column(name="arxiv_id", type="varchar"),
        oso.Column(name="base_model", type="varchar"),
        oso.Column(name="linked_from", type="varchar"),
        oso.Column(name="fetched_at", type="timestamp"),
        oso.Column(name="title", type="varchar"),
        oso.Column(name="summary", type="varchar"),
        oso.Column(name="published_at", type="timestamp"),
        oso.Column(name="primary_category", type="varchar"),
        oso.Column(name="github_repo", type="varchar"),
        oso.Column(name="hf_model", type="varchar"),
        oso.Column(name="fetch_status", type="varchar"),
        oso.Column(name="error_class", type="varchar"),
        oso.Column(name="http_status", type="bigint"),
        oso.Column(name="error_message", type="varchar"),
        oso.Column(name="error_at", type="timestamp"),
    ],
)
async def raw_linked_artifact_stats(context: oso.AsyncContext) -> oso.DataFrame:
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
        "artifact_type": 'status',
        "artifact_key": STATUS_KEY,
        **status})
    schema = base_schema()
    for f in [pa.field("fetch_status", pa.string()), pa.field("error_class", pa.string()),
              pa.field("http_status", pa.int64()), pa.field("error_message", pa.string()),
              pa.field("error_at", pa.timestamp("us"))]:
        schema = schema.append(f)
    return pa.Table.from_pylist(rows, schema=schema)
