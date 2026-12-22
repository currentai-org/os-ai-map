"""Which claims each openness source backs, as `build.reverify` checks them.

`build.reverify` re-fetches a product's cited sources and confirms each recorded openness claim
from the sources that establish it. `build.serialize_rubric` exports the same attribution to
`registry.product_score_sources.source_claims`, so the platform freshness producer checks every
source for exactly the claims the repo checks it for, without a copy of the recipes or the
license alias table. Both read this module, so the two cannot drift apart.

It imports only `build.check_rubric`, `build.rubrics` and `build.vocabulary`, which the
registry publish already depends on. `build.reverify` itself pulls in the fetcher and the warehouse client, and importing
it from a serializer would widen the registry workflow's trigger to all of them
(`tests/test_registry_triggers.py`).
"""

from __future__ import annotations

import functools
import re
from pathlib import Path
from urllib.parse import urlsplit

import yaml

from build.check_rubric import (components_of, establishes, hub_license_aliases, license_part, license_segments,
                                normalize_license, recorded_dimensions, recorded_license_aliases,
                                structured_components_of)
from build.rubrics import load_product_types, load_shared, recipe_for, resolve_recipe_variants
from build.vocabulary import is_ended

#: The dimension each record kind can speak to, and the access states each recorded value
#: claims. `weights: open` says the weights download. The model ladders give `weights` no gated
#: value (`open`, `closed`, `pending`), so a gated download is recorded as `open`: any public
#: state satisfies the value, and a gate the record itself names narrows it below. The dataset
#: values carry the gate in the
#: value. `yes` and `false` are open only under the keys that give them that sense: `ungated:
#: yes` and `gated: false`. `terms-acceptance` is a click-through that grants without review,
#: which is the Hub's `auto`. Anything not listed abstains.
HUB_CLAIMS: dict[str, tuple[str, dict[str, frozenset[str]]]] = {
    "weights": ("model", {"open": frozenset({"unrestricted", "auto", "manual"})}),
    "availability": ("dataset", {
        **{v: frozenset({"unrestricted"}) for v in ("public", "ungated", "downloadable", "open", "yes", "false")},
        "auto": frozenset({"auto"}),
        "manual": frozenset({"manual"}),
        "terms-acceptance": frozenset({"auto"}),
        "terms-acceptance+contact-info": frozenset({"auto"}),
        "hf-gated": frozenset({"auto", "manual"}),
        "gated": frozenset({"auto", "manual"}),
    }),
}


#: The bare repository record, `https://api.github.com/repos/<owner>/<repo>`, with the
#: `<owner>/<repo>` it names captured: one repository, not its `/license` sub-resource or any
#: other path under it. `build.reverify` reads a license and the record's own state from a URL
#: this matches, and the export below decides which `source` claims that state check reads, so
#: both use this one definition and cannot disagree about which URL is a repository record.
GITHUB_REPO_RE = re.compile(r"^https://api\.github\.com/repos/([^/]+/[^/]+)/?$")

#: The one dimension a GitHub repository record's own state is read for. The software ladder's
#: `source.machine_signal` says repo presence "establishes that a repo exists but never that it
#: is the whole product", so the record is read for this claim only beside another source that
#: establishes it (`github_record_positions`).
GITHUB_RECORD_DIMENSION = "source"

#: Where a `shows` splits into clauses: a comma, semicolon or colon followed by a space, a spaced
#: dash, "and", parentheses, and a sentence-ending period. A comma inside a number (`4,891`) or a
#: period inside a name (`mistral.rs`, `gvisor.dev`) has no space after it and does not split. A
#: colon after a field name (`license: MIT`) is joined to its value first (`_FIELD_COLON`).
_SHOWS_CLAUSE_SPLIT = re.compile(r"[,;:]\s+|\s+-\s+|\s+and\s+|\s*[()]\s*|\.(?:\s+|$)")
_FIELD_COLON = re.compile(r"\b(private|archived|fork|disabled|visibility|license|spdx_id|default[ _]branch|language|"
                          r"homepage|size|pushed_at|pushed|full_name):\s+", re.IGNORECASE)

