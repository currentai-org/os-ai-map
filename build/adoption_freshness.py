"""Adoption's date comes from the run that measured it, and a disagreement raises the product.

`build/adoption_reconciliation.py` compares what the authoritative route MEASURES for a product
against what a curator RECORDED, one row per product. This turns that comparison into the two
things it is for:

  * **an agreement dates the axis.** Where the route measured the same band a curator recorded,
    the recorded band has been re-derived from an observation the collectors fetched, and
    `adoption.last_verified` takes the date of that observation.
  * **a disagreement raises the product.** Where the measured band differs, nothing was
    confirmed, the stored date stays exactly where it was, and the product goes on the
    tier-change queue for a person to read.

## Why this is a confirmation and not a computation over the repo

`docs/reference/evidence-and-freshness.md` forbids a date derived by computing over already-
recorded values, and that rule is what makes this legitimate rather than an exception to it.
The comparison's left-hand side comes from outside the repository: a collector fetched a usage
figure, the warehouse recorded it with an `observed_at`, and the routing tables banded it. When
that band equals the recorded one, something external was consulted and the recorded conclusion
was re-established — which is the general case the guide describes, arriving by machine.

What is emphatically NOT a confirmation is the other direction. A curator's citation of a counts
endpoint is a hashed snapshot of a number that changes daily; re-fetching it and finding the
bytes unchanged would confirm the page still renders, never that the figure is current. The date
rests on the observation, and the citation records where a person looked.

## The date is the observation's, not the run's

`measurement_as_of` is the OLDEST contributing observation, so an aggregate is dated by its
stalest part. That is the date written, rather than the day the run executed: a run that
compares month-old observations has confirmed a month-old figure, and dating it today would
claim a currency nobody has. The `observation_snapshot_id` and the route are written beside it,
and `sources/snapshots/observation_snapshots.yaml` resolves that id to the window it observed,
so the claim can be checked without the warehouse.

## Comparing across instruments is not comparing

A row whose measured instrument differs from the recorded one carries no delta, by the
reconciliation's own rule: stars and monthly downloads are not the same quantity, so their
levels neither agree nor disagree. Such a row can never date an axis, and where the two levels
differ it is queued as a route disagreement rather than a tier change — the finding is that the
recorded instrument and the applicable route disagree about what to measure, which is a
different repair from re-banding a figure.

## A match is not an agreement until a run is attributable

`docs/architecture/data-architecture.md` §4.3 is explicit that a current-state table cannot prove
a collector ran: identical values are what a successful collection, a failed collector whose
previous table stayed readable, and a source that never ran at all all look like. So an
observation with no run behind it may not be read as agreement, and that rule is not suspended
here. The comparison says the measured band MATCHES the recorded one; what turns a match into a
confirmation is evidence of the run that produced the rows.

`build/read_binding.py` is where that evidence comes from. The read of
`observations.product_adoption_current` is bracketed between two control-plane reads of the
model's newest materialization, and a read served by one materialization throughout is bound to
that materialization's `run_id`. The attribution is at READ grain, not row grain — every row came
from the run that materialized the table, which is not true of each observation individually.
The warehouse will not gain a row-level binding (#355 closed as not planned), so the
reconciliation's `source_unavailable` status is unchanged by this. What it changes is that a date now names a run somebody can look up.

Read-grain binding leaves one thing open, and the date itself is what closes it: if a collector
failed and the table is serving last week's figures, the run that materialized it is still
attributable, and what gets written is those figures' own observation date. Staleness is recorded
rather than laundered into currency.

Without a bound read — over the frozen baseline parquet, or when a refresh lands mid-bracket —
nothing is dated at all, and the queue is emitted exactly as it would be otherwise. The
comparison is diagnostic on its own; it dates only when it can say which run measured what.

## The run has to be the scheduled one

A bound read names the run that materialized the table, and the control plane records how that
run was started. Only a `SCHEDULED` run may date an axis here. A `MANUAL` run is a person
pressing refresh, and a date earned from one is that person's date wearing a run id — which is
the thing this mechanism exists to stop adoption depending on. Requiring the trigger is also
what makes the weekly claim checkable: a cron that is configured and never fires produces no
`SCHEDULED` materialization, so no date is earned and the queue says why, rather than the
schedule being believed because the YAML says so (#376 was closed on an observed `SCHEDULED`
run for exactly this reason). A run that has not reported `SUCCESS` dates nothing either.

The trigger is recorded in the ledger beside the snapshot, so the gate can ask it of a stored
date months later without the control plane.

## One measurement, written down twice

A derived date is recorded in both halves of the evidence, deliberately. The axis carries
`derived_from` — the snapshot, the run, the route, the level that was measured and the date it
was observed — and the snapshot ledger carries the same measurement under the product's slug.
Neither is believed on its own: the gate requires them to agree, so an edit to a score file that
moves the date, re-bands the level or renames the route parts company with the ledger and fails.
A record that describes only itself can be checked against nothing.

The recorded level is part of the support for the same reason. The run confirmed the band it
measured; once a person re-bands the axis, that confirmation describes a band the score has left,
and the date has to be earned again rather than inherited by the new level.

## A match on part of what the record sums is not an agreement

A route sums one artifact kind: the PyPI route sums the PyPI packages a product declares, and
nothing on npm, crates.io or the Hub. A record whose figure sums PyPI and npm can therefore match
the route's band while the route has read only part of what the record measured, and since a sum
only grows as channels are added, the fuller figure may sit a band higher. That is a precise count
from a partial channel, which R-2026-10-16-a calls undercoverage rather than confirmation; ezkl
and supermemory were dated that way in #1217 before a review caught them. So a band match dates
the axis only when the route sums every primary download channel the record sums, and is declined
otherwise, with the route and the channels named.

Which channels a record sums is read from structured data, never from its note. Two facts, and
both are required:

  * **the record read the channel's figure.** Its adoption `sources` cite that artifact's
    download-count endpoint (`DOWNLOAD_COUNT_ENDPOINTS`: pypistats and pepy, the npm downloads
    API, the crates.io API, a Hugging Face model or dataset record or listing, the Docker Hub
    repository API). A citation of a counts endpoint is provenance for a figure the record used,
    which is what the guide says those citations are for. A registry's project or metadata page
    (`pypi.org/pypi/<name>/json`, `registry.npmjs.org`) is cited for identity at least as often
    and is not read as a channel.
  * **the product declares that artifact as a shipping channel.** A declared artifact without
    `not_primary_channel` is the corpus's structured statement that the product ships through
    it, and the only one the routing reads. A cited package the product does not declare is
    invisible to every route, and the corpus cites such packages mostly to say they were left
    out (a meta-package's core distribution, a legacy harness, a superseded Hub repository);
    one declared `not_primary_channel` is left out of the route's sum by that declaration.

Declarations alone would be the wrong half to read. A model product may declare its training
corpus, and a package that fetches its checkpoints may declare the Hub repository beside it; the
route sums neither with the winning kind by design, and a record banding on the one channel it
cites is not short. The citation is what says which of the declared channels the figure covers.

A channel of the route's own kind is covered when the snapshot observed it, because the route sums
every observed primary artifact of its kind and abstains when one is missing. A channel of any
other kind is never covered. One the snapshot holds no observation of is named as such: missing
evidence goes to a person rather than being read as an empty channel. The rule only declines.
It writes no date, moves no level and releases no hold.

One match is dated all the same: at the top of the route's ladder. There the route's own channel
already reaches the highest band, and since adding a channel can only raise a sum, the record's
fuller figure sits in that band too.

An axis that sums a channel of another kind than its route's is not one the scheduled
reconciliation reliably measures, so `build/check_verification.py` leaves it on the read-based
path, where a person who re-reads every channel the record sums dates it
(`machine_routed_adoption`). That holds at the top band too. There a run dates the axis only when
the route's own channel reaches the top band, and the gate, which has no observation, cannot tell
that from a top-band record whose route channel alone sits a band lower; holding the second for a
run would hold it for good. So a top-band axis of that shape takes either a run's date or a hand
date. A channel of the route's own kind does not move an axis to the read-based path, because a
later run that observes it can date it.

## A hold is a person's, unless it says otherwise

An axis held in `sources/verification_queue.yaml` is one a person parked with a question, and a
held axis carries no date. A run that dated it anyway would answer a question it was never
asked, and would leave the axis both held and dated, which every reader of the queue rejects.
So a held axis is declined like any other match the run may not date, and reported.

The exception is a hold whose question IS the measurement: an axis re-banded by hand, or one
whose band a hand-refreshed read could not date, waits for exactly one thing, a scheduled read
that measures the recorded band. Such a hold says so with `settled_by: scheduled_reconciliation`.
For that axis the agreement is the settlement, so the run writes the date and removes the hold
in the same change, and the re-dating PR carries both. The marker belongs only on an axis a run
can date: on one whose record sums a channel its route never sums, the coverage check declines
the match first, and the hold stays.

## Advance-only

A stored date newer than the derived one is a person's confirmation of something the run has not
seen, so the run leaves it alone. A derived date only ever moves a date forward.

Usage:
    uv run python -m build.adoption_freshness                  # the queue, over the baseline
    uv run python -m build.adoption_freshness --live           # over the deployed current table
    uv run python -m build.adoption_freshness --queue queue.md # write the tier-change queue
    uv run python -m build.adoption_freshness --declined d.md  # write every match it did not date
    uv run python -m build.adoption_freshness --live --apply   # write the dates it earned
    uv run python -m build.adoption_freshness --live --json-out read.json  # the same read, as JSON

`--json` carries the reconciliation rows beside the binding, so the Phase 4 gate
(`build/check_reconciliation.py`) judges exactly the read this run judged, without a second read.

`--apply` without `--live` earns nothing: the frozen baseline carries no run to attribute a
measurement to, so the run reports what it would have dated and writes no date.
"""

