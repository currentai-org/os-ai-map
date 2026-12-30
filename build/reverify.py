"""Deterministic rolling re-verification of the oldest products.

What it does: for each of the N oldest products (by the oldest of its three axis dates,
ties broken by slug), re-fetch every digested source that `establishes` a recorded
dimension on the selected axes through build.fetch_source. A dimension re-confirms when
every establishing source's fresh fetch is non-transient and either (a) the body is
byte-identical to what was recorded, (b) the source's recorded `shows` still checks out
against the fresh body — the whole sentence occurs, or every fragment quoted inside it
does and at least one of those is long enough to discriminate — (c) for a GitHub
license API / repo endpoint or a Hugging Face model-info or dataset-info source, the fresh
SPDX id normalizes to the same license already recorded, (d) for a `weights` or
`availability` claim cited to a single Hugging Face record, the record's gate, visibility and
file list show that claim holding (`_hub_access_verdict`), or (e) for a `source` claim cited to
a bare GitHub repository record whose `shows` paraphrases only the record's own fields, beside
another digested source that establishes `source`, the record shows the repository it names still
public, enabled, not archived and not a fork, and still shows every fact the `shows` states
(`_github_record_verdict`). That confirms the record's own facts and never that the repository
is the whole product, so a record that is the only source for `source`, or whose `shows` says
anything about what the repository holds, is not read this way.
Whichever path confirms it, the source takes the new `accessed`, `http_status` and
`content_sha256`, and once every dimension an axis records has confirmed, that axis's
`last_verified` is stamped to today. The report keeps three outcomes apart per source: the
body was unchanged (a), the body changed and the claim was verified in it (b-e), and
unresolved. `--summarize REPORT` prints them as the freshness pull request's description. Any drift, any transient result, or any dimension
with no digested establishing source leaves the axis untouched and goes in the report for
the agent leg.

The dimension set an axis must confirm is not re-derived here: `build.check_verification`
already owns the definition the `invariant` gate enforces (it excludes non-evidence keys
like `free_text`), so this module imports and reuses it rather than keeping a second copy
that could drift from the gate.

What it never does: derive a date from `accessed`, record a transient fetch as evidence,
touch an axis whose evidence changed, write an adoption date by any route at all, change a
score, band, value, basis or relation, write a capability `comparison` by any route, or write
YAML by any route other than build.components. Ruled on #445 (2026-09): a byte-identical
re-fetch confirms an openness dimension; adoption sources carry numbers that move, so adoption
is excluded, and the refusal binds the write as well as the flag. Adoption's date is earned
instead by build.adoption_freshness, from the observation a route re-measured the band from.
Ruled again 2026-09-03 (#445 follow-up): shows-match and SPDX comparison are also acceptable
confirmations, since byte identity is the wrong test for evidence pages that legitimately
re-render on every load.

Capability is re-dated only inside a narrow machine lane (R-2026-12-13-a,
`capability_abstention`): a `feature_matrix` or `training_value` band whose every cited source
confirms, whose peer is already confirmed today or is re-dated earlier in the same run, and
whose comparison, if it records one, was attested today by the agent lane. A benchmark or
computed band, a comparison to re-attest, and anything else the lane does not cover abstains
and goes in the report for the agent lane. `reverify_batch` puts peers ahead of the products
placed against them, so one run can date a chain from its root. See
docs/reference/evidence-and-freshness.md.

Shows-match tests the quoted fragments as well as the whole sentence, because `shows` is
written as a curator's sentence *about* the page with the verbatim material quoted inside
it, and such a sentence never occurs on the page it describes. Measured 2026-09-12 over
the 25 oldest products: 72 sources drifted, 0 were skipped, 0 carried a placeholder
`shows`, and whole-sentence match confirmed 4 of them. See `_fragments_confirm`.
"""
from __future__ import annotations

import argparse
import copy
import functools
import html
import json
import re
import sys
import tempfile
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

from build import components
from build.check_freshness import held_axes, parse_date
from build.check_rubric import license_part, license_segments
from build.check_verification import PLACEHOLDER_SHOWS
from build.fetch_source import fetch as _fetch
from build.source_claims import (
    GITHUB_RECORD_DIMENSION,
    GITHUB_STATES,
    github_record_facts,
    github_record_positions,
    github_repo,
    github_stated_facts,
)
from build.source_claims import GITHUB_REPO_RE as _GITHUB_REPO_RE
from build.source_claims import HUB_CLAIMS as _HUB_CLAIMS
from build.source_claims import canonical_license, openness_claims, source_dimensions
from build.source_claims import openness_dimensions as _openness_dimensions
from build.taxonomy import category_statuses
from build.vocabulary import axes as _axes, ended_products

ROOT = Path(__file__).resolve().parents[1]

# api.github.com/repos/<owner>/<repo>/license and the bare repo endpoint both carry a
# `license.spdx_id`; a Hugging Face model-info endpoint carries the license under
# `cardData.license` or, on older records, a top-level `license`. A Hugging Face dataset-info
# endpoint carries it under `cardData.license` too, as a string or a list. Only the dataset's
# own endpoint qualifies: a listing or a collection is many artifacts, not one. The bare repo
# endpoint's pattern, `_GITHUB_REPO_RE`, is `source_claims.GITHUB_REPO_RE`, imported above,
# because the export decides from it which `source` claims `_github_record_verdict` reads.
_GITHUB_LICENSE_RE = re.compile(r"^https://api\.github\.com/repos/[^/]+/[^/]+/license/?$")
_HF_MODEL_RE = re.compile(r"^https://huggingface\.co/api/models/.+$")
_HF_DATASET_RE = re.compile(r"^https://huggingface\.co/api/datasets/[^/?#]+/[^/?#]+/?$")

#: Values that mean "this source has no answer", per route source, read from
#: `sources/signal_routing.yaml` rather than written out here. That file owns source
#: semantics and already declares them per source — `[other, cc]` for the Hub, where bare
#: `cc` names a license family with no version and no terms, and `[NOASSERTION]` for GitHub.
#: A flat set applied to every source got this wrong in both directions: it abstained on
#: GitHub's `other`, which GitHub does not declare, and it did NOT abstain on the Hub's `cc`,
#: which is an absence of information and would otherwise be read as a disagreement.
#: `serialize_rubric.evidence_abstentions` flattens the same declaration for the warehouse,
#: for the same reason — one declaration, or they diverge.
@functools.lru_cache(maxsize=None)
def _abstain_values(root_str: str) -> dict[str, frozenset[str]]:
    routing = yaml.safe_load(
        (Path(root_str) / "sources" / "signal_routing.yaml").read_text()
    ) or {}
    out: dict[str, set[str]] = {}
    for dimension in (routing.get("dimensions") or {}).values():
        if not isinstance(dimension, dict):
            continue
        for route in dimension.get("routes") or []:
            if not isinstance(route, dict) or not route.get("source"):
                continue
            values = {str(v).strip().lower() for v in (route.get("abstain_values") or [])}
            out.setdefault(str(route["source"]), set()).update(values)
    # The empty string is not a declared abstention anywhere and does not need to be: it is
    # "the field was present and blank", which no source means as an answer.
    return {k: frozenset(v | {""}) for k, v in out.items()}

#: What a license re-read concluded. `_spdx_verdict` returns one of these; the two-valued
#: predicate it replaced collapsed REFUTES and ABSTAINS into a single `False`, so the
#: strongest finding the function can reach -- a repository that now classifies as something
#: else entirely -- was reported as the same event as a page whose bytes moved. That is the
#: distinction `docs/reference/evidence-and-freshness.md` opens on: drift is the source not
#: reading as it did, a contradiction is a collected signal disagreeing with the record.
CONFIRMS, REFUTES, ABSTAINS = "confirms", "refutes", "abstains"
#: What a Hub record concluded about a `weights` or `availability` claim, or a GitHub repository
#: record about a `source` claim, when it is not a confirmation or an abstention: the record is
#: complete and readable, and it shows the claim's condition failing (a different gate, a private,
#: disabled or archived repository, a fork, no weight files). It is kept apart from REFUTES, which
#: names two license ids, and it is handled as drift that the `shows` match may not rescue; see
#: `_hub_access_verdict` and `_github_record_verdict`.
DISAGREES = "disagrees"


def _published_slugs(root: Path) -> list[str]:
    """Every product on a published roster that routine re-verification reaches.

    An ended product (`end_of_life.ended`) is on its roster and is not here: its record stands as
    it was last checked, and re-reading the pages of a service that is gone would either fail or
    date an axis that describes nothing current (docs/reference/identity.md, "A product that has
    ended"). Neither the oldest-first batch nor the capability worklist reaches it.
    """
    ended = ended_products(root)
    taxonomy = yaml.safe_load((root / "sources" / "taxonomy.yaml").read_text())
    if taxonomy.get("arcs"):
        # The real corpus groups categories under arcs (see build/taxonomy.py); the unit
        # test fixture uses the older flat `categories:` shape, handled below.
        published = {slug for slug, status in category_statuses(taxonomy).items()
                     if status == "published"}
    else:
        published = {c["name"] for c in taxonomy.get("categories") or []
                     if c.get("status", "published") == "published"}
    slugs: list[str] = []
    for path in sorted((root / "sources" / "categories").glob("*.yaml")):
        cat = yaml.safe_load(path.read_text())
        if cat["name"] in published:
            slugs.extend(s for s in cat.get("products") or [] if s not in ended)
    return slugs


def _score(root: Path, slug: str) -> dict:
    return yaml.safe_load((root / "sources" / "scores" / f"{slug}.yaml").read_text())


