"""Compile sources/ (+ frozen long-tail) into the notebook_data.json payload.

Reproduces the exact structure the live notebook consumes:
  { descriptions, layer_order[], group_order[],
    categories: {cid: {label, arc, layer, group, group_slug, products[]}},
    order[], n_total, n_active, generated, version, released, contract, long_tail }
"""
from datetime import date
from pathlib import Path
import json
import math
import re
import tomllib
import yaml

from build.depth_ladder import CATEGORY as DEPTH_CATEGORY, UNRESOLVED_REASONS
from build.depth_ladder import compute as depth_compute
from build.check_rubric import components_parts, components_string
from build.taxonomy import arc_grouped_categories
from build.vocabulary import is_ended, lineage_relations

ROOT = Path(__file__).resolve().parents[1]

PRODUCT_KEY_ORDER = ["slug", "product", "org_slug", "org", "type", "steward", "languages",
                     "description",
                     "openness", "adoption", "capability", "overall_score", "overall_basis", "tier",
                     "maturity", "mature", "end_of_life", "ended",
                     "freshness", "version_note", "lineage"]

# --- Gap analysis (category-level stage + gaps) -----------------------------
# Mirrors the open / open-ish / closed verdict in docs/openness-class-map.json
# (the canonical map). Kept inline here so serialize is self-contained; if these
# diverge from the JSON, the JSON is source of truth.
_GAP_OPEN = {"open_source", "open", "open_core", "open_hardware"}
_GAP_OPENISH = {"open_weights", "source_available", "gated", "open_toolchain"}
_MATURE_MIN = 4.5          # blended adoption/capability score for a product to be "mature"
_STAGE5_MIN_MATURE = 4     # mature fully-open products needed for Stage 5 (Mature Open Ecosystem)
_CAPABLE_MIN = 4           # raw capability below which an open option is "not capable yet"
_ADOPTED_MIN = 4           # raw adoption below which an open option is "not adopted yet"
# Product-level score tiers, banded on the overall score -- the adoption/capability blend, or
# adoption alone where capability is unmeasured. Leading is 4.5+, Strong is 4.0 <= score < 4.5.
# The bands are honest about how the number was reached: they name a score over the product's
# available measured axes, not a claim about both. Where both axes are measured they are whole
# numbers 1-5, so clearing 4.5 always needs a 5 on at least one axis -- but whether the partner
# axis can be a 4 or must also be a 5 depends on the category weights (an even split clears at
# 5-and-4; a lopsided split may not). An adoption-only product reaches Leading only at adoption
# 5. Scored across all openness buckets -- the tier
# describes the product -- while `mature` gates the same 4.5 bar on the fully-open bucket,
# because only fully-open products advance a category's stage.
_AXIS_TOP = 5              # a raw axis value the open ecosystem has "topped"
_LEADING_MIN = _MATURE_MIN     # 4.5
_STRONG_MIN = 4.0
_STAGE_NAMES = {0: "Void", 1: "Open Experiments", 2: "Emerging Alternatives",
                3: "Viable Alternatives", 4: "Competitive Open Ecosystem",
                5: "Mature Open Ecosystem"}
# Plain-language definitions of each stage, gap and score tier, emitted into the payload's
# top-level `descriptions` block so downstream consumers render a legend without re-deriving the
# methodology. The stage and gap sentences are the definitions, full stop: gap-analysis.md and
# methodology.md quote them VERBATIM and carry the mechanism -- thresholds, which rung fires what,
# derived vs declared -- around them rather than restating them in other words. Edit here and copy
# across; test_descriptions_match_the_reference_doc pins all four lists. The tier descriptions
# below are not quoted in either doc and are not covered by that test.
# Stage and gap text render together in the category drawer, so they divide the work rather than
# describe the same fact twice: a STAGE says where the category stands, a GAP says what it needs.
# Written in one mood they were redundant -- `resiliency` fires if and only if the stage is 4, so
# "at least one product has reached the leading tier, but the field is thin" and "products have
# reached the leading tier, but there are too few" were one sentence printed twice. The needs mood
# makes that impossible. Gap text also renders in the legend with no stage beside it, so each one
# still has to stand alone.
#
# The wording avoids the bare words "leading" and "strong" except where the tier is genuinely
# meant: both are tier names, and a category can sit on a rung with no product in either tier
# (safeguards is Stage 3 with a best fully-open score of 3.5, below the strong floor).
# The exact thresholds are the constants above and the table in docs/reference/gap-analysis.md.
_STAGE_DESC = {
    0: "The category is still nascent overall, with no category-leading products and no "
       "meaningful fully open options.",
    1: "Fully open products are absent or remain substantially limited in adoption, "
       "capability, or both.",
    2: "Fully open products are becoming credible, but remain limited in adoption or "
       "capability.",
    3: "Fully open options are proven in real use, but none leads the category.",
    4: "A small number of fully open products lead the category.",
    5: "Several fully open products lead the category, so no single project carries it.",
}

# One sentence each, in the reader's terms. These render in the site legend and the category
# drawer, so they carry no implementation detail (which rung a gap fires on, whether it is
# derived or declared) and no repo paths -- that reasoning lives in the two prose docs below.
_GAP_DESC = {
    "void": "Needs a usable fully open option at all.",
    "capability": "Needs a more capable fully open option.",
    "adoption": "Needs broader adoption of its fully open options.",
    "resiliency": "Needs more fully open products at the leading tier to be resilient.",
    "openness": "Needs its category-leading products to be fully open.",
    "disclosure": "Needs the closed alternatives to disclose their data and training recipes.",
}

# The "available measured axes" qualification is deliberate: a product with no capability
# grade is scored on adoption alone, so a tier names the score over whatever axes exist for that
# product rather than asserting a judgment on both.
_TIER_DESC = {
    "leading": "an overall score of 4.5 or higher, calculated from the product's available "
               "measured axes.",
    "strong": "an overall score of at least 4.0 but below 4.5 (4.0 ≤ score < 4.5), calculated "
              "from the product's available measured axes.",
}


# What a row's overall score rests on (`overall_basis`), so a reader can tell a score blended from
# both axes from one read off adoption alone (R-2026-11-08-a).
_OVERALL_BASIS_DESC = {
    "adoption_and_capability": "the overall score blends adoption and capability.",
    "adoption_only": "the overall score is adoption alone, because capability has no band; it is "
                     "not comparable to a blended score, and an unresolved capability is not a "
                     "low one.",
}


def _gap_bucket(cls: str) -> str:
    if cls in _GAP_OPEN:
        return "open"
    if cls in _GAP_OPENISH:
        return "open-ish"
    return "closed"