_REPO_NAME = r"(?P<repo>[\w.-]+/[\w.-]+)"
_RECORD = r"(?:repo|repository)(?: metadata| record)?"

#: Each clause a `shows` may be made of, with the record facts it states as (field, value). A
#: clause that names the record without stating a fact states none. State fields appear only in
#: their open form, so a `shows` that records a repository private, archived or a fork never
#: parses, and the source keeps the `shows` match it was cited under.
_SHOWS_CLAUSES: tuple[tuple[re.Pattern, object], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), facts) for pattern, facts in (
        (_RECORD, lambda m: ()),
        (rf"(?:{_RECORD} )?for [\w.-]+'s canonical repository", lambda m: ()),
        (rf"(?:{_RECORD} )?(?:for |full_name:? )?{_REPO_NAME}", lambda m: (("full_name", m["repo"]),)),
        (rf"(?:{_RECORD} )?(?:is )?public", lambda m: (("visibility", "public"), ("private", False))),
        (r"visibility:? public", lambda m: (("visibility", "public"),)),
        (r"(?P<field>private|archived|fork|disabled):? false", lambda m: ((m["field"].lower(), False),)),
        (r"not private", lambda m: (("private", False),)),
        (r"not archived|unarchived", lambda m: (("archived", False),)),
        (r"not a fork", lambda m: (("fork", False),)),
        (r"not disabled", lambda m: (("disabled", False),)),
        (r"(?:license(?: spdx_id)?|spdx_id):? (?P<v>[\w.+-]+)", lambda m: (("license", m["v"]),)),
        (r"default[ _]branch:? (?P<v>[\w./-]+)", lambda m: (("default_branch", m["v"]),)),
        (r"language:? (?P<v>[\w#+.-]+)", lambda m: (("language", m["v"]),)),
        (r"homepage:? (?P<v>\S+)", lambda m: (("homepage", m["v"]),)),
        (r"(?P<v>\d[\d,]*) (?:stars|stargazers)", lambda m: (("stargazers_count", int(m["v"].replace(",", ""))),)),
        (r"(?P<v>\d[\d,]*) forks", lambda m: (("forks_count", int(m["v"].replace(",", ""))),)),
        (r"size:? (?P<v>\d[\d,]*) ?KB", lambda m: (("size", int(m["v"].replace(",", ""))),)),
        (r"(?:last )?(?:pushed_at|pushed|push)(?: on| at)?:? (?P<v>\d{4}-\d{2}-\d{2})",
         lambda m: (("pushed_at", m["v"]),)),
    ))


def github_record_facts(shows: object) -> tuple[tuple[str, object], ...] | None:
    """The record facts a `shows` states, as (field, value) pairs, when the whole `shows` is a
    paraphrase of a GitHub repository record's own fields; else None.

    Only such a `shows` may be confirmed from the record: `reverify._github_record_verdict` checks
    every fact it states against the fetched record, so a re-dated source never carries a
    statement the record no longer bears out. A `shows` with any double-quoted fragment (a quoted
    description is evidence about the content, which only the `shows` match can test), any clause
    that is not about a record field (what the repository holds, what was carved out of it), or a
    state recorded in its closed form, is None, and the source keeps the `shows` match."""
    text = str(shows or "").strip()
    if not text or any(mark in text for mark in '"\u201c\u201d\u201e\u201f`'):
        return None
    facts: list[tuple[str, object]] = []
    for clause in _SHOWS_CLAUSE_SPLIT.split(_FIELD_COLON.sub(r"\1 ", text)):
        clause = clause.strip()
        if not clause:
            continue
        for pattern, read in _SHOWS_CLAUSES:
            match = pattern.fullmatch(clause)
            if match:
                facts.extend(read(match))
                break
        else:
            return None
    return tuple(facts)