def oldest_products(root: Path, limit: int,
                    axes: tuple[str, ...] | None = None) -> list[tuple[date, str]]:
    """The `limit` published products whose oldest date on `axes` is earliest.

    `axes` defaults to every axis. A run that re-reads only some axes passes them, so the batch
    is the products stalest on what the run can re-date. Ranked on every axis, a batch for an
    openness-only run filled up with products whose capability date was old and whose openness
    date was recent: on 2026-12-28, 19 of the 150 products it chose had openness older than 30
    days, while 496 published products did.
    """
    ranked = []
    for slug in _published_slugs(root):
        score = _score(root, slug)
        dates = [parse_date(score[a]["last_verified"]) for a in (axes or _axes())
                 if isinstance(score.get(a), dict) and score[a].get("last_verified")]
        if dates:
            ranked.append((min(dates), slug))
    ranked.sort()
    return ranked[:limit]


@dataclass(frozen=True)
class Confirmation:
    """One re-read citation: the URL as it read at confirmation time, and the fetch record.

    The URL is captured HERE rather than recovered at write time. `apply` used to read it
    back out of a fresh parse at the same position, which made `set_source`'s index/url
    agreement check compare that parse against itself — it could never fire, and a
    confirmation would be stamped onto whatever now occupied the slot, carrying the wrong
    digest. Holding the URL from the moment of confirmation is what lets that check mean
    something.
    """
    url: str
    fetched: dict


@dataclass
class ProductResult:
    slug: str
    stamped: list[str] = field(default_factory=list)
    # axis -> the source's position in that axis's `sources` list -> the Confirmation for
    # it. Keyed by position and not by URL: two entries may cite one page for different
    # dimensions, and keying by URL collapsed them into a single record that `apply` then
    # wrote to whichever came first (#527).
    reconfirmed: dict[str, dict[int, Confirmation]] = field(default_factory=dict)
    # A source whose body returned the recorded digest, as (axis, url). Kept apart from the two
    # lists below, whose bodies changed and whose claim was confirmed in the fresh body: both
    # re-date a source, and only one of them says the page is unchanged.
    unchanged: list[tuple[str, str]] = field(default_factory=list)
    reconfirmed_by_shows: list[tuple[str, str]] = field(default_factory=list)
    reconfirmed_by_spdx: list[tuple[str, str]] = field(default_factory=list)
    drifted: list[tuple[str, str]] = field(default_factory=list)
    # A license the source now contradicts, as (axis, url, recorded, found). Separate from
    # `drifted` because the two want different handling: drift asks whether the page still
    # says what it said, a refutation says the page says something else and names both
    # values, so a reader can act on it without refetching.
    refuted: list[tuple[str, str, str, str]] = field(default_factory=list)
    # A `weights` or `availability` claim confirmed by the Hub record's own fields: its gate,
    # its visibility and its file list (`_hub_access_verdict`). It holds GitHub repository
    # records too: a `source` claim confirmed by the record's own state, beside another source
    # for `source` (`_github_record_verdict`).
    reconfirmed_by_record: list[tuple[str, str]] = field(default_factory=list)
    # A Hub or GitHub record that read cleanly and showed the claim's condition failing, or a
    # GitHub record that contradicts its own `shows`, as (axis, url, dimension, what it showed).
    # Every entry is also in `drifted`, which is what holds the axis back and sends the source to
    # the agent leg; this list only says why.
    disagreed: list[tuple[str, str, str, str]] = field(default_factory=list)
    transient: list[tuple[str, str]] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)


def plan_product(root: Path, slug: str, score: dict, axes: tuple[str, ...]
                 ) -> dict[str, dict[str, list[tuple[int, dict]]]]:
    """axis -> dimension -> digested sources that establish it, each with its position.

    The position is the source's ordinal in the axis's `sources` list, and it is carried
    from here rather than recovered later because it is the only thing that distinguishes
    two entries citing one URL (#527). A URL does not identify an entry; an ordinal does.
    """
    plan: dict[str, dict[str, list[tuple[int, dict]]]] = {}
    for axis in axes:
        block = score.get(axis)
        if not isinstance(block, dict) or not block.get("last_verified"):
            continue
        if axis == "openness":
            required = _openness_dimensions(root, slug, block)  # name -> recorded key
        else:
            required = {axis: axis}
        dims: dict[str, list[tuple[int, dict]]] = {name: [] for name in required}
        # A source may name either the dimension or the recorded key that answers it
        # (`establishes: [post-training-data]` is more precise than `[data]`) — the same
        # either-or the invariant gate itself accepts.
        for position, src in enumerate(block.get("sources") or []):
            if not src.get("content_sha256"):
                continue
            targets = source_dimensions(required, src) if axis == "openness" else [axis]
            for name in targets:
                dims[name].append((position, src))
        plan[axis] = dims
    return plan


def _normalize_text(text: str) -> str:
    return " ".join(text.split())


def _is_placeholder_shows(shows: object) -> bool:
    normalized = _normalize_text(str(shows or ""))
    return any(marker in normalized for marker in PLACEHOLDER_SHOWS)


def _read_body(fetched: dict) -> str | None:
    body_path = fetched.get("body_path")
    if not body_path:
        return None
    try:
        raw = Path(body_path).read_bytes()
    except OSError:
        return None
    return html.unescape(raw.decode("utf-8", errors="replace"))


# The corpus quotes with both straight and curly double quotes, sometimes in one
# sentence, so the delimiters are folded together before the pair scan.
_SMART_DOUBLE_QUOTES = "\u201c\u201d\u201e\u201f\u2033"

# A quoted fragment shorter than this does not count toward a confirmation. Chosen off
# the corpus rather than by taste: of the 1,714 fragments quoted inside a `shows` today,
# the 563 below 24 characters are almost entirely JSON key names and license ids —
# `license`, `name`, `spdx_id`, `MIT`, `Apache-2.0`, `open_issues_count` — and one- or
# two-word English like `gated`, `open source`, `Enterprise`. Those occur on any page of
# the kind being cited, so finding one discriminates nothing. 426 of the 563 are one or
# two words, and at 24 characters only 5 of the 1,151 surviving fragments are that short
# (they are file paths, `surfsense_backend/app/proprietary/LICENSE` and the like). At a
# floor of 20 characters, 93 two-word fragments still qualify; at 24, two do. A two-word
# quote found somewhere on a page proves nothing, and 24 is where the corpus stops
# offering them.
MIN_FRAGMENT_CHARS = 24

#: Quoted text a host prints on every page of a kind, so finding it on the cited page says nothing
#: about that page. Like a short fragment, it must still be there, and it cannot be the fragment
#: that earns the date. Lowercased and whitespace-normalized; matched whole, never as a substring,
#: so a quote that names the dataset after the chrome ("Models trained or fine-tuned on
#: ai4bharat/sangraha") still counts. Measured 2026-12-13 (#1192): over the bodies saved by that
#: day's re-verification runs, these were the long fragments quoted in a `shows` that also occur
#: on three or more unrelated pages of the same host, and are printed by the host or a template
#: whatever the page says. "Models trained or fine-tuned on" heads the model list on 52 of 401 saved
#: Hugging Face pages. It is the only long fragment three capability sources quote (sangraha,
#: nepali-text-corpus, kazakh-speech-corpus-2), which now confirm only on unchanged bytes; no
#: openness source rests on these alone. License text is not chrome: on a LICENSE file it is the
#: evidence, and a template's "[More Information Needed]" can be what a source cites.
_PAGE_CHROME = frozenset({
    "artificial analysis intelligence index",
    "code samples are licensed under the",
    "models trained or fine-tuned",
    "models trained or fine-tuned on",
    "supported tasks and leaderboards",
})


def _shows_fragments(shows: str) -> list[str] | None:
    """The verbatim material quoted inside a curator's `shows` sentence, or None when the
    quote delimiters do not pair off.

    A plain double-quote pair scan: split the whitespace-normalized sentence on `"` and
    the odd-indexed segments are the insides of the pairs. Nested quotes are not parsed as
    nesting — the scan just pairs off quotes in order, which is what a curator writing
    `"license":{"spdxId":"MIT"}` inside a sentence actually means.

    An odd number of delimiters is refused outright rather than repaired. The last quote
    opens a claim that never closes, so the material the curator says the page carries
    cannot be read out of the sentence at all — and dropping that dangling segment would
    confirm the source on a strict subset of what it claims, which is the same rubber
    stamp as a partial match reached through a typo. `... the banner reads "Archived` would
    otherwise be re-dated by a page with no archive banner anywhere on it. The sentence is
    ambiguous, a confirmation is not allowed to be, so the fragment path declines and the
    source drifts to the agent leg where a person can read it.

    Fragments are matched with `in` and are never compiled, so a regex metacharacter, a
    bracket or a bare URL inside one is only ever text.
    """
    text = _normalize_text(str(shows))
    for ch in _SMART_DOUBLE_QUOTES:
        text = text.replace(ch, '"')
    parts = text.split('"')
    if len(parts) % 2 == 0:  # an odd number of `"` — some quoted claim has no end
        return None
    return [f for f in (p.strip() for p in parts[1::2]) if f]


def _fragments_confirm(shows: str, body: str) -> bool:
    """Every fragment quoted inside `shows` still occurs in `body`, and at least one of
    them is long enough to mean something. `body` is already normalized.

    Both halves carry weight, and dropping either one breaks it in a different
    direction. **Every** is what stops a partial match being read as a confirmation: a
    `shows` that quotes nine things and finds two of them on the page has not been
    confirmed; seven of the things it says the page carries are not on the page.
    **At least one long fragment** stops the opposite failure, where a `shows` whose
    only quoted material is `"license"` and `"MIT"` would confirm against any GitHub API
    response ever served. A short fragment still has to be there; it just cannot be the
    thing that earns the date, and neither can a fragment in `_PAGE_CHROME`, which is long
    and still on every page of its kind. A `shows` that quotes nothing at all has no long fragment,
    so it never reaches this path: saying less must not make a source easier to confirm.
    A sentence whose quotes do not pair off yields no fragments at all and is refused for
    the same reason — see `_shows_fragments`.
    """
    fragments = _shows_fragments(shows)
    if fragments is None:
        return False
    if not any(len(f) >= MIN_FRAGMENT_CHARS and f.lower() not in _PAGE_CHROME for f in fragments):
        return False
    return all(f in body for f in fragments)