from __future__ import annotations

import argparse
import copy
import datetime
import json
import re
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote

import yaml

from build import components
from build.identity import fold_for_proposal
from build.observation_snapshot import record_snapshot, snapshot_record
from build.vocabulary import ended_products

ROOT = Path(__file__).resolve().parents[1]

#: The field a derived date carries beside it, and the axis it may appear on.
DERIVATION_FIELD = "derived_from"
DERIVED_AXIS = "adoption"
DERIVATION_KEYS = (
    "observation_snapshot_id",
    "source_run_id",
    "route_id",
    "measured_level",
    "measurement_as_of",
)

#: The fields the ledger keeps per agreeing product — `derived_from` minus the snapshot id it is
#: already filed under. The gate requires the two records to carry the same values.
AGREEMENT_KEYS = ("source_run_id", "route_id", "measured_level", "measurement_as_of")

#: What a bound read has to name before a measurement may date anything.
BINDING_KEYS = (
    "run_id",
    "materialization_id",
    "model",
    "read_at",
    "run_trigger_type",
    "run_status",
)

#: The fields the ledger keeps per dating run. Recorded once per run rather than per product:
#: every product a run dates was dated by the same run, and the agreement already says which.
RUN_KEYS = ("trigger_type", "status", "started_at")

#: The only trigger that may date an axis, and the only status. A MANUAL run is a person.
DATING_TRIGGER = "SCHEDULED"
#: Where holds live, and the marker that lets a scheduled agreement settle an adoption hold. See
#: "A hold is a person's, unless it says otherwise" above.
QUEUE_PATH = Path("sources") / "verification_queue.yaml"
# Adoption axes dated by hand before `check_verification` required `derived_from` wherever a
# route measures the band, as `slug|date` lines. Draining: dating one of these products here
# deletes its line in the same change, the way a released hold leaves the queue.
HAND_DATED_PATH = Path("sources") / "allowlists" / "hand_dated_adoption.txt"
RELEASE_KEY = "settled_by"
RELEASE_ON = "scheduled_reconciliation"
DATING_STATUS = "SUCCESS"

#: How old the materialization behind a read may be before it stops counting as this cycle's
#: measurement. The observations refresh weekly, so two cycles tolerates one missed run while
#: still catching a schedule that has stopped: without it, a successful SCHEDULED run from
#: months ago satisfies every other check forever, and a stalled refresh reads as a healthy one
#: because nothing about a stale table looks different from a fresh one that found no change.
MAX_BINDING_AGE_DAYS = 14