#: The record's state fields. Each is a boolean, and true is the closed state.
GITHUB_STATES = ("private", "archived", "fork", "disabled")
_STATE = "|".join(GITHUB_STATES)
#: The record fields whose value a `shows` may quote (`"spdx_id": "MIT"`), by the fact they state.
_QUOTED_FIELDS = {"spdx_id": "spdx_id", "spdxid": "spdx_id", "spdx id": "spdx_id",
                  "license": "license", "full_name": "full_name",
                  "visibility": "visibility", "language": "language", "default_branch": "default_branch",
                  "homepage": "homepage", "pushed_at": "pushed_at", "description": "description"}
_FIELD_BEFORE_QUOTE = re.compile(rf"\b({'|'.join(_QUOTED_FIELDS)})\s*[:=]?\s*$", re.IGNORECASE)
#: The two forms the corpus quotes a description in without naming the field: `described as "..."`,
#: with or without an article, and a second extract joined to it (`and a "..."`).
_DESCRIBED_AS = re.compile(r"\bdescribed\s+as(?:\s+an?)?\s*:?\s*$", re.IGNORECASE)
_DESCRIBED_ALSO = re.compile(r"\s*,?\s*and(?:\s+an?)?\s*", re.IGNORECASE)
#: The record's `spdx_id` stated outside quotes, anywhere in a clause. The value keeps its case, so
#: "the spdx_id does not reflect ..." states none.
_SPDX_FIELD = re.compile(r"\b(?i:spdx[_ ]?id)\s*:?\s*([A-Z0][\w.+-]*\w|null)(?![\w+-])")
_FIELD_EQUALS = re.compile(rf"\b({_STATE}|{'|'.join(_QUOTED_FIELDS)}|size)\s*=\s*", re.IGNORECASE)
_COUNT_FIELD = re.compile(r"\b(\w+_count)\s*[:=]?\s*(\d[\d,]*)")
_VISIBILITY_FIELD = re.compile(r"\bvisibility\s*:?\s*(public|private|internal)\b", re.IGNORECASE)
_PUSHED_FIELD = re.compile(r"\bpushed_at\s*:?\s*(\d{4}-\d{2}-\d{2})", re.IGNORECASE)
_STATE_FIELD = re.compile(rf"\b({_STATE})\b\s*:?\s*(?:is\s+)?(true|false)\b", re.IGNORECASE)
#: "not archived", "non-archived", "no longer private", "neither private nor a fork".
_STATE_DENIED = re.compile(
    rf"(?:\b(?:not|never|non|neither|no\s+longer|isn't|wasn't)\b[\s-]+"
    rf"(?:(?:currently|yet|been|marked|as)\s+)*(?:an?\s+)?(?:{_STATE})\b"
    rf"(?:\s*,?\s*\b(?:or|nor)\s+(?:an?\s+)?(?:{_STATE})\b)*)|\bunarchived\b", re.IGNORECASE)
#: Wording that says the repository is in a closed state. The bare word is not enough: "private" in
#: "a private runtime" describes the product.
_STATE_ASSERTED = re.compile(
    rf"\b(?:is|was|been|now|currently|marked)\s+(?:as\s+)?(?:an?\s+)?({_STATE})\b"
    r"|\b(private|archived|disabled)\s+(?:repo|repository|since|on|by)\b|\ba\s+(fork)\s+of\b"
    r"|\bpublic\s+(archive)\b", re.IGNORECASE)