def _shows_confirms(src: dict, fetched: dict) -> bool:
    """The source's recorded `shows` still checks out against the fresh body.

    Two ways, under one normalization (whitespace collapsed, the body read through
    `html.unescape`). The whole sentence may occur verbatim, which is the original test
    and is unchanged. Otherwise the fragments quoted inside it must all occur.

    The second path exists because `shows` is almost never an excerpt. It is a curator's
    sentence *about* the page with the verbatim material quoted inside it — "repo page
    carries the label "Public archive" and the banner "This repository was archived..."" —
    and a sentence like that does not appear on the page it describes, so testing the
    whole of it tests the curator's prose rather than the evidence. Measured 2026-09-12
    over the 25 oldest products through `build.fetch_source`: 72 sources drifted, none
    skipped, none carrying a placeholder `shows`, and the whole-sentence path confirmed 4.

    A GitHub repository record whose quoted description survives beside a stale star count never
    reaches this: `reverify_product` holds it back first (`_github_record_contradiction`).
    """
    shows = src.get("shows")
    if not shows or _is_placeholder_shows(shows):
        return False
    body = _read_body(fetched)
    if body is None:
        return False
    body = _normalize_text(body)
    if _normalize_text(str(shows)) in body:
        return True
    return _fragments_confirm(str(shows), body)


def _spdx_verdict(url: str, fetched: dict, recorded_license: str) -> tuple[str, str]:
    """CONFIRMS, REFUTES or ABSTAINS on a license, from a GitHub license/repo API or an HF
    model-info or dataset-info source.

    CONFIRMS: a fresh spdx id that normalizes to the recorded license.
    REFUTES:  a fresh, usable spdx id that normalizes to something else. The source is
              readable and it disagrees, which is a finding rather than noise.
    ABSTAINS: everything the function cannot conclude from -- a compound license, an
              unreadable or non-JSON body, a source URL that is not one of the recognized
              API endpoints, or a value that source declares as "no answer". Which values
              those are is SOURCE-SPECIFIC and read from `sources/signal_routing.yaml`:
              GitHub declares `NOASSERTION`, the Hub declares `other` and bare `cc` for
              models and datasets alike.

    Returns `(verdict, found)`, where `found` is the fresh spdx id the source carried and is
    `""` on anything but REFUTES. It comes back from here rather than from a second reader so
    that the value reported and the value compared cannot drift apart -- two functions
    mirroring one parse by hand is the failure `check_rubric` and the scoring SQL already
    demonstrate.

    ABSTAINS is the only verdict that may fall through to the shows-match. A REFUTES must
    not: falling through would let a page whose `shows` string still appears confirm a
    license the same page now contradicts.

    A dataset-info source confirms or abstains and never refutes; see the branch below for why.

    The source URL has to be one of those API endpoints, not merely the same host. A
    `github.com/<owner>/<repo>` or `huggingface.co/<org>/<model>` web page returns HTML, so
    it fails the JSON parse below and abstains -- 293 products in the corpus cite the right
    host in a form this function cannot read. Reaching those means fetching the API endpoint
    corresponding to a recorded web URL, which is a different resource from the one the score
    cites, and comparing a license to an artifact that may not carry it (an HF *dataset*
    endpoint cited as evidence for a `data` dimension produced five false refutations when
    tried). Both were ruled on 2026-09-25 (#691) and are implemented in `build/license_rows.py`,
    which judges such a citation from the artifact's weekly `artifact_state` row; it reports and
    does not yet date. This function deliberately does neither.

    A dataset-info endpoint the score itself cites is a different case, and is read. The caller
    asks only for the `license` dimension, so the license compared is the one the score records
    for that dataset, from the dataset's own record: no URL is rewritten and no `data` dimension
    is judged against it.
    """
    if not recorded_license:
        return ABSTAINS, ""
    segments = license_segments(recorded_license)
    if len(segments) != 1:
        return ABSTAINS, ""
    body = _read_body(fetched)
    if body is None:
        return ABSTAINS, ""
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return ABSTAINS, ""
    if _GITHUB_LICENSE_RE.match(url) or _GITHUB_REPO_RE.match(url):
        spdx = (payload.get("license") or {}).get("spdx_id") if isinstance(payload, dict) else None
        source = "github"
    elif _HF_MODEL_RE.match(url):
        card = payload.get("cardData") if isinstance(payload, dict) else None
        spdx = (card or {}).get("license") or (payload.get("license") if isinstance(payload, dict) else None)
        source = "huggingface_model"
    elif _HF_DATASET_RE.match(url):
        card = payload.get("cardData") if isinstance(payload, dict) else None
        spdx = (card or {}).get("license") if isinstance(card, dict) else None
        # A dataset card may list its license. One entry is an answer; several are a compound
        # the recorded single license cannot be compared with, so they abstain below.
        if isinstance(spdx, list):
            spdx = spdx[0] if len(spdx) == 1 else None
        source = "huggingface_dataset"
    else:
        return ABSTAINS, ""
    abstain = _abstain_values(str(ROOT)).get(source, frozenset({""}))
    if not isinstance(spdx, str) or spdx.strip().lower() in abstain:
        return ABSTAINS, ""
    recorded_name = license_part(segments[0])["name"]
    # Case folds after normalizing, as tier matching does (`check_rubric.resolve_license_parts`) and as
    # the sweep's license leg does: the Hub serves `apache-2.0` where the corpus records
    # `Apache-2.0`. A Hub slug also reads through the `huggingface:` alias group, as the sweep's
    # license rows read it (`build.license_rows.canonical`), so `llama3.1` reads as the recorded
    # `Llama-3.1-Community` instead of refuting it; measured 2026-12-11, that was 3 false
    # refutations on 2 products. See `source_claims.canonical_license`.
    hub = source != "github"
    if canonical_license(spdx, hub) == canonical_license(recorded_name, hub):
        return CONFIRMS, ""
    if source == "huggingface_dataset":
        # A dataset card's license tag can confirm the record and never refutes it. Datasets
        # record what curators found beyond the tag: a per-subset license the tag summarizes
        # for the collection only, or a card body that contradicts its own metadata. Measured
        # 2026-12-11 over the 124 dataset-info sources cited for a license dimension: 76
        # confirmed and 9 disagreed, and all 9 were such a known disagreement, already
        # written into the recorded license's qualifier. A refutation there would be a false
        # finding, so the source abstains and the `shows` match decides, as before this route.
        return ABSTAINS, ""
    return REFUTES, spdx.strip()


# ---- weights and availability, read from the Hub record the source cites -------------------
#
# A Hub model-info or dataset-info record changes on every fetch (downloads, likes,
# lastModified), so the digest never matches and the `shows` match rarely can: what a curator
# quotes from it ("gated": "auto", a shard name) is too short to discriminate. The record does
# carry the facts a `weights` or `availability` claim rests on as fields, and they are read
# here, one claim at a time. Approved by the maintainer on 2026-12-11 on these terms: real
# weight files are told apart from adapters, configuration, tokenizers and placeholders;
# unrestricted access, an automatic gate, discretionary approval, a private repository and an
# unavailable one are told apart; an incomplete record or a failed fetch abstains; and a
# confirmation confirms the one claim, never the openness assessment around it.

#: A single model or dataset record: `/api/models/<org>/<name>` or a legacy one-segment id,
#: optionally with a query such as `?expand[]=gated`. A listing (`/api/models?author=...`) is
#: many artifacts and is not read; neither is a sub-resource such as `/tree/main`.
_HF_RECORD_RE = {
    "model": re.compile(r"^https://huggingface\.co/api/models/([^/?#]+(?:/[^/?#]+)?)/?(?:\?[^#]*)?$"),
    "dataset": re.compile(r"^https://huggingface\.co/api/datasets/([^/?#]+(?:/[^/?#]+)?)/?(?:\?[^#]*)?$"),
}

_KEY_BOUND_VALUES = {"yes": "ungated", "false": "gated"}

#: A gate state named in the record's own words, the component's detail or the source's `shows`:
#: `ungated`, `"gated": false`, `gated as false`, `gating as auto`, `gated "manual"`. A bare
#: "gated" names no state and is not read.
_GATE_WORD = r"\bgat(?:ed|ing)\W{0,5}(?:(?:is|as|set to|reported as)\W{1,5})?"
_GATE_ASSERTIONS = {
    "unrestricted": re.compile(r"\bungated\b|\bnot gated\b|\bwithout (?:a|any) gate\b|\bno gate\b|"
                               + _GATE_WORD + r"false\b", re.IGNORECASE),
    "auto": re.compile(_GATE_WORD + r"auto\b|\bauto[- ]approv", re.IGNORECASE),
    "manual": re.compile(_GATE_WORD + r"manual\b|\bmanual(?:ly)? approv", re.IGNORECASE),
}

#: A source's `shows` that records the cited model record holding no weights, or only an
#: adapter: a SKU the product does not distribute (voyage-4-large beside voyage-4-nano), cited
#: for that absence. Naming a file such as "adapter_model.safetensors" is not this assertion.
_ABSENT_WEIGHTS = re.compile(
    r"\bno (?:model )?weights?(?: files?| shards?)?\b|\bwithout (?:any )?weights\b|"
    r"\bonly (?:an? )?(?:LoRA )?adapters?\b|\badapters? only\b", re.IGNORECASE)

