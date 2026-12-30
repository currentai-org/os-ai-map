"""Serialize the registry — what exists — to flat CSVs for downstream consumers.

This is deliberately NOT `serialize.py`. That module builds the scored payload the
notebooks render. This one emits only the *declarative* layer: which products,
organizations and categories exist, and how they relate. Scores are excluded on
purpose, because scoring is computed downstream and flows back out; if scores
appeared here the registry would become a scoreboard and the dependency would
point the wrong way.

Emitted tables (one CSV each, written to build/registry/):

  products              slug, display_name, type, description, comments, steward, languages
                        (`languages` is the dataset's sorted ISO 639-3 codes joined with a
                         comma, empty for a product that declares none; `steward` is an
                         org slug, empty unless governance sits outside the owning org)
  organizations         slug, display_name, type, homepage, github, country
  categories            slug, display_name, description, strapline,
                        weight_adopt, weight_cap, arc_name, layer, group_name,
                        group_slug, status
  tail_products          slug, display_name, product_type, org_slug,
                        category_slug, artifact_kind, artifact_id, artifact_url
  product_artifacts     product_slug, product_type, artifact_kind, artifact_id,
                        artifact_url, not_primary_channel
                        (kinds: github, huggingface_model, huggingface_dataset,
                         pypi, npm, crates, arxiv)
  product_categories    product_slug, category_slug
  product_organizations product_slug, org_slug
  product_lineage       product_slug, relation, target
  resolution_ledger     artifact_kind, artifact_id, relation, verdict, resolves_to,
                        boundary, decided_in, decided_on, note
                        (grain: one row per (artifact_kind, artifact_id, relation,
                         resolves_to) -- a product_membership ruling names the product
                         it is about, so the same artifact may carry a separate row per
                         product it has been weighed against)
  product_aliases       alias, product_slug
  org_handles           platform, handle, org_slug
  model_families        pattern, product_slug, note, decided_in
  organization_aliases  alias, org_slug
  product_end_of_life   product_slug, end_date, after, on_or_before, source_url, accessed,
                        ended_confirmed, ended_source_url
                        (`end_date` is empty where no source gives the exact day; an ended
                         product then has the window `after`..`on_or_before` instead, and
                         `ended_confirmed` is empty until its ending is confirmed)
  category_order        category_slug, display_order
                        (every category, counting from 1 in taxonomy.yaml's sequence)
  product_pages         product_slug, artifact_type, url
                        (web pages that identify a product and are not measured: `homepage`,
                         or `model` for a closed model's official page. Kept out of
                         `product_artifacts`, whose readers count its rows)
  artifact_main_products
                        artifact_kind, artifact_id, artifact_url, product_slug
                        (grain: one row per artifact that several products list and that
                         names its main one; the first two columns join `product_artifacts`, or
                         `product_pages` on its type and URL when the artifact is a web page)
  category_preferred_signals
                        category_slug, axis, position, signal
                        (best first, from 1; no rows for a category that sets none)

The last three exist only in `data/`, so they are read from there and not from `sources/`.
`publish_registry` refuses the whole publish when a table that has loaded before has no rows, so
removing the last alias, ending or preferred signal from the repo needs its table dropped first.
A category's stage and gaps are computed from scores, so `serialize_scores` publishes them.

`arxiv` exists so citation lookups join on an exact identifier. Matching papers
by product name was measured at 2 correct out of 10 — APPS resolved to a medical
software paper with 25k citations and MATH to a psychology paper with 3.4k, both
of which would have looked entirely credible in a table.

Two structural notes:

  * Membership is declared on the parent — categories and organizations each list
    their products — so it is inverted here into join tables.
  * A category's `layer` is never stored on the category. It is derived from
    whichever arc contains it in taxonomy.yaml, matching the comment in that file.
    Storing it twice is how the two drift apart.

Usage:
    uv run python -m build.serialize_registry            # write CSVs
    uv run python -m build.serialize_registry --check    # verify, write nothing
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import yaml

from build import data_format
from build.identity import ARXIV_ID, canonical, homepage_canonical_url, id_from_url
from build.resolution import artifact_of as _ledger_artifact_of
from build.resolution import load as load_resolution_ledger
from build.resolution import relation_of as _ledger_relation_of
from build.serialize import _aliases
from build.taxonomy import arc_categories, arc_grouped_categories, category_statuses
from build.validate import load_sources, published_products
from build.vocabulary import lineage_relations

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "build" / "registry"

ARTIFACT_KINDS = (
    "github",
    "huggingface_model",
    "huggingface_dataset",
    "pypi",
    "npm",
    "crates",
    "arxiv",
    "homebrew",
    "docker",
)
LINEAGE_RELATIONS = lineage_relations()

TABLES: dict[str, tuple[str, ...]] = {
    # `steward` and `languages` are appended so the existing column order is undisturbed.
    "products": ("slug", "display_name", "type", "description", "comments", "steward", "languages"),
    "organizations": ("slug", "display_name", "type", "homepage", "github", "country"),
    "categories": (
        "slug",
        "display_name",
        "description",
        "strapline",
        "weight_adopt",
        "weight_cap",
        "arc_name",
        "layer",
        "group_name",
        "group_slug",
        "status",
    ),
    "tail_products": (
        "slug",
        "display_name",
        "product_type",
        "org_slug",
        "category_slug",
        "artifact_kind",
        "artifact_id",
        "artifact_url",
    ),
    "product_artifacts": (
        "product_slug",
        "product_type",
        "artifact_kind",
        "artifact_id",
        "artifact_url",
        # Why this artifact is not how the product ships, declared per artifact on the URL
        # wrapper in sources/products/*.yaml and carried through verbatim. Empty for all but
        # a handful of artifacts. The warehouse models that band package downloads
        # (currentai.signal_packages.downloads and .product_adoption) were written against
        # this column before anything produced it, and read NULL until it existed (#562).
        "not_primary_channel",
    ),
    "product_categories": ("product_slug", "category_slug"),
    "product_organizations": ("product_slug", "org_slug"),
    "product_lineage": ("product_slug", "relation", "target"),
    "resolution_ledger": (
        "artifact_kind",
        "artifact_id",
        "relation",
        "verdict",
        "resolves_to",
        "boundary",
        "decided_in",
        "decided_on",
        "note",
    ),
    "product_aliases": ("alias", "product_slug"),
    "org_handles": ("platform", "handle", "org_slug"),
    "model_families": ("pattern", "product_slug", "note", "decided_in"),
    "organization_aliases": ("alias", "org_slug"),
    "product_end_of_life": (
        "product_slug",
        "end_date",
        "after",
        "on_or_before",
        "source_url",
        "accessed",
        "ended_confirmed",
        "ended_source_url",
    ),
    "category_order": ("category_slug", "display_order"),
    "product_pages": ("product_slug", "artifact_type", "url"),
    "artifact_main_products": ("artifact_kind", "artifact_id", "artifact_url", "product_slug"),
    "category_preferred_signals": ("category_slug", "axis", "position", "signal"),
}

def _artifact_entries(value: object) -> list[tuple[str, str]]:
    """Artifact values as (url, not_primary_channel) pairs, the reason empty where unset.

    The wrapper object is where per-artifact metadata lives (docs/schemas/product.schema.json,
    `definitions.url`), so an artifact block is read as entries rather than as bare URLs. A bare
    string is tolerated on read exactly as `_urls` tolerates it, and carries no reason.
    """
    out: list[tuple[str, str]] = []
    if isinstance(value, str):
        return [(value, "")]
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict) and isinstance(item.get("url"), str):
                reason = item.get("not_primary_channel")
                out.append((item["url"], reason if isinstance(reason, str) else ""))
            elif isinstance(item, str):
                out.append((item, ""))
    return out


def _urls(value: object) -> list[str]:
    """Artifact values are lists of {url: ...}; tolerate a bare string too."""
    if isinstance(value, str):
        return [value]
    out: list[str] = []
    if isinstance(value, list):
        for item in value:
            if isinstance(item, dict) and isinstance(item.get("url"), str):
                out.append(item["url"])
            elif isinstance(item, str):
                out.append(item)
    return out


def artifact_id(kind: str, url: str) -> str | None:
    """Reduce a URL to the canonical identifier the relevant API expects.

    Returns None when the URL is not addressable as that artifact kind — an
    org-level GitHub link, for instance, which names no repo. Delegates the
    pattern and the canonical form to `build.identity`, except arXiv also
    accepts a bare id with no `arxiv:` wrapper (`id_from_url` requires one),
    since that is the form a tail registry row and this module's own callers
    sometimes carry.
    """
    trimmed = (url or "").rstrip("/")
    if not trimmed:
        return None
    ident = id_from_url(kind, trimmed)
    if ident is not None:
        return canonical(kind, ident)
    if kind == "arxiv":
        bare = trimmed.removeprefix("arxiv:").removeprefix("ARXIV:")
        match = ARXIV_ID.match(bare)
        return match.group(1).lower() if match else None
    return None


def product_artifact_rows(slug: str, product: dict) -> tuple[list[dict], list[str]]:
    """One product's `product_artifacts` rows, and a warning per artifact URL that names nothing.

    The one reading of a product file's artifact blocks. `build_registry` publishes these rows,
    and `build/adoption_freshness.py` reads one product's declarations through this rather than
    through the whole registry, so the planner and the routing tables cannot disagree about what
    a product declares or which of its artifacts is `not_primary_channel`.
    """
    rows: list[dict] = []
    warnings: list[str] = []
    for kind in ARTIFACT_KINDS:
        for url, not_primary_channel in _artifact_entries(product.get(kind)):
            identifier = artifact_id(kind, url)
            if identifier is None:
                warnings.append(f"product '{slug}': {kind} url names no repo: {url}")
                continue
            rows.append(
                {
                    "product_slug": slug,
                    "product_type": product.get("type", ""),
                    "artifact_kind": kind,
                    "artifact_id": identifier,
                    "artifact_url": url,
                    "not_primary_channel": not_primary_channel,
                }
            )
    return rows, warnings


def category_layers(taxonomy: dict) -> dict[str, tuple[str, str, str, str]]:
    """Map category slug -> (arc name, layer slug, group name, group slug).

    All four are derived from where the category sits rather than stored on it, which is
    why one function returns them together: a category file carries no `arc`, no `layer`
    and no `group`, and the manifest is the only declaration of any of them.
    """
    out: dict[str, tuple[str, str, str, str]] = {}
    for arc in taxonomy.get("arcs") or []:
        if not isinstance(arc, dict):
            continue
        name = arc.get("name")
        layer = arc.get("layer")
        for gname, gslug, slug, _status in arc_grouped_categories(arc):
            if isinstance(name, str) and isinstance(layer, str):
                out[slug] = (name, layer, gname, gslug)
    return out


# Appended (crates, arxiv, homepage) rather than inserted, so existing per-kind ordering
# in any downstream diff or fixture is undisturbed -- #365 added crates/arxiv as tail row
# fields but they were still absent here, so a crates- or arxiv-only tail row validated
# and then silently produced no `tail_products` row at all. `homepage` had the identical
# bug: a homepage-only tail row satisfies the `anyOf` in the schema and validates, but
# emitted zero `tail_products` rows because this list never carried it.
TAIL_ARTIFACT_KINDS = (
    "github", "pypi", "npm", "huggingface_model", "huggingface_dataset",
    "crates", "arxiv", "homepage",
)


def load_registry(root: Path = ROOT) -> dict:
    """The tail registry records, keyed by category slug.

    The same shape `build.validate.load_sources` puts under its `registry` key, loaded on its
    own for a caller that needs the tail rows and nothing else (`build.identity_eval`) --
    `load_sources` reads the whole scored corpus, which is several seconds this caller has no
    use for.
    """
    return {
        path.stem: yaml.safe_load(path.read_text()) or {}
        for path in sorted((root / "sources" / "registry").glob("*.yaml"))
    }


def tail_artifact_url(kind: str, identifier: str) -> str:
    """The dereferenceable URL for a tail row's artifact of this kind.

    Unlike the other kinds, a tail row's `homepage` field is already a full URI (see
    docs/schemas/registry.schema.json), so it goes through `homepage_canonical_url` rather
    than the per-kind templating.
    """
    if kind == "homepage":
        return homepage_canonical_url(identifier)
    if kind == "github":
        return f"https://github.com/{identifier}"
    if kind == "pypi":
        return f"https://pypi.org/project/{identifier}/"
    if kind == "npm":
        return f"https://www.npmjs.com/package/{identifier}"
    if kind == "huggingface_model":
        return f"https://huggingface.co/{identifier}"
    if kind == "huggingface_dataset":
        return f"https://huggingface.co/datasets/{identifier}"
    if kind == "crates":
        return f"https://crates.io/crates/{identifier}"
    if kind == "arxiv":
        return f"https://arxiv.org/abs/{identifier}"
    raise ValueError(kind)


def tail_product_rows(registry: dict) -> list[dict]:
    """One `tail_products` row per (tail product, declared artifact).

    Split out of `build_registry` so `build.identity_eval` can read tail declarations as
    replay truth through the same derivation rather than re-parsing `sources/registry/*.yaml`
    with its own idea of which fields are artifacts. `artifact_id` carries a homepage's full
    canonical URL (host + path), not the bare domain -- a homepage is evidence, not identity,
    and two products sharing a company's domain at different paths are not a collision (see
    docs/reference/identity.md). SQL that wants the domain alone derives it from this URL
    rather than reading a separate column; `homepage_domain` stays available for that
    derivation but is not stored here.
    """
    rows: list[dict] = []
    for category_slug, record in sorted(registry.items()):
        for product in record.get("products") or []:
            for kind in TAIL_ARTIFACT_KINDS:
                identifier = product.get(kind)
                if not identifier:
                    continue
                row_artifact_id = canonical("homepage", identifier) if kind == "homepage" else identifier
                rows.append(
                    {
                        "slug": product.get("slug", ""),
                        "display_name": product.get("display_name", ""),
                        "product_type": product.get("type", ""),
                        "org_slug": product.get("org", ""),
                        "category_slug": category_slug,
                        "artifact_kind": kind,
                        "artifact_id": row_artifact_id,
                        "artifact_url": tail_artifact_url(kind, identifier),
                    }
                )
    return rows


def end_of_life_row(slug: str, eol: dict) -> dict:
    """One product's `product_end_of_life` row. Bounds are never passed off as the date."""
    ended = eol.get("ended") or {}
    return {
        "product_slug": slug,
        "end_date": eol.get("date", ""),
        "after": eol.get("after", ""),
        "on_or_before": eol.get("on_or_before", ""),
        "source_url": eol.get("source", ""),
        "accessed": eol.get("accessed", ""),
        "ended_confirmed": ended.get("confirmed", ""),
        "ended_source_url": ended.get("source", ""),
    }