def _maturity_score(row: dict, w: dict) -> float | None:
    # Per-category linear blend of the 1-5 axes, normalized by the weight sum so the
    # result stays on the 1-5 scale for any weights (identity when they sum to 1).
    # Maturity is anchored on adoption: a product with no adoption signal has no
    # maturity score (None) rather than a spurious zero. Capability may be legitimately
    # null for some product types (e.g. datasets), which are graded on adoption alone.
    # Rounded to 2dp so the stage thresholds compare the same value we display, and so
    # float noise (e.g. 0.3*3 + 0.7*3 = 2.9999999999999996) can't push a product across
    # a stage boundary.
    adoption = (row.get("adoption") or {}).get("level")
    if adoption is None:
        return None
    capability = (row.get("capability") or {}).get("score")
    if capability is None:
        return round(float(adoption), 2)
    wa, wc = w.get("adopt", 0.5), w.get("cap", 0.5)
    return round((wa * adoption + wc * capability) / ((wa + wc) or 1.0), 2)


def _unresolved_capability(row: dict) -> bool:
    """True for a row whose capability band does not stand: a depth-ladder set whose computed
    band is unresolved (`capability.depth.status`), or any other row whose record says its
    assessment is unresolved (`capability.status`).

    Its capability is unknown, not zero and not a pass: the row keeps an overall score, labeled
    adoption-only, but carries no tier, is never `mature`, and stays out of the stage arithmetic,
    so an unresolved capability can read neither as maturity nor as immaturity. A null with
    neither status is an abstention and keeps counting on adoption alone.
    docs/reference/capability.md, "An unresolved band".
    """
    cap = row.get("capability") or {}
    if cap.get("score") is not None:
        return False
    depth = cap.get("depth") or {}
    return cap.get("status") == "unresolved" or depth.get("status") == "unresolved"


def _stage_score(row: dict, w: dict) -> float | None:
    """The score the stage engine reads: the overall score, except None for a row whose
    capability is unresolved, which is excluded from the stage as a row with no adoption is."""
    return None if _unresolved_capability(row) else _maturity_score(row, w)


def _overall_basis(row: dict) -> str | None:
    """What the overall score rests on: both axes, adoption alone, or nothing (no adoption)."""
    if (row.get("adoption") or {}).get("level") is None:
        return None
    if (row.get("capability") or {}).get("score") is None:
        return "adoption_only"
    return "adoption_and_capability"


def _depth_block(result: dict) -> dict:
    """The depth ladder's companion figures as the payload carries them (R-2026-11-02-o).

    `per_language` carries each target language's band and its figures, an unmeasured target
    language as `band: null` (#953). Those are results the ladder computed, and the set's band is
    their median, so they ship here beside it. The per-language EVIDENCE they were computed from,
    `language_coverage`, stays out of this payload (R-2026-11-01-f; `_without_language_coverage`).
    """
    reason = result.get("unresolved_reason")
    return {
        "status": result["status"],
        "unresolved_reason": reason,
        "unresolved_reason_text": UNRESOLVED_REASONS.get(reason) if reason else None,
        "face_value": result["face_value"],
        "best_original": result["best_original"],
        "task_count": result["task_count"],
        "completeness": result["completeness"],
        "cap": result["cap"],
        "sensitivity": result["sensitivity"],
        "per_language": result["per_language"],
    }


def _unreached_axes(fully_open: list[dict]) -> list[str]:
    """The gap(s) for a category whose best fully-open option clears both cutoffs and still
    misses the maturity bar.

    The per-product drivers ask what holds the BEST BLENDED product back. Where that product
    clears both cutoffs the honest answer is "nothing, on its own axes" — `compilers` sits at
    4 and 4, which clears both and blends to 4.0 against a 4.5 bar. Asserting a shortfall
    there would be a knowingly false label, so the engine said nothing at all, and a reader
    got a stage with no explanation.

    So ask the category-level question instead: which axis has the open ecosystem never
    topped? compilers has three fully-open products at capability 5 (apache-tvm, iree, xla)
    and, across 44 products, none at adoption 5. The capability exists in the open; it has
    not been adopted. That is `adoption`, and it is a fact about the category rather than an
    inference about one product.

    An axis no fully-open product records at all is UNMEASURED, not deficient, and yields no
    gap: a category scored on adoption alone must not be told it has a capability shortfall.
    A category where both axes are topped, but never in the same product, still reports
    nothing — the parts exist and nobody has assembled them, which is a real state this
    vocabulary cannot yet name.

    The population here is every FULLY-OPEN product, not the ones carrying a maturity score.
    A product with no adoption is excluded from the stage arithmetic - we cannot judge what we
    cannot measure - but its recorded capability is still a fact about what the open ecosystem
    has reached, and dropping it would report "nobody topped capability" because the product
    that did lacks an adoption band.

    33 fully-open products across 13 categories sit at exactly 4/4, so the dead zone this
    covers is structural. Two categories reach this branch today -- compilers and
    search_retrieval -- and it names an axis for both.
    """
    gaps: list[str] = []
    for name, block, key in (("capability", "capability", "score"),
                             ("adoption", "adoption", "level")):
        recorded = [v for r in fully_open
                    if (v := ((r.get(block) or {}).get(key))) is not None]
        if recorded and max(recorded) < _AXIS_TOP:
            gaps.append(name)
    return gaps


def lineage_groups(roster: list[str], prods: dict) -> dict[str, tuple[str, ...]]:
    """Which lineage group(s) each product in one category's roster counts with.

    A group is a suite plus every product that declares membership in it through
    `lineage.part_of`, directly or through a member suite, among the rows of THIS roster. It
    is named by its top suite: the row that has members here and is itself a member of
    nothing here. A nested suite therefore folds into the suite above it, and a dataset in two
    suites belongs to both groups. A product with no edge to another row of the roster is in
    no group and is absent from the result, so a category nobody has linked returns {}. An
    edge to a suite in another category groups nothing here. The rule is in
    docs/reference/gap-analysis.md; build/validate.py guarantees the edges are acyclic, and the
    walk below guards against a cycle anyway so an unvalidated tree cannot hang serialize.
    """
    on_roster = set(roster)
    up: dict[str, list[str]] = {}
    for slug in roster:
        lineage = (prods.get(slug) or {}).get("lineage")
        suites = lineage.get("part_of") if isinstance(lineage, dict) else None
        up[slug] = [s for s in (suites or []) if s in on_roster and s != slug]
    has_members = {suite for suites in up.values() for suite in suites}

    def tops(slug: str, trail: frozenset[str]) -> set[str]:
        parents = [s for s in up[slug] if s not in trail]
        if not parents:
            return {slug}
        return set().union(*(tops(s, trail | {slug}) for s in parents))

    return {slug: tuple(sorted(tops(slug, frozenset())))
            for slug in roster if up[slug] or slug in has_members}