#: File names that hold model parameters. `.bin` and `.pt` also name training state, and a
#: tokenizer can ship as `.bin`, so those names are excluded; `adapter_*` files are a LoRA or
#: similar delta over another model's weights, counted apart. A file whose listed size is under
#: 1 KiB is a placeholder or a bare LFS pointer. Sizes appear only when the cited URL asks for
#: them; otherwise the name decides, and a `safetensors` header summary of zero parameters
#: overrides the names.
_WEIGHT_SUFFIXES = (".safetensors", ".bin", ".gguf", ".ggml", ".pt", ".pth", ".ckpt", ".onnx", ".onnx_data",
                    ".h5", ".msgpack", ".nemo", ".tflite", ".pdparams", ".pdiparams", ".npz", ".mlmodel",
                    ".keras", ".llamafile")
#: A sharded checkpoint keeps its parameters in data shards and describes them in metadata files.
#: Only the shards count as weights: an Orbax/TensorStore `d/<hash>` file, or a TensorFlow
#: `*.data-00000-of-00001` file. The metadata (`_CHECKPOINT_METADATA`, `_METADATA`,
#: `manifest.ocdbt`, a TensorFlow `checkpoint`, `*.index` or `saved_model.pb`) says a checkpoint
#: was written, not that its parameters are in the repository, so on its own it confirms nothing
#: and asserts nothing either: a list holding metadata and no shards abstains.
_CHECKPOINT_SHARD = re.compile(r"(?:^|/)d/[0-9a-f]{16,}$|\.data-\d{5}-of-\d{5}$", re.IGNORECASE)
_CHECKPOINT_METADATA = re.compile(r"^(?:_checkpoint_metadata|_metadata|_sharding|manifest\.ocdbt|checkpoint|"
                                  r"saved_model\.pb|keras_metadata\.pb|fingerprint\.pb)$|\.index$", re.IGNORECASE)
_NOT_WEIGHTS = re.compile(r"^(?:training_args|optimizer|scheduler|scaler|rng_state|trainer_state)|tokenizer",
                          re.IGNORECASE)
#: Files that are known not to be weights: documentation, configuration, code, tokenizers,
#: images and sample media. A model whose file list holds no weight files *and* nothing outside
#: this set has no weights; one with a file this set does not know (an unrecognized checkpoint
#: format) is not judged, and abstains.
_KNOWN_NOT_WEIGHTS = (".md", ".txt", ".json", ".jsonl", ".yaml", ".yml", ".py", ".ipynb", ".sh", ".bat", ".jinja",
                      ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".pdf", ".rst", ".html", ".css", ".js",
                      ".toml", ".cfg", ".ini", ".csv", ".gitattributes", ".gitignore", ".ds_store", ".tiktoken",
                      ".wav", ".flac", ".mp3", ".mp4", ".md5", ".sig", ".lock", ".cff")
_KNOWN_NOT_WEIGHT_NAMES = re.compile(r"^(?:license|notice|copying|readme|citation)(?:\.|$)|spiece|sentencepiece|"
                                     r"vocab|merges|\.spm$", re.IGNORECASE)
_ADAPTER_FILE = re.compile(r"^adapter_", re.IGNORECASE)
_PLACEHOLDER_BYTES = 1024

#: File names that hold a corpus. Images are left out, because a README's figures are images
#: too, so an image-only dataset abstains; metadata a loader writes beside the data is left out
#: by name. A `.py` loading script with no data files beside it fetches the corpus from
#: somewhere the record does not show, so that abstains as well.
_DATA_SUFFIXES = (".parquet", ".arrow", ".jsonl", ".json", ".csv", ".tsv", ".txt", ".zip", ".tar", ".gz",
                  ".tgz", ".bz2", ".xz", ".zst", ".7z", ".h5", ".hdf5", ".npy", ".npz", ".feather", ".avro",
                  ".orc", ".lance", ".db", ".sqlite", ".wav", ".flac", ".mp3", ".ogg", ".opus", ".mp4",
                  ".webm", ".xml", ".pkl", ".pickle", ".warc", ".conll", ".conllu")
_NOT_DATA = frozenset({"dataset_infos.json", "dataset_info.json", "dataset_dict.json", "state.json",
                       "croissant.json", "config.json", "package.json", "requirements.txt", "license.txt",
                       "notice.txt", "citation.txt", "readme.txt"})


def _hub_access(payload: dict) -> str | None:
    """The access state a Hub record shows: `unrestricted`, `auto`, `manual`, `private` or
    `disabled`, or None when it does not say. `private` and `disabled` must both be present and
    false before the gate is read, because a record fetched with `expand[]=` omits them and an
    omitted field is not a "no"."""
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


def _hub_files(payload: dict, kind: str) -> str | None:
    """What a record's file list holds: `weights`, `adapter` or `none` for a model; `data`,
    `script` or `none` for a dataset. None when the record carries no complete file list, or when
    a model's list holds no recognized weights beside a file whose kind is not known or beside
    checkpoint metadata without its shards."""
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
        if isinstance(size, int) and size < _PLACEHOLDER_BYTES:
            continue
        if kind == "model":
            if _NOT_WEIGHTS.search(base) or base.endswith(_KNOWN_NOT_WEIGHTS) or _KNOWN_NOT_WEIGHT_NAMES.search(base):
                continue
            if _CHECKPOINT_SHARD.search(name.lower()):
                full += 1
            elif _CHECKPOINT_METADATA.search(base):
                metadata += 1
            elif base.endswith(_WEIGHT_SUFFIXES):
                if _ADAPTER_FILE.match(base):
                    adapter += 1
                else:
                    full += 1
            else:
                unknown += 1
        elif base.endswith(".py"):
            script += 1
        elif base.endswith(_DATA_SUFFIXES) and base not in _NOT_DATA:
            data += 1
    if kind == "model":
        header = payload.get("safetensors")
        if full and isinstance(header, dict) and header.get("total") == 0:
            full = 0
        if full:
            return "weights"
        if unknown or metadata:
            return None
        return "adapter" if adapter else "none"
    return "data" if data else "script" if script else "none"


def _gate_assertions(text: str) -> frozenset[str]:
    return frozenset(state for state, pattern in _GATE_ASSERTIONS.items() if pattern.search(text))


def _hub_access_verdict(dim: str, url: str, fetched: dict, key: str, value: object,
                        text: str, shows: str = "") -> tuple[str, str]:
    """CONFIRMS, DISAGREES or ABSTAINS on one recorded `weights` or `availability` claim, from the
    single Hub model or dataset record the source cites. `key` and `value` are the recorded
    component; `text` is its detail and the source's `shows`, read only for a gate state they name.

    CONFIRMS:  the record is the repository the URL names, it is public and enabled, its gate is
               one the claim allows (narrowed to the one the record's own words name, if they name
               one), and its file list holds real weights or data files.
    DISAGREES: the record is complete and shows the condition failing: a gate the claim does not
               allow, a private or disabled repository, or for a model, a file list with no weight
               files or only adapters. Handled as drift, and not offered to the `shows` match,
               which could otherwise re-date a page whose quoted shard name survives a new gate.
    ABSTAINS:  everything else, so the `shows` match decides as it did before: a value this does
               not read, a listing, a failed or non-200 fetch, a body that is not a record, a
               record for another id (a renamed or moved repository is a change for a person to
               note), a record without the fields (an `expand[]=` query omits them), words that
               name two gate states or a gate the value does not allow, and for a dataset a file
               list with no data files, since the corpus may be hosted elsewhere. Also a model
               record whose source `shows` records it holding no weights or only an adapter
               (`_ABSENT_WEIGHTS`): it was cited for that absence, so its file list neither
               contradicts the claim nor confirms it, whichever way the list now reads.

    The second element is what the record showed, on DISAGREES only.
    """
    kind, claims = _HUB_CLAIMS.get(dim, (None, {}))
    if kind is None or isinstance(value, bool) or not isinstance(value, str):
        return ABSTAINS, ""
    value = value.strip().lower()
    if _KEY_BOUND_VALUES.get(value, key) != key:
        return ABSTAINS, ""
    expected = claims.get(value)
    match = _HF_RECORD_RE[kind].match(url)
    if not expected or not match or fetched.get("http_status") != 200:
        return ABSTAINS, ""
    body = _read_body(fetched)
    if body is None:
        return ABSTAINS, ""
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return ABSTAINS, ""
    if not isinstance(payload, dict) or str(payload.get("id", "")).lower() != match.group(1).lower():
        return ABSTAINS, ""
    if kind == "model" and _ABSENT_WEIGHTS.search(shows or ""):
        return ABSTAINS, ""
    named = _gate_assertions(text)
    if len(named) > 1 or not named <= expected:
        return ABSTAINS, ""
    expected = named or expected
    access = _hub_access(payload)
    if access is None:
        return ABSTAINS, ""
    if access not in expected:
        return DISAGREES, f"access {access}, the claim allows {'/'.join(sorted(expected))}"
    files = _hub_files(payload, kind)
    if files is None:
        return ABSTAINS, ""
    if kind == "model" and files != "weights":
        return DISAGREES, f"file list holds {'only adapters' if files == 'adapter' else 'no weight files'}"
    if kind == "dataset" and files != "data":
        return ABSTAINS, ""
    return CONFIRMS, ""


# ---- a `source` claim, read from the GitHub repository record the source cites --------------
#
# A repository record (`api.github.com/repos/<owner>/<repo>`) changes every day, because it
# carries stars, forks and `pushed_at`, and what a curator records from it is a paraphrase
# ("private false, archived false, fork false") that never occurs in the JSON. Those facts are
# fields, and they are read here for the record's own state only. The software ladder's
# `source.machine_signal` sets the limit: repo presence "establishes that a repo exists but never
# that it is the whole product". So the export reads a record this way only beside another
# digested source that establishes `source`, and only when the `shows` is a paraphrase of record
# fields and nothing else (`source_claims.github_record_positions`, `github_record_facts`). Every
# fact that `shows` states is checked against the fetched record, so a re-dated source never
# carries a stale statement, and a confirmation says the repository is still there and open,
# nothing about what it holds.

