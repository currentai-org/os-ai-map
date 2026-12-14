"""The one owner for vocabularies more than one module needs.

Every entry here was a literal repeated across `build/`, and this repo has now shipped four
defects of exactly that shape in a fortnight — a sibling copy that had quietly fallen behind
the thing it mirrored:

  * `check_routing.SOURCE_ARTIFACT` named five sources where the routing table declared
    seven, so a bridged `npm`/`crates` route would have read as uncovered;
  * `check_routing.artifacts_of` enumerated the same vocabulary a second time in the same
    file, so a correctly declared new kind was invisible to coverage;
  * the prose applier reimplemented the verification line's method-word vocabulary more
    narrowly, so `substitute sources` passed as a document name (both the applier and the
    line are gone now, the vocabulary with them);
  * two modules each validated a date by shape, accepting `2026-99-99`.

None of them failed loudly. Each reported success over a narrower question than the one it
claimed to answer, which is the failure mode this module exists to stop repeating.

**The rule: a vocabulary that already has a declarative owner is derived from it, not
copied.** The score schema declares the axes; `sources/signal_routing.yaml` declares the
artifact kinds. Where a literal genuinely differs from its declarative source, the difference
is written down and tested, so it is a decision rather than drift.

## What is deliberately NOT here

`docs/openness-class-map.json` and its two in-code copies stay where they are. They are
already gated by `tests/test_openness_buckets.py`, which asserts all three agree — that is the
same protection this module provides, arrived at differently, and moving them would churn a
working invariant for symmetry.

`check_adoption._DOWNLOAD_INSTRUMENTS` also stays. It is not a copy of the `signal_type` enum;
it names the subset measured on a download scale, and its module explains why `unknown` is
excluded. A narrower vocabulary with a written reason is a decision, not a duplicate.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def is_iso_date(value: object) -> bool:
    r"""A real calendar date in the hyphenated form this corpus uses.

    Not a vocabulary, but here for the same reason and by the same rule: two modules need it,
    it has one correct definition, and this repo has already shipped the wrong one twice —
    three days apart, the second written after the first was fixed.

    BOTH halves are required. A `\d{4}-\d{2}-\d{2}` shape test alone accepts `2026-99-99`
    and `2026-02-30`, which is a date check answering "does this look like a date".
    `date.fromisoformat` alone accepts Python 3.11's compact `20260815`, which would put a
    second date spelling into a corpus whose schema declares `format: date`.
    """
    text = str(value)
    if len(text) != 10 or text[4] != "-" or text[7] != "-":
        return False
    return parse_date(text) is not None


def parse_date(value: object) -> date | None:
    """A date for COMPARING, or None. The permissive sibling of `is_iso_date`.

    Two modules held identical copies of this, and a third rejected shapes the other two
    accepted, so "is this date fresh enough" and "is this field well-formed" were being
    answered by three different definitions of a date.

    The passthrough matters: PyYAML returns a real `date` for an unquoted `2026-08-15`, so a
    caller reading straight from a corpus file gets an object here and a string from a
    payload. Both must land on the same value or a freshness comparison silently fails one
    way round.

    This does NOT enforce the hyphenated spelling. `is_iso_date` is the gate; this is
    arithmetic, and refusing to compare a date because it was spelled unusually would fail a
    freshness check for a formatting reason.
    """
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def is_iso_timestamp(value: object) -> bool:
    r"""A real ISO-8601 timestamp carrying a time AND a timezone, in the form the runs API emits.

    The timestamp sibling of `is_iso_date`, and here for the same reason: `source_runs` records
    instants (`2026-08-23T01:00:00.266Z`), not calendar dates, so it needs a check that ACCEPTS a
    time and offset rather than rejecting them for exceeding ten characters. Both halves of the
    date rule carry over: a shape a `datetime` can actually parse — so `2026-99-99T99:99:99garbage`
    is refused for looking like a timestamp without being one — AND a timezone, because a run
    instant without an offset is ambiguous and this corpus records only UTC-stamped ones.
    """
    dt = parse_timestamp(value)
    return dt is not None and dt.tzinfo is not None


def parse_timestamp(value: object) -> datetime | None:
    """A timezone-carrying datetime for COMPARING, or None. The permissive sibling of
    `is_iso_timestamp`, mirroring `parse_date`/`is_iso_date`.

    `datetime.fromisoformat` accepts a trailing `Z` only on newer Pythons, so it is swapped for
    `+00:00` first. A `datetime` passthrough matches `parse_date`, for a caller that already holds
    one; ordering two of these is what a capture-bounds check needs.
    """
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


# The canonical adoption instrument vocabulary: the `signal_type` values a recorded score
# or a routing route may declare. A literal rather than a derivation — `signal_routing.yaml`
# names the routed instruments but not `unknown` (a recorded score with no routable
# instrument), so no declarative file carries the full set. Held here, once, because
# `validate.py` gates recorded scores against it and `serialize_routing.py` gates compiled
# routes against it, and a sibling copy in either is exactly the drift this module exists to
# stop: `mystery` compiled an eighth route with no error until both read the same set.
SIGNAL_TYPES = frozenset(
    {"active_users", "install_volume", "usage_volume", "reported_traction", "stars_fallback", "unknown"}
)

# The routable subset: the instruments a routing route or an aggregation rule may declare.
# `unknown` is a legitimate recorded-score `signal_type` — a score with no routable instrument
# behind it — but it is NOT a route: nothing fetches or bands it, so a route or a rule naming
# `unknown` is a declaration evaluation could not act on. `validate.py` keeps the full
# `SIGNAL_TYPES` for recorded scores; `serialize_routing.py` gates compiled routes and rules
# against this narrower set, and the difference between the two is the decision written here.
ROUTABLE_INSTRUMENTS = SIGNAL_TYPES - {"unknown"}


@lru_cache(maxsize=1)
def axes() -> tuple[str, ...]:
    """The three scored axes, from `docs/schemas/score.schema.json`.

    The schema is the declarative owner: it lists them as properties and requires all three.
    Ten modules held this triple as a literal — seven as a named constant and three inline,
    including `validate.py`, the schema gate itself. None had drifted, because no fourth axis
    has ever been added; a fourth axis is also exactly the change that would narrow ten
    denominators at once, and a walk that quietly skips an axis passes green.
    """
    schema = json.loads((ROOT / "docs" / "schemas" / "score.schema.json").read_text())
    return tuple(k for k in schema["properties"] if k != "product")


@lru_cache(maxsize=1)
def confidence_levels() -> frozenset[str]:
    """The confidence vocabulary, from `docs/schemas/score.schema.json`.

    Each of the three axes declares its own `confidence` enum; this reads all three and asserts
    they agree, so a schema that let one axis drift is caught here rather than in a consumer.
    `registry.axis_assessments` enforces a confidence on every `confirmed` axis (the schema
    describes the field but does not require it), and this is the owner it derives the allowed set
    from rather than copying the three strings.
    """
    schema = json.loads((ROOT / "docs" / "schemas" / "score.schema.json").read_text())
    per_axis = {}
    for axis in axes():
        enum = (((schema["properties"].get(axis) or {}).get("properties") or {})
                .get("confidence") or {}).get("enum")
        assert enum, f"score.schema.json: {axis}.confidence declares no enum"
        per_axis[axis] = tuple(enum)
    distinct = set(per_axis.values())
    assert len(distinct) == 1, f"score.schema.json axes disagree on the confidence enum: {per_axis}"
    return frozenset(next(iter(distinct)))


@lru_cache(maxsize=1)
def lineage_relations() -> tuple[str, ...]:
    """The edges a product's `lineage` block can carry, from `docs/schemas/product.schema.json`.

    In schema order. The payload resolves them, the registry exports them as
    `product_lineage.relation` and the Neon serving layer enforces them as an enum, and each of
    the three held its own copy until `part_of` became the fourth edge, which would otherwise
    have reached the source files and none of the outputs.
    """
    schema = json.loads((ROOT / "docs" / "schemas" / "product.schema.json").read_text())
    return tuple(schema["properties"]["lineage"]["properties"])


@lru_cache(maxsize=1)
def artifact_kinds() -> frozenset[str]:
    """Product artifact keys any routing source declares it consumes, via `artifact_key`.

    A SOURCE (`semanticscholar`) and an ARTIFACT KEY (`arxiv`) are different layers, and
    conflating them is what made `arxiv` look undeclared while the router already reached it.
    """
    routing = yaml.safe_load((ROOT / "sources" / "signal_routing.yaml").read_text())
    return frozenset(
        source["artifact_key"]
        for source in (routing.get("sources") or {}).values()
        if source.get("artifact_key")
    )


# A product's lifecycle state, read in one place because a dozen modules act on it: the stage
# engine and the product counts leave an ended product out, and so does every routine
# verification path (re-verification planning, the adoption reconciliation, the freshness window,
# the sweep bookkeeping, the platform producer's export, the contradiction sweep). Each of those
# asking the record its own way is how one of them would come to read a past `end_of_life.date`
# as an ending. docs/reference/identity.md, "A product that has ended", is the rule.

#: The `settled_by` value of a hold that closed because the product's service ended. Its axis
#: keeps the value it had and carries no date, and nothing is waiting to settle it.
HOLD_ENDED = "product_ended"


def is_ended(product: object) -> bool:
    """True when a product record declares that its service has ended (`end_of_life.ended`).

    Only the declaration counts. A product whose `end_of_life.date` has gone by, with no `ended`
    block, has not ended as far as anything here is concerned, and nothing compares that date to
    today: a category must not lose a rung on a calendar tick, with no evidence read and no curator
    deciding. `ended` is that decision, written down with its own source.
    """
    eol = product.get("end_of_life") if isinstance(product, dict) else None
    return isinstance(eol, dict) and isinstance(eol.get("ended"), dict)


def ended_products(root: Path | None = None) -> frozenset[str]:
    """Slugs of every product under `sources/products/` whose record declares `end_of_life.ended`.

    For the modules that read the corpus file by file rather than through `load_sources`. A file
    that does not mention `ended:` at all cannot declare it, so only the few that do are parsed.
    Not cached: it is read once per command, and a cache keyed on the path would go on answering
    for a record somebody has since edited.
    """
    out = set()
    for path in sorted(((root or ROOT) / "sources" / "products").glob("*.yaml")):
        text = path.read_text()
        if "ended:" in text and is_ended(yaml.safe_load(text)):
            out.add(path.stem)
    return frozenset(out)


# The ISO code lists behind the identity attributes (#684). The country list is a frozen
# snapshot of ISO 3166-1 under sources/snapshots/. The language list is the ISO 639-3 codes the
# map's own records use, each confirmed against the Artio classification table, which holds the
# full code set privately (R-2026-11-11-p); build/language_codes.py writes it and says how a new
# code enters. Either way the allowed set is a fact about a file in the repo rather than a list
# typed into a gate. `country` on an organization is checked against the first; `languages` on
# a dataset product against the second. Neither schema can carry the list (an enum of hundreds or
# thousands of codes would be a second copy that drifts), so `build/validate.py` and
# `build/apply_attributes.py` both ask here.
_COUNTRY_SNAPSHOT = ROOT / "sources" / "snapshots" / "iso-3166-1.tsv"
_LANGUAGE_SNAPSHOT = ROOT / "sources" / "snapshots" / "language-codes.tsv"


def _snapshot_lines(path: Path) -> list[str]:
    """The snapshot's lines, split on `\\n` only. `str.splitlines` also breaks on form feeds and
    Unicode separators, which a free-text column is entitled to contain."""
    return [line.rstrip("\r") for line in path.read_text(encoding="utf-8").split("\n")]


@lru_cache(maxsize=1)
def country_codes() -> frozenset[str]:
    """Allowed `country` values: every `alpha_2` code in `sources/snapshots/iso-3166-1.tsv`.

    ISO 3166-1 alpha-2 and nothing else: the exceptionally reserved codes some tools accept
    (`UK`, `EU`) are not in the snapshot and so are not allowed, and neither is Kosovo's
    user-assigned `XK`. `GB` is the United Kingdom.
    """
    lines = _snapshot_lines(_COUNTRY_SNAPSHOT)
    column = lines[0].split("\t").index("alpha_2")
    return frozenset(line.split("\t")[column] for line in lines[1:] if line.strip())


@lru_cache(maxsize=1)
def language_codes() -> frozenset[str]:
    """Allowed `languages` values: the codes in `sources/snapshots/language-codes.tsv`.

    Every code there is an ISO 639-3 code of scope individual or macrolanguage, confirmed to
    have a row in the Artio classification table, so the special codes (`mul`, `und`, `zxx`) and
    the two-letter ISO 639-1 forms are never in it. Two-letter codes (`en`) are not allowed: a
    corpus that mixed `en` and `eng` would count one language twice. A code no record uses yet is
    not in the file; `build/language_codes.py --sync` confirms it on Artio and adds it.
    """
    return frozenset(read_language_snapshot(_LANGUAGE_SNAPSHOT))


def read_language_snapshot(path: Path = _LANGUAGE_SNAPSHOT) -> list[str]:
    """The language list's codes, in file order. Comment lines and the column header are skipped.

    It lives here, not in build/language_codes.py, so the gate and the serializers that reach
    `language_codes()` never import the module that reads the warehouse.
    """
    rows = [line for line in _snapshot_lines(path) if line.strip() and not line.startswith("#")]
    if not rows or rows[0] != "iso639_3":
        raise ValueError(f"{path}: expected an 'iso639_3' header after the comment lines")
    return rows[1:]