def _leading_count(leading: list[dict], groups: dict[str, tuple[str, ...]]) -> int:
    """How many of these category-leading fully-open rows count toward the stage (`L`).

    A row in no lineage group counts as itself. A group counts at most once, through its
    highest-scoring fully-open row, so the group counts exactly when that row is category-
    leading, however many of its other rows are too. Where a row sits in two groups it can
    carry only one of them, so `L` is the largest number of distinct groups and ungrouped rows
    that distinct leading rows can each stand for: a maximum bipartite matching, by augmenting
    paths. With no groups that is simply len(leading), which is what keeps every category
    nobody has linked exactly where it was. See docs/reference/gap-analysis.md.
    """
    units = [tuple(("group", g) for g in groups[slug]) if (slug := r.get("slug")) in groups
             else (("row", i),)
             for i, r in enumerate(leading)]
    held_by: dict[tuple, int] = {}

    def place(i: int, tried: set) -> bool:
        for unit in units[i]:
            if unit in tried:
                continue
            tried.add(unit)
            if unit not in held_by or place(held_by[unit], tried):
                held_by[unit] = i
                return True
        return False

    return sum(place(i, set()) for i in range(len(units)))


def _stage_and_gaps(rows: list[dict], weights: dict, disclosure: bool = False,
                    groups: dict[str, tuple[str, ...]] | None = None) -> dict:
    """Assign a maturity stage (0-5) and the set of gaps for one category.

    Strict open-only: only fully-open products count toward maturity/stage;
    open-ish only serves to detect the openness gap. See docs/reference/gap-analysis.md.
    `disclosure` is a declared per-category attribute (not inferred): set it where the
    closed frontier's equivalent to these open products is structurally undisclosed.
    `groups` is `lineage_groups` for this category's roster, keyed by each row's `slug`: a
    suite and its members count once toward the Stage 4/5 count. Omitted, every row counts
    as itself.
    """
    w = weights or {"adopt": 0.5, "cap": 0.5}
    # Products with no maturity score (missing adoption) are excluded from the stage
    # computation — we can't judge what we can't measure, so they neither advance nor
    # depress the category's stage.
    enr = [(r, _gap_bucket((r.get("openness") or {}).get("class")), _stage_score(r, w)) for r in rows]
    open_rows = [(r, s) for r, b, s in enr if b == "open" and s is not None]
    # Only the count reads lineage groups. `best_open` is a maximum and `mature_anywhere` an
    # existence test, and neither can be inflated by overlap, so both stay per row.
    mature_open = _leading_count([r for r, s in open_rows if s >= _MATURE_MIN], groups or {})
    best_open = max((s for _, s in open_rows), default=0.0)
    mature_anywhere = any(s >= _MATURE_MIN for _, _, s in enr if s is not None)

    if mature_open >= _STAGE5_MIN_MATURE:
        stage = 5
    elif mature_open >= 1:
        stage = 4
    elif best_open < 2 and not mature_anywhere:
        stage = 0
    elif best_open < 3:
        stage = 1
    elif best_open < 3.5:
        stage = 2
    else:
        stage = 3

    if stage == 5:
        gaps: list[str] = []
    elif stage == 0:
        gaps = ["void"]
    elif stage == 4:
        # Count, not quality: the category has proven top-tier (Leading) open options but not
        # enough of them. Deliberately fires at Stage 4 only -- defining resiliency as "no Leading
        # open product at all" would spread it over the weaker categories and rebuild the
        # near-ubiquitous chip this taxonomy replaced.
        gaps = ["resiliency"]
    else:
        # Stages 1-3: no fully-open product clears the maturity bar, so name the driver(s)
        # holding the best one back rather than the umbrella. Both fire where both apply --
        # there is no longer a one-diagnostic-per-category rule, which is what kept
        # `capability` unreachable behind `openness` and hid the edge_hardware case.
        #
        # A driver gap says its axis is SHORT FOR THE CATEGORY, and that is true in two ways.
        # The best fully-open product is below the axis cutoff -- the per-product reading -- or
        # no fully-open product has reached the top of the axis at all, which `_unreached_axes`
        # answers when the per-product reading is silent.
        #
        # The second clause is a widening of the contract #318 set, made deliberately. That
        # contract read the drivers off the best product alone, so a category whose best option
        # sat at exactly 4 and 4 cleared both cutoffs, missed the 4.5 bar and reported NOTHING.
        # The old comment here argued that naming an axis there would be a knowingly false
        # label, and on the per-product reading it would be. The category-level claim is a
        # different and checkable one: compilers has three fully-open products at capability 5
        # and, across 44 products, none at adoption 5.
        #
        # Both readings answer the same question a reader is asking -- which axis is holding
        # this category back -- so they share a label rather than minting a seventh gap type.
        # docs/reference/gap-analysis.md carries the contract in full.
        best = max(open_rows, key=lambda rs: rs[1])[0] if open_rows else None
        cap = ((best or {}).get("capability") or {}).get("score")
        adopt = ((best or {}).get("adoption") or {}).get("level")
        gaps = []
        if cap is not None and cap < _CAPABLE_MIN:
            gaps.append("capability")
        if adopt is not None and adopt < _ADOPTED_MIN:
            gaps.append("adoption")
        if not gaps:
            gaps = _unreached_axes([r for r, b, _ in enr if b == "open"])
        if mature_anywhere:                  # capable mature options exist, but none fully open
            gaps.append("openness")

    # Disclosure flag (orthogonal, any stage): a declared category attribute, set where
    # the closed frontier's equivalent to these open products is structurally undisclosed
    # (its proprietary data and recipe). Declared rather than inferred so it can't silently
    # toggle on a curation change, and so training data (declared) and benchmark data (not
    # declared -- open benchmarks are the shared public standard) are treated deliberately.
    # See docs/reference/gap-analysis.md.
    if disclosure:
        gaps.append("disclosure")

    return {"num": stage, "name": _STAGE_NAMES[stage], "gaps": gaps}