#: The record's state fields, each of which must be present as a boolean. A record that omits
#: one is incomplete, and an omitted field is not a "no".
_GITHUB_RECORD_FLAGS = GITHUB_STATES


def _github_fact_holds(payload: dict, field: str, value: object) -> bool:
    """The record shows `field` with the value a `shows` stated (`github_record_facts`). Names and
    the license id compare without case, a homepage without its scheme, `www.` or trailing slash,
    `pushed_at` by its date, and counts exactly: a count the record no longer shows is a statement
    the re-dated source would carry falsely."""
    have = payload.get(field)
    if field == "license":
        have = (have or {}).get("spdx_id") if isinstance(have, dict) else None
        return isinstance(have, str) and have.lower() == str(value).lower()
    if field in ("full_name", "visibility", "language"):
        return isinstance(have, str) and have.lower() == str(value).lower()
    if field == "homepage":
        def bare(url: object) -> str:
            return re.sub(r"^(?:https?://)?(?:www\.)?", "", str(url or "").strip().lower()).rstrip("/")
        return isinstance(have, str) and bool(have.strip()) and bare(have) == bare(value)
    if field == "pushed_at":
        return isinstance(have, str) and have[:10] == value
    if isinstance(value, bool):
        return have is value
    if isinstance(value, int):
        return isinstance(have, int) and not isinstance(have, bool) and have == value
    return have == value


def _read_raw_body(fetched: dict) -> str | None:
    """The saved body as fetched, without the HTML unescaping `_read_body` applies for page text:
    a JSON record is parsed from its own bytes, so an `&quot;` in a description stays text."""
    body_path = fetched.get("body_path")
    if not body_path:
        return None
    try:
        return Path(body_path).read_bytes().decode("utf-8", errors="replace")
    except OSError:
        return None


def _github_record_verdict(url: str, fetched: dict, shows: str = "") -> tuple[str, str]:
    """CONFIRMS, DISAGREES or ABSTAINS on a `source` claim, from the bare GitHub repository record
    the source cites, read for the record's own fields and nothing else.

    CONFIRMS:  the record is the repository the URL names, it is complete and shows that
               repository public (`private` false, `visibility` public), enabled, not archived and
               not a fork, and it still shows every fact the `shows` states (`github_record_facts`,
               `_github_fact_holds`). That is the whole of what it confirms: never that the
               repository holds the whole product, which is why only a record beside another source
               for `source` is read this way, and only one whose `shows` states nothing else.
    DISAGREES: the record is complete and shows `private`, `disabled`, `archived` or `fork` true,
               or a visibility other than public. Handled as drift, and not offered to the `shows`
               match.
    ABSTAINS:  everything else, so byte identity and the `shows` match decide as before: a URL
               that is not a bare repository record, a `shows` that is not a paraphrase of record
               fields (a quoted description, a sentence about what the repository holds, a state
               recorded closed), a failed or non-200 fetch, a body that is not a JSON object, a
               record whose `full_name` is another repository (a renamed or transferred repository
               is a change for a person to note), a record missing any of the four state fields as
               booleans or `visibility`, and a record that no longer shows a fact the `shows`
               states, such as a star count or a license id.

    The second element is what the record showed, on DISAGREES only.
    """
    repo = github_repo(url)
    if repo is None or fetched.get("http_status") != 200:
        return ABSTAINS, ""
    facts = github_record_facts(shows)
    if facts is None:
        return ABSTAINS, ""
    body = _read_raw_body(fetched)
    if body is None:
        return ABSTAINS, ""
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return ABSTAINS, ""
    if not isinstance(payload, dict):
        return ABSTAINS, ""
    full_name = payload.get("full_name")
    if not isinstance(full_name, str) or full_name.lower() != repo.lower():
        return ABSTAINS, ""
    flags = {name: payload.get(name) for name in _GITHUB_RECORD_FLAGS}
    visibility = payload.get("visibility")
    if not all(isinstance(v, bool) for v in flags.values()) or not isinstance(visibility, str) \
            or not visibility.strip():
        return ABSTAINS, ""
    shown = [f"{name} true" for name, value in flags.items() if value]
    if visibility.strip().lower() != "public":
        shown.append(f"visibility {visibility.strip()}")
    if shown:
        return DISAGREES, ", ".join(shown)
    if not all(_github_fact_holds(payload, name, value) for name, value in facts):
        return ABSTAINS, ""
    return CONFIRMS, ""


def _github_fact_contradicted(payload: dict, field: str, value: object) -> bool:
    """The record carries `field` with a value other than the one a `shows` stated. A field it omits
    contradicts nothing. A license compares by its id, key or name through the alias table, as the
    license check compares it. A stated `spdx_id` is a value of that one field and compares only with
    it, and a quoted description may be an extract of the record's."""
    if field == "spdx_id":
        if "license" not in payload:
            return False
        license_record = payload["license"] or {}
        if not isinstance(license_record, dict) or (license_record and "spdx_id" not in license_record):
            return False
        return str(license_record.get("spdx_id") or "null").lower() != str(value).lower()
    if field not in payload:
        return False
    have = payload[field]
    if field == "license":
        if not isinstance(have, dict):
            return str(value).lower() not in ("null", "none")
        return canonical_license(str(value), hub=False) not in {
            canonical_license(str(have[k]), hub=False) for k in ("spdx_id", "key", "name") if have.get(k)}
    if field == "description":
        stated = _normalize_text(html.unescape(str(value))).rstrip(" .,;")  # a comma or period inside the quotes
        return stated not in _normalize_text(html.unescape(str(have or "")))
    return not _github_fact_holds(payload, field, value)


def _github_record_contradiction(url: str, fetched: dict, shows: str, unchanged: bool = False) -> str:
    """What the bare GitHub record at `url` shows against its `shows`, or "" when nothing.

    Either the record contradicts a fact the `shows` states (`github_stated_facts`), or it shows the
    repository private, disabled, archived, a fork or not publicly visible and the `shows` does not
    record that. A re-dated source keeps its `shows`, so whichever claim the record is cited for, and
    however that claim would be confirmed, the stale statement would be re-dated with it.

    On an `unchanged` body a stated license is left alone: a person may have ruled on a license the
    record reports differently, and only build/check_contradictions.py sees those rulings. A stated
    `spdx_id` is checked there too: it quotes the record, and no ruling makes a wrong quote true."""
    if github_repo(url) is None:
        return ""
    try:
        payload = json.loads(_read_raw_body(fetched) or "")
    except json.JSONDecodeError:
        return ""
    if not isinstance(payload, dict):
        return ""
    facts = github_stated_facts(shows)
    against = []
    for name, value in facts:
        if (unchanged and name == "license") or not _github_fact_contradicted(payload, name, value):
            continue
        have = payload["license" if name == "spdx_id" else name]
        shown = have.get("spdx_id") if name in ("license", "spdx_id") and isinstance(have, dict) else have
        against.append(f"{name} {str(shown).lower() if isinstance(shown, bool) else shown}, "
                       f"not {str(value).lower() if isinstance(value, bool) else value}")
    against += [f"{state} true, which the shows does not record" for state in _GITHUB_RECORD_FLAGS
                if payload.get(state) is True and not any(name == state for name, _ in facts)]
    visibility = str(payload.get("visibility") or "public").strip().lower()
    if visibility != "public" and not any(name == "visibility" for name, _ in facts) \
            and not (visibility == "private" and ("private", True) in facts):
        against.append(f"visibility {visibility}, which the shows does not record")
    return "; ".join(against)


def _status_ok(fetched: dict) -> bool:
    """The fetch was answered with a 2xx status."""
    try:
        return 200 <= int(fetched.get("http_status") or 0) < 300
    except (TypeError, ValueError):
        return False


