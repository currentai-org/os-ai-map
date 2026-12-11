# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Raw arXiv submissions for the discovery feed (layer 1, one API, no depends_on).

Submissions in cs.AI, cs.CL, cs.LG, cs.CV and cs.RO whose published timestamp falls in the last
ARXIV_LOOKBACK_DAYS UTC days (in_window = true). arXiv only lists a paper once it is announced,
and announcements skip weekends and US holidays, so the window is 4 days, and an empty result is
normal: it is logged, not raised. GitHub and Hugging Face links in the abstract and comments are
kept, because they connect papers to repos and models.

Papers linked from Hacker News that the window missed are looked up by raw_linked_artifact_stats,
not here, so this model calls one API and reads no table. in_window is always true and hn_linked
always false from revision 3 on; both columns stay so the table keeps its history.

as_of_date is the previous UTC day. Append-only history: incremental by unique key
(as_of_date, arxiv_id). Requests retry on HTTP 429 and 503 with exponential backoff, honoring
Retry-After, and arXiv requests are spaced about 3 seconds apart.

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
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any

import oso
import pyarrow as pa

SOURCE_NAME = "arxiv"
STATUS_KEY = "__fetch_status__"

ARXIV = "https://export.arxiv.org/api/query"
CATS = ["cs.AI", "cs.CL", "cs.LG", "cs.CV", "cs.RO"]
ARXIV_LOOKBACK_DAYS = 4
PAGE = 200
MAX_PAGES_PER_CAT = 12
SPACING_SECONDS = 3.2
# Isolation test only: True makes the run fail before any request.
FORCE_FAIL = False
NS = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
GH_PATTERN = r"https?://github\.com/([A-Za-z0-9][A-Za-z0-9-]{0,38})/([A-Za-z0-9._-]{1,100})"
HF_PATTERN = r"https?://huggingface\.co/(?!datasets/|spaces/|papers/|collections/|docs/)([A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*)"
ID_PATTERN = r"arxiv\.org/abs/([^v]+?)(?:v\d+)?$"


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


def first_model(text: str) -> str | None:
    for m in re.finditer(HF_PATTERN, text, re.IGNORECASE):
        return m.group(1).rstrip(".-_,)")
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


def parse(e: ET.Element) -> dict[str, Any] | None:
    m = re.search(ID_PATTERN, e.findtext("a:id", default="", namespaces=NS))
    pub = to_ts(e.findtext("a:published", default="", namespaces=NS))
    if not m or pub is None:
        return None
    pc = e.find("x:primary_category", NS)
    summary = " ".join(e.findtext("a:summary", default="", namespaces=NS).split())
    text = " ".join([
        e.findtext("a:summary", default="", namespaces=NS),
        e.findtext("x:comment", default="", namespaces=NS),
        " ".join(l.get("href", "") for l in e.findall("a:link", NS)),
    ])
    return {
        "arxiv_id": m.group(1),
        "title": " ".join(e.findtext("a:title", default="", namespaces=NS).split()),
        "summary": summary,
        "published_at": pub,
        "updated_at": to_ts(e.findtext("a:updated", default="", namespaces=NS)),
        "primary_category": pc.get("term") if pc is not None else None,
        "categories": ",".join(c.get("term", "") for c in e.findall("a:category", NS)) or None,
        "github_repo": first_repo(text),
        "hf_model": first_model(text),
    }


def base_schema() -> pa.Schema:
    return pa.schema([
            ("as_of_date", pa.date32()), ("arxiv_id", pa.string()), ("title", pa.string()), ("summary", pa.string()),
            ("published_at", pa.timestamp("us")), ("updated_at", pa.timestamp("us")), ("primary_category", pa.string()),
            ("categories", pa.string()), ("github_repo", pa.string()), ("hf_model", pa.string()),
            ("in_window", pa.bool_()), ("hn_linked", pa.bool_()), ("fetched_at", pa.timestamp("us")),
    ])


async def fetch_source(context: oso.AsyncContext) -> pa.Table:
    if FORCE_FAIL:
        raise RuntimeError("raw_arxiv forced failure (isolation test, simulated HTTP 503)")
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    w_end = now.replace(hour=0, minute=0, second=0)
    a_start = w_end - timedelta(days=ARXIV_LOOKBACK_DAYS)
    as_of = (w_end - timedelta(days=1)).date()
    rows: dict[str, dict[str, Any]] = {}

    for cat in CATS:
        for page in range(MAX_PAGES_PER_CAT):
            url = (f"{ARXIV}?search_query=cat:{cat}&sortBy=submittedDate&sortOrder=descending"
                   f"&start={page * PAGE}&max_results={PAGE}")
            root = ET.fromstring(await fetch_text(context, url))
            entries = root.findall("a:entry", NS)
            if not entries:
                break
            oldest = w_end
            for e in entries:
                r = parse(e)
                if r is None:
                    continue
                oldest = min(oldest, r["published_at"])
                if not (a_start <= r["published_at"] < w_end) or r["arxiv_id"] in rows:
                    continue
                rows[r["arxiv_id"]] = {**r, "in_window": True, "hn_linked": False}
            if oldest < a_start or len(entries) < PAGE:
                break
            await asyncio.sleep(SPACING_SECONDS)
        await asyncio.sleep(SPACING_SECONDS)
    print(f"as_of {as_of}: {len(rows)} arXiv papers in the {ARXIV_LOOKBACK_DAYS}-day window")

    out = [{"as_of_date": as_of, **r, "fetched_at": now} for r in rows.values()]
    schema = base_schema()
    return pa.Table.from_pylist(out, schema=schema)


def redact(text: str) -> str:
    text = re.sub(r"(?i)\bbearer\s+\S+", "Bearer [redacted]", text)
    text = re.sub(r"(?i)\b(token|access_token|authorization|api[_-]?key)(\s*[=:]\s*)\S+", r"\1\2[redacted]", text)
    text = re.sub(r"\b(gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{8,}", "[redacted]", text)
    return " ".join(text.split())[:300]


@oso.model(
    external_origins=["https://export.arxiv.org"],
    capabilities=oso.Capabilities(fetch=True),
    columns=[
        oso.Column(name="as_of_date", type="date"),
        oso.Column(name="arxiv_id", type="varchar"),
        oso.Column(name="title", type="varchar"),
        oso.Column(name="summary", type="varchar"),
        oso.Column(name="published_at", type="timestamp"),
        oso.Column(name="updated_at", type="timestamp"),
        oso.Column(name="primary_category", type="varchar"),
        oso.Column(name="categories", type="varchar"),
        oso.Column(name="github_repo", type="varchar"),
        oso.Column(name="hf_model", type="varchar"),
        oso.Column(name="in_window", type="boolean"),
        oso.Column(name="hn_linked", type="boolean"),
        oso.Column(name="fetched_at", type="timestamp"),
        oso.Column(name="fetch_status", type="varchar"),
        oso.Column(name="error_class", type="varchar"),
        oso.Column(name="http_status", type="bigint"),
        oso.Column(name="error_message", type="varchar"),
        oso.Column(name="error_at", type="timestamp"),
    ],
)
async def raw_arxiv(context: oso.AsyncContext) -> oso.DataFrame:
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