def _catalog_ids(prods: dict) -> dict:
    """Artifact ids now claimed by a categorized product, keyed by long-tail entry
    type, so the frozen 'uncategorized' sample can self-heal as products are added."""
    ids = {"repo": set(), "package": set(), "dataset": set(), "model": set()}
    for p in prods.values():
        for u in p.get("github", []):
            m = re.search(r"github\.com/([^/]+/[^/]+?)(?:\.git)?/?$", u["url"])
            if m:
                ids["repo"].add(m.group(1).lower())
        for key in ("pypi", "npm"):
            for u in p.get(key, []):
                m = re.search(r"/([^/]+?)/?$", u["url"])
                if m:
                    ids["package"].add(m.group(1).lower())
        for u in p.get("huggingface_dataset", []):
            m = re.search(r"huggingface\.co/datasets/([^/]+/[^/]+?)/?$", u["url"])
            if m:
                ids["dataset"].add(m.group(1).lower())
        for u in p.get("huggingface_model", []):
            m = re.search(r"huggingface\.co/([^/]+/[^/]+?)/?$", u["url"])
            if m:
                ids["model"].add(m.group(1).lower())
    return ids


def derived_long_tail_counts(frozen: dict, published: set[str]) -> dict:
    """Counts that depend on the roster are derived here, never read from the file.

    `scored` is the published head count. The other two are each a subtraction, and they
    subtract different things because they are not the same grain:

      * `scored_outside` = scored PRODUCTS minus the products that came out of the universe
        (`overlap`). What is left is the closed and proprietary products the map went looking
        for rather than discovered.
      * `uncategorized` = universe ARTIFACTS minus the artifacts a scored product already
        declares (`matched`). What is left is the tail nobody has scored yet.

    Subtracting `overlap` from `total` mixes products into an artifact count, which is what
    this did until the universe gained its model and package slices: every scored product's
    Hugging Face model and published package stayed in the universe and was published as not
    yet scored. `matched` is the artifact-grain figure, and `build/sync_long_tail.py` measures
    both.

    The universe numbers themselves (repos, models, packages, total, matched, overlap) are
    measured from the warehouse by that script and committed by the weekly sync, so adding a
    product never edits long_tail.json.
    """
    counts = dict(frozen.get("counts") or {})
    scored = len(published)
    total = int(counts.get("total", 0))
    counts["scored"] = scored
    counts["scored_outside"] = scored - int(counts.get("overlap", 0))
    counts["uncategorized"] = total - int(counts.get("matched", counts.get("overlap", 0)))
    return counts


def _filter_long_tail(frozen: dict, prods: dict) -> dict:
    """Drop frozen 'top' sample rows that are now categorized products. The frozen
    universe numbers stay as the point-in-time warehouse snapshot (synced by hand
    after a batch); the roster-dependent counts (`scored`, `scored_outside`,
    `uncategorized`) are derived from the published roster instead, and the visible
    sample is derived too, so neither ever lists a scored product.

    `prods` must be the PUBLISHED products, not every product file. A product in a
    preliminary category is absent from the payload's categories, so dropping its row from
    the long-tail sample too would delete it from the map in both directions: not scored
    above, and no longer listed below. Its caller passes the published subset.
    """
    ids = _catalog_ids(prods)
    lt = dict(frozen)
    lt["top"] = [t for t in frozen.get("top", [])
                 if t.get("name", "").lower() not in ids.get(t.get("type"), set())]
    lt["counts"] = derived_long_tail_counts(frozen, set(prods))
    return lt


# The per-language evidence on the capability axis: the coverage entries and the pivot
# declaration they are read against. It ships as its own data asset with the per-language view
# (R-2026-11-01-f), never inside the notebook payload.
PER_LANGUAGE_KEYS = ("language_coverage", "pivot_languages")


def _without_language_coverage(capability):
    """The capability block as the payload carries it: everything but the per-language evidence.

    Drops `language_coverage` and `pivot_languages`. Returned unchanged, the same object, when
    neither key is present, so a record without them serializes byte-for-byte as it did before
    the fields existed.
    """
    if isinstance(capability, dict) and any(k in capability for k in PER_LANGUAGE_KEYS):
        return {k: v for k, v in capability.items() if k not in PER_LANGUAGE_KEYS}
    return capability


#: The measurement line's link when the product declares no artifact on the route it was read on.
MEASUREMENT_METHOD_URL = (
    "https://github.com/currentai-org/os-ai-map/blob/main/docs/reference/"
    "evidence-and-freshness.md#how-an-adoption-date-is-earned"
)

#: How a weekly adoption route reads on the page: where it counts, and what one unit of it is.
#: A route missing from this table still publishes, under its id, rather than not at all.
MEASUREMENT_ROUTES = {
    "github.stargazers_count": ("GitHub", "stars"),
    "pypi.downloads_30d": ("PyPI", "downloads in the last 30 days"),
    "npm.downloads_30d": ("npm", "downloads in the last 30 days"),
    "crates.downloads_30d": ("crates.io", "downloads in the last 30 days"),
    "huggingface_model.downloads_30d": ("Hugging Face", "downloads in the last 30 days"),
    "huggingface_dataset.downloads_30d": ("Hugging Face", "downloads in the last 30 days"),
    "homebrew.installs_30d": ("Homebrew", "installs in the last 30 days"),
}


def measurement_source(adoption: dict, slug: str = "", prod: dict | None = None) -> dict | None:
    """The weekly measurement that dated this adoption axis, as a source line the page renders.

    A machine-dated axis earns its date from the weekly route, not from the source a person
    cited when the band was first set, so without this the page shows that first reading (for
    `otari`, "63 stars (July 2026)") beside a date months later. The line is built only where
    the measurement still supports the axis: same level, and the date it earned is the stored
    one. A re-banded or re-dated axis has left the measurement, and publishing it would cite a
    reading for a band the score no longer has.

    It carries no digest because nothing was fetched: the count comes from the warehouse, and
    `derived_from` in the score file is its provenance. `raw_value` is recorded by runs from
    2026-12-21 on; an older derivation publishes the recorded range instead of a count.
    """
    derived = adoption.get("derived_from")
    if not isinstance(derived, dict):
        return None
    as_of = derived.get("measurement_as_of")
    if as_of is None or str(adoption.get("last_verified")) != str(as_of):
        return None
    if derived.get("measured_level") != adoption.get("level"):
        return None
    route = str(derived.get("route_id") or "")
    where, unit = MEASUREMENT_ROUTES.get(route, (route, "counted"))
    raw = derived.get("raw_value")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        # Whole counts print whole. A fractional figure is truncated to one decimal, never
        # rounded: bands are lower bounds, so rounding up could print a figure in the band above
        # the one measured (999.99 is not "1,000.0").
        figure = (f"{int(raw):,}" if float(raw).is_integer()
                  else f"{math.floor(raw * 10) / 10:,.1f}")
        shows = f"{figure} {unit}, from the map's weekly {where} count"
    elif adoption.get("reach"):
        reach = str(adoption["reach"])
        # `reach` carries its own unit for stars ("<1K stars") and none for downloads ("1M-10M").
        if unit.split()[0] not in reach:
            reach = f"{reach} {unit}"
        shows = f"{reach}, from the map's weekly {where} count"
    else:
        shows = f"From the map's weekly {where} count"
    # The link is the product's declared artifact on the route, which is what a reader expects to
    # follow from a star or download count (decided 2026-12-21, over linking the method doc: the
    # site prints the URL as the line's text, and a docs URL there read as noise). The derivation
    # does not record which artifacts the count summed, so this is today's declaration; artifact
    # lists rarely change after a measurement. Where the route sums several listings the first is
    # linked and the text says how many; with none declared the line links the method doc, since
    # the site renders every URL as a link and an empty one would point at the page itself.
    from build.serialize_registry import product_artifact_rows

    rows, _warnings = product_artifact_rows(slug, prod or {})
    kind = route.split(".", 1)[0]
    urls = [r["artifact_url"] for r in rows
            if r["artifact_kind"] == kind and not r["not_primary_channel"]]
    if len(urls) > 1:
        shows += f", summed across {len(urls)} {where} listings"
    return {"url": urls[0] if urls else MEASUREMENT_METHOD_URL, "shows": shows,
            "accessed": str(as_of), "measured": True}


