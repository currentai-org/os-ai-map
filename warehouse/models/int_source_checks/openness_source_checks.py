# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Daily re-fetch of the Gap Map's cited openness sources, the producer for the proposals bridge.

Picks a batch of products whose openness date is due inside os-ai-map's 45-day freshness window,
re-fetches every cited openness source the way the repo's build.fetch_source does (same
User-Agent, GitHub blob -> raw rewrite, redirects followed, transient statuses retried, the
403 Accept-Encoding retry, bot walls treated as transient) and records the outcome against the
digest in currentai.registry.product_score_sources. A source whose body changed is confirmed
the two ways build/reverify.py confirms one: a GitHub repository or license API, or a Hugging
Face model API, that serves the product's recorded license id (`_spdx_verdict`), or a recorded
`shows` that still checks out (`_shows_confirms`). A served license id that differs is a refutation
and is not offered to the shows-match.

The batch size comes from currentai.ops_source_checks.batch_settings, which the source-check
batch agent rewrites. Products are walked oldest first in a cycle of ceil(due / batch) days, so
each due product is checked once per cycle without the model reading its own history.

currentai.proposals.proposals turns a product whose every source came back unchanged into a
`redate` proposal. The applier in the repo fetches everything again and decides on its own.
"""

import asyncio
import gzip
import hashlib
import html
import json
import re
import time
from collections.abc import Mapping
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

import oso
import pandas as pd

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 os-ai-map-verification/1.0"
TRANSIENT = [403, 408, 425, 429, 500, 502, 503, 504]
AUTH_REJECTED = [401]
RETRIES = 5
BACKOFF = 2.0
TIMEOUT = 20
MAX_REDIRECTS = 30
GITHUB_HOSTS = ["github.com", "raw.githubusercontent.com", "api.github.com"]
BOT_WALL_MARKERS = [
    "<title>Client Challenge</title>",
    "JavaScript is disabled in your browser",
    "Enable JavaScript and cookies to continue",
    "Checking your browser before accessing",
]
BOT_WALL_MAX_BYTES = 25000
MIN_FRAGMENT_CHARS = 24
SMART_DOUBLE_QUOTES = "\u201c\u201d\u201e\u201f\u2033"
PLACEHOLDER_SHOWS = ["flagship phase-C verification source"]
GITHUB_LICENSE_PATTERN = r"^https://api\.github\.com/repos/[^/]+/[^/]+/license/?$"
GITHUB_REPO_PATTERN = r"^https://api\.github\.com/repos/[^/]+/[^/]+/?$"
HF_MODEL_PATTERN = r"^https://huggingface\.co/api/models/.+$"
LICENSE_ABSTAIN = {"github": ["", "noassertion"], "huggingface_model": ["", "other", "cc"]}
LICENSE_ALIASES = {"gplv3": "gpl-3.0", "agplv3": "agpl-3.0"}
HARD_MAX_BATCH = 150
DEADLINE_SECONDS = 220

SELECT_BATCH = """
WITH settings AS (
  SELECT CAST(batch_size AS bigint) AS batch_size,
         CAST(sla_days AS bigint) AS sla_days,
         CAST(lead_days AS bigint) AS lead_days,
         CAST(max_batch_size AS bigint) AS max_batch_size
  FROM currentai.ops_source_checks.batch_settings
  ORDER BY CAST(set_on AS date) DESC
  LIMIT 1
),
src AS (
  SELECT product_slug, source_url, source_content_sha256, max(source_shows) AS source_shows
  FROM currentai.registry.product_score_sources
  WHERE axis = 'openness' AND admitted AND source_url IS NOT NULL
  GROUP BY product_slug, source_url, source_content_sha256
),
prod AS (
  SELECT product_slug, min(openness_last_verified) AS last_verified,
         arbitrary(openness_components) AS components
  FROM currentai.registry.product_scores
  WHERE openness_last_verified IS NOT NULL
  GROUP BY product_slug
),
due AS (
  SELECT p.product_slug, p.last_verified, p.components,
         row_number() OVER (ORDER BY p.last_verified, p.product_slug) - 1 AS rn,
         count(*) OVER () AS n_due
  FROM prod p CROSS JOIN settings s
  WHERE CAST(p.last_verified AS date) <= current_date - (s.sla_days - s.lead_days) * INTERVAL '1' DAY
    AND p.product_slug IN (SELECT product_slug FROM src WHERE source_content_sha256 IS NOT NULL)
),
plan AS (
  SELECT d.*, s.batch_size AS b,
         CAST(ceil(CAST(d.n_due AS double) / s.batch_size) AS bigint) AS cycle_days,
         date_diff('day', DATE '2026-12-10', current_date) AS day_no
  FROM due d CROSS JOIN settings s
)
SELECT plan.product_slug, plan.last_verified, plan.b AS batch_size, plan.n_due,
       plan.components AS openness_components, src.source_url, src.source_content_sha256, src.source_shows