def reverify_product(root: Path, slug: str, today: date, axes: tuple[str, ...] = ("openness",),
                     fetch=_fetch, pace: float = 0.0, sleep=time.sleep,
                     body_dir: Path | None = None,
                     peer_dates: Mapping[str, date] | None = None) -> ProductResult:
    """Re-read one product's sources on `axes` and say which axes they confirm.

    `peer_dates` names the capability axes re-dated earlier in the same run, with the date they
    took, so a dependent placed against one of them can be dated in the same run;
    `reverify_batch` passes it. Without it a peer counts only by the date its file records.
    """
    refusal = axes_refusal(tuple(axes))
    if refusal:
        raise ValueError(refusal)
    score = _score(root, slug)
    result = ProductResult(slug=slug)
    block = score.get("capability")
    if "capability" in axes and isinstance(block, dict) and block.get("last_verified"):
        # Checked before anything is fetched: an axis the lane does not cover costs no request,
        # and it is reported as an abstention rather than as drift, because nothing was read.
        abstains = capability_abstention(root, block, today, peer_dates, slug=slug)
        if abstains:
            result.skipped.append(("capability", abstains))
            axes = tuple(a for a in axes if a != "capability")
    # An undated axis is not planned (`plan_product`), because a re-date confirms a date and
    # there is none. Say so, rather than return a result with no trace of the axis: a caller
    # reading an empty result cannot tell "nothing to read" from "read and settled nothing".
    for axis in axes:
        axis_block = score.get(axis)
        if not isinstance(axis_block, dict) or axis_block.get("last_verified"):
            continue
        since = held_axes(root).get((slug, axis))
        result.skipped.append((axis, (
            f"is held in sources/verification_queue.yaml (since {since}), and a hold is settled "
            "by a read" if since else "has no last_verified, so a re-date has nothing to confirm")))
    cache: dict[str, dict] = {}
    for axis, dims in plan_product(root, slug, score, axes).items():
        block = score[axis]
        # dimension -> (recorded key, value, detail) for the claims a Hub record can speak to,
        # and the recorded license clause: from `openness_claims`, which the export shares. The
        # positions of the GitHub repository records whose `source` claim is read from the
        # record's own state come from `github_record_positions`, which the export shares too.
        hub_claims: dict[str, tuple[str, object, str]] = {}
        github_records: dict[int, str] = {}
        recorded_license = ""
        if axis == "openness":
            required, hub_claims, recorded_license = openness_claims(root, slug, block)
            github_records = github_record_positions(required, block.get("sources") or [])

        ok = True
        # Keyed by position, so two entries citing one URL stay two confirmations. The
        # fetch cache stays keyed by URL — fetching one page once is correct, and it is
        # only the write-back that has to know which citation it belongs to.
        confirmed: dict[int, Confirmation] = {}
        for dim, sources in dims.items():
            if not sources:
                result.skipped.append((axis, f"{dim} has no digested establishing source"))
                ok = False
                continue
            for position, src in sources:
                url = src["url"]
                if url not in cache:
                    cache[url] = fetch(url, body_dir=body_dir)
                    if pace:
                        sleep(pace)
                got = cache[url]
                if got.get("transient") or not got.get("content_sha256"):
                    result.transient.append((axis, url))
                    ok = False
                    continue
                if axis == "capability" and not _status_ok(got):
                    # A capability date rests on what a live page says. An error page confirms
                    # nothing, even one whose bytes match a digest recorded from the same error.
                    result.drifted.append((axis, url))
                    ok = False
                    continue
                unchanged = got["content_sha256"] == src["content_sha256"]
                if dim in hub_claims:
                    key, value, detail = hub_claims[dim]
                    verdict, found = _hub_access_verdict(
                        dim, url, got, key, value, f"{detail} {src.get('shows') or ''}",
                        shows=src.get("shows") or "")
                elif dim == GITHUB_RECORD_DIMENSION and position in github_records:
                    verdict, found = _github_record_verdict(url, got, src.get("shows") or "")
                elif dim == "license" and not unchanged:
                    verdict, found = _spdx_verdict(url, got, recorded_license)
                else:
                    verdict, found = ABSTAINS, ""
                # A repository record that contradicts its own `shows` confirms nothing, whichever
                # claim it is read for and whatever would confirm it: a matching license id proves
                # the license, not the star count stated beside it.
                if verdict not in (DISAGREES, REFUTES):
                    against = _github_record_contradiction(url, got, src.get("shows") or "", unchanged)
                    if against:
                        verdict, found = DISAGREES, against
                # A byte-identical body is not a pass on a Hub or GitHub record whose fields
                # contradict the claim: the contradiction was already there when the source was
                # recorded, and re-dating it would re-affirm it. The check runs on the unchanged
                # body too, and a disagreement there is handled like any other below. A license is
                # not re-read on an unchanged body: a license a classifier reports differently is
                # swept by build/check_contradictions.py, where a person's ruling on it is recorded
                # and honored, and this path has no access to those rulings.
                if unchanged and verdict != DISAGREES:
                    confirmed[position] = Confirmation(url, got)
                    result.unchanged.append((axis, url))
                    continue
                if verdict == CONFIRMS:
                    confirmed[position] = Confirmation(url, got)
                    (result.reconfirmed_by_spdx if dim == "license"
                     else result.reconfirmed_by_record).append((axis, url))
                    continue
                if verdict == DISAGREES:
                    # Drift the `shows` match may not rescue: the record is complete and shows
                    # the claim's condition failing, so a surviving quote is not evidence.
                    result.drifted.append((axis, url))
                    result.disagreed.append((axis, url, dim, found))
                    ok = False
                    continue
                if verdict == REFUTES:
                    # Recorded separately and NOT offered to the shows-match: a page whose
                    # `shows` string survives while its spdx id changed would otherwise
                    # confirm a license that same page contradicts.
                    result.refuted.append((axis, url, recorded_license, found))
                    ok = False
                    continue
                if _shows_confirms(src, got):
                    confirmed[position] = Confirmation(url, got)
                    result.reconfirmed_by_shows.append((axis, url))
                    continue
                result.drifted.append((axis, url))
                ok = False
        if ok and confirmed:
            result.stamped.append(axis)
            result.reconfirmed[axis] = confirmed
    return result


def apply(root: Path, slug: str, result: ProductResult, today: date) -> None:
    """Write the confirmations and the new dates.

    The policy check is repeated HERE, not only where axes are chosen, because this is the
    function that writes `last_verified`. A caller that assembled a `ProductResult` by some
    other route — a hand-built result, a future planner — would otherwise reach the write with
    no check between it and the field. Binding the guard to the write is the same doctrine the
    merge interlock uses: check the thing you are about to do, where you do it.
    """
    stamped_refusal = axes_refusal(tuple(result.stamped))
    if result.stamped and stamped_refusal:
        raise ValueError(stamped_refusal)
    path = root / "sources" / "scores" / f"{slug}.yaml"
    original = path.read_text()
    text = original
    if "capability" in result.stamped:
        # The lane's conditions are read again from the file about to be written. The peer's
        # date comes from its own file here, which a run writing in dependency order has
        # already updated.
        abstains = capability_abstention(root, yaml.safe_load(original).get("capability") or {}, today,
                                         slug=slug)
        if abstains:
            raise ValueError(f"{slug}: the capability machine lane abstains: {abstains}")
    for axis in result.stamped:
        for position, confirmation in sorted(result.reconfirmed[axis].items()):
            # The URL comes from the confirmation, not from a re-read of the file, so
            # `set_source` compares what was confirmed against what is there now and
            # refuses when the citation at that position has changed underneath us.
            text = components.set_source(text, axis, confirmation.url, {
                "accessed": today.isoformat(),
                "http_status": confirmation.fetched["http_status"],
                "content_sha256": confirmation.fetched["content_sha256"],
            }, index=position)
        text = components.put_field(text, today.isoformat(), axis=axis, key="last_verified", before="sources")
    if _without_redating(yaml.safe_load(text), result.stamped) != \
            _without_redating(yaml.safe_load(original), result.stamped):
        raise ValueError(f"{slug}: re-dating would change more than a date and a fetch record; "
                         f"refusing to write")
    if text != original:
        path.write_text(text)


#: What re-dating writes on a source: the fetch it rests on. Nothing else on the source, and
#: nothing on a `comparison`, which sits outside the axis's own `sources`.
_FETCH_RECORD = ("accessed", "http_status", "content_sha256")


def _without_redating(doc: dict, axes: list[str]) -> dict:
    """`doc` less what re-dating `axes` may write: each axis's `last_verified` and the fetch
    record on each of its own sources. Before and after must then compare equal, so a write that
    moved a score, a band, a value, a basis, a relation or a comparison is refused where it is
    made. `components.set_source` already guards the one entry it edits; this guards the file."""
    out = copy.deepcopy(doc)
    for axis in axes:
        block = out.get(axis)
        if not isinstance(block, dict):
            continue
        block.pop("last_verified", None)
        for source in block.get("sources") or []:
            if isinstance(source, dict):
                for key in _FETCH_RECORD:
                    source.pop(key, None)
    return out


#: The axes a machine may re-date HERE. Openness by the #445 ruling; capability inside the narrow
#: lane of R-2026-12-13-a, whose conditions `capability_abstention` holds. Adoption cites numbers
#: that move: an unchanged body there does not establish that the figure is still current — it
#: only shows the page has not been rewritten — so re-dating on it would claim a confirmation
#: nobody made.
#:
#: Adoption has its own date-earning path in `build/adoption_freshness.py`, and it is not this
#: one: it re-measures the band from a warehouse observation and writes the observation's date,
#: never a fetch of the cited page. Two tools may not write one field on two different grounds,
#: so this refuses adoption at the flag, in `reverify_product` and again in `apply`.
MACHINE_REDATABLE_AXES = ("openness", "capability")

#: The capability instruments the machine lane re-dates. A `feature_matrix` band rests on what a
#: product's own pages say it does, and a `training_value` band on what a paper or card says a
#: dataset improved, so a page that still says it is still the evidence. A `benchmark` band rests
#: on a published figure: a self-reported number confirms forever while the field moves past it,
#: and a leaderboard's figure moves under its URL. An `evaluation_depth` band is computed from
#: per-language counts, and `n/a` records no band. Those stay with the agent lane. The subset is a
#: decision, not a copy of the schema's enum; `tests/test_reverify.py` holds it inside that enum.
MACHINE_REDATABLE_CAPABILITY_BASES = ("feature_matrix", "training_value")


def _held_axes(root: Path) -> frozenset[tuple[str, str]]:
    """(slug, axis) for every axis parked in `sources/verification_queue.yaml`, from
    `check_freshness.held_axes`, read again only when the file changes."""
    try:
        stamp = (root / "sources" / "verification_queue.yaml").stat().st_mtime_ns
    except OSError:
        return frozenset()
    return _held_axes_at(str(root), stamp)


@functools.lru_cache(maxsize=8)
def _held_axes_at(root: str, _stamp: int) -> frozenset[tuple[str, str]]:
    return frozenset(held_axes(Path(root)))