def _split_quoted(shows: object) -> tuple[list[tuple[str, str]], str]:
    """(the record fields whose value a `shows` quotes, the text outside its quotes).

    A quoted field name stays in the text as the field, so `"archived": false` reads as
    `archived: false`. Any other quoted text is dropped: it is matched against the page, not read."""
    parts = re.sub("[\u201c\u201d\u201e\u201f]", '"', str(shows or "")).replace("`", "").split('"')
    values: list[tuple[str, str]] = []
    text = parts[0]
    described = False  # the previous quote was a `described as` extract
    i = 1
    while i < len(parts):
        quoted, after = parts[i].strip(), parts[i + 1] if i + 1 < len(parts) else ""
        before = _FIELD_BEFORE_QUOTE.search(text)
        described = bool(_DESCRIBED_AS.search(text)) or (
            described and _DESCRIBED_ALSO.fullmatch(parts[i - 1]) is not None)
        if re.fullmatch(r"\w+", quoted) and re.match(r"\s*[:=]", after):
            if re.fullmatch(r"\s*[:=]\s*", after) and i + 2 < len(parts):  # "field": "value"
                if quoted.lower() in _QUOTED_FIELDS:
                    values.append((_QUOTED_FIELDS[quoted.lower()], parts[i + 2]))
                text += " ; " + (parts[i + 3] if i + 3 < len(parts) else "")
                i += 4
                continue
            text += f" {quoted}: {after.lstrip().lstrip(':=')}"
        else:
            if before:  # spdx_id "MIT"
                values.append((_QUOTED_FIELDS[before.group(1).lower()], quoted))
            elif described:
                values.append(("description", quoted))
            text += " ; " + after
        i += 2
    return values, _FIELD_EQUALS.sub(r"\1: ", text)


def github_stated_facts(shows: object) -> tuple[tuple[str, object], ...]:
    """The record facts a `shows` states, whatever else it says, as (field, value) pairs.

    `github_record_facts` answers only for a `shows` made of record facts and nothing else. This
    reads the mixed shape, a quoted description beside a star count or a push date, so a caller can
    tell that the record now contradicts part of it. A state is read as true only where the text
    says so, as a field (`archived: true`) or in words ("is archived", "a fork of"), and as false
    where it is denied ("not archived"). Wording this does not recognize states nothing. An unquoted
    repository name is left out, because any `a/b` in prose reads as one. An id stated as the
    record's own `spdx_id` is that fact, apart from a `license`, which may be a claim about the
    product. It can only show a contradiction, never confirm a source."""
    values, text = _split_quoted(shows)
    facts: list[tuple[str, object]] = [
        (name, value[:10] if name == "pushed_at" else value.strip()) for name, value in values if value.strip()]
    facts += [(name, int(value.replace(",", ""))) for name, value in _COUNT_FIELD.findall(text)]
    facts += [("visibility", value.lower()) for value in _VISIBILITY_FIELD.findall(text)]
    facts += [("pushed_at", value) for value in _PUSHED_FIELD.findall(text)]
    facts += [("spdx_id", value) for value in _SPDX_FIELD.findall(text)]
    for clause in _SHOWS_CLAUSE_SPLIT.split(_FIELD_COLON.sub(r"\1 ", text)):
        for pattern, read in _SHOWS_CLAUSES:
            match = pattern.fullmatch(clause.strip())
            if match:
                facts.extend(("spdx_id", value) if name == "license" and "spdx_id" in clause.lower()
                             else (name, value) for name, value in read(match) if name != "full_name")
                break
    facts += [(name.lower(), value.lower() == "true") for name, value in _STATE_FIELD.findall(text)]
    text = _STATE_FIELD.sub(" ; ", text)
    for match in _STATE_DENIED.finditer(text):
        denied = re.findall(_STATE, match.group().lower())
        facts += [(name, False) for name in denied]
    for match in _STATE_ASSERTED.finditer(_STATE_DENIED.sub(" ; ", text)):
        name = next(group for group in match.groups() if group).lower()
        facts.append(("archived" if name == "archive" else name, True))
    return tuple(dict.fromkeys(facts))


def _repo_surface(url: object) -> bool:
    """The URL is a bare repository record on GitHub's API or a repository's github.com root page,
    for any repository and with the host spelled in any case or with a port. Either shows only that
    a repository exists, so neither can be the other source a record needs beside it."""
    parts = urlsplit(str(url or ""))
    host = (parts.hostname or "").lower()
    path = parts.path.rstrip("/")
    if host == "api.github.com":
        return re.fullmatch(r"/repos/[^/]+/[^/]+", path) is not None
    if host in ("github.com", "www.github.com"):
        return re.fullmatch(r"/[^/]+/[^/]+", path) is not None
    return False