FROM plan JOIN src ON src.product_slug = plan.product_slug
WHERE plan.rn >= (plan.day_no % plan.cycle_days) * plan.b
  AND plan.rn < (plan.day_no % plan.cycle_days + 1) * plan.b
ORDER BY plan.last_verified, plan.product_slug, src.source_url
"""


def canonical(url: str) -> str:
    """build.check_refetch.canonical: a GitHub blob URL read as its raw file."""
    prefix = "https://github.com/"
    if url.startswith(prefix):
        parts = url[len(prefix):].split("/", 3)
        if len(parts) == 4 and parts[2] == "blob":
            return f"https://raw.githubusercontent.com/{parts[0]}/{parts[1]}/{parts[3]}"
    return url


def bot_wall(body: bytes) -> str | None:
    if len(body) > BOT_WALL_MAX_BYTES:
        return None
    text = body.decode("utf-8", "replace")
    for marker in BOT_WALL_MARKERS:
        if marker in text:
            return marker
    return None


def header(headers: Mapping[str, str] | None, name: str) -> str:
    for key, value in (headers or {}).items():
        if str(key).lower() == name.lower():
            return str(value)
    return ""


def decoded(res: oso.FetchResponse) -> bytes:
    """The body as requests' `response.content` would hold it: content-encoding undone."""
    body = res.body or b""
    if isinstance(body, str):
        body = body.encode("utf-8")
    if body[:2] == b"\x1f\x8b" and "gzip" in header(res.headers, "content-encoding").lower():
        try:
            return gzip.decompress(body)
        except Exception:
            return body
    return body


def normalize_text(text: str) -> str:
    return " ".join(text.split())


def shows_fragments(shows: str) -> list[str] | None:
    """reverify._shows_fragments: the quoted material inside a curator's `shows`, or None
    when the quotes do not pair off."""
    text = normalize_text(shows)
    for ch in SMART_DOUBLE_QUOTES:
        text = text.replace(ch, '"')
    parts = text.split('"')
    if len(parts) % 2 == 0:
        return None
    return [f for f in (p.strip() for p in parts[1::2]) if f]


def shows_confirms(shows: str | None, body: bytes) -> bool:
    """reverify._shows_confirms: the whole `shows` sentence occurs in the fresh body, or every
    fragment quoted in it does and at least one is MIN_FRAGMENT_CHARS long."""
    if not shows or any(m in normalize_text(shows) for m in PLACEHOLDER_SHOWS):
        return False
    text = normalize_text(html.unescape(body.decode("utf-8", errors="replace")))
    if normalize_text(shows) in text:
        return True
    fragments = shows_fragments(shows)
    if fragments is None or not any(len(f) >= MIN_FRAGMENT_CHARS for f in fragments):
        return False
    return all(f in text for f in fragments)


def recorded_license(components: str | None) -> str | None:
    """The one license name the product's openness components record, read the way
    check_rubric reads it: the `license` clause (split on `;` at paren depth zero), refused when
    it joins licenses with `+` at depth zero, its detail cut off at the first `(` or `,`, a
    `code`/`model`/`app` scope and an `assumed-` prefix dropped."""
    if not components:
        return None
    clauses = []
    depth = 0
    current = ""
    for ch in components:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        if ch == ";" and depth == 0:
            clauses.append(current)
            current = ""
        else:
            current += ch
    clauses.append(current)
    value = ""
    for clause in clauses:
        key, sep, rest = clause.partition(":")
        if sep and key.strip() == "license":
            value = rest.strip()
    if not value:
        return None
    depth = 0
    for ch in value:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif ch == "+" and depth == 0:
            return None
    name = re.split(r"[(,]", value, maxsplit=1)[0].strip()
    name = re.sub(r"(?i)^(code|model|app)[ =]", "", name).strip()
    name = re.sub(r"(?i)^assumed-", "", name).strip()
    return name or None