def capability_abstention(root: Path, block: dict, today: date,
                          peer_dates: Mapping[str, date] | None = None,
                          slug: str | None = None) -> str | None:
    """Why the machine lane leaves this capability axis to the agent lane, or None.

    None means the lane may re-date the axis to `today` if every source it cites confirms; that
    part is the re-read's, not this check's. In order:

    - the axis is not held in `sources/verification_queue.yaml`. A held axis carries no
      `last_verified`, which the planner already skips, and this names the hold as well so the
      rule does not rest on that invariant alone (R-2026-12-13-a);
    - the basis is one the lane covers (`MACHINE_REDATABLE_CAPABILITY_BASES`);
    - the axis carries no `language_coverage`, whose counts are dated by its sources' `accessed`
      and would be re-dated with them;
    - it cites at least one source, and every source is digested, because the lane re-dates only
      when EVERY source confirms, and an undigested source has nothing to compare against;
    - a recorded `comparison` was attested on or after `today`. The gate refuses an axis dated
      later than its attestation, and a machine never writes `last_attested`: re-attesting a
      spacing needs a real read of the peer and a judgment that no third product sits between
      them, which is the agent lane's;
    - otherwise a recorded `relative_to` peer is confirmed on or after `today`, by its own file
      or because the same run re-dated it (`peer_dates`). That is `check_capability`'s
      transitive-freshness rule, so a re-dated dependent never turns the gate red.
    """
    if slug and (slug, "capability") in _held_axes(root):
        return "is held in sources/verification_queue.yaml, and a hold is settled by a read"
    basis = block.get("basis")
    if basis not in MACHINE_REDATABLE_CAPABILITY_BASES:
        return f"basis {basis!r} is re-verified by the agent lane"
    if block.get("language_coverage"):
        return "carries a language_coverage record, whose counts the agent lane re-reads"
    sources = [s for s in block.get("sources") or [] if isinstance(s, dict)]
    if not sources:
        return "cites no source"
    undigested = sum(1 for s in sources if not s.get("content_sha256"))
    if undigested:
        return f"cites {undigested} undigested source(s), and every cited source must confirm"
    peer = block.get("relative_to")
    comparison = block.get("comparison")
    if comparison:
        attested = parse_date(comparison.get("last_attested")) if isinstance(comparison, dict) else None
        if attested is None or attested < today:
            return (f"its comparison against {peer} was attested {attested}; a machine never writes "
                    f"last_attested, so the agent lane re-attests it first")
        return None
    if peer:
        confirmed = (peer_dates or {}).get(peer)
        if confirmed is None:
            path = root / "sources" / "scores" / f"{peer}.yaml"
            peer_block = (yaml.safe_load(path.read_text()) or {}).get("capability") if path.exists() else None
            confirmed = parse_date((peer_block or {}).get("last_verified"))
        if confirmed is None or confirmed < today:
            return (f"its peer {peer} was last confirmed {confirmed}; a dependent is re-dated only "
                    f"after its peer")
    return None


def dependency_order(root: Path, slugs: list[str]) -> list[str]:
    """`slugs` with each capability peer moved ahead of the products placed against it.

    Otherwise the given order is kept. A peer outside `slugs` is not pulled in: its dependents
    then rest on the date its file records. `check_capability` refuses a cycle, and a cycle met
    here anyway is walked once and left where it stands, so this always terminates.
    """
    chosen = set(slugs)
    ordered: list[str] = []
    placed: set[str] = set()

    def visit(slug: str, trail: tuple[str, ...]) -> None:
        if slug in placed or slug in trail:
            return
        path = root / "sources" / "scores" / f"{slug}.yaml"
        peer = (((yaml.safe_load(path.read_text()) or {}).get("capability") or {}).get("relative_to")
                if path.exists() else None)
        if peer in chosen:
            visit(peer, trail + (slug,))
        placed.add(slug)
        ordered.append(slug)

    for slug in slugs:
        visit(slug, ())
    return ordered


def reverify_batch(root: Path, slugs: list[str], today: date, axes: tuple[str, ...],
                   fetch=_fetch, pace: float = 0.0, sleep=time.sleep,
                   body_dir: Path | None = None, dry_run: bool = False, log=print) -> dict:
    """Re-verify `slugs` on `axes` in one run and return the report `main` writes.

    With capability among the axes the products run in `dependency_order`, and each capability
    axis this run re-dates is passed on as a peer date, so a chain is dated from its root in one
    run, dry or not. Each product is written as soon as it is read unless `dry_run`.
    """
    refusal = axes_refusal(tuple(axes))
    if refusal:
        raise ValueError(refusal)
    order = dependency_order(root, slugs) if "capability" in axes else list(slugs)
    peer_dates: dict[str, date] = {}
    report = {"today": today.isoformat(), "axes": list(axes), "products": []}
    for slug in order:
        result = reverify_product(root, slug, today, axes=axes, fetch=fetch, pace=pace,
                                  sleep=sleep, body_dir=body_dir, peer_dates=peer_dates)
        if not dry_run:
            apply(root, slug, result, today)
        if "capability" in result.stamped:
            peer_dates[slug] = today
        report["products"].append({
            "slug": slug, "stamped": result.stamped, "drifted": result.drifted,
            "refuted": result.refuted,
            "transient": result.transient, "skipped": result.skipped,
            "unchanged": result.unchanged,
            "reconfirmed_by_shows": result.reconfirmed_by_shows,
            "reconfirmed_by_spdx": result.reconfirmed_by_spdx,
            "reconfirmed_by_record": result.reconfirmed_by_record,
            "disagreed": result.disagreed,
        })
        verified = (len(result.reconfirmed_by_shows) + len(result.reconfirmed_by_spdx)
                    + len(result.reconfirmed_by_record))
        log(f"{slug}: stamped={result.stamped} unchanged={len(result.unchanged)} "
            f"verified={verified} "
            f"drifted={len(result.drifted)} refuted={len(result.refuted)} "
            f"transient={len(result.transient)} skipped={len(result.skipped)}")
        # Printed per product AND counted at the end: a refutation names two licenses and is
        # the one outcome here a person has to act on, so it does not belong only in a JSON
        # report nobody opens on a green run.
        for _axis, url, recorded, found in result.refuted:
            log(f"  REFUTED {slug}: records {recorded!r}, {url} now reads {found!r}")
        for _axis, url, dim, found in result.disagreed:
            log(f"  DISAGREES {slug}: {dim} at {url}: {found}")
    return report


def axes_refusal(axes: tuple[str, ...]) -> str | None:
    """Why `--axes` may not be honoured, or None.

    The #445 limit was documented and enforced nowhere: `--axes` took any string, so
    `--axes capability` would have re-dated capability against the ruling, and `--axes opennes`
    would have planned nothing at all and reported a clean run over zero dimensions. A limit
    that lives only in prose and in how a workflow happens to invoke the tool is not a limit.
    Capability is allowed here and narrowed per axis by `capability_abstention`.
    """
    if not axes:
        return "--axes is empty; pass at least one axis"
    unknown = [a for a in axes if a not in _axes()]
    if unknown:
        return (f"--axes names {', '.join(sorted(unknown))}, which is not an axis. Known axes: "
                f"{', '.join(_axes())}, of which only {' and '.join(MACHINE_REDATABLE_AXES)} may be "
                f"machine re-dated (#445, R-2026-12-13-a).")
    refused = [a for a in axes if a not in MACHINE_REDATABLE_AXES]
    if refused:
        return (f"--axes names {', '.join(sorted(refused))}. Machine re-dating is limited to "
                f"{' and '.join(MACHINE_REDATABLE_AXES)} (#445, R-2026-12-13-a): adoption cites "
                f"numbers that move, and an unchanged body does not establish that such a figure "
                f"is still current. Adoption earns its date by re-measurement in "
                f"build/adoption_freshness.py.")
    return None


def outcome_counts(product: dict) -> dict[str, int]:
    """One product's claim checks by what the re-read found, from its entry in the report.

    Each count is of claim checks: one per claim a source is cited for, so a source that backs
    three claims counts three times (`redated_sources` counts it once, for re-dated checks).
    `unchanged` and `verified` are the two ways a check confirms; `unresolved` is every check
    that did not (drift, a refuted license, a transient fetch). `redated_unchanged` and
    `redated_verified` count the confirmed checks on an axis that was stamped, which are the
    ones the run rewrote. A check that confirmed on an axis another source held back was read
    and not re-dated.
    """
    stamped = set(product["stamped"])
    unchanged = [axis for axis, _url in product.get("unchanged", [])]
    verified = [axis for axis, _url in product.get("reconfirmed_by_shows", []) + product.get("reconfirmed_by_spdx", [])
                + product.get("reconfirmed_by_record", [])]
    return {
        "unchanged": len(unchanged),
        "verified": len(verified),
        "unresolved": len(product["drifted"]) + len(product.get("refuted", [])) + len(product["transient"]),
        "redated_unchanged": sum(axis in stamped for axis in unchanged),
        "redated_verified": sum(axis in stamped for axis in verified),
    }


def redated_sources(product: dict) -> set[str]:
    """The distinct source URLs behind one product's re-dated checks: what `outcome_counts`
    counts once per claim, counted once per source."""
    stamped = set(product["stamped"])
    return {url for key in ("unchanged", "reconfirmed_by_shows", "reconfirmed_by_spdx", "reconfirmed_by_record")
            for axis, url, *_rest in product.get(key, []) if axis in stamped}


def abstention_kind(reason: str) -> str:
    """The class of a `capability_abstention` reason, for counting: the reason's own opening
    words name it, so the count cannot disagree with the message."""
    for opening, kind in (("is held", "held"), ("basis", "by basis"), ("carries a language_coverage", "language coverage"),
                          ("cites", "by sources"), ("its comparison", "comparison to re-attest"),
                          ("its peer", "peer not yet confirmed")):
        if reason.startswith(opening):
            return kind
    return "other"