def _published_adoption(block: dict, slug: str = "", prod: dict | None = None) -> dict:
    """The adoption axis without `derived_from`, plus the measurement that dated it, if any."""
    out = {k: v for k, v in block.items() if k != "derived_from"}
    measured = measurement_source(block, slug, prod)
    if measured is not None:
        out["sources"] = [measured, *(out.get("sources") or [])]
    return out


def _row(slug: str, prod: dict, org_slug: str, org_name: str, score: dict,
         weights: dict | None, name_map: dict | None = None,
         freshness: dict | None = None, depth: dict | None = None) -> dict:
    # Pre-compute the open / open-ish / closed bucket alongside the raw class, so
    # consumers get a stable 3-way verdict that survives changes to the openness.class
    # vocabulary. Same collapse the category gap logic uses (_gap_bucket).
    # The payload's `components` stays a flat string whatever shape the record carries, and
    # `raw` never ships. The front end's contract with this payload is declared as
    # PAYLOAD_CONTRACT below but is not enforced field by field, and build/render.py plus the
    # rendered notebook both do `row('Components',
    # o.components)` on it — so a mapping here would render as [object Object] in the product
    # detail panel and force a regeneration of a bot-owned file. Keeping the key a string
    # means the structured-dimensions migration is invisible downstream, which is also what
    # makes "zero published scores moved" a byte comparison rather than a judgment.
    block = score["openness"] or {}
    openness = {**block, "bucket": _gap_bucket(block.get("class"))}
    openness.pop("raw", None)
    if block.get("components"):
        openness["components"] = components_string(block)
        # The same evidence as a list nobody has to split: the flat string cannot be split
        # correctly when a detail holds a `;`. An addition, so the contract does not move.
        openness["components_parts"] = components_parts(block)
    row = {
        "slug": slug,
        "product": prod["display_name"],
        "org_slug": org_slug,
        "org": org_name,
        "type": prod["type"],
        "description": prod.get("description", ""),
        "openness": openness,
        # `derived_from` stays in the repository. It is the provenance of the axis's DATE --
        # which observation snapshot re-measured the band -- and shipping it would put a content
        # hash and a route id in front of every reader to answer a question only the audit asks.
        # What a reader needs from it ships instead as one source line: the count, where it was
        # counted and when (`measurement_source`).
        "adoption": _published_adoption(score["adoption"] or {}, slug, prod),
        # `language_coverage` and `pivot_languages` never enter this payload: they ship as a
        # separate structured data asset with the per-language view (R-2026-11-01-f). A
        # many-language suite carries one entry per language, task, component and split, and
        # the payload's transport is already its tightest constraint. Every other capability
        # key ships as recorded. See docs/reference/capability.md.
        "capability": _without_language_coverage(score["capability"]),
    }
    # A depth-ladder row (`basis: evaluation_depth`) carries the ladder's companion figures beside
    # its band: evidence status, face value, best original band, task count, completeness, whether
    # the corroboration cap binds and why, and the unverified-lineage sensitivity (R-2026-11-02-o).
    if depth is not None:
        row["capability"] = {**row["capability"], "depth": _depth_block(depth)}
    # A row outside the ladder whose record says its assessment is unresolved carries the same
    # plain reading of its reason as a depth-ladder row does, beside the recorded code, so the
    # map can show why (docs/reference/capability.md, "An unresolved band").
    elif (row["capability"] or {}).get("status") == "unresolved":
        reason = row["capability"].get("unresolved_reason")
        row["capability"] = {**row["capability"],
                             "unresolved_reason_text": UNRESOLVED_REASONS.get(reason)}
    # The weighted product maturity score (per-category blend of adoption/capability),
    # already rounded to 2dp by _maturity_score, or null when adoption is missing. The
    # category stage thresholds in _stage_and_gaps compare this same 2dp value.
    m = _maturity_score(row, weights or {"adopt": 0.5, "cap": 0.5})
    # `overall_score` is the new name for this number and `maturity` the old one. Both ship for
    # one release so the front end and the warehouse can move over before the old key goes away:
    # a routine data sync must not be able to break the map halfway through. Same value, and the
    # rename is the point -- the number blends capability and adoption, which "maturity" implies
    # age for, and it is not the category-level Maturity Stage that shares the old word.
    row["overall_score"] = m
    row["maturity"] = m
    # What the overall score rests on, so an adoption-only score is never read as comparable to
    # one that blends both axes (R-2026-11-08-a): adoption_and_capability, adoption_only, or null
    # where there is no adoption and so no overall score.
    row["overall_basis"] = _overall_basis(row)
    # Leading / Strong / null, derived from the score alone (see _LEADING_MIN). Emitted rather
    # than left to each consumer so the two tier boundaries stay methodology constants.
    row["tier"] = (None if m is None or _unresolved_capability(row) else
                   "leading" if m >= _LEADING_MIN else
                   "strong" if m >= _STRONG_MIN else None)
    # Canonical `mature` flag: the SAME rule the category stage engine uses
    # (_stage_and_gaps) — a fully-open product whose blended maturity clears
    # _MATURE_MIN. Emitted here so downstream consumers stop recomputing it with a
    # looser threshold. Uses the unrounded score `m` to match the stage logic.
    # An ended product (`end_of_life.ended`) is never `mature`, because `mature` is the flag the
    # stage engine counts and an ended product is not in the stage. Its scores and `tier` stay as
    # they stood: they describe the product as it was last measured, and the `ended` key below
    # says that it is gone.
    eol = prod.get("end_of_life")
    ended = is_ended(prod)
    row["mature"] = (
        m is not None and m >= _MATURE_MIN and openness["bucket"] == "open"
        and not _unresolved_capability(row) and not ended
    )
    # A declared end-of-life date. Emitted as the date and the announcement link, so a consumer
    # can say the product is ending and point at who said so; the `shows` quote stays in sources/
    # because the payload is not the audit trail. The date is inert in every number above it --
    # the openness, adoption and capability blocks, `overall_score`, `tier`, `mature` and the
    # category stage all read the same as they did before the field was declared. A date that
    # moved a score would move a category's stage with no evidence change and no curator
    # acting; where a sunset has really moved usage, that belongs in the adoption LEVEL with a
    # source. Nothing here compares the date to today either: the payload carries what was
    # declared, and whether that day has passed is the reader's arithmetic, not a value that
    # silently changes overnight. The key keeps the shape contract 2 promises, `{date, source}`,
    # so it is emitted only where a date is declared; an ended record whose day nobody
    # documented has no date to give it. See docs/reference/identity.md.
    if eol and eol.get("date"):
        row["end_of_life"] = {"date": eol["date"], "source": eol["source"]}
    # An ended product: a curator recorded the vendor saying the service is gone. The row stays in
    # the payload so a reader can still find the product, and this key is how a consumer knows to
    # show it as ended. It keeps the two dates the record keeps apart: `termination`, when the
    # service stopped -- the documented `date`, or the window `after`..`on_or_before` when nobody
    # published the day -- with the page that establishes it, and `confirmed`, the day the map
    # confirmed the ending, with the page that says so. build_payload leaves the row out of its
    # category's stage and gaps and out of `n_active`. See docs/reference/identity.md, "A product
    # that has ended".
    if ended:
        termination = {k: eol[k] for k in ("date", "after", "on_or_before") if eol.get(k)}
        row["ended"] = {
            "termination": {**termination, "source": eol["source"]},
            "confirmed": {"date": eol["ended"]["confirmed"], "source": eol["ended"]["source"]},
        }
    # Identity attributes (#684), emitted only where declared, like `end_of_life` and `lineage`:
    # a product row with nothing to say about governance or language carries no key, so the
    # payload does not grow by two empty fields on every row. `steward` is the org slug of the
    # governing body when that is not the owner (its type and country are on that org's own
    # record); `languages` is the sorted ISO 639-3 list of a dataset's content. Neither feeds a
    # score, a tier or a stage. See docs/reference/identity.md.
    if prod.get("steward"):
        row["steward"] = prod["steward"]
    if prod.get("languages"):
        row["languages"] = list(prod["languages"])
    # Bridge: the source field is now `comments` (a string), but the payload key
    # the notebook consumes is still `version_note`. Same value, renamed at rest.
    if prod.get("comments"):
        row["version_note"] = prod["comments"]
    # Lineage is a provenance block (derived_from / curated_with / trains / part_of). It
    # feeds no score; `part_of` alone is also read by the stage count, through
    # lineage_groups in build_payload, and not from this row. On-map references are
    # resolved to display names via name_map; anything not on the map (curation tools,
    # external corpora like Common Crawl) passes through verbatim. Empty edges are dropped;
    # the whole key is omitted when a product has no lineage.
    lineage = prod.get("lineage")
    if lineage:
        nm = name_map or {}
        resolved = {}
        for edge in lineage_relations():
            refs = lineage.get(edge) or []
            if refs:
                resolved[edge] = [nm.get(r, r) for r in refs]
        if resolved:
            row["lineage"] = resolved
    # Optional so the unit tests can call build_payload with no repo context. Task 5
    # computes it in __main__ and threads it through.
    if freshness:
        row["freshness"] = freshness
    return {k: row[k] for k in PRODUCT_KEY_ORDER if k in row}