def license_verdict(source_url: str, body: bytes, recorded: str | None) -> str:
    """reverify._spdx_verdict: "confirms", "refutes" or "abstains" on the recorded license, from
    a GitHub repository or license API, or a Hugging Face model API. Every other URL, a compound
    or missing recorded license, an unreadable body and a "no answer" value abstain."""
    if not recorded:
        return "abstains"
    if re.match(GITHUB_LICENSE_PATTERN, source_url) or re.match(GITHUB_REPO_PATTERN, source_url):
        source = "github"
    elif re.match(HF_MODEL_PATTERN, source_url):
        source = "huggingface_model"
    else:
        return "abstains"
    try:
        payload = json.loads(html.unescape(body.decode("utf-8", errors="replace")))
    except ValueError:
        return "abstains"
    if not isinstance(payload, dict):
        return "abstains"
    spdx = None
    if source == "github":
        lic = payload.get("license")
        if isinstance(lic, dict):
            spdx = lic.get("spdx_id")
    else:
        card = payload.get("cardData")
        if isinstance(card, dict):
            spdx = card.get("license")
        if spdx is None:
            spdx = payload.get("license")
    if not isinstance(spdx, str) or spdx.strip().lower() in LICENSE_ABSTAIN[source]:
        return "abstains"
    fresh = spdx.strip().lower()
    want = recorded.strip().lower()
    if LICENSE_ALIASES.get(fresh, fresh) == LICENSE_ALIASES.get(want, want):
        return "confirms"
    return "refutes"


