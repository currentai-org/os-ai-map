# ────── PLATFORM MIRROR (read-only) ──────
# A snapshot of a model that runs on the OSO platform to build one of the gap map's
# tables. The platform is the source of truth; nothing deploys from this copy, and
# editing it here changes nothing. See README.md and manifest.yaml in this folder.

"""Daily candidate selection from the discovery feed, the producer for new-candidate proposals.

Reads the newest day of currentai.discovery.discovery_feed and keeps the repositories and Hugging
Face models the feed saw for the first time that day, that state a license, and that the map does
not already hold: no product artifact, no registry row and no resolution-ledger ruling names them
or the repository or model the feed links them to (matched case-insensitively). That is the same
dedup docs/workflows/discover-candidates.md runs before a sweep.

Retrieval cutoff, predeclared and disclosed in the bridge's pull request: walk each kind in
descending order of its own traction signal (stars for a repository, likes for a model, with a
floor of MIN_STARS and MIN_LIKES) until MAX_REPOS repositories and MAX_MODELS models are judged.
A model whose repository name marks a weight-format conversion (GGUF, GPTQ, AWQ, EXL2, MLX, ONNX,
FP8, NVFP4, INT4, INT8 and the like) is parked as `format_conversion` and does not take a slot.
That is a retrieval scope and not an identity ruling: R-2026-11-21-d does not let a tag or a name
alone resolve a quantization to a model, so nothing here says what the conversion is a copy of.

Each judged candidate is shown to the platform LLM with the map's categories, read live from
currentai.registry.categories, and the products its publishing account already has on the map.
The LLM suggests one category or none, and names the account's product the candidate is a version
or variant of, if it is one. That is a suggestion (ruling R-2026-11-21-c): the applier in the
repository checks the category exists and resolves every artifact against its own registry, and a
person approves by merging. Nothing the LLM says is written to the registry.

Every row the walk reaches is written with one outcome, so the table is the batch record:

    proposed           a category was suggested and the candidate is no variant: one proposal
    no_category        the LLM found no category that fits; parked with its reason
    variant            a version or variant of a product the account already has; parked
    format_conversion  a weight-format conversion; parked without a judgment
    unreadable         the LLM's reply for it could not be read; parked
    not_reached        the token cap was reached before it was judged

currentai.proposals.proposals turns each `proposed` row into one new-candidate proposal, using the
proposal_id, artifacts_json and evidence_json written here.
"""

import json
import re
from datetime import datetime, timezone

import oso
import pandas as pd

MAX_REPOS = 30
MAX_MODELS = 10
MIN_STARS = 100
MIN_LIKES = 10
BATCH = 8
MAX_TOKENS = 80000
MAX_REPLY_TOKENS = 1600
FEED_MAX_AGE_DAYS = 3
USER_AGENT = "os-ai-map-discovery/1.0"
FORMAT_CONVERSION = (
    r"(?i)(^|[-_.])(gguf|gptq|awq|exl2|exl3|mlx|onnx|openvino|nvfp4|mxfp4|fp8|fp4|int8|int4|"
    r"w4a16|w8a8|bnb|[2-8]bit|q[2-8](_k)?(_[msl])?)([-_.]|$)"
)
DESCRIPTION_CHARS = 400
CATEGORY_CHARS = 220
ARXIV = r"^\d{4}\.\d{4,5}$"
OWNER_NAME = r"^[^/\s]+/[^/\s]+$"