def _organizations(orgs: dict, product_org: dict, published: set[str], prods: dict) -> dict:
    """The organization roster, emitted for the app's /map/org/<slug> pages.

    Sourced from sources/organizations/*.yaml rather than build/registry/organizations.csv:
    the registry is gitignored, so it never reaches a consumer, and its github column is a
    stringified Python repr. Here github is a list of {url: ...} mappings, flattened to URLs.

    Everything is sorted. A curator reordering a YAML roster must not produce a payload diff,
    because a payload diff is a daily bot PR in the app repo.

    `published` is the set of product slugs the payload's categories carry, and this index is
    built from it rather than from every org file. Two things follow, and both were leaks found
    in review of the compilers/storage promotion: a roster never lists a product the categories
    do not, and an organization all of whose products sit in preliminary categories does not
    appear at all. Otherwise marking a category preliminary hid its products from /map while
    leaving them addressable at /map/org/<slug>, and shipped orgs - openxla, mlc-ai - that
    exist on the map nowhere else.

    An org named as the `steward` of a published product is in the index too, with only the
    products it owns on its roster, which for a steward-only foundation is none. A steward is an
    org slug precisely so that its `type` and `country` come with it (#684); an index that left
    it out would publish a slug the payload cannot resolve. `build/check_payload.py` requires
    every steward to resolve here.
    """
    by_org: dict[str, list[str]] = {}
    for prod_slug, org_slug in product_org.items():
        if prod_slug in published:
            by_org.setdefault(org_slug, []).append(prod_slug)
    for prod_slug in published:
        steward = (prods.get(prod_slug) or {}).get("steward")
        if steward:
            by_org.setdefault(steward, [])
    return {
        slug: {
            "slug": slug,
            "display_name": orgs[slug].get("display_name", ""),
            "type": orgs[slug].get("type", "unknown"),
            "homepage": orgs[slug].get("homepage", ""),
            "github": sorted(e["url"] for e in (orgs[slug].get("github") or [])
                             if isinstance(e, dict) and e.get("url")),
            "country": orgs[slug].get("country", ""),
            "products": sorted(by_org[slug]),
        }
        for slug in sorted(by_org)
    }