#: Where an adoption record reads a download figure, per artifact kind: the structured record of a
#: channel its figure sums ("A match on part of what the record sums is not an agreement" above).
#: Matched against the URL with its percent-escapes decoded; the captured groups, joined with `/`,
#: are the artifact id, and a pattern with no group is a listing, which a record sums over every
#: artifact of the kind it declares. Download counts only: a Homebrew install is its own
#: instrument and is never added to one, and a registry's project or metadata page is cited for
#: identity as often as for a figure.
DOWNLOAD_COUNT_ENDPOINTS: tuple[tuple[str, re.Pattern[str]], ...] = tuple(
    (kind, re.compile(pattern, re.IGNORECASE))
    for kind, pattern in (
        ("pypi", r"^https?://pypistats\.org/(?:api/)?packages/([^/?#]+)"),
        ("pypi", r"^https?://(?:www\.)?pepy\.tech/projects?/([^/?#]+)"),
        ("pypi", r"^https?://api\.pepy\.tech/api/v\d+/projects/([^/?#]+)"),
        ("npm", r"^https?://api\.npmjs\.org/downloads/(?:point|range)/[^/?#]+/((?:@[^/?#]+/)?[^/?#]+)"),
        ("crates", r"^https?://crates\.io/api/v1/crates/([^/?#]+)"),
        ("huggingface_model", r"^https?://huggingface\.co/api/models/([^/?#]+/[^/?#]+)"),
        ("huggingface_model", r"^https?://huggingface\.co/api/models/?(?:\?.*)?$"),
        ("huggingface_dataset", r"^https?://huggingface\.co/api/datasets/([^/?#]+/[^/?#]+)"),
        ("huggingface_dataset", r"^https?://huggingface\.co/api/datasets/?(?:\?.*)?$"),
        ("docker", r"^https?://hub\.docker\.com/v2/repositories/([^/?#]+)/([^/?#]+)"),
        ("docker", r"^https?://hub\.docker\.com/v2/namespaces/([^/?#]+)/repositories/([^/?#]+)"),
    )
)
#: The artifact kinds a record can sum a download count over. A band match is checked for channel
#: coverage only when its route sums one of these; a stars or install route sums its own unit.
DOWNLOAD_KINDS = frozenset(kind for kind, _ in DOWNLOAD_COUNT_ENDPOINTS)
#: The ruling a partial-channel match is declined under, named in every such decline.
UNDERCOVERAGE_RULING = "R-2026-10-16-a"

BAND_MATCH = "band_match"
TIER_CHANGE = "tier_change"
ROUTE_DISAGREEMENT = "route_disagreement"
NOT_COMPARED = "not_compared"


def _utcnow() -> "datetime.datetime":
    """Now, in UTC. A named seam so a test can pin the clock in one place: the age check would
    otherwise make every fixture with a fixed `materialized_at` expire on a wall-clock date.
    """
    return datetime.datetime.now(datetime.timezone.utc)


def _staleness(binding: Mapping, now: "datetime.datetime | None") -> str | None:
    """The complaint about how old this materialization is, or `None` if it is current enough.

    Read from `materialized_at` — when the table was BUILT, not when it was read, which is always
    now and would make every read look fresh. An unparseable or absent timestamp is refused
    rather than waved through: a binding that cannot say when it was built cannot show it is
    current, and defaulting that to "fine" is how the check would come to pass on everything.
    """
    raw = binding.get("materialized_at")
    if not raw:
        return "the binding does not say when the table was materialized, so its age cannot be checked"
    try:
        built = datetime.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return f"the binding's materialized_at ({raw!r}) is not a timestamp, so its age cannot be checked"
    if built.tzinfo is None:
        built = built.replace(tzinfo=datetime.timezone.utc)
    current = now or _utcnow()
    if current.tzinfo is None:
        current = current.replace(tzinfo=datetime.timezone.utc)
    age = (current - built).days
    if age > MAX_BINDING_AGE_DAYS:
        return (
            f"the table was materialized {age} days ago, past the {MAX_BINDING_AGE_DAYS}-day "
            f"limit. The observations refresh weekly, so a read this old is not this cycle's "
            f"measurement and cannot date anything; check whether the schedule is still running"
        )
    return None


def binding_problems(binding: Mapping | None, now: "datetime.datetime | None" = None) -> list[str]:
    """Why this read cannot attribute its rows to a source run, or an empty list.

    The ways a read fails to bind are different facts and are reported as such: the baseline
    carries no binding at all, a bracket that straddled a refresh cannot say which materialization
    served the rows, a bound bracket missing its identifiers names a run nobody can look up, and
    a bound bracket whose run was started by a person is not the weekly cadence this date is
    supposed to come from.

    Age is the last of them. A run's trigger and status say how the table was built, never when,
    so a successful SCHEDULED materialization stays valid by those tests however long ago it ran.
    A read older than `MAX_BINDING_AGE_DAYS` is refused for dating, which is what separates "the
    weekly measurement found no change" from "the weekly measurement stopped happening". `now`
    is a parameter so a test can state the age it is exercising rather than depend on the clock.
    """
    if not binding:
        return ["the read recorded no binding, so no run can be attributed to it"]
    status = binding.get("binding_status")
    if status == "bound":
        missing = [k for k in BINDING_KEYS if not binding.get(k)]
        if missing:
            return [f"the binding names no {' and no '.join(missing)}"]
        if binding["run_status"] != DATING_STATUS:
            return [
                f"the run that materialized the table reports {binding['run_status']}, not "
                f"{DATING_STATUS}; a run that has not succeeded has not measured anything"
            ]
        if binding["run_trigger_type"] != DATING_TRIGGER:
            return [
                f"the table was materialized by a {binding['run_trigger_type']} run. Adoption's "
                f"date comes from the weekly cadence, so only a {DATING_TRIGGER} run may earn "
                f"one; a person pressing refresh is the thing it is meant not to depend on"
            ]
        stale = _staleness(binding, now)
        if stale:
            return [stale]
        return []
    if status == "unstable":
        return [
            f"a refresh landed mid-read ({binding.get('materialization_id_before')} -> "
            f"{binding.get('materialization_id_after')}), so the rows cannot be attributed to "
            f"one materialization"
        ]
    if status == "unbound":
        return [str(binding.get("reason") or "the observations are not bound to a source run")]
    return [f"unrecognized binding status {status!r}"]


def verdict(row: Mapping) -> str:
    """What one reconciliation row says about the recorded band.

    ``delta`` is the reconciliation's own answer to "may these two numbers be subtracted": it is
    null wherever the instruments differ or either level is absent. So a zero delta is a MATCH on
    the same instrument, and a non-zero one is a tier change. Levels that differ with no delta
    between them are a disagreement about the route, not about the tier.

    A match is as far as a comparison reaches. Whether it is an agreement that may date an axis
    depends on evidence this row does not carry — the run that produced the observations — which
    is `binding_problems`' question and the reason `plan` takes a binding.
    """
    recorded, measured, delta = row["recorded_level"], row["measured_level"], row["delta"]
    if delta == 0:
        return BAND_MATCH
    if delta is not None:
        return TIER_CHANGE
    if recorded is not None and measured is not None and recorded != measured:
        return ROUTE_DISAGREEMENT
    return NOT_COMPARED