def data_only_rows(data: dict) -> tuple[dict[str, list[dict]], list[str]]:
    """The tables whose facts `sources/` cannot hold, and an error per artifact that can't be keyed.

    `data` is what `build.data_format.load` returns.
    """
    tables: dict[str, list[dict]] = {
        "product_pages": [], "artifact_main_products": [], "category_preferred_signals": []}
    errors: list[str] = []
    types = data_format.artifact_sources(data["artifact_types"])
    for slug, product in sorted(data["products"].items()):
        for artifact in product.get("artifacts") or []:
            url = artifact["url"]
            source = data_format.source_of(artifact["type"], url, types)
            if isinstance(source, str):
                errors.append(f"product '{slug}': {source}")
                continue
            if not source.formats:
                tables["product_pages"].append(
                    {"product_slug": slug, "artifact_type": artifact["type"], "url": url})
            # Written from the main product's own entry, so an artifact gets one row however many
            # products list it. data_format.check holds them to one main product that lists it.
            if artifact.get("main_product") != slug:
                continue
            kind = source.artifact_kind if source.formats else artifact["type"]
            identifier = artifact_id(kind, url) if source.formats else url
            if identifier is None:
                errors.append(f"product '{slug}': shared artifact {url} has no {kind} id")
                continue
            tables["artifact_main_products"].append(
                {"artifact_kind": kind, "artifact_id": identifier, "artifact_url": url,
                 "product_slug": slug})
    for slug, category in sorted(data["categories"].items()):
        for axis, signals in sorted((category.get("preferred_signals") or {}).items()):
            tables["category_preferred_signals"] += [
                {"category_slug": slug, "axis": axis, "position": position, "signal": signal}
                for position, signal in enumerate(signals, 1)]
    tables["artifact_main_products"].sort(key=lambda r: (r["artifact_kind"], r["artifact_id"]))
    return tables, errors


