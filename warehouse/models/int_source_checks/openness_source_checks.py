# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Daily re-fetch of the Gap Map's cited openness sources, the producer for the proposals bridge.

Picks a batch of products whose openness date is due inside os-ai-map's 45-day freshness window,
re-fetches every cited openness source the way the repo's build.fetch_source does (same
User-Agent, GitHub blob -> raw rewrite, redirects followed, transient statuses retried, the
403 Accept-Encoding retry, bot walls treated as transient) and records the outcome against the
digest in currentai.registry.product_score_sources.

Revision 8 checks each source for the claims build/reverify.py checks it for, read from that
table's `source_claims` column (build/source_claims.py writes it), and judges them the way
reverify_product does, one cited position and one claim at a time:

  * a `weights` or `availability` claim is read from the Hugging Face record the source cites:
    its gate, its visibility and its file list (reverify._hub_access_verdict, ported verbatim).
    It runs on an unchanged body too, so an identical digest cannot pass a record whose fields
    contradict the claim, and a disagreement is not offered to the shows-match;
  * a license claim on a changed body is read from a GitHub repository or license API, or a
    Hugging Face model or dataset API (reverify._spdx_verdict). It confirms when the served id is
    one the export lists in `license_match`, refutes when it is another (a dataset card abstains
    instead), and abstains on a "no answer" value;
  * anything else that abstains falls back to the recorded `shows` (reverify._shows_confirms).

A source whose claims are empty is one a repo run never reads, and it is not fetched. A matching
license id corroborates the recorded license; it is not a reading of the license's terms.

The batch size comes from currentai.ops_source_checks.batch_settings, which the source-check
batch agent rewrites. Products are walked oldest first in a cycle of ceil(due / batch) days, so
each due product is checked once per cycle without the model reading its own history.

currentai.proposals.proposals turns a product whose every source came back unchanged or verified
into a `redate` proposal. The applier in the repo fetches everything again and decides on its own.

Revision 9 is revision 8's code unchanged, released again so that its release locks against the
registry export that carries `source_claims`: revision 8 was staged before that column was
published, and a release reads its upstreams' columns as they stood when it was staged.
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
HF_DATASET_PATTERN = r"^https://huggingface\.co/api/datasets/[^/?#]+/[^/?#]+/?$"
LICENSE_ABSTAIN = {
    "github": ["", "noassertion"],
    "huggingface_model": ["", "other", "cc"],
    "huggingface_dataset": ["", "other", "cc"],
}
SCOPE_PREFIX = r"(?i)^\s*(code|model)\s+"
CONFIRMS = "confirms"
REFUTES = "refutes"
ABSTAINS = "abstains"
DISAGREES = "disagrees"

# ---- weights and availability, read from the Hub record the source cites: build/reverify.py,
# ---- verbatim. The platform takes only literal values at the top level, so the patterns are
# ---- strings (matched case-insensitively, as the repo compiles them) and the sets are lists.
# ---- tests/test_producer_parity.py compares every one with the repo's and runs both sides over
# ---- one set of records.
HF_RECORD_PATTERNS = {
    "model": '^https://huggingface\\.co/api/models/([^/?#]+(?:/[^/?#]+)?)/?(?:\\?[^#]*)?$',
    "dataset": '^https://huggingface\\.co/api/datasets/([^/?#]+(?:/[^/?#]+)?)/?(?:\\?[^#]*)?$',
}
HUB_CLAIM_KIND = {"weights": "model", "availability": "dataset"}
HUB_CLAIM_STATES = {
    "weights": {"open": ['auto', 'manual', 'unrestricted']},
    "availability": {
        'public': ['unrestricted'],
        'ungated': ['unrestricted'],
        'downloadable': ['unrestricted'],
        'open': ['unrestricted'],
        'yes': ['unrestricted'],
        'false': ['unrestricted'],
        'auto': ['auto'],
        'manual': ['manual'],
        'terms-acceptance': ['auto'],
        'terms-acceptance+contact-info': ['auto'],
        'hf-gated': ['auto', 'manual'],
        'gated': ['auto', 'manual'],
    },
}
KEY_BOUND_VALUES = {'yes': 'ungated', 'false': 'gated'}
GATE_ASSERTIONS = {
    'unrestricted': '\\bungated\\b|\\bnot gated\\b|\\bwithout (?:a|any) gate\\b|\\bno gate\\b|\\bgat(?:ed|ing)\\W{0,5}(?:(?:is|as|set to|reported as)\\W{1,5})?false\\b',
    'auto': '\\bgat(?:ed|ing)\\W{0,5}(?:(?:is|as|set to|reported as)\\W{1,5})?auto\\b|\\bauto[- ]approv',
    'manual': '\\bgat(?:ed|ing)\\W{0,5}(?:(?:is|as|set to|reported as)\\W{1,5})?manual\\b|\\bmanual(?:ly)? approv',
}
ABSENT_WEIGHTS = '\\bno (?:model )?weights?(?: files?| shards?)?\\b|\\bwithout (?:any )?weights\\b|\\bonly (?:an? )?(?:LoRA )?adapters?\\b|\\badapters? only\\b'
WEIGHT_SUFFIXES = ['.safetensors', '.bin', '.gguf', '.ggml', '.pt', '.pth', '.ckpt', '.onnx',
                   '.onnx_data', '.h5', '.msgpack', '.nemo', '.tflite', '.pdparams', '.pdiparams',
                   '.npz', '.mlmodel', '.keras', '.llamafile']