def select_candidates():
    """The pool: first-seen, licensed, unmapped repositories and models, ranked within each kind."""
    return f"""
WITH feed AS (
  SELECT *
  FROM currentai.discovery.discovery_feed
  WHERE as_of_date = (SELECT max(as_of_date) FROM currentai.discovery.discovery_feed)
),
known AS (
  SELECT artifact_kind, lower(artifact_id) AS aid FROM currentai.registry.product_artifacts
  UNION
  SELECT artifact_kind, lower(artifact_id) FROM currentai.registry.tail_products
  WHERE artifact_id IS NOT NULL
  UNION
  SELECT artifact_kind, lower(artifact_id) FROM currentai.registry.resolution_ledger
),
fresh AS (
  SELECT f.*,
         CASE f.entity_type WHEN 'repo' THEN 'github' ELSE 'huggingface_model' END AS artifact_kind,
         CASE f.entity_type WHEN 'repo' THEN f.stars ELSE f.likes END AS rank_metric
  FROM feed f
  WHERE f.first_seen_at = f.as_of_date
    AND f.as_of_date >= current_date - INTERVAL '{FEED_MAX_AGE_DAYS}' DAY
    AND f.entity_type IN ('repo', 'model')
    AND regexp_like(f.artifact_id, '^[^/\\s]+/[^/\\s]+$')
    AND f.license IS NOT NULL
    AND lower(trim(f.license)) NOT IN ('', 'noassertion', 'other', 'unknown', 'none')
),
novel AS (
  SELECT fr.*
  FROM fresh fr
  WHERE NOT EXISTS (SELECT 1 FROM known k
                    WHERE k.artifact_kind = fr.artifact_kind AND k.aid = lower(fr.artifact_id))
    AND NOT EXISTS (SELECT 1 FROM known k
                    WHERE k.artifact_kind = 'github' AND k.aid = lower(fr.linked_repo))
    AND NOT EXISTS (SELECT 1 FROM known k
                    WHERE k.artifact_kind = 'huggingface_model' AND k.aid = lower(fr.linked_model))
),
ranked AS (
  SELECT n.*,
         row_number() OVER (PARTITION BY n.artifact_kind
                            ORDER BY n.rank_metric DESC, lower(n.artifact_id)) AS rank_in_kind
  FROM novel n
  WHERE (n.artifact_kind = 'github' AND n.rank_metric >= {MIN_STARS})
     OR (n.artifact_kind = 'huggingface_model' AND n.rank_metric >= {MIN_LIKES})
)
SELECT CAST(as_of_date AS varchar) AS observed_on, artifact_kind, artifact_id, url, name,
       description, license, category AS feed_category,
       array_join(discovery_sources, ',') AS discovery_sources,
       CAST(stars AS bigint) AS stars, CAST(likes AS bigint) AS likes,
       CAST(downloads_30d AS bigint) AS downloads_30d, CAST(hn_points AS bigint) AS hn_points,
       linked_repo, linked_model, linked_paper, CAST(rank_in_kind AS bigint) AS rank_in_kind
FROM ranked
WHERE rank_in_kind <= {3 * max(MAX_REPOS, MAX_MODELS)}
ORDER BY artifact_kind, rank_in_kind
"""


SELECT_CATEGORIES = """
SELECT slug, display_name, description
FROM currentai.registry.categories
WHERE status IN ('published', 'preliminary')
ORDER BY slug
"""

# The products each publishing account already has, keyed by platform family and lower-cased
# account, so the LLM can say whether a candidate is a version of one of them.
SELECT_PUBLISHERS = """
SELECT CASE WHEN artifact_kind = 'github' THEN 'github' ELSE 'huggingface' END AS family,
       lower(split_part(artifact_id, '/', 1)) AS account,
       array_join(array_sort(array_distinct(array_agg(product_slug))), ',') AS products
FROM (
  SELECT artifact_kind, artifact_id, product_slug FROM currentai.registry.product_artifacts
  UNION ALL
  SELECT artifact_kind, artifact_id, slug FROM currentai.registry.tail_products
  WHERE artifact_id IS NOT NULL
)
WHERE artifact_kind IN ('github', 'huggingface_model', 'huggingface_dataset')
  AND strpos(artifact_id, '/') > 0
GROUP BY 1, 2
"""

SYSTEM = """You sort newly discovered open source AI projects into the categories of a public map
of the AI stack. The map catalogs products people use to build, train, evaluate, serve or use AI
systems: models, datasets, software and hardware. You get the map's categories and a list of
candidates, each with what a public feed knows about it.

For each candidate, answer:
- category_slug: the one category whose description fits the candidate as a product, or "none".
  Answer "none" when no description fits, and when the candidate is a tutorial, course, book,
  list of links, demo, personal configuration, or software whose purpose is not AI.
- variant_of: if publisher_products is not empty and the candidate is a new version, size,
  checkpoint, format or edition of one of those products, that product's slug exactly as given;
  otherwise an empty string.
- reason: at most 20 words, saying what the candidate is.

Answer every candidate once, by its artifact_id. Use only the information given."""