def build_registry(
    sources: dict, data: dict | None = None
) -> tuple[dict[str, list[dict]], list[str], list[str]]:
    """Return (tables, errors, warnings).

    Without `data` (see `data_only_rows`), the tables that only `data/` can fill stay empty.

    Errors are structural — a reference that points at nothing, a product with no
    category or no organization. Those break any downstream join, so they fail. Once `data/`
    holds the products, one may have no category, and then has no `product_categories` row.

    Warnings are data-quality: an artifact URL that names no addressable resource,
    such as a GitHub org rather than a repo. Those cost coverage but break nothing,
    and choosing the right replacement is a curation decision, so they do not fail.
    """
    products: dict = sources["products"]
    organizations: dict = sources["organizations"]
    categories: dict = sources["categories"]
    registry: dict = sources.get("registry") or {}
    layers = category_layers(sources.get("taxonomy") or {})
    statuses = category_statuses(sources.get("taxonomy") or {})

    tables: dict[str, list[dict]] = {name: [] for name in TABLES}
    errors: list[str] = []
    warnings: list[str] = []

    # Two products sharing a display_name render as two identically labeled entries,
    # so a reader cannot tell them apart and cannot tell whether the map is double
    # counting. Slugs are unique by construction — they are filenames — so nothing
    # caught this, and four collisions accumulated: 'Nemotron 3', 'GPT-4.1',
    # 'Gemini 3.5 Flash' and 'GitHub Copilot'.
    #
    # A warning rather than an error, because the collisions are not one defect. Some
    # are genuinely two product surfaces needing distinct labels (Copilot's agent mode
    # vs its IDE assistant); others are one product entered twice and the fix is a
    # deletion, which is a curation decision. Failing the build would force whoever
    # hits it next to pick under time pressure.
    by_display_name: dict[str, list[str]] = {}
    for slug, product in sorted(products.items()):
        name = (product.get("display_name") or "").strip()
        if name:
            by_display_name.setdefault(name, []).append(slug)
    for name, slugs in sorted(by_display_name.items()):
        if len(slugs) > 1:
            where = ", ".join(
                f"{slug} ({', '.join(c for c, spec in sorted(categories.items()) if slug in (spec.get('products') or [])) or 'no category'})"
                for slug in slugs
            )
            warnings.append(f"display_name {name!r} is shared by {len(slugs)} products: {where}")

    for slug, product in sorted(products.items()):
        tables["products"].append(
            {
                "slug": slug,
                "display_name": product.get("display_name", ""),
                "type": product.get("type", ""),
                "description": product.get("description", ""),
                "comments": product.get("comments", ""),
                "steward": product.get("steward", ""),
                # A list in a flat CSV cell: sorted codes joined by a comma. Not flattened to the
                # first element the way `organizations.github` is, because the first language of
                # a multilingual dataset is not a summary of it.
                "languages": ",".join(product.get("languages") or []),
            }
        )
        rows, unaddressable = product_artifact_rows(slug, product)
        tables["product_artifacts"].extend(rows)
        warnings.extend(unaddressable)
        if product.get("end_of_life"):
            tables["product_end_of_life"].append(end_of_life_row(slug, product["end_of_life"]))
        lineage = product.get("lineage")
        if isinstance(lineage, dict):
            for relation in LINEAGE_RELATIONS:
                for target in lineage.get(relation) or []:
                    if isinstance(target, str):
                        tables["product_lineage"].append(
                            {"product_slug": slug, "relation": relation, "target": target}
                        )

    for slug, org in sorted(organizations.items()):
        # `organizations.github` is flattened to the first declared account URL, matching
        # every other single-valued column in this table -- the full set of accounts (and
        # every other platform handle) lives in `org_handles`, which a consumer joins on
        # `org_slug` for the complete roster.
        github_urls = _urls(org.get("github"))
        tables["organizations"].append(
            {
                "slug": slug,
                "display_name": org.get("display_name", ""),
                "type": org.get("type", ""),
                "homepage": org.get("homepage", ""),
                "github": github_urls[0] if github_urls else "",
                "country": org.get("country", ""),
            }
        )
        for alias in org.get("aliases") or []:
            tables["organization_aliases"].append({"alias": alias, "org_slug": slug})
        for product_slug in org.get("products") or []:
            if product_slug not in products:
                errors.append(f"organization '{slug}' lists unknown product '{product_slug}'")
                continue
            tables["product_organizations"].append(
                {"product_slug": product_slug, "org_slug": slug}
            )

    # Org handles live in their own file (sources/org_handles.yaml), not on the organization
    # record -- see docs/reference/identity.md. `org` is checked against the real org set
    # here too, matching the model_families pattern below: build.validate already gates this,
    # but a caller that runs serialize_registry standalone must not silently drop a bad row.
    for entry in sorted(
        (sources.get("org_handles") or {}).get("handles") or [],
        key=lambda e: (e.get("org", ""), e.get("platform", ""), e.get("handle", "")),
    ):
        org_slug, platform, handle = entry.get("org"), entry.get("platform"), entry.get("handle")
        if org_slug not in organizations:
            errors.append(
                f"org_handles: handle {platform}:{handle!r} names unknown organization "
                f"'{org_slug}'"
            )
            continue
        tables["org_handles"].append(
            {"platform": platform, "handle": handle, "org_slug": org_slug}
        )

    for slug, category in sorted(categories.items()):
        arc_name, layer, group_name, group_slug = layers.get(slug, ("", "", "", ""))
        if not layer:
            errors.append(f"category '{slug}' sits in no arc in taxonomy.yaml")
        weights = category.get("weights") or {}
        tables["categories"].append(
            {
                "slug": slug,
                "display_name": category.get("display_name", ""),
                "description": category.get("description", ""),
                "strapline": category.get("strapline", ""),
                "weight_adopt": weights.get("adopt", ""),
                "weight_cap": weights.get("cap", ""),
                "arc_name": arc_name,
                "layer": layer,
                "group_name": group_name,
                "group_slug": group_slug,
                "status": statuses.get(slug, ""),
            }
        )
        for product_slug in category.get("products") or []:
            if product_slug not in products:
                errors.append(f"category '{slug}' lists unknown product '{product_slug}'")
                continue
            tables["product_categories"].append(
                {"product_slug": product_slug, "category_slug": slug}
            )

    ordered = [slug for arc in (sources.get("taxonomy") or {}).get("arcs") or []
               for slug, _status in arc_categories(arc)]
    tables["category_order"] = [
        {"category_slug": slug, "display_order": position}
        for position, slug in enumerate(ordered, 1)]

    if data is not None:
        rows, data_errors = data_only_rows(data)
        tables.update(rows)
        errors.extend(data_errors)

    tables["tail_products"].extend(tail_product_rows(registry))

    # The decision memory: one row per (artifact, relation, resolves_to) ruling, exactly the
    # grain `build.resolution.load` keys on -- a `product_membership` ruling is a statement
    # about ONE product, so the same artifact may carry a separate `member_of`/`not_member_of`
    # row per product it has been weighed against. Sorted for determinism, since this feeds the
    # same daily automated PR the other tables do.
    ledger = load_resolution_ledger()
    for entry in sorted(
        ledger.values(),
        key=lambda e: (*_ledger_artifact_of(e), _ledger_relation_of(e), e.get("resolves_to") or ""),
    ):
        kind, canonical_id = _ledger_artifact_of(entry)
        relation = _ledger_relation_of(entry)
        tables["resolution_ledger"].append(
            {
                "artifact_kind": kind,
                "artifact_id": canonical_id,
                "relation": relation,
                "verdict": entry.get("verdict", ""),
                "resolves_to": entry.get("resolves_to") or entry.get("product") or "",
                "boundary": entry.get("boundary") or "",
                "decided_in": entry.get("decided_in") or "",
                "decided_on": entry.get("decided_on") or "",
                "note": entry.get("note") or "",
            }
        )

    # Model families: which release-name patterns bridge to which tier-level product slug.
    # Every `product` is checked against the real product set here too -- build.validate
    # already gates this, but a caller that runs serialize_registry standalone (as
    # build.validate does not) must not silently drop a bad row.
    for entry in sorted(
        (sources.get("model_families") or {}).get("families") or [],
        key=lambda e: e.get("pattern", ""),
    ):
        product_slug = entry.get("product")
        if product_slug not in products:
            errors.append(
                f"model_families: pattern '{entry.get('pattern')}' names unknown product "
                f"'{product_slug}'"
            )
            continue
        tables["model_families"].append(
            {
                "pattern": entry.get("pattern", ""),
                "product_slug": product_slug,
                "note": entry.get("note", ""),
                "decided_in": entry.get("decided_in", ""),
            }
        )

    tables["organization_aliases"].sort(key=lambda row: row["alias"])
    tables["org_handles"].sort(key=lambda row: (row["platform"], row["handle"], row["org_slug"]))

    # Aliases, published products only -- must match build.serialize._aliases exactly
    # (same helper, same "published" set) so the table and the notebook payload can never
    # disagree about which redirects exist.
    published = published_products(sources.get("taxonomy") or {}, categories)
    product_aliases = _aliases(products, organizations, published, set())["products"]
    for alias, product_slug in sorted(product_aliases.items()):
        tables["product_aliases"].append({"alias": alias, "product_slug": product_slug})

    placed = {row["product_slug"] for row in tables["product_categories"]}
    owned = {row["product_slug"] for row in tables["product_organizations"]}
    if not sources.get("category_optional"):
        for slug in sorted(set(products) - placed):
            errors.append(f"product '{slug}' is in no category")
    for slug in sorted(set(products) - owned):
        errors.append(f"product '{slug}' has no organization")

    return tables, errors, warnings