CHECKPOINT_SHARD = '(?:^|/)d/[0-9a-f]{16,}$|\\.data-\\d{5}-of-\\d{5}$'
CHECKPOINT_METADATA = '^(?:_checkpoint_metadata|_metadata|_sharding|manifest\\.ocdbt|checkpoint|saved_model\\.pb|keras_metadata\\.pb|fingerprint\\.pb)$|\\.index$'
NOT_WEIGHTS = '^(?:training_args|optimizer|scheduler|scaler|rng_state|trainer_state)|tokenizer'
KNOWN_NOT_WEIGHTS = ['.md', '.txt', '.json', '.jsonl', '.yaml', '.yml', '.py', '.ipynb', '.sh',
                     '.bat', '.jinja', '.png', '.jpg', '.jpeg', '.gif', '.svg', '.webp', '.pdf',
                     '.rst', '.html', '.css', '.js', '.toml', '.cfg', '.ini', '.csv',
                     '.gitattributes', '.gitignore', '.ds_store', '.tiktoken', '.wav', '.flac',
                     '.mp3', '.mp4', '.md5', '.sig', '.lock', '.cff']
KNOWN_NOT_WEIGHT_NAMES = '^(?:license|notice|copying|readme|citation)(?:\\.|$)|spiece|sentencepiece|vocab|merges|\\.spm$'
ADAPTER_FILE = '^adapter_'
PLACEHOLDER_BYTES = 1024
DATA_SUFFIXES = ['.parquet', '.arrow', '.jsonl', '.json', '.csv', '.tsv', '.txt', '.zip', '.tar',
                 '.gz', '.tgz', '.bz2', '.xz', '.zst', '.7z', '.h5', '.hdf5', '.npy', '.npz',
                 '.feather', '.avro', '.orc', '.lance', '.db', '.sqlite', '.wav', '.flac', '.mp3',
                 '.ogg', '.opus', '.mp4', '.webm', '.xml', '.pkl', '.pickle', '.warc', '.conll',
                 '.conllu']