async def get_once(context: oso.AsyncContext, url: str, headers: dict[str, str]) -> tuple[oso.FetchResponse, str]:
    """One GET with redirects followed, as requests.get(allow_redirects=True) does."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        res = await context.fetch(current, headers=headers, timeout=TIMEOUT)
        if res.status in (301, 302, 303, 307, 308):
            location = header(res.headers, "location")
            if not location:
                return res, current
            current = urljoin(current, location)
            if urlparse(current).hostname not in GITHUB_HOSTS:
                headers = {k: v for k, v in headers.items() if k != "Authorization"}
            continue
        return res, current
    raise RuntimeError("too many redirects")


async def check_source(context: oso.AsyncContext, token: str, started: float, row: dict) -> dict:
    url = canonical(str(row["source_url"]))
    out = {
        "fetched_url": url, "final_url": None, "http_status": None, "content_sha256": None,
        "bytes": None, "attempts": 0, "outcome": "error", "note": None,
    }
    if not row["source_content_sha256"]:
        out["outcome"] = "no_digest"
        return out
    auth = bool(token) and urlparse(url).hostname in GITHUB_HOSTS
    encoding_retried = False
    while True:
        if time.monotonic() - started > DEADLINE_SECONDS:
            out["outcome"] = "not_reached"
            out["note"] = "run deadline reached before this source was read"
            return out
        out["attempts"] += 1
        headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
        if auth:
            headers["Authorization"] = f"Bearer {token}"
        try:
            res, final = await get_once(context, url, headers)
        except Exception as exc:
            if out["attempts"] <= RETRIES:
                await asyncio.sleep(BACKOFF * out["attempts"])
                continue
            out["outcome"] = "transient"
            out["note"] = f"{type(exc).__name__}: {str(exc)[:200]}"
            return out
        if auth and res.status in AUTH_REJECTED:
            auth = False
            continue
        if res.status == 403 and not encoding_retried:
            encoding_retried = True
            retry_headers = {**headers, "Accept-Encoding": "gzip"}
            try:
                retried, retried_final = await get_once(context, url, retry_headers)
                out["attempts"] += 1
                if retried.status not in TRANSIENT:
                    res, final = retried, retried_final
                else:
                    res = retried
            except Exception:
                pass
        if res.status in TRANSIENT and out["attempts"] <= RETRIES:
            await asyncio.sleep(BACKOFF * out["attempts"])
            continue
        body = decoded(res)
        out["http_status"] = int(res.status)
        out["final_url"] = final
        out["bytes"] = len(body)
        if res.status in TRANSIENT:
            out["outcome"] = "transient"
            out["note"] = f"HTTP {res.status} after {out['attempts']} attempts"
            return out
        wall = bot_wall(body)
        if wall:
            out["outcome"] = "transient"
            out["note"] = f"bot challenge page ({wall})"
            return out
        digest = hashlib.sha256(body).hexdigest()
        out["content_sha256"] = digest
        if digest == row["source_content_sha256"]:
            out["outcome"] = "unchanged"
            return out
        verdict = license_verdict(str(row["source_url"]), body,
                                  recorded_license(row.get("openness_components")))
        if verdict == "confirms":
            out["outcome"] = "verified"
            out["note"] = "body changed; the license id it serves is the recorded license"
        elif verdict == "refutes":
            out["outcome"] = "changed"
            out["note"] = "the license id it serves differs from the recorded license"
        elif shows_confirms(row.get("source_shows"), body):
            out["outcome"] = "verified"
            out["note"] = "body changed; the recorded shows still checks out"
        else:
            out["outcome"] = "changed"
        return out


@oso.model(
    depends_on=[
        "currentai.ops_source_checks.batch_settings",
        "currentai.registry.product_score_sources",
        "currentai.registry.product_scores",
    ],
    external_origins=[
        "https://raw.githubusercontent.com",
        "https://huggingface.co",
        "https://github.com",
        "https://ungh.cc",
        "https://api.github.com",
        "https://cdn.jsdelivr.net",
        "https://pypi.org",
        "https://arxiv.org",
        "https://repos.ecosyste.ms",
        "https://registry.npmjs.org",
    ],
    secrets=["GITHUB_TOKEN"],
    environment_name="Default",
    capabilities=oso.Capabilities(fetch=True),
    columns=[
        oso.Column(name="checked_on", type="date"),
        oso.Column(name="product_slug", type="varchar"),
        oso.Column(name="source_url", type="varchar"),
        oso.Column(name="openness_last_verified", type="varchar"),
        oso.Column(name="recorded_sha256", type="varchar"),
        oso.Column(name="fetched_url", type="varchar"),
        oso.Column(name="final_url", type="varchar"),
        oso.Column(name="http_status", type="bigint"),
        oso.Column(name="content_sha256", type="varchar"),
        oso.Column(name="bytes", type="bigint"),
        oso.Column(name="attempts", type="bigint"),
        oso.Column(name="outcome", type="varchar"),
        oso.Column(name="note", type="varchar"),
        oso.Column(name="batch_size", type="bigint"),
        oso.Column(name="products_due", type="bigint"),
        oso.Column(name="checked_at", type="timestamp"),
    ],
)
async def openness_source_checks(context: oso.AsyncContext) -> oso.DataFrame:
    started = time.monotonic()
    result = await context.query(SELECT_BATCH)
    batch = await result.as_pd()
    rows = batch.to_dict("records")
    if rows:
        cap = min(int(rows[0]["batch_size"]), HARD_MAX_BATCH)
        keep = []
        for slug in dict.fromkeys(r["product_slug"] for r in rows):
            keep.append(slug)
            if len(keep) >= cap:
                break
        rows = [r for r in rows if r["product_slug"] in set(keep)]
    try:
        token = await context.secret("GITHUB_TOKEN")
    except Exception:
        token = ""
    checks = await asyncio.gather(*(check_source(context, token, started, r) for r in rows))
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    out = []
    for r, c in zip(rows, checks):
        out.append({
            "checked_on": now.date(),
            "product_slug": r["product_slug"],
            "source_url": r["source_url"],
            "openness_last_verified": r["last_verified"],
            "recorded_sha256": r["source_content_sha256"],
            "fetched_url": c["fetched_url"],
            "final_url": c["final_url"],
            "http_status": c["http_status"],
            "content_sha256": c["content_sha256"],
            "bytes": c["bytes"],
            "attempts": c["attempts"],
            "outcome": c["outcome"],
            "note": c["note"],
            "batch_size": r["batch_size"],
            "products_due": r["n_due"],
            "checked_at": now,
        })
    df = pd.DataFrame(out, columns=[
        "checked_on", "product_slug", "source_url", "openness_last_verified", "recorded_sha256",
        "fetched_url", "final_url", "http_status", "content_sha256", "bytes", "attempts",
        "outcome", "note", "batch_size", "products_due", "checked_at",
    ])
    df = df.drop_duplicates(subset=["checked_on", "product_slug", "source_url"])
    df["checked_on"] = pd.to_datetime(df["checked_on"]).dt.date
    for col in ["http_status", "bytes", "attempts", "batch_size", "products_due"]:
        df[col] = df[col].astype("Int64")
    df["checked_at"] = pd.to_datetime(df["checked_at"]).astype("datetime64[us]")
    return df