def queue(rows: Iterable[Mapping], ended: Collection[str] = ()) -> list[dict]:
    """The tier-change queue: every product whose measured band differs from the recorded one.

    `ended` names products whose service has ended (`build.vocabulary.ended_products`). They are
    left out: a falling count on a service that is gone is not a tier change anybody should
    re-score, because the record stands as it was last checked (docs/reference/identity.md, "A
    product that has ended").
    """
    out = []
    for row in rows:
        kind = verdict(row)
        if kind not in (TIER_CHANGE, ROUTE_DISAGREEMENT) or row["product_slug"] in ended:
            continue
        out.append(
            {
                "product_slug": row["product_slug"],
                "kind": kind,
                "recorded_level": row["recorded_level"],
                "recorded_instrument_type": row["recorded_instrument_type"],
                "measured_level": row["measured_level"],
                "measured_instrument_type": row["measured_instrument_type"],
                "route_id": row["route_id"],
                "route_authority": row["route_authority"],
                "raw_value": row["raw_value"],
                "measurement_as_of": _as_date(row["measurement_as_of"]),
            }
        )
    out.sort(key=lambda r: (r["kind"], r["product_slug"]))
    return out


def render_queue(entries: Sequence[Mapping]) -> str:
    """The queue as one line per product, naming both levels and the route."""
    if not entries:
        return "no disagreements: every comparable route measured the band that is recorded"
    lines = []
    for entry in entries:
        lines.append(
            f"{entry['product_slug']:<34} recorded {entry['recorded_level']} "
            f"({entry['recorded_instrument_type'] or 'no instrument'}) vs measured "
            f"{entry['measured_level']} ({entry['measured_instrument_type'] or 'no instrument'}) "
            f"on route {entry['route_id']}"
            + ("" if entry["kind"] == TIER_CHANGE else "  [instruments differ]")
        )
    return "\n".join(lines)


def render_declined(declined: Sequence[str], unbound: Sequence[str] = ()) -> str:
    """Every match the run did not date, one line each with its reason.

    Named rather than counted, so the re-dating PR shows which agreements were withheld and why
    as well as which dates moved. An unbound read declines every match for the one reason the
    `source run` line already gives, so those lines are summarized and the rest still listed.
    """
    if not declined:
        return "none: every match was dated or already carried the date it earned"
    lines = list(declined)
    if unbound:
        kept = [line for line in lines if unbound[0] not in line]
        if len(kept) < len(lines):
            lines = [f"{len(lines) - len(kept)} match(es) not dated because {unbound[0]}"] + kept
    return "\n".join(lines)


def _as_date(value: object) -> str | None:
    """An observation timestamp as an ISO date string."""
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        return value.date().isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    return str(value)[:10]


def derivation(row: Mapping, binding: Mapping) -> dict:
    """What an agreeing row records beside the date it earns.

    The measured level is kept because the confirmation is OF that level: a score re-banded
    afterwards is no longer the thing the run agreed with. The run id is kept because a date whose
    run cannot be named is a date §4.3 does not allow.
    """
    out = {
        "observation_snapshot_id": row["observation_snapshot_id"],
        "source_run_id": binding["run_id"],
        "route_id": row["route_id"],
        "measured_level": row["measured_level"],
        "measurement_as_of": _as_date(row["measurement_as_of"]),
    }
    # The count itself, so the published page can say what was measured and not only that the
    # band held. Not part of the agreement: the ledger's second record is of the measurement's
    # identity, and a band is what the gate checks. Omitted, not null, when the row has none.
    if row.get("raw_value") is not None:
        out["raw_value"] = row["raw_value"]
    return out


@dataclass(frozen=True)
class Change:
    """One product's derived date, and the derivation that supports it."""

    product_slug: str
    was: str | None
    now: str
    derived_from: dict
    verdict: str = BAND_MATCH
    releases_hold: bool = False


def _score_path(root: Path, slug: str) -> Path:
    return root / "sources" / "scores" / f"{slug}.yaml"


def _already_supported(block: Mapping, derived: Mapping) -> bool:
    """Is this axis already dated by the same measurement, under some run?

    The run id is excluded from the comparison on purpose. A later run that reads the same
    observations mints the same snapshot id and measures the same band, so it re-confirms a date
    that is already correct and re-writing it would churn three hundred files a week to swap one
    opaque identifier for another. What matters is that the measurement is the same measurement.
    """
    stored = block.get(DERIVATION_FIELD)
    if not isinstance(stored, dict):
        return False
    return all(
        stored.get(k) == derived.get(k) for k in DERIVATION_KEYS if k != "source_run_id"
    ) and str(block.get("last_verified")) == str(derived["measurement_as_of"]) and (
        # A derivation written before `raw_value` was recorded is re-written once to carry it.
        derived.get("raw_value") is None or stored.get("raw_value") == derived.get("raw_value")
    )


def adoption_holds(root: Path | None = None) -> dict[str, dict]:
    """slug -> the hold on its adoption axis, from the verification queue.

    A whole-product hold (no axis keys, the older shape `sweep_status` still reads) holds the
    adoption axis too, and never carries the release marker.
    """
    path = (root or ROOT) / QUEUE_PATH
    if not path.exists():
        return {}
    held = (yaml.safe_load(path.read_text()) or {}).get("held") or {}
    out: dict[str, dict] = {}
    for slug, axes in held.items():
        axes = axes or {}
        if DERIVED_AXIS in axes:
            out[slug] = dict(axes[DERIVED_AXIS] or {})
        elif "because" in axes:
            out[slug] = {k: v for k, v in axes.items() if k != RELEASE_KEY}
    return out


def release_holds(text: str, slugs: Iterable[str]) -> str:
    """`text` (the verification queue) with the adoption hold of each slug removed.

    A product left holding nothing loses its entry. The edit is by line, so every other entry
    keeps its exact spelling, and the result is reparsed and compared with the expected mapping:
    a shape this cannot edit safely raises rather than being rewritten.
    """
    slugs = list(slugs)
    if not slugs:
        return text
    before = yaml.safe_load(text) or {}
    expected = copy.deepcopy(before)
    lines = text.splitlines(keepends=True)
    for slug in slugs:
        head = f"  {slug}:\n"
        if head not in lines:
            raise ValueError(f"{slug}: no entry in the verification queue to release")
        start = lines.index(head)
        end = start + 1
        while end < len(lines) and (not lines[end].strip() or lines[end].startswith("    ")):
            end += 1
        block = lines[start + 1:end]
        opener = f"    {DERIVED_AXIS}:\n"
        if opener not in block:
            raise ValueError(f"{slug}: no block-style adoption hold to release")
        first = block.index(opener)
        last = first + 1
        while last < len(block) and (not block[last].strip() or block[last].startswith("      ")):
            last += 1
        block = block[:first] + block[last:]
        if not any(line.startswith("    ") and line.strip() for line in block):
            lines[start:end] = []
        else:
            lines[start + 1:end] = block
        del expected["held"][slug][DERIVED_AXIS]
        if not expected["held"][slug]:
            del expected["held"][slug]
    new_text = "".join(lines)
    if (yaml.safe_load(new_text) or {}) != expected:
        raise ValueError("releasing adoption holds changed something else; refusing to write")
    return new_text