NOT_DATA = ['citation.txt', 'config.json', 'croissant.json', 'dataset_dict.json', 'dataset_info.json',
            'dataset_infos.json', 'license.txt', 'notice.txt', 'package.json', 'readme.txt',
            'requirements.txt', 'state.json']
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
  SELECT DISTINCT product_slug, source_url, source_content_sha256, source_shows, source_claims
  FROM currentai.registry.product_score_sources
  WHERE axis = 'openness' AND source_url IS NOT NULL
    AND source_claims IS NOT NULL AND source_claims NOT IN ('', '[]')
),
prod AS (
  SELECT product_slug, min(openness_last_verified) AS last_verified
  FROM currentai.registry.product_scores
  WHERE openness_last_verified IS NOT NULL
  GROUP BY product_slug
),
due AS (
  SELECT p.product_slug, p.last_verified,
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
       src.source_url, src.source_content_sha256, src.source_shows, src.source_claims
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


def read_body(body: bytes) -> str:
    """reverify._read_body: the bytes decoded, replacement characters for bad UTF-8, and HTML
    entities unescaped."""
    return html.unescape(body.decode("utf-8", errors="replace"))


def license_verdict(source_url: str, body: bytes, license_match: list[str] | None) -> tuple[str, str]:
    """reverify._spdx_verdict, given the license ids the export lists as the recorded license
    (`source_claims.license_match`): CONFIRMS, REFUTES or ABSTAINS, and on REFUTES the id served.

    The repo compares `normalize_license(fresh).lower()` with the recorded license's normal form.
    `normalize_license` drops a `code`/`model` scope and an `assumed-` prefix and then applies
    the alias table, so the ids that compare equal are exactly the export's list after the same
    two prefixes are dropped here. A null list is a compound or missing license, which abstains.
    A dataset card confirms or abstains and never refutes."""
    if not license_match:
        return ABSTAINS, ""
    if re.match(GITHUB_LICENSE_PATTERN, source_url) or re.match(GITHUB_REPO_PATTERN, source_url):
        source = "github"
    elif re.match(HF_MODEL_PATTERN, source_url):
        source = "huggingface_model"
    elif re.match(HF_DATASET_PATTERN, source_url):
        source = "huggingface_dataset"
    else:
        return ABSTAINS, ""
    try:
        payload = json.loads(read_body(body))
    except ValueError:
        return ABSTAINS, ""
    if not isinstance(payload, dict):
        return ABSTAINS, ""
    card = payload.get("cardData")
    card = card if isinstance(card, dict) else {}
    if source == "github":
        lic = payload.get("license")
        spdx = lic.get("spdx_id") if isinstance(lic, dict) else None
    elif source == "huggingface_model":
        spdx = card.get("license") or payload.get("license")
    else:
        spdx = card.get("license")
        if isinstance(spdx, list):
            spdx = spdx[0] if len(spdx) == 1 else None
    if not isinstance(spdx, str) or spdx.strip().lower() in LICENSE_ABSTAIN[source]:
        return ABSTAINS, ""
    fresh = re.sub(SCOPE_PREFIX, "", spdx.strip()).strip()
    fresh = re.sub(r"(?i)^assumed-", "", fresh).strip().lower()
    if fresh in set(license_match):
        return CONFIRMS, ""
    if source == "huggingface_dataset":
        return ABSTAINS, ""
    return REFUTES, spdx.strip()


def hub_access(payload: dict) -> str | None:
    """reverify._hub_access: `unrestricted`, `auto`, `manual`, `private` or `disabled`, or None
    when the record does not say. `private` and `disabled` must both be present and false."""
    if payload.get("disabled") is True:
        return "disabled"
    if payload.get("private") is True:
        return "private"
    if payload.get("private") is not False or payload.get("disabled") is not False:
        return None
    gated = payload.get("gated")
    if gated is False:
        return "unrestricted"
    if gated in ("auto", "manual"):
        return gated
    return None


def hub_files(payload: dict, kind: str) -> str | None:
    """reverify._hub_files: `weights`, `adapter` or `none` for a model; `data`, `script` or `none`
    for a dataset. None when the file list is missing or incomplete, or when a model's list holds
    no recognized weights beside a file of unknown kind or checkpoint metadata without shards."""
    siblings = payload.get("siblings")
    if not isinstance(siblings, list):
        return None
    full = adapter = data = script = unknown = metadata = 0
    for sibling in siblings:
        name = sibling.get("rfilename") if isinstance(sibling, dict) else None
        if not isinstance(name, str):
            return None
        base = name.rsplit("/", 1)[-1].lower()
        size = sibling.get("size")
        if isinstance(size, int) and size < PLACEHOLDER_BYTES:
            continue
        if kind == "model":
            if (re.search(NOT_WEIGHTS, base, re.IGNORECASE) or base.endswith(tuple(KNOWN_NOT_WEIGHTS))
                    or re.search(KNOWN_NOT_WEIGHT_NAMES, base, re.IGNORECASE)):
                continue
            if re.search(CHECKPOINT_SHARD, name.lower(), re.IGNORECASE):
                full += 1
            elif re.search(CHECKPOINT_METADATA, base, re.IGNORECASE):
                metadata += 1
            elif base.endswith(tuple(WEIGHT_SUFFIXES)):
                if re.match(ADAPTER_FILE, base, re.IGNORECASE):
                    adapter += 1
                else:
                    full += 1
            else:
                unknown += 1
        elif base.endswith(".py"):
            script += 1
        elif base.endswith(tuple(DATA_SUFFIXES)) and base not in NOT_DATA:
            data += 1
    if kind == "model":
        header_ = payload.get("safetensors")
        if full and isinstance(header_, dict) and header_.get("total") == 0:
            full = 0
        if full:
            return "weights"
        if unknown or metadata:
            return None
        return "adapter" if adapter else "none"
    return "data" if data else "script" if script else "none"


def hub_access_verdict(dim: str, url: str, status: int | None, body: bytes | None, key: str,
                       value: object, text: str, shows: str = "") -> tuple[str, str]:
    """reverify._hub_access_verdict: CONFIRMS, DISAGREES or ABSTAINS on one recorded `weights` or
    `availability` claim, from the single Hub record the source cites, and on DISAGREES what the
    record showed. `text` is the component's detail and the source's `shows`, read only for a gate
    state they name; `shows` alone is read for a record cited for holding no weights."""
    kind = HUB_CLAIM_KIND.get(dim)
    claims = HUB_CLAIM_STATES.get(dim, {})
    if kind is None or isinstance(value, bool) or not isinstance(value, str):
        return ABSTAINS, ""
    value = value.strip().lower()
    if KEY_BOUND_VALUES.get(value, key) != key:
        return ABSTAINS, ""
    expected = frozenset(claims.get(value) or ())
    match = re.match(HF_RECORD_PATTERNS[kind], url)
    if not expected or not match or status != 200 or body is None:
        return ABSTAINS, ""
    try:
        payload = json.loads(read_body(body))
    except ValueError:
        return ABSTAINS, ""
    if not isinstance(payload, dict) or str(payload.get("id", "")).lower() != match.group(1).lower():
        return ABSTAINS, ""
    if kind == "model" and re.search(ABSENT_WEIGHTS, shows or "", re.IGNORECASE):
        return ABSTAINS, ""
    named = frozenset(state for state, pattern in GATE_ASSERTIONS.items() if re.search(pattern, text, re.IGNORECASE))
    if len(named) > 1 or not named <= expected:
        return ABSTAINS, ""
    expected = named or expected
    access = hub_access(payload)
    if access is None:
        return ABSTAINS, ""
    if access not in expected:
        return DISAGREES, f"access {access}, the claim allows {'/'.join(sorted(expected))}"
    files = hub_files(payload, kind)
    if files is None:
        return ABSTAINS, ""
    if kind == "model" and files != "weights":
        return DISAGREES, f"file list holds {'only adapters' if files == 'adapter' else 'no weight files'}"
    if kind == "dataset" and files != "data":
        return ABSTAINS, ""
    return CONFIRMS, ""


def judge_position(claims: list[dict], recorded_digest: str | None, digest: str, url: str,
                   status: int | None, body: bytes, shows: str | None) -> tuple[str, str | None]:
    """One cited position's outcome, the way reverify_product judges it claim by claim:
    `unchanged` (same digest, nothing disagrees), `verified` (body changed, every claim
    reconfirmed) or `changed`, with a note on what decided it.

    An unchanged digest passes every claim except a Hub record that disagrees, which is checked on
    the unchanged body too. A disagreement and a refutation are not offered to the shows-match."""
    unchanged = digest == recorded_digest
    how = []
    for claim in claims:
        dim = str(claim.get("dimension") or "")
        check = claim.get("check")
        if check == "hub":
            verdict, found = hub_access_verdict(
                dim, url, status, body, str(claim.get("key") or ""), claim.get("value"),
                f"{claim.get('detail') or ''} {shows or ''}", shows=shows or "")
        elif check == "license":
            verdict, found = (ABSTAINS, "") if unchanged else license_verdict(url, body, claim.get("license_match"))
        elif check == "shows":
            verdict, found = ABSTAINS, ""
        else:
            return "changed", f"{dim}: a claim this revision cannot read ({check})"
        if unchanged and verdict != DISAGREES:
            continue
        if verdict == CONFIRMS:
            how.append(f"{dim} by the license id it serves" if check == "license" else f"{dim} by the Hub record")
            continue
        if verdict == DISAGREES:
            return "changed", f"{dim}: the Hub record disagrees ({found})"
        if verdict == REFUTES:
            return "changed", f"{dim}: it serves license {found}, not the recorded one"
        if shows_confirms(shows, body):
            how.append(f"{dim} by the recorded shows")
            continue
        return "changed", None
    if unchanged:
        return "unchanged", None
    return "verified", "body changed; reconfirmed " + ", ".join(how) if how else None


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
    """Fetch one cited URL and judge each position that cites it (`row["positions"]`, one
    (digest, shows, claims) per citation); the worst outcome is the URL's."""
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
        rank = {"unchanged": 0, "verified": 1, "changed": 2}
        worst = ("unchanged", None)
        for recorded, shows, claims in row["positions"]:
            if not recorded:
                continue  # a citation with no digest is one a repo run does not read
            judged = judge_position(claims, recorded, digest, str(row["source_url"]),
                                    int(res.status), body, shows)
            if rank[judged[0]] > rank[worst[0]] or (judged[0] == worst[0] and worst[1] is None):
                worst = judged
        out["outcome"], out["note"] = worst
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
    # One fetch per (product, URL); each citation of it is judged against its own digest, shows
    # and claims, as reverify judges positions. A citation whose claims do not parse fails closed.
    grouped: dict[tuple[str, str], dict] = {}
    for r in rows:
        try:
            claims = json.loads(r["source_claims"])
        except (TypeError, ValueError):
            claims = [{"dimension": "unreadable", "check": "unreadable"}]
        g = grouped.setdefault((r["product_slug"], r["source_url"]), {**r, "positions": []})
        if r["source_content_sha256"] and not g["source_content_sha256"]:
            g["source_content_sha256"] = r["source_content_sha256"]
        g["positions"].append((r["source_content_sha256"], r["source_shows"], claims))
    rows = list(grouped.values())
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