def write_tables(
    tables: dict[str, list[dict]],
    out_dir: Path,
    spec: dict[str, tuple[str, ...]] | None = None,
) -> None:
    """Write one CSV per declared table. `spec` defaults to the registry's own.

    Shared with build/serialize_rubric.py, which emits a different table set into
    the same directory, so the column order comes from the caller's spec rather
    than from this module's TABLES.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, columns in (spec or TABLES).items():
        path = out_dir / f"{name}.csv"
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(columns))
            writer.writeheader()
            writer.writerows(tables[name])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="validate only, write nothing")
    parser.add_argument("--out", type=Path, default=OUT_DIR, help="output directory")
    args = parser.parse_args()

    sources = load_sources(ROOT)
    data, unreadable = data_format.load(ROOT)
    if unreadable:
        for error in unreadable:
            print(f"  - {error}", file=sys.stderr)
        return 1
    tables, errors, warnings = build_registry(sources, data)

    for name in TABLES:
        print(f"  {name:<26} {len(tables[name]):>5} rows")

    if warnings:
        print(f"\n{len(warnings)} warning(s) - coverage lost, nothing broken:")
        for warning in warnings:
            print(f"  - {warning}")

    if errors:
        print(f"\n{len(errors)} error(s) - these break downstream joins:", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1

    if args.check:
        print("\ncheck only: nothing written")
        return 0

    write_tables(tables, args.out)
    print(f"\nwrote {len(TABLES)} CSVs to {args.out.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