def hand_dated_allowlist(root: Path | None = None) -> set[str]:
    """The grandfathered `slug|date` lines of the hand-dated adoption allowlist."""
    path = (root or ROOT) / HAND_DATED_PATH
    if not path.exists():
        return set()
    return {
        line.strip()
        for line in path.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    }


def drop_hand_dated(text: str, slugs: Iterable[str]) -> str:
    """`text` (the hand-dated allowlist) without the lines of `slugs`, everything else as it was."""
    gone = set(slugs)
    return "".join(
        line
        for line in text.splitlines(keepends=True)
        if line.startswith("#") or line.split("|", 1)[0].strip() not in gone
    )


#: A download channel: an artifact kind and the artifact's declared id, or `None` for every
#: artifact of the kind the product declares (what a Hugging Face listing sums over).
Channel = tuple[str, str | None]


def cited_download_channels(url: object) -> list[Channel]:
    """The download channels one cited URL reads a figure from, as cited, or an empty list.

    One URL is usually one channel. The npm point and range APIs take a comma-separated list of
    unscoped packages, so one citation can name several.
    """
    if not isinstance(url, str):
        return []
    decoded = unquote(url.strip())
    for kind, pattern in DOWNLOAD_COUNT_ENDPOINTS:
        match = pattern.match(decoded)
        if match is None:
            continue
        ident = "/".join(group for group in match.groups() if group)
        if not ident:
            return [(kind, None)]
        names = ident.split(",") if kind == "npm" else [ident]
        return [(kind, name) for name in names if name]
    return []


def summed_channels(slug: str, block: Mapping, product: Mapping | None) -> list[Channel]:
    """The primary download channels this adoption record sums, in citation order.

    Reads the product's declared artifacts from its record (`product`, as parsed from
    `sources/products/<slug>.yaml`) and hands them to `cited_primary_channels`.
    """
    if not product:
        return []
    from build.serialize_registry import product_artifact_rows

    primary = [
        (artifact["artifact_kind"], artifact["artifact_id"])
        for artifact in product_artifact_rows(slug, dict(product))[0]
        if not artifact["not_primary_channel"]
    ]
    return cited_primary_channels(block, primary)


def cited_primary_channels(block: Mapping, primary: Iterable[tuple[str, str]]) -> list[Channel]:
    """The channels in `primary` whose download figure this adoption record cites.

    `primary` is the product's declared artifacts without `not_primary_channel`, as
    `(artifact_kind, artifact_id)` pairs. A channel counts when the record cites its
    download-count endpoint AND it is one of these; the module docstring says why both. A listing
    counts as its kind when a primary artifact of that kind is declared. Ids come back in the
    product's declared spelling, so a decline names the artifact the way the product file does.
    """
    declared: dict[tuple[str, str], str] = {
        (kind, fold_for_proposal(kind, ident)): ident
        for kind, ident in primary
        if kind in DOWNLOAD_KINDS
    }
    declared_kinds = {kind for kind, _ in declared}
    out: list[Channel] = []
    for source in block.get("sources") or []:
        if not isinstance(source, Mapping):
            continue
        for kind, ident in cited_download_channels(source.get("url")):
            if ident is None:
                channel: Channel | None = (kind, None) if kind in declared_kinds else None
            else:
                spelled = declared.get((kind, fold_for_proposal(kind, ident)))
                channel = (kind, spelled) if spelled is not None else None
            if channel is not None and channel not in out:
                out.append(channel)
    return out


def observed_artifacts(observations: Iterable[Mapping]) -> dict[str, set[tuple[str, str, str]]]:
    """slug -> every `(artifact_kind, metric_type, folded id)` the snapshot observed for it.

    Only download kinds are kept: they are the only channels a coverage check asks about, and an
    observation of a kind the identity rules do not know (a new collector's) must not stop the
    run, which folding it would.
    """
    out: dict[str, set[tuple[str, str, str]]] = {}
    for obs in observations:
        kind = obs["artifact_kind"]
        if kind not in DOWNLOAD_KINDS:
            continue
        out.setdefault(obs["product_slug"], set()).add(
            (kind, obs["metric_type"], fold_for_proposal(kind, str(obs["artifact_id"])))
        )
    return out


def _was_observed(
    seen: set[tuple[str, str, str]] | None, channel: Channel, metric: str | None = None
) -> bool | None:
    """Did the snapshot observe this channel (on `metric`, when given)? `None` when unknown."""
    if seen is None:
        return None
    kind, ident = channel
    folded = None if ident is None else fold_for_proposal(kind, ident)
    return any(
        k == kind and (metric is None or m == metric) and (folded is None or i == folded)
        for k, m, i in seen
    )


def _channel_label(channel: Channel) -> str:
    kind, ident = channel
    return f"{kind} {ident}" if ident is not None else f"the {kind} artifacts it declares (a listing)"


def coverage_problem(
    route: Mapping | None,
    channels: Iterable[Channel],
    seen: set[tuple[str, str, str]] | None = None,
    *,
    level: int | None = None,
) -> str | None:
    """Why the winning route does not sum every channel in `channels`, or `None` if it does.

    `route` is the compiled route the reconciliation row names, and `channels` is what the record
    sums (`summed_channels`). The check applies only to a route that sums a download count; a
    stars or install route sums its own unit, and the record's download citations there are
    context. `seen` is what the snapshot observed for this product; `None` means the caller has
    no observations, in which case a channel of the route's kind is taken as summed (the
    reconciliation abstains when one is missing) and a channel of another kind is still not.

    `level` is the band the record carries. At the top of the route's ladder (`top_level`, which
    `compiled_routes` attaches) nothing is wrong: a band match there means the route's own channel
    already reaches the top band, and adding channels can only raise a sum.
    """
    if not route or route.get("artifact_kind") not in DOWNLOAD_KINDS:
        return None
    top = route.get("top_level")
    if top is not None and level is not None and level >= top:
        return None
    uncovered: list[str] = []
    for channel in channels:
        same_kind = channel[0] == route["artifact_kind"]
        observed = _was_observed(seen, channel, route.get("metric_type") if same_kind else None)
        if same_kind and observed is not False:
            continue
        uncovered.append(
            _channel_label(channel)
            + (" (this snapshot holds no observation of it)" if observed is False else "")
        )
    if not uncovered:
        return None
    return (
        f"route {route['route_id']} does not sum {' or '.join(uncovered)}, which the record sums. "
        f"A precise count from a partial channel is undercoverage ({UNDERCOVERAGE_RULING}), so "
        f"the match is not dated"
    )


def _product_record(root: Path, slug: str) -> dict | None:
    path = root / "sources" / "products" / f"{slug}.yaml"
    return (yaml.safe_load(path.read_text()) or {}) if path.exists() else None