@functools.lru_cache(maxsize=None)
def recipe_context(root_str: str) -> tuple[dict[str, str], dict[str, dict], dict[str, str]]:
    """(category slug per product, resolved recipe variants per category, product type per product).

    Loaded the same way `build.check_verification.load` loads it, just parametrized on
    `root` so tests can point it at a fixture corpus instead of the real one.
    """
    root = Path(root_str)
    categories = {
        p.stem: yaml.safe_load(p.read_text()) or {}
        for p in sorted((root / "sources" / "categories").glob("*.yaml"))
    }
    shared = load_shared(root)
    recipes: dict[str, dict] = {}
    for slug, category in categories.items():
        variants, errors = resolve_recipe_variants(category, shared)
        if variants and not errors:
            recipes[slug] = variants
    # product slug -> its category slug, as `check_verification.category_of` builds it.
    owner = {product: slug for slug, category in categories.items()
             for product in (category.get("products") or [])}
    return owner, recipes, load_product_types(root)


def openness_dimensions(root: Path, slug: str, block: dict) -> dict[str, str]:
    """dimension name -> recorded key, for exactly the dimensions `check_verification`'s
    invariant gate requires an establishing source for. Not re-derived: this calls the
    gate's own `recorded_dimensions` against the recipe governing this product."""
    owner, recipes, product_types = recipe_context(str(root))
    variants = recipes.get(owner.get(slug, ""), {})
    recipe, _ = recipe_for(variants, product_types.get(slug, ""))
    return recorded_dimensions(components_of(block), recipe or {})


def source_dimensions(required: dict[str, str], src: dict) -> list[str]:
    """The required dimensions one openness source establishes, in the order it lists them.

    A source may name the dimension or the recorded key that answers it, the either-or
    `plan_product` and the invariant gate accept. Shared with `plan_product` so the platform
    export (`openness_source_claims`) attributes a source exactly as a run does.

    Two dimensions can read one recorded key: on the hardware ladders `board_design` and
    `form_factor` both answer from `form_factor`. The invariant gate
    (`check_verification`) counts a source naming that key as establishing each of them, so this
    does too, and each is still checked on its own. It once mapped a key to a single dimension,
    so a run held back a product the gate passed (19 hardware and robotics products, measured
    2026-12-11). A dimension appears once, however many of its names the source lists.

    Whether a source establishes a dimension is `check_rubric.establishes`, the predicate the
    gate calls, so the two cannot drift apart; this adds only the order."""
    listed = list(src.get("establishes") or [])

    def first_listed(name: str) -> int:
        return min(listed.index(n) for n in (name, required[name]) if n in listed)

    return sorted((name for name, key in required.items() if establishes(src, name, key)), key=first_listed)


def github_repo(url: object) -> str | None:
    """`<owner>/<repo>` exactly as the URL spells it, when the URL is a bare GitHub repository
    record (`GITHUB_REPO_RE`), else None."""
    match = GITHUB_REPO_RE.match(str(url or ""))
    return match.group(1) if match else None


def github_record_positions(required: dict[str, str], sources: list) -> dict[int, str]:
    """Source position -> `<owner>/<repo>`, for each GitHub repository record whose `source`
    claim the record's own fields may confirm.

    A repository record establishes that a public repository exists, not that it holds the whole
    product, so it never confirms `source` on its own. It is read for that claim only when its
    `shows` is a paraphrase of the record's own fields (`github_record_facts`), and when at least
    one other digested source also establishes `source` that is neither a repository record nor a
    repository's github.com root page (`_repo_surface`). A `shows` that names a repository names
    the one the URL does. Every other repository record keeps the `shows` check. Whether a source
    establishes the dimension is `source_dimensions`, as everywhere else here. Read by
    `reverify_product` and by the export alike, so a run and the producer are told the same thing
    about each source."""
    if GITHUB_RECORD_DIMENSION not in required:
        return {}

    def establishes_source(src: object) -> bool:
        return isinstance(src, dict) and GITHUB_RECORD_DIMENSION in source_dimensions(required, src)

    positions: dict[int, str] = {}
    for position, src in enumerate(sources):
        if not establishes_source(src) or (repo := github_repo(src.get("url"))) is None:
            continue
        facts = github_record_facts(src.get("shows"))
        if facts is None or any(name == "full_name" and str(value).lower() != repo.lower()
                                for name, value in facts):
            continue
        if any(other != position and establishes_source(companion) and companion.get("content_sha256")
               and not _repo_surface(companion.get("url"))
               for other, companion in enumerate(sources)):
            positions[position] = repo
    return positions