OUTPUT = [
    "observed_on", "artifact_kind", "artifact_id", "url", "name", "description", "license",
    "feed_category", "discovery_sources", "stars", "likes", "downloads_30d", "hn_points",
    "rank_in_kind", "hf_pipeline_tag", "hf_base_models", "publisher_products", "outcome",
    "category_slug", "variant_of", "reason", "proposal_id", "artifacts_json", "evidence_json",
    "model_alias", "batch_tokens", "selected_at",
]


def present(value):
    if value is None:
        return False
    try:
        return not pd.isna(value)
    except (TypeError, ValueError):
        return True


def text(value):
    return str(value) if present(value) else ""


def number(value):
    return int(value) if present(value) else None


def parse_json_reply(content):
    raw = (content or "").strip()
    if raw.startswith("```"):
        lines = raw.split("\n")[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        raw = "\n".join(lines).strip()
    return json.loads(raw)


def hf_details(context, model_id):
    """Pipeline tag and declared base models from the Hugging Face API, or blanks on any failure."""
    try:
        res = context.fetch(f"https://huggingface.co/api/models/{model_id}",
                            headers={"User-Agent": USER_AGENT}, timeout=20)
        if res.status != 200:
            return "", ""
        data = res.json() or {}
    except Exception:
        return "", ""
    bases = []
    for tag in data.get("tags") or []:
        if isinstance(tag, str) and tag.startswith("base_model:") and tag.count(":") >= 2:
            relation, base = tag.split(":", 2)[1:]
            entry = f"{relation}:{base}"
            if entry not in bases:
                bases.append(entry)
    return text(data.get("pipeline_tag")), ",".join(bases[:4])


def artifacts_for(row):
    """The candidate's identifiers, keyed as a registry row is; only well-formed ones."""
    out = {row["artifact_kind"]: row["artifact_id"]}
    if row["artifact_kind"] != "github" and re.match(OWNER_NAME, text(row.get("linked_repo"))):
        out["github"] = text(row["linked_repo"])
    if row["artifact_kind"] != "huggingface_model" and re.match(OWNER_NAME, text(row.get("linked_model"))):
        out["huggingface_model"] = text(row["linked_model"])
    if re.match(ARXIV, text(row.get("linked_paper"))):
        out["arxiv"] = text(row["linked_paper"])
    return out


def evidence_for(row, judged):
    """What the producer saw, as discovery_signal objects (docs/schemas/proposal.schema.json)."""
    metrics = {k: number(row.get(k)) for k in ("stars", "likes", "downloads_30d", "hn_points")}
    metrics["rank_in_kind"] = number(row.get("rank_in_kind"))
    feed_summary = text(row.get("description"))[:DESCRIPTION_CHARS]
    facts = [f"license {text(row.get('license'))}"]
    if text(row.get("feed_category")):
        facts.append(f"feed category {text(row.get('feed_category'))}")
    if row.get("hf_base_models"):
        facts.append(f"declared base models {row['hf_base_models']}")
    signals = [{
        "url": text(row["url"]),
        "source": f"discovery_feed {text(row['observed_on'])}: {text(row.get('discovery_sources'))}"[:200],
        "summary": (f"{feed_summary} ({'; '.join(facts)})" if feed_summary else "; ".join(facts))[:2000],
        "metrics": metrics,
    }]
    signals.append({
        "url": text(row["url"]),
        "source": "category suggestion by the platform LLM (economy); a proposal, not a ruling",
        "summary": (f"{judged['category_slug']}: {judged['reason']}"
                    + (f" Publisher's products on the map: {row['publisher_products']}."
                       if row.get("publisher_products") else ""))[:2000],
    })
    return signals


@oso.model(
    depends_on=[
        "currentai.discovery.discovery_feed",
        "currentai.registry.categories",
        "currentai.registry.product_artifacts",
        "currentai.registry.resolution_ledger",
        "currentai.registry.tail_products",
    ],
    external_origins=["https://huggingface.co"],
    capabilities=oso.Capabilities(llm=True, fetch=True),
    columns=[
        oso.Column(name="observed_on", type="date"),
        oso.Column(name="artifact_kind", type="varchar"),
        oso.Column(name="artifact_id", type="varchar"),
        oso.Column(name="url", type="varchar"),
        oso.Column(name="name", type="varchar"),
        oso.Column(name="description", type="varchar"),
        oso.Column(name="license", type="varchar"),
        oso.Column(name="feed_category", type="varchar"),
        oso.Column(name="discovery_sources", type="varchar"),
        oso.Column(name="stars", type="bigint"),
        oso.Column(name="likes", type="bigint"),
        oso.Column(name="downloads_30d", type="bigint"),
        oso.Column(name="hn_points", type="bigint"),
        oso.Column(name="rank_in_kind", type="bigint"),
        oso.Column(name="hf_pipeline_tag", type="varchar"),
        oso.Column(name="hf_base_models", type="varchar"),
        oso.Column(name="publisher_products", type="varchar"),
        oso.Column(name="outcome", type="varchar"),
        oso.Column(name="category_slug", type="varchar"),
        oso.Column(name="variant_of", type="varchar"),
        oso.Column(name="reason", type="varchar"),
        oso.Column(name="proposal_id", type="varchar"),
        oso.Column(name="artifacts_json", type="varchar"),
        oso.Column(name="evidence_json", type="varchar"),
        oso.Column(name="model_alias", type="varchar"),
        oso.Column(name="batch_tokens", type="bigint"),
        oso.Column(name="selected_at", type="timestamp(6)"),
    ],
)
def new_candidates(context: oso.Context) -> oso.DataFrame:
    pool = context.query(select_candidates()).as_pd().to_dict("records")
    categories = context.query(SELECT_CATEGORIES).as_pd().to_dict("records")
    publishers = {
        (r["family"], r["account"]): r["products"]
        for r in context.query(SELECT_PUBLISHERS).as_pd().to_dict("records")
    }
    slugs = [c["slug"] for c in categories]
    selected_at = datetime.now(timezone.utc).replace(tzinfo=None)

    # The walk: park conversions, take the first MAX_* of each kind for the LLM.
    walked, to_judge = [], []
    taken = {"github": 0, "huggingface_model": 0}
    limit = {"github": MAX_REPOS, "huggingface_model": MAX_MODELS}
    for r in pool:
        kind = r["artifact_kind"]
        if taken[kind] >= limit[kind]:
            continue
        family = "github" if kind == "github" else "huggingface"
        r["publisher_products"] = publishers.get(
            (family, r["artifact_id"].split("/", 1)[0].lower()), "")
        r["hf_pipeline_tag"], r["hf_base_models"] = "", ""
        if kind == "huggingface_model" and re.search(FORMAT_CONVERSION, r["artifact_id"].split("/", 1)[1]):
            r["outcome"] = "format_conversion"
            r["reason"] = "the repository name marks a weight-format conversion"
            walked.append(r)
            continue
        if kind == "huggingface_model":
            r["hf_pipeline_tag"], r["hf_base_models"] = hf_details(context, r["artifact_id"])
        taken[kind] += 1
        walked.append(r)
        to_judge.append(r)

    category_list = [
        {"slug": c["slug"], "name": text(c["display_name"]),
         "description": text(c["description"])[:CATEGORY_CHARS]}
        for c in categories
    ]
    spent, unreadable_batches = 0, []
    for start in range(0, len(to_judge), BATCH):
        batch = to_judge[start:start + BATCH]
        if spent >= MAX_TOKENS or not slugs:
            for r in batch:
                r["outcome"], r["reason"] = "not_reached", "the run's token cap was reached first"
            continue
        payload = {
            "categories": category_list,
            "candidates": [{
                "artifact_id": r["artifact_id"],
                "kind": "repository" if r["artifact_kind"] == "github" else "Hugging Face model",
                "name": text(r.get("name")),
                "description": text(r.get("description"))[:DESCRIPTION_CHARS],
                "license": text(r.get("license")),
                "feed_category": text(r.get("feed_category")),
                "pipeline_tag": r["hf_pipeline_tag"],
                "declared_base_models": r["hf_base_models"],
                "publisher_products": r["publisher_products"].split(",") if r["publisher_products"] else [],
            } for r in batch],
        }
        schema = {
            "type": "object",
            "properties": {"items": {"type": "array", "items": {
                "type": "object",
                "properties": {
                    "artifact_id": {"type": "string"},
                    "category_slug": {"type": "string", "enum": slugs + ["none"]},
                    "variant_of": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["artifact_id", "category_slug", "variant_of", "reason"],
                "additionalProperties": False,
            }}},
            "required": ["items"],
            "additionalProperties": False,
        }
        reply = context.ai.completion(
            model="economy",
            messages=[
                {"role": "system", "content": SYSTEM},
                {"role": "user", "content": json.dumps(payload)},
            ],
            max_tokens=MAX_REPLY_TOKENS,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "candidate_categories", "strict": True, "schema": schema},
            },
        )
        tokens = int(reply["usage"]["total_tokens"])
        spent += tokens
        content = reply["choices"][0]["message"]["content"]
        try:
            answers = {
                str(item["artifact_id"]).lower(): item
                for item in parse_json_reply(content)["items"]
                if isinstance(item, dict) and "artifact_id" in item
            }
        except (ValueError, KeyError, TypeError, AttributeError):
            answers = {}
            unreadable_batches.append(f"{len(batch)} candidates ({tokens} tokens): {str(content)[:120]!r}")
        for r in batch:
            r["batch_tokens"], r["model_alias"] = tokens, "economy"
            item = answers.get(r["artifact_id"].lower())
            if item is None or item.get("category_slug") not in slugs + ["none"]:
                r["outcome"], r["reason"] = "unreadable", "no readable answer for this candidate"
                continue
            category = item["category_slug"]
            products = r["publisher_products"].split(",") if r["publisher_products"] else []
            variant = text(item.get("variant_of")).strip()
            r["reason"] = text(item.get("reason")).strip()[:300]
            r["category_slug"] = None if category == "none" else category
            r["variant_of"] = variant if variant in products else None
            if category == "none":
                r["outcome"] = "no_category"
            elif r["variant_of"]:
                r["outcome"] = "variant"
            else:
                proposal_id = f"new-candidate:{r['artifact_kind']}:{r['artifact_id'].lower()}:{category}"
                if len(proposal_id) > 200:  # the bridge's schema caps an id at 200 characters
                    r["outcome"], r["reason"] = "unreadable", f"proposal id over 200 characters; {r['reason']}"
                    continue
                r["outcome"], r["proposal_id"] = "proposed", proposal_id
                r["artifacts_json"] = json.dumps(artifacts_for(r), sort_keys=True)
                r["evidence_json"] = json.dumps(
                    evidence_for(r, {"category_slug": category, "reason": r["reason"]}))

    # One unreadable batch is left for a person to see; most batches unreadable fails the run.
    judged_batches = (len(to_judge) + BATCH - 1) // BATCH
    if unreadable_batches and len(unreadable_batches) * 2 > judged_batches:
        raise RuntimeError(
            f"{len(unreadable_batches)} of {judged_batches} category replies were unreadable, e.g. "
            + "; ".join(unreadable_batches[:2]))

    out = pd.DataFrame([{**{c: r.get(c) for c in OUTPUT}, "selected_at": selected_at} for r in walked],
                       columns=OUTPUT)
    out = out.drop_duplicates(subset=["observed_on", "artifact_kind", "artifact_id"])
    out["observed_on"] = pd.to_datetime(out["observed_on"]).dt.date
    for col in ["stars", "likes", "downloads_30d", "hn_points", "rank_in_kind", "batch_tokens"]:
        out[col] = out[col].astype("Int64")
    for col in [c for c in OUTPUT if c not in (
            "observed_on", "stars", "likes", "downloads_30d", "hn_points", "rank_in_kind",
            "batch_tokens", "selected_at")]:
        out[col] = out[col].astype("object").where(out[col].notna(), None)
    # The platform takes microsecond timestamps only; pandas defaults to nanoseconds.
    out["selected_at"] = pd.to_datetime(out["selected_at"]).astype("datetime64[us]")
    return out