def plan(
    rows: Iterable[Mapping],
    binding: Mapping | None = None,
    root: Path | None = None,
    now: "datetime.datetime | None" = None,
    *,
    observations: Iterable[Mapping] | None = None,
    routes: Mapping[str, Mapping] | None = None,
    contradicted: Mapping[str, Sequence[str]] | None = None,
) -> tuple[list[Change], list[str]]:
    """The dates this run earns, and a line for every match it declined to date.

    Declines are reported rather than dropped, because most of them are the mechanism working: a
    match that does not move a date is the normal outcome once the corpus is current; a match
    whose observation is older than the stored date is a person's confirmation the run must not
    overwrite; and a match from a read with no run behind it is a comparison, never a
    confirmation. The last of those declines EVERY match at once, so it is reported once per
    product rather than as a silent empty plan.

    A match whose route does not sum every primary download channel the record sums is declined
    too (`coverage_problem`). `observations` are the rows the reconciliation was built from, so a
    channel the snapshot never observed is named as such; `routes` maps each route id to its
    compiled route, and is compiled from `root` when a record first needs it.

    `contradicted` maps a slug to the packages that its star-based note says don't exist, from
    `build.check_package_channel --contradictions`. A star count that agrees doesn't settle whether
    stars are the right thing to count, so such a record is declined.
    """
    base = root or ROOT
    changes: list[Change] = []
    declined: list[str] = []
    unbound = binding_problems(binding, now)
    holds = adoption_holds(base)
    ended = ended_products(base)
    seen = None if observations is None else observed_artifacts(observations)
    route_of: Callable[[str], Mapping | None] = _route_lookup(routes, base)
    for row in rows:
        if verdict(row) != BAND_MATCH:
            continue
        slug = row["product_slug"]
        if slug in ended:
            declined.append(
                f"{slug}: the product has ended; its record stands as it was last checked and "
                f"is not re-dated"
            )
            continue
        if unbound:
            declined.append(
                f"{slug}: the route measured the recorded band, but {unbound[0]}. An unbound "
                f"observation is not an agreement (§4.3), so nothing is dated"
            )
            continue
        derived = derivation(row, binding or {})
        now = derived["measurement_as_of"]
        path = _score_path(base, slug)
        if now is None:
            declined.append(f"{slug}: the agreeing measurement carries no observation date")
            continue
        if not path.exists():
            declined.append(f"{slug}: no score file")
            continue
        block = (yaml.safe_load(path.read_text()) or {}).get(DERIVED_AXIS) or {}
        was = None if block.get("last_verified") is None else str(block["last_verified"])
        if was is not None and was > now:
            declined.append(
                f"{slug}: stored {was} is newer than the observation {now}; a person confirmed "
                f"it more recently than this run measured it"
            )
            continue
        hold = holds.get(slug)
        if hold is not None and hold.get(RELEASE_KEY) != RELEASE_ON:
            declined.append(
                f"{slug}: the route measured the recorded band, but the axis is held in the "
                f"verification queue (since {hold.get('since')}) for a question a measurement "
                f"does not settle, so nothing is dated"
            )
            continue
        packages = (contradicted or {}).get(slug)
        if packages and block.get("signal_type") == "stars_fallback":
            declined.append(
                f"{slug}: the stars agree, but the note says there is no package to count and "
                f"{', '.join(packages)} exists, so nothing is dated until a person settles it"
            )
            continue
        channels = summed_channels(slug, block, _product_record(base, slug))
        problem = coverage_problem(
            route_of(row["route_id"]), channels,
            None if seen is None else seen.get(slug, set()), level=block.get("level"),
        ) if channels else None
        if problem:
            declined.append(f"{slug}: {problem}")
            continue
        if _already_supported(block, derived):
            continue
        changes.append(Change(slug, was, now, derived, releases_hold=hold is not None))
    changes.sort(key=lambda c: c.product_slug)
    return changes, declined


def run_receipt(binding: Mapping) -> dict[str, dict]:
    """The ledger's record of the run that dated this week's agreements.

    Kept so the trigger can be asked of a stored date long after the control plane has aged the
    run out of what it will answer for. A date whose run the ledger cannot show was SCHEDULED is
    a date nobody can now tell from a hand refresh.
    """
    return {
        binding["run_id"]: {
            "trigger_type": binding.get("run_trigger_type"),
            "status": binding.get("run_status"),
            "started_at": binding.get("run_started_at"),
        }
    }


def agreements(changes: Iterable[Change]) -> dict[str, dict]:
    """The ledger's half of the record: what was measured for each product this run dated."""
    return {
        change.product_slug: {k: change.derived_from[k] for k in AGREEMENT_KEYS}
        for change in changes
    }


def apply(changes: Iterable[Change], root: Path | None = None) -> int:
    """Write the derived dates. Returns how many files changed.

    Every change is re-checked here rather than trusted. `plan` is the only thing that builds
    one, but the write is the act that matters, so the refusal lives beside it: a change that is
    not an agreement, or whose date is not the observation date it claims, is a date with no
    confirmation under it and this raises instead of writing it.
    """
    base = root or ROOT
    changes = list(changes)
    holds = adoption_holds(base)
    for change in changes:
        hold = holds.get(change.product_slug)
        if hold is not None and not (change.releases_hold and hold.get(RELEASE_KEY) == RELEASE_ON):
            raise ValueError(
                f"{change.product_slug}: refusing to date a held adoption axis whose hold does not "
                f"say a scheduled reconciliation settles it; a held axis carries no date"
            )
        if change.releases_hold and hold is None:
            raise ValueError(f"{change.product_slug}: the change releases a hold the queue does not hold")
    queue_path = base / QUEUE_PATH
    releasing = [c.product_slug for c in changes if c.releases_hold]
    # Built before any score is written, so a queue this cannot edit stops the run whole.
    queue_text = release_holds(queue_path.read_text(), releasing) if releasing else None
    allowlist_path = base / HAND_DATED_PATH
    allowlist_text = allowlist_path.read_text() if allowlist_path.exists() else None
    dated: list[str] = []
    written = 0
    for change in changes:
        if change.verdict != BAND_MATCH:
            raise ValueError(
                f"{change.product_slug}: refusing to write adoption.last_verified for a "
                f"{change.verdict!r} row. A disagreement confirms nothing, so it leaves the "
                f"date where it is and goes on the tier-change queue."
            )
        if not change.derived_from.get("source_run_id"):
            raise ValueError(
                f"{change.product_slug}: refusing to write a date with no source run behind it. "
                f"An observation that cannot be attributed to a run is not an agreement (§4.3)."
            )
        if change.now != change.derived_from.get("measurement_as_of"):
            raise ValueError(
                f"{change.product_slug}: the date {change.now} is not the observation date "
                f"{change.derived_from.get('measurement_as_of')} it claims to derive from"
            )
        if change.was is not None and change.was > change.now:
            raise ValueError(
                f"{change.product_slug}: refusing to move adoption.last_verified backwards "
                f"({change.was} -> {change.now})"
            )
        path = _score_path(base, change.product_slug)
        text = path.read_text()
        recorded_level = ((yaml.safe_load(text) or {}).get(DERIVED_AXIS) or {}).get("level")
        if recorded_level != change.derived_from.get("measured_level"):
            raise ValueError(
                f"{change.product_slug}: the score records level {recorded_level} but the "
                f"measurement read {change.derived_from.get('measured_level')}; a run confirms "
                f"the band it measured, and this is not that band"
            )
        text = components.put_field(text, change.now, axis=DERIVED_AXIS, key="last_verified")
        text = components.put_field(
            text, dict(change.derived_from), axis=DERIVED_AXIS, key=DERIVATION_FIELD,
            before="sources",
        )
        if text != path.read_text():
            path.write_text(text)
            written += 1
        dated.append(change.product_slug)
    if queue_text is not None:
        queue_path.write_text(queue_text)
    if allowlist_text is not None and dated:
        trimmed = drop_hand_dated(allowlist_text, dated)
        if trimmed != allowlist_text:
            allowlist_path.write_text(trimmed)
    return written