def openness_claims(root: Path, slug: str, block: dict
                    ) -> tuple[dict[str, str], dict[str, tuple[str, object, str]], str]:
    """(required, hub_claims, recorded_license) for one product's openness block.

    `required` is dimension -> recorded key (`openness_dimensions`); `hub_claims` is dimension
    -> (key, value, detail) for the claims a Hub record can speak to (`HUB_CLAIMS`); and
    `recorded_license` is the license clause the license dimension's key records. One function,
    read by `reverify_product` and by the export, so the two cannot disagree about a claim."""
    required = openness_dimensions(root, slug, block)
    license_key = required.get("license")
    recorded_license = components_of(block).get(license_key, "") if license_key else ""
    hub_claims: dict[str, tuple[str, object, str]] = {}
    structured = structured_components_of(block)
    for name in HUB_CLAIMS:
        key = required.get(name)
        part = structured.get(key) if key else None
        if isinstance(part, dict):
            hub_claims[name] = (key, part.get("value"), str(part.get("detail") or ""))
        elif isinstance(part, str):
            hub_claims[name] = (key, part, "")
    return required, hub_claims, recorded_license


#: The license APIs whose served value is a Hub slug. A Hub record outside the model and dataset
#: endpoints abstains in `build.reverify._spdx_verdict` and in the producer alike, so the prefix
#: is enough to choose the alias group.
HUB_API_PREFIX = "https://huggingface.co/api/"


def canonical_license(name: str, hub: bool) -> str:
    """One license name as the freshness check compares it, lowercased.

    `normalize_license` drops a scope prefix and `assumed-` and applies the `recorded` alias
    group. A Hub source also reads its slug through the `huggingface:` group, on both sides, as
    `build.license_rows.canonical` does: the Hub serves `llama3.1` where the corpus records
    `Llama-3.1-Community`, and without the group a matching license read as a refutation. The
    group is applied after the prefix is dropped, so a prefixed slug reads as the bare one, which
    is how the producer compares it. Case folds last; the warehouse mirrors `normalize_license`
    by hand, so the fold stays out of it.
    """
    value = normalize_license(str(name).strip())
    if hub:
        value = normalize_license(hub_license_aliases().get(value.lower(), value))
    return value.lower()


def license_match(recorded_license: str, hub: bool = False) -> list[str] | None:
    """Every lowercased license id a source may serve that `_spdx_verdict` reads as the recorded
    license, or None when the clause is compound or empty, where it abstains.

    The comparison is `canonical_license(fresh, hub) == canonical_license(recorded, hub)`, and
    `canonical_license` only drops a scope prefix and `assumed-`, then applies the alias groups.
    So the ids that confirm are the recorded name's normal form and the alias keys that map to it,
    and listing them lets the platform producer compare without a copy of the tables. `hub` says
    the source is a Hub record, whose slugs read through the `huggingface:` group.
    """
    if not recorded_license:
        return None
    segments = license_segments(recorded_license)
    if len(segments) != 1:
        return None
    target = canonical_license(license_part(segments[0])["name"], hub)
    if not target:
        return None
    candidates = {target} | set(recorded_license_aliases()) | (set(hub_license_aliases()) if hub else set())
    return sorted(c for c in candidates if canonical_license(c, hub) == target)