def _aliases(prods: dict, orgs: dict, published: set[str], org_slugs: set[str]) -> dict:
    """Retired slug -> live slug, for the app's redirects.

    Gathered from the records rather than from one mapping, which is where these lived
    until 2026-08-08. The mapping had a silent failure mode - PyYAML keeps only the last
    of two duplicate keys - and it held four other top-level keys that looked like alias
    maps and were not. Two of those are now fields on the records they describe
    (`version_in_identity` on the product, `governing_release` on the openness score);
    the third, `renamed_before_links`, is gone, and its absence is the point.

    A rename made before anything linked to the slug owes no redirect, and treating one
    as an alias is actively wrong: `grok` was renamed to `grok-app` and has since been
    REUSED for a different live product, so a redirect would 308 that live page onto
    another one. build/validate.py now rejects an alias that collides with a live slug,
    which is the mechanism that used to be this docstring. See docs/reference/identity.md.

    Sorted, because this payload feeds a daily automated PR in another repo and
    unsorted keys would show up there as a phantom diff.

    Scoped to what the payload serves, same as `_organizations` and for the same reason: a
    redirect to a page the payload does not carry is a 404 with extra steps. `published` is the
    product slugs in published categories, `org_slugs` the organizations that own at least one
    of them.
    """
    return {
        "products": dict(sorted(
            (alias, slug) for slug, p in prods.items() if slug in published
            for alias in (p.get("aliases") or [])
        )),
        "organizations": dict(sorted(
            (alias, slug) for slug, o in orgs.items() if slug in org_slugs
            for alias in (o.get("aliases") or [])
        )),
    }


# The shape of this payload, as a number a consumer can compare against.
#
# Bump it when a consumer reading the PREVIOUS contract would MISREAD this payload — a renamed
# or removed key, a field changing type or meaning. Do not bump for additions: a new key a reader
# does not know about is ignored, which is why adding is safe and renaming is not.
#
# It exists because the alternative is doing the check by hand. Renaming the `depth` gap to
# `resiliency` in 2026-08 needed a transitional alias in the front end, three pull requests across
# two repositories, and a merge order written on the ticket so nobody landed them the wrong way
# round. A consumer that declares the contract it understands turns all of that into one
# comparison: if the payload's contract is higher than what the consumer supports, the consumer
# ships support first. Nothing else enforces that ordering.
#
# History:
#   1 - the shape as of 2026-08. Gap keys void/capability/adoption/resiliency/openness/disclosure.
#   2 - `organizations[].country` changes meaning: an ISO 3166-1 alpha-2 code (`US`, `GB`) where
#       it was uncontrolled free text (`USA`, `United States`), "" still meaning unrecorded
#       (#684). `organizations` also lists the orgs named as a product's `steward`, some of which
#       own no published product and carry an empty `products` roster. The new product keys
#       `steward` and `languages` are additions and would not on their own need the bump.
#
# Not a bump: the row key `ended` and the top-level `n_active` (R-2026-12-14-a) are additions.
# An ended product's row is still in its category's `products`, as it was before it ended, and
# `end_of_life` keeps its `{date, source}` shape, emitted only where a date is declared. What a
# contract-2 reader cannot know is that such a row no longer counts toward the stage; it reads
# the stage and gaps this build computed, so it shows the right values, and it shows the row as
# it did before. One reader can go wrong: docs/reference/gap-analysis.md tells a consumer
# replacing the legacy `mature` flag how to derive it from the row, and that mapping now ends in
# "and no `ended`". A consumer that reimplemented the mapping before that clause existed would
# count an ended product as mature, and read its category higher than the payload's own stage.
PAYLOAD_CONTRACT = 2


def repo_version(root: Path | None = None) -> str:
    """The release version this payload was built from, read from ``pyproject.toml``.

    Consumers show it as the map's version, so it has to be the same string the release
    carries. ``pyproject.toml`` is one of the records ``tests/test_release_metadata.py``
    holds in agreement with the changelog and the git tag, so reading it here means the
    payload cannot name a version the repo never released.
    """
    data = tomllib.loads(((root or ROOT) / "pyproject.toml").read_text(encoding="utf-8"))
    return data["project"]["version"]


def release_date(version: str, root: Path | None = None) -> str:
    """The date ``version`` was released, from its dated heading in ``CHANGELOG.md``.

    This is the date the release was cut, which is not the date the payload was built —
    a rebuild between releases keeps the release date and moves ``generated``. Looking the
    date up *by version* rather than taking the newest heading means a payload can never
    pair one release's number with another's date; a version with no dated heading is an
    error rather than a silent fallback.
    """
    text = ((root or ROOT) / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"^## \[{re.escape(version)}\]\s+-\s+(\d{{4}}-\d{{2}}-\d{{2}})\s*$",
                  text, re.M)
    if not m:
        raise ValueError(f"CHANGELOG.md has no dated heading for release {version}")
    return m.group(1)