# --- what the gates ask of a derived date ---------------------------------------


def derivation_problems(
    slug: str,
    block: Mapping,
    ledger: Mapping,
    known_routes: Iterable[str] | None = None,
) -> list[str]:
    """Why this axis's `derived_from` does not support its `last_verified`, or an empty list.

    A malformed derivation is a failure rather than a fallback. The record exists so a date can
    be audited without the warehouse, and a record that cannot be read is a date nobody can
    check — worse than no record, because the field advertises a support it is not giving.

    The questions asked here are the ones a reader of the score file cannot answer alone. Does
    the date equal the observation it names? Is the level still the level that was measured? Is
    the route one the routing tables compile? Was the run that measured it the weekly scheduled
    one rather than a person? Does the snapshot ledger, written by the same run, record this
    product's agreeing measurement — with the same run, route, level and date? A derivation that
    only agrees with itself is checked against nothing.

    `known_routes` is the compiled route ids when the caller has them; the route is not checked
    for existence when it is not supplied.
    """
    record = block.get(DERIVATION_FIELD)
    if record is None:
        return []
    key = f"{slug}:{DERIVED_AXIS}"
    if not isinstance(record, dict):
        return [f"{key}: {DERIVATION_FIELD} is {type(record).__name__}, not a mapping"]
    # `not record.get(k)` would read a measured level of 0 as missing, and 0 is a real band.
    missing = [k for k in DERIVATION_KEYS if record.get(k) is None or record.get(k) == ""]
    if missing:
        return [f"{key}: {DERIVATION_FIELD} records no {' and no '.join(missing)}"]
    problems = []
    claimed = None if block.get("last_verified") is None else str(block["last_verified"])
    as_of = str(record["measurement_as_of"])
    if claimed != as_of:
        problems.append(
            f"{key}: last_verified {claimed} is not the observation date {as_of} it derives "
            f"from; a derived date is the observation's date, never the run's"
        )
    if block.get("level") != record["measured_level"]:
        problems.append(
            f"{key}: the score records level {block.get('level')}, but the measurement that "
            f"dated it read level {record['measured_level']}. A re-banded score is not confirmed "
            f"by the run that agreed with the band it used to carry"
        )
    if known_routes is not None and str(record["route_id"]) not in set(known_routes):
        problems.append(
            f"{key}: route {record['route_id']!r} is not a route the routing tables compile, so "
            f"nothing could have measured this band on it"
        )
    snapshot_id = str(record["observation_snapshot_id"])
    entry = ledger.get(snapshot_id)
    if entry is None:
        problems.append(
            f"{key}: observation snapshot {snapshot_id[:12]}… is not in "
            f"sources/snapshots/observation_snapshots.yaml, so the date it dates cannot be "
            f"resolved to a window"
        )
        return problems
    if not (str(entry["observed_from"]) <= as_of <= str(entry["observed_to"])):
        problems.append(
            f"{key}: the observation date {as_of} is outside snapshot {snapshot_id[:12]}…, "
            f"which observed {entry['observed_from']} .. {entry['observed_to']}"
        )
    run_id = str(record["source_run_id"])
    ran = (entry.get("source_runs") or {}).get(run_id)
    if ran is None:
        problems.append(
            f"{key}: snapshot {snapshot_id[:12]}… records nothing about run {run_id}, so there "
            f"is no way to tell whether the weekly schedule or a person produced this date"
        )
    else:
        if ran.get("status") != DATING_STATUS:
            problems.append(
                f"{key}: run {run_id} is recorded as {ran.get('status')!r}, not "
                f"{DATING_STATUS!r}; a run that did not succeed measured nothing"
            )
        if ran.get("trigger_type") != DATING_TRIGGER:
            problems.append(
                f"{key}: run {run_id} is recorded as {ran.get('trigger_type')!r}, not "
                f"{DATING_TRIGGER!r}. Adoption's date comes from the weekly cadence, and a run "
                f"a person started is not it"
            )
    agreed = (entry.get("agreements") or {}).get(slug)
    if agreed is None:
        problems.append(
            f"{key}: snapshot {snapshot_id[:12]}… records no agreeing measurement for this "
            f"product, so the date rests on a claim the score file makes about itself"
        )
        return problems
    for field in AGREEMENT_KEYS:
        if agreed.get(field) != record[field]:
            problems.append(
                f"{key}: {DERIVATION_FIELD} says {field} is {record[field]!r}, the snapshot "
                f"ledger says {agreed.get(field)!r}; the two records of one measurement disagree"
            )
    return problems


def known_route_ids(root: Path | None = None) -> set[str]:
    """Every route id the routing tables compile.

    A derived date names the route that measured it, and a route id nothing compiles cannot have
    measured anything — the commonest way for that to be true is a hand edit. Compiling reads the
    routing source, so gates call this once and pass the result down rather than per product.
    """
    return set(compiled_routes(root))


def compiled_routes(root: Path | None = None) -> dict[str, dict]:
    """route id -> the compiled adoption route, as the routing tables build it.

    The planner reads a route's artifact kind and metric from here to ask which channels a band
    match summed, and `top_level` to know when that question cannot change the answer.
    Compiling reads the routing source, so a caller compiles once per run.
    """
    from build.adoption_measurements import all_routes, load_inputs

    inputs = load_inputs(root or ROOT)
    routes = with_top_levels(all_routes(inputs.routing_tables), inputs.routing_tables,
                             inputs.band_rows)
    return {route["route_id"]: route for route in routes}