def capability_left(report: dict) -> list[tuple[str, str]]:
    """(slug, reason) for every capability axis a run read or weighed and did not re-date.

    The agent lane's handoff from one run: an abstention before any fetch names the lane rule it
    failed, and a re-read names the sources that changed without the recorded claim, came back
    as an error, or could not be fetched. It goes into the pull request's description and the
    run's job summary, and the full report is kept as the run's artifact, so a run that re-dates
    nothing still leaves the list behind.
    """
    out: list[tuple[str, str]] = []
    for product in report["products"]:
        if "capability" in product["stamped"]:
            continue
        reasons = [reason for axis, reason in product.get("skipped", []) if axis == "capability"]
        drifted = [url for axis, url in product.get("drifted", []) if axis == "capability"]
        refuted = [entry[1] for entry in product.get("refuted", []) if entry[0] == "capability"]
        transient = [url for axis, url in product.get("transient", []) if axis == "capability"]
        if drifted or refuted:
            reasons.append("the recorded claim was not confirmed at " + ", ".join(drifted + refuted))
        if transient:
            reasons.append("could not fetch " + ", ".join(transient))
        if reasons:
            out.append((product["slug"], "; ".join(reasons)))
    return out


def capability_worklist(root: Path, today: date, max_age_days: int = 45) -> list[dict]:
    """The agent lane's queue, read from the corpus with nothing fetched.

    Every published product's dated capability axis older than `max_age_days`, with the reason the
    machine lane leaves it (a stale axis inside the lane is one whose sources did not confirm on its
    last run, or one no run has reached), and every comparison its root has outrun
    (`check_capability.stale_attestations`). Ordered by how many other bands are placed against
    the axis, then oldest first, and then each listed peer is moved ahead of the products placed
    against it (`dependency_order`), so a dependent never comes before the root it waits on. A
    held axis has no date and is not listed; it is settled by the read its hold names.
    """
    from build.check_capability import stale_attestations
    scores: dict[str, dict] = {}
    for path in sorted((root / "sources" / "scores").glob("*.yaml")):
        scores[path.stem] = yaml.safe_load(path.read_text()) or {}
    dependents: dict[str, int] = {}
    for doc in scores.values():
        peer = (doc.get("capability") or {}).get("relative_to")
        if peer:
            dependents[peer] = dependents.get(peer, 0) + 1
    outrun = {dependent: (root_slug, attested) for dependent, root_slug, attested, _root_date
              in stale_attestations(scores)}
    published = set(_published_slugs(root))
    rows = []
    for slug, doc in scores.items():
        if slug not in published:
            continue
        block = doc.get("capability")
        if not isinstance(block, dict):
            continue
        verified = parse_date(block.get("last_verified"))
        stale = verified is not None and (today - verified).days > max_age_days
        if not stale and slug not in outrun:
            continue
        reasons = []
        if stale:
            reasons.append(capability_abstention(root, block, today, slug=slug)
                           or "inside the machine lane; its sources did not all confirm on its last run, "
                              "or no run has reached it")
        if slug in outrun:
            root_slug, attested = outrun[slug]
            reasons.append(f"its comparison against {root_slug} was attested {attested}, before "
                           f"{root_slug} was last re-read")
        rows.append({"slug": slug, "basis": block.get("basis"), "last_verified": verified,
                     "dependents": dependents.get(slug, 0), "reason": "; ".join(reasons)})
    rows.sort(key=lambda r: (-r["dependents"], r["last_verified"] or date.min, r["slug"]))
    by_slug = {r["slug"]: r for r in rows}
    return [by_slug[slug] for slug in dependency_order(root, [r["slug"] for r in rows])]


def summary_markdown(report: dict, selection: str | None = None) -> str:
    """The body of the freshness pull request: the three outcomes, counted, then every product.

    `selection` names how the products were chosen, for the opening sentence; the default is
    this module's own rule, the N oldest. `build.proposals` passes its own wording.
    """
    per_product = [(p, outcome_counts(p)) for p in report["products"]]
    selection = selection or f"the {len(per_product)} oldest products"
    total = {key: sum(counts[key] for _p, counts in per_product) for key in
             ("unchanged", "verified", "unresolved", "redated_unchanged", "redated_verified")}
    stamped = sum(1 for p, _counts in per_product if p["stamped"])
    # Distinct across the run: a page two products cite is one source.
    distinct = len(set().union(*(redated_sources(p) for p, _counts in per_product)))
    refuted = sum(len(p.get("refuted", [])) for p, _counts in per_product)
    # The re-dated checks confirmed by a Hub or GitHub record's own fields, one part of
    # `redated_verified`, named apart so a reader can see how many dates rest on a record's state.
    by_record = sum(axis in p["stamped"] for p, _counts in per_product
                    for axis, _url in p.get("reconfirmed_by_record", []))
    abstained: dict[str, int] = {}
    for p, _counts in per_product:
        for axis, reason in p.get("skipped", []):
            kind = abstention_kind(reason) if axis == "capability" else "other"
            if kind != "other":
                abstained[kind] = abstained.get(kind, 0) + 1
    lines = [
        f"Deterministic re-verification of {selection}. An axis was re-dated only where every "
        "source behind it was fetched again and still supports the recorded claim, and a capability "
        "axis only inside the machine lane (docs/reference/evidence-and-freshness.md). No score, band, "
        "value, basis, relation or comparison was written.",
        "",
        f"{stamped} product(s) re-dated, on {total['redated_unchanged'] + total['redated_verified']} claim "
        f"check(s) across {distinct} source(s). A source is checked once for each claim it is cited for:",
        "",
        f"- **{total['redated_unchanged']} unchanged.** The body returned the recorded digest.",
        f"- **{total['redated_verified']} changed, claim verified.** The body differs. The cited extract, the "
        "license id on a license endpoint, the gate and file list on a Hugging Face record, or the state of a "
        "GitHub repository record cited beside another source for `source`, was confirmed in the fresh body, "
        "and the new digest was recorded."
        + (f" {by_record} of them confirmed by a record's own fields (Hugging Face or GitHub)." if by_record
           else ""),
        "",
        f"**{total['unresolved']} check(s) unresolved**, and their axes are untouched: the body differs and "
        "the claim could not be confirmed in it, or the source could not be fetched. "
        + (f"{refuted} of them now read a different license than the record, named in the run log. " if refuted else "")
        + "These need the agent leg (refresh-category, scoped to these products).",
        "",
        f"A further {total['unchanged'] - total['redated_unchanged']} unchanged and "
        f"{total['verified'] - total['redated_verified']} verified check(s) sit on axes that another source "
        "held back, so they were read and not re-dated.",
        "",
    ]
    if abstained:
        lines += [
            f"**{sum(abstained.values())} capability axis(es) left to the agent lane** before anything was "
            "fetched: " + ", ".join(f"{n} {kind}" for kind, n in sorted(abstained.items())) + ".",
            "",
        ]
    left = capability_left(report)
    if left:
        lines += [
            f"<details><summary>Every capability axis this run left to the agent lane ({len(left)}), "
            "with the reason</summary>",
            "",
            *[f"- `{slug}`: {reason}" for slug, reason in left],
            "",
            "</details>",
            "",
        ]
    lines += [
        "```",
    ]
    for product, counts in per_product:
        lines.append(
            f"{product['slug']:32} stamped={product['stamped']} unchanged={counts['unchanged']} "
            f"verified={counts['verified']} drifted={len(product['drifted'])} "
            f"refuted={len(product.get('refuted', []))} transient={len(product['transient'])} "
            f"skipped={len(product['skipped'])}"
        )
    lines.append("```")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    root = root or ROOT
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--limit", type=int, default=150)
    p.add_argument("--axes", default="openness",
                   help="comma-separated; default openness. capability is re-dated only inside "
                        "the machine lane (see capability_abstention)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--report", type=Path, default=None)
    p.add_argument("--today", default=None)
    p.add_argument("--pace", type=float, default=1.0, help="seconds to sleep between fetches")
    p.add_argument("--body-dir", type=Path, default=None,
                    help="where to save fetched bodies for shows/spdx matching (default: a temp dir)")
    p.add_argument("--summarize", type=Path, default=None, metavar="REPORT",
                   help="print the pull-request summary of a saved --report and exit; fetches nothing")
    p.add_argument("--capability-worklist", action="store_true",
                   help="print the agent lane's capability queue, roots first, and exit; fetches nothing")
    p.add_argument("--max-age-days", type=int, default=45,
                   help="with --capability-worklist: the freshness window (default 45)")
    args = p.parse_args(argv)
    if args.summarize:
        print(summary_markdown(json.loads(args.summarize.read_text())), end="")
        return 0
    if args.capability_worklist:
        today = parse_date(args.today) if args.today else date.today()
        rows = capability_worklist(root, today, args.max_age_days)
        print(f"{len(rows)} capability axis(es) for the agent lane, most-cited peers first:")
        for row in rows:
            print(f"- {row['slug']} ({row['basis']}, last verified {row['last_verified']}, "
                  f"{row['dependents']} placed against it): {row['reason']}")
        return 0
    today = parse_date(args.today) if args.today else date.today()
    axes = tuple(a.strip() for a in args.axes.split(",") if a.strip())
    refusal = axes_refusal(axes)
    if refusal:
        print(f"[FAIL] {refusal}", file=sys.stderr)
        return 2
    body_dir = args.body_dir or Path(tempfile.mkdtemp(prefix="os-ai-map-reverify-"))

    slugs = [slug for _oldest, slug in oldest_products(root, args.limit, axes)]
    report = reverify_batch(root, slugs, today, axes, pace=args.pace, body_dir=body_dir,
                            dry_run=args.dry_run)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2))
    stamped = sum(1 for r in report["products"] if r["stamped"])
    refuted = sum(len(r["refuted"]) for r in report["products"])
    print(f"{stamped}/{len(report['products'])} products re-dated on {','.join(axes)}")
    if refuted:
        print(f"{refuted} license refutation(s): a source read cleanly and disagreed with the "
              f"record. These are findings, not drift.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