def build_payload(sources: dict, frozen_long_tail: dict, generated: str | None = None,
                  freshness: dict | None = None, version: str | None = None,
                  released: str | None = None, contract: int | None = None) -> dict:
    if generated is None:
        generated = date.today().isoformat()
    if version is None:
        version = repo_version()
    if released is None:
        released = release_date(version)
    if contract is None:
        contract = PAYLOAD_CONTRACT
    # A caller cannot assert a shape claim the code does not hold. Below 1 every consumer
    # rejects the payload outright; above PAYLOAD_CONTRACT it claims a shape this build does
    # not produce, which would make every consumer refuse a payload that is in fact fine.
    if not isinstance(contract, int) or isinstance(contract, bool) or contract < 1:
        raise ValueError(f"contract must be an integer >= 1, got {contract!r}")
    if contract > PAYLOAD_CONTRACT:
        raise ValueError(
            f"contract {contract} claims a shape this build does not produce "
            f"(PAYLOAD_CONTRACT is {PAYLOAD_CONTRACT}); bump the constant instead"
        )
    orgs, cats, prods, scores = (sources["organizations"], sources["categories"],
                                 sources["products"], sources["scores"])
    taxonomy = sources["taxonomy"]
    # Global slug -> display name map, used to resolve lineage references (which
    # point at other on-map products by slug) into readable names at serialize time.
    name_map = {slug: p["display_name"] for slug, p in prods.items()}
    # Products no longer carry an `org` field; the organization owns the roster.
    # Build the reverse map (product_slug -> org_slug) by walking every org roster.
    product_org: dict[str, str] = {}
    for org_slug, org in orgs.items():
        for prod_slug in org.get("products", []):
            product_org[prod_slug] = org_slug
    # The curated display order + arc grouping live in sources/taxonomy.yaml.
    # Arcs are the Columbia ontology layers; each arc carries a `layer` slug.
    # Flatten arcs[].categories in sequence to get the global `order` list, and
    # build {category_slug: arc_name} + {category_slug: layer_slug} maps so both
    # the display arc and the machine layer are derived from the same source.
    order: list[str] = []
    cid_arc: dict[str, str] = {}
    cid_layer: dict[str, str] = {}
    # layer_order is the Columbia layers in stacking order, taken from the arc
    # sequence in sources/taxonomy.yaml (one layer per arc). Consumers use it to
    # render layers in order without re-deriving it from the per-category `layer`.
    layer_order: list[str] = []
    # group_order is the group slugs in display order, carried for the same reason
    # layer_order is: a consumer rendering groups in order should not have to re-derive
    # that order from the per-category `group_slug`. A group whose categories are all
    # preliminary contributes no category here, and so does not appear -- the order lists
    # what the payload actually contains.
    group_order: list[str] = []
    cid_group: dict[str, str] = {}
    cid_group_slug: dict[str, str] = {}
    for arc in taxonomy["arcs"]:
        lyr = arc.get("layer")
        if lyr and lyr not in layer_order:
            layer_order.append(lyr)
        for gname, gslug, cid, status in arc_grouped_categories(arc):
            if status != "published":
                continue
            # A pre-group ref yields an empty group slug (see build/taxonomy.py). The
            # category still belongs in the payload -- what a cross-ref diff compares is
            # stage, gaps, products and tiers -- it simply has no group to order by.
            if gslug and gslug not in group_order:
                group_order.append(gslug)
            order.append(cid)
            cid_arc[cid] = arc["name"]
            cid_layer[cid] = lyr
            cid_group[cid] = gname
            cid_group_slug[cid] = gslug
    # The depth ladder's results for its category's roster, computed from the records (the band
    # itself is recorded, and build/validate.py holds the record to it). Needs the lineage
    # registry, which a test's hand-built sources may not carry.
    depth: dict[str, dict] = {}
    if "lineage" in sources and DEPTH_CATEGORY in order:
        depth = {slug: depth_compute(sources["lineage"], slug)
                 for slug in cats[DEPTH_CATEGORY]["products"]}
    out_cats = {}
    n = 0
    n_ended = 0
    published_slugs: set[str] = set()
    for cid in order:
        cat = cats[cid]
        rows = []
        for slug in cat["products"]:
            published_slugs.add(slug)
            p = prods[slug]
            # The `unknown` sentinel org is the registry placeholder for products
            # that had an empty org string in the source. Reconstruct that empty
            # string so the round-trip is lossless (the registry keeps the display
            # name "Unknown", which is schema-valid; the overlay carries "").
            org_slug = product_org[slug]
            org_name = "" if org_slug == "unknown" else orgs[org_slug]["display_name"]
            rows.append(_row(slug, p, org_slug, org_name, scores[slug],
                             cat.get("weights"), name_map,
                             (freshness or {}).get(slug), depth.get(slug)))
            n += 1
            n_ended += is_ended(p)
        # An ended product stays on its roster and in `rows`, so a reader can still find it, but
        # it describes a field that has moved on: its row is left out of the stage and the gaps.
        # Its ending is a curator's declaration (`end_of_life.ended`), never a date that passed,
        # so nothing here moves on a calendar tick (docs/reference/identity.md). The lineage
        # groups are still read over the whole roster: a member's `part_of` is the member's own
        # record, so members of an ended suite go on counting once between them, and the end
        # of a product can never raise its category's count.
        sg = _stage_and_gaps([r for r in rows if "ended" not in r], cat.get("weights"),
                             disclosure=cat.get("disclosure_gap", False),
                             groups=lineage_groups(cat["products"], prods))
        out_cats[cid] = {"label": cat["display_name"], "arc": cid_arc[cid],
                         "layer": cid_layer[cid], "group": cid_group[cid],
                         "group_slug": cid_group_slug[cid],
                         "stage": {"num": sg["num"], "name": sg["name"]},
                         "gaps": sg["gaps"], "products": rows}
    # Editable legend for the derived attributes, carried at the top of the payload.
    # Stage/gap text are methodology constants (above); the per-category one-liner is
    # the neutral `description` from sources/categories/<cid>.yaml ("what it is", as
    # opposed to the editorial strapline). Edit at the source; it flows here on build.
    # Built before the payload literal because the alias index is scoped to the organizations
    # this leaves standing, and both are scoped to the published products.
    organizations = _organizations(orgs, product_org, published_slugs, prods)
    descriptions = {
        "stages": {str(k): v for k, v in _STAGE_DESC.items()},
        "gaps": dict(_GAP_DESC),
        "tiers": dict(_TIER_DESC),
        "overall_basis": dict(_OVERALL_BASIS_DESC),
        "categories": {cid: cats[cid].get("description", "") for cid in order},
    }
    return {"descriptions": descriptions, "layer_order": layer_order,
            "group_order": group_order,
            "categories": out_cats, "order": order,
            "organizations": organizations,
            "aliases": _aliases(prods, orgs, published_slugs, set(organizations)),
            # `n_total` counts every published row; `n_active` leaves out the ended ones, and is
            # the number to quote as how many products the map tracks.
            "n_total": n, "n_active": n - n_ended, "generated": generated,
            "version": version, "released": released, "contract": contract,
            # Published products only: see _filter_long_tail. A preliminary category's
            # products are not shown above, so their tail rows stay visible below.
            "long_tail": _filter_long_tail(
                frozen_long_tail, {s: prods[s] for s in published_slugs})}


if __name__ == "__main__":
    import argparse
    from build.validate import load_sources
    from build.freshness_payload import resolve_freshness
    parser = argparse.ArgumentParser()
    parser.add_argument("--date", default=None,
                        help="value for the payload 'generated' field (default: today)")
    parser.add_argument("--version", default=None,
                        help="value for the payload 'version' field (default: pyproject.toml)")
    parser.add_argument("--released", default=None,
                        help="value for the payload 'released' field (default: CHANGELOG.md)")
    parser.add_argument("--contract", default=None, type=int,
                        help="value for the payload 'contract' field (default: PAYLOAD_CONTRACT)")
    args = parser.parse_args()
    sources = load_sources(ROOT)
    frozen = json.load(open(ROOT / "sources" / "snapshots" / "long_tail.json"))
    payload = build_payload(sources, frozen, generated=args.date,
                            freshness=resolve_freshness(ROOT), version=args.version,
                            released=args.released, contract=args.contract)
    (ROOT / "build" / "notebook_data.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    print(f"wrote build/notebook_data.json "
          f"({payload['n_total']} products, {payload['n_active']} active, "
          f"v{payload['version']} contract {payload['contract']} "
          f"released {payload['released']}, built {payload['generated']})")