def _ended(root: Path, slug: str) -> bool:
    path = root / "sources" / "products" / f"{slug}.yaml"
    return path.exists() and is_ended(yaml.safe_load(path.read_text()))


def openness_source_claims(root: Path, slug: str, score: dict) -> list[list[dict]]:
    """Per openness source, by position, the claims a run checks it for.

    One entry per required dimension the source establishes: `check` is `hub` (a weights or
    availability claim a single Hub record can confirm, with its key, value and detail),
    `license` (with `license_match`), `github` (a `source` claim on a bare GitHub repository
    record whose `shows` paraphrases only the record's own fields, beside another digested source
    for `source`, with the record's `repo` as `<owner>/<repo>`; see `github_record_positions`),
    or `shows` (only the recorded `shows` can confirm it). Any other repository record keeps
    `shows` for `source`, and its other claims are exported as on any other source.
    A source that establishes no required dimension gets an empty list, because a run never
    reads it. An openness block without `last_verified` gets empty lists throughout, because a
    run skips it, and so does every source of an ended product (`end_of_life.ended`), because
    no run reaches one: the producer selects only sources that carry a claim, so the product
    drops out of its batch with no change on the platform. This is what `build.serialize_rubric` exports as `source_claims`, so that
    the platform producer checks each source for the claims the repo checks it for.

    A run confirms nothing from a repository record that contradicts its `shows`
    (`reverify._github_record_contradiction`), and the producer has no such check. So every other
    repository record that carries a claim also carries `{"dimension": <name>, "check":
    "github_facts"}`, a check the producer does not read and reports as `changed`, until a producer
    revision ports it. A record marked `github` is already reported that way.

    A required dimension that no digested source establishes holds a run back whatever the
    sources say (`ProductResult.skipped`), and the producer judges sources one at a time, so it
    cannot see that. Every digested source that carries a claim then also carries
    `{"dimension": <name>, "check": "unestablished"}`, a check the producer does not read, which
    it reports as `changed`. So the product is not proposed, as a run would not re-date it.
    Measured 2026-12-11 on the 229 products the producer checked that day, this was the one
    product the producer passed and a run refused (`berkeley-humanoid-lite`, whose
    `board_design` reads the same recorded key as `form_factor`). That case is gone now that
    `source_dimensions` maps a shared key to every dimension reading it; the marker still
    guards a dimension that no digested source names at all."""
    block = score.get("openness")
    sources = (block or {}).get("sources") or [] if isinstance(block, dict) else []
    if not isinstance(block, dict) or not block.get("last_verified") or _ended(root, slug):
        return [[] for _ in sources]
    required, hub_claims, recorded = openness_claims(root, slug, block)
    established = {dim for src in sources if isinstance(src, dict) and src.get("content_sha256")
                   for dim in source_dimensions(required, src)}
    unestablished = [{"dimension": dim, "check": "unestablished"}
                     for dim in required if dim not in established]
    github = github_record_positions(required, sources)
    out: list[list[dict]] = []
    for position, src in enumerate(sources):
        claims: list[dict] = []
        if isinstance(src, dict):
            for dim in dict.fromkeys(source_dimensions(required, src)):
                if dim in hub_claims:
                    key, value, detail = hub_claims[dim]
                    claims.append({"dimension": dim, "check": "hub", "key": key, "value": value,
                                   "detail": detail})
                elif dim == GITHUB_RECORD_DIMENSION and position in github:
                    claims.append({"dimension": dim, "check": "github", "repo": github[position]})
                elif dim == "license":
                    hub = str(src.get("url") or "").startswith(HUB_API_PREFIX)
                    claims.append({"dimension": dim, "check": "license",
                                   "license_match": license_match(recorded, hub)})
                else:
                    claims.append({"dimension": dim, "check": "shows"})
            if claims and github_repo(src.get("url")) and position not in github:
                claims.append({"dimension": claims[0]["dimension"], "check": "github_facts"})
            if claims and src.get("content_sha256"):
                claims.extend(unestablished)
        out.append(claims)
    return out