def with_top_levels(
    routes: Iterable[Mapping], routing_tables: Mapping[str, Sequence[Mapping]],
    band_rows: Iterable[Mapping],
) -> list[dict]:
    """Each route with `top_level`: the highest level any of its band sets reaches.

    The highest over every product type, so a match counts as the top band only where no band
    set of the route reaches higher. A route with no band set carries `None`.
    """
    level_of: dict[str, int] = {}
    for row in band_rows:
        level_of[row["band_set_id"]] = max(level_of.get(row["band_set_id"], 0), int(row["level"]))
    top: dict[str, int] = {}
    for row in routing_tables["adoption_route_band_sets"]:
        if row["band_set_id"] in level_of:
            top[row["route_id"]] = max(top.get(row["route_id"], 0), level_of[row["band_set_id"]])
    return [{**route, "top_level": top.get(route["route_id"])} for route in routes]


def _route_lookup(routes: Mapping[str, Mapping] | None, root: Path) -> Callable[[str], Mapping | None]:
    """A route-id lookup over `routes`, or over the routes compiled from `root` on first use.

    Lazy so that a run whose records sum no download channel never compiles the routing tables,
    and a test corpus without them can still plan.
    """
    table: dict[str, Mapping] | None = None if routes is None else dict(routes)

    def lookup(route_id: str) -> Mapping | None:
        nonlocal table
        if table is None:
            table = compiled_routes(root)
        return table.get(route_id)

    return lookup


# --- the CLI ---------------------------------------------------------------------


#: What the baseline read honestly reports about its own attribution. The frozen parquet records
#: `source_run_id` as NULL for every row and its capture says so (§4.3); there is no run to name,
#: and inventing one from the capture timestamp is the timestamp inference the binding refuses.
BASELINE_BINDING = {
    "binding_status": "unbound",
    "model": "warehouse/data/observations/product_adoption_baseline.parquet",
    "reason": (
        "the frozen baseline records no source run for any of its rows, so a measurement read "
        "from it cannot be attributed to a run that produced it"
    ),
}


def _reconciliation_rows(
    live: bool, allow_dirty: bool
) -> tuple[list[dict], list[dict], dict]:
    """The reconciliation rows, the observations behind them, and what the read is bound to.

    The live read goes through `build.read_binding.bound_read`, which brackets it between two
    control-plane reads of `observations.product_adoption_current`'s newest materialization. The
    baseline read is honestly unbound: nothing about a frozen file names the run that filled it.
    """
    from build.adoption_reconciliation import resolve

    if live:
        from build.adoption_measurements import load_current_observations
        from build.read_binding import bound_read

        read = bound_read(load_current_observations)
        observations = read.rows
        binding = {
            **read.binding,
            "read_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        }
    else:
        from build.observation_snapshot import rows_from_parquet

        observations = rows_from_parquet()
        binding = dict(BASELINE_BINDING)
    rows = resolve(observations, allow_dirty=allow_dirty,
                   evaluated_at=datetime.datetime.now(datetime.timezone.utc))
    return rows, observations, binding


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true",
                        help="read the deployed current table via pyoso")
    parser.add_argument("--apply", action="store_true",
                        help="write the derived dates into sources/scores/")
    parser.add_argument("--queue", type=Path, default=None,
                        help="write the tier-change queue to this file")
    parser.add_argument("--declined", type=Path, default=None,
                        help="write every match the run did not date, with the reason, to this file")
    parser.add_argument("--json", action="store_true", help="emit the queue as JSON")
    parser.add_argument("--json-out", type=Path, default=None,
                        help="also write the JSON document to this file, from the same read; "
                             "build.check_reconciliation reads it")
    parser.add_argument("--allow-dirty", action="store_true",
                        help="stamp a diagnostic declaration_version_id over a dirty worktree")
    parser.add_argument("--contradictions", type=Path, default=None,
                        help="the file build.check_package_channel --contradictions wrote")
    args = parser.parse_args(argv)
    base = root or ROOT
    contradicted = json.loads(args.contradictions.read_text()) if args.contradictions else None

    rows, observations, binding = _reconciliation_rows(args.live, args.allow_dirty)
    snapshot = snapshot_record(observations)
    entries = queue(rows, ended_products(base))
    changes, declined = plan(rows, binding, root=base, observations=observations,
                             contradicted=contradicted)
    unbound = binding_problems(binding)

    document = json.dumps({"snapshot": snapshot, "binding": binding, "queue": entries,
                           "dates": [c.__dict__ for c in changes], "declined": declined,
                           "rows": rows},
                          indent=2, default=str)
    if args.json_out:
        args.json_out.write_text(document + "\n")
    if args.queue:
        args.queue.write_text(render_queue(entries) + "\n")
    if args.declined:
        args.declined.write_text(render_declined(declined, unbound) + "\n")
    if args.json:
        print(document)
        return 0

    counts: dict[str, int] = {}
    for row in rows:
        kind = verdict(row)
        counts[kind] = counts.get(kind, 0) + 1
    print(f"observation snapshot    {snapshot['observation_snapshot_id'][:12]}…  "
          f"observed {snapshot['observed_from']} .. {snapshot['observed_to']}  "
          f"({snapshot['row_count']} rows)")
    if unbound:
        print(f"source run              NONE — {unbound[0]}")
    else:
        print(f"source run              {binding['run_id']}  "
              f"{binding['run_trigger_type']}/{binding['run_status']} started "
              f"{binding['run_started_at']}  "
              f"(materialization {binding['materialization_id']}, read {binding['read_at']})")
    for kind in sorted(counts):
        print(f"  {kind:<20}{counts[kind]:>5}")
    print(f"dates earned            {len(changes)}")
    print(f"matches not dated       {len(declined)}")
    print()
    print("tier-change queue")
    print(render_queue(entries))
    print()
    print("matches not dated")
    print(render_declined(declined, unbound))

    if args.apply and unbound:
        # Not an error. The comparison is worth running unbound — it is what produces the queue —
        # and a read that cannot name its run has simply not earned a date this week.
        print(f"\nno date earned: {unbound[0]}")
    elif args.apply:
        record_snapshot(
            snapshot,
            agreements=agreements(changes),
            source_runs=run_receipt(binding),
            path=base / "sources/snapshots/observation_snapshots.yaml",
        )
        written = apply(changes, root=base)
        print(f"\nwrote {written} score file(s)")
        released = sum(c.releases_hold for c in changes)
        if released:
            print(f"released {released} adoption hold(s) a scheduled agreement settles")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
