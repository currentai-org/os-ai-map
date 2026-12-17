"""The persistent adoption disagreement queue: every disagreement the weekly reconciliation sees, kept.

The weekly reconciliation (`.github/workflows/adoption-reconciliation.yml`) compares the band each
product's authoritative route measures with the band a curator recorded. An agreement dates the
axis. A disagreement dates nothing and used to be written only to the run summary, which expires
and keeps nothing from one week to the next, so no run could tell a disagreement seen for the first
time from one seen for two months. This module keeps each one in a file instead, carried from run
to run: when it was first and last seen, on which instrument and route, the recorded and the
measured band, how many runs in a row have seen it, and its status. A disagreement that stops being
observed is marked resolved, with the reason, and stays in the file.

## What it writes, and what it never writes

It writes `sources/snapshots/adoption_disagreements.yaml` and nothing else. It never touches a
score, a band, a date or a hold: a recorded band is changed only by a person who re-reads the
evidence, and no status here does it for them. A status says what a disagreement is waiting for.

## Which reads count

The queue is updated only by a read that could date an axis: bound to one materialization of the
observations, whose run was SCHEDULED, succeeded, and is recent (`adoption_freshness.
binding_problems`). A disagreement that counts toward a threshold rests on the same attributable
evidence an agreement needs. Any other read leaves the queue as it was and says why; the run summary
still lists that week's disagreements. A read of the same run or the same observation snapshot as
the last counted one changes nothing, so a re-dispatched run is never counted twice.

## Where a run starts, and what it may never lose

The newest queue lives on a carry branch until `main` holds it, because the re-dating PRs that
deliver it are sometimes closed or merged late. A run starts from the carry, unless `main`'s copy
was edited by another route (a reviewer's commit on a re-dating PR, a pull request of its own):
then the edits are merged onto the carry's queue, field by field, against the version of the carry
they were made to (`starting_queue`), and an entry resolved on `main` is taken whole from it. An edit that conflicts with the carry, or a copy the carry
never held a version of, stops the queue's part of the run rather than dropping either side. And
the file only grows: `history_problems` fails a copy that lost a run, lost a disagreement, or
changed a resolved one, against the copy it replaces.

## One entry per disagreement

An entry is one disagreement: a product, its recorded band and instrument, the route's instrument,
the route, and the direction (`up` when the route measures higher, `down` when lower). Its measured
band may move within that direction from week to week. When a run measures the product and the
entry's disagreement is not what it sees, the entry is resolved:

    measured_band_matched   the route measured the recorded level: on the recorded instrument for a
                           tier change, on its own instrument for a route disagreement
    recorded_band_changed   the recorded band or instrument changed, normally a person's re-band
    superseded             the route, its instrument or the direction changed; a new entry opens
                           when the new reading still disagrees
    product_ended          the product's service has ended, so it is no longer reconciled
    no_recorded_band       the product no longer records an adoption band

A run that measures nothing for the product leaves the entry open, and breaks its run of
consecutive sightings, because nothing was seen that week. So does a week no counted run covered:
two counted runs whose observations were materialized more than `MAX_WEEK_GAP_DAYS` apart are not
consecutive weeks.

## Status

The weekly reconciliation's thresholds are R-2026-12-07-b's defaults, to be calibrated:

    watching            a tier change below its threshold; recorded, no work item
    proposal_due        the route measured a higher band on `UPGRADE_RUNS` consecutive weeks: an
                        upgrade for a person to propose and merge
    investigation_due   the route measured a lower band on `DECLINE_RUNS` consecutive weeks: a
                        sustained decline for a person to investigate and decide
    coverage_question   the route measures a different instrument from the recorded one, which is
                        a question about measurement coverage, never evidence of a decline
    resolved            no longer observed, with the reason above

A due status, once reached, stays until the entry is resolved: a week the route measured nothing
does not withdraw a proposal or an investigation that is already owed. No status opens a pull
request, re-bands an axis or removes a date. The rules are in `docs/reference/adoption.md` and
`docs/reference/evidence-and-freshness.md`; how the file is carried from run to run is in
`docs/operations/deploy-evaluation.md`.

Usage:
    uv run python -m build.disagreement_queue update --read reconciliation.json \\
        --queue sources/snapshots/adoption_disagreements.yaml      # fold one run's read in
    uv run python -m build.disagreement_queue start --carry <sha>   # the queue a run starts from
    uv run python -m build.disagreement_queue check                 # the file's own invariants
    uv run python -m build.disagreement_queue check --base-ref origin/main   # and nothing lost
    uv run python -m build.disagreement_queue show                  # what is open and what is due
"""

from __future__ import annotations

import argparse
import datetime
import json
import subprocess
import sys
from collections.abc import Collection, Mapping
from pathlib import Path

import jsonschema
import yaml

from build.adoption_freshness import (
    BAND_MATCH,
    ROUTE_DISAGREEMENT,
    TIER_CHANGE,
    _as_date,
    binding_problems,
    verdict,
)
from build.proposals import CARRY_FILES, DISAGREEMENTS
from build.vocabulary import ended_products

ROOT = Path(__file__).resolve().parents[1]
QUEUE_PATH = Path("sources") / "snapshots" / "adoption_disagreements.yaml"
SCHEMA_PATH = ROOT / "docs" / "schemas" / "adoption_disagreements.schema.json"
VERSION = 1

#: R-2026-12-07-b's defaults: an upgrade is owed after this many consecutive weeks measuring a
#: higher band, and an investigation after this many measuring a lower one.
UPGRADE_RUNS = 2
DECLINE_RUNS = 8
#: Two counted runs further apart than this are not consecutive weeks. The observations
#: materialize weekly, so a gap past ten days means a week went uncounted.
MAX_WEEK_GAP_DAYS = 10

UP, DOWN = "up", "down"
WATCHING = "watching"
PROPOSAL_DUE = "proposal_due"
INVESTIGATION_DUE = "investigation_due"
COVERAGE_QUESTION = "coverage_question"
RESOLVED = "resolved"
STATUSES = (WATCHING, PROPOSAL_DUE, INVESTIGATION_DUE, COVERAGE_QUESTION, RESOLVED)

MATCHED = "measured_band_matched"
RECORDED_CHANGED = "recorded_band_changed"
SUPERSEDED = "superseded"
ENDED = "product_ended"
NO_BAND = "no_recorded_band"
RESOLUTIONS = (MATCHED, RECORDED_CHANGED, SUPERSEDED, ENDED, NO_BAND)

#: The fields that make a disagreement the same one from week to week. The recorded half and the
#: route's half are kept apart so a resolution can say which side moved.
RECORDED_KEY = ("recorded_level", "recorded_instrument_type")
MEASURED_KEY = ("kind", "direction", "measured_instrument_type", "route_id")

#: The order of an entry's fields in the file.
FIELDS = (
    "product_slug", "kind", "direction", "status",
    "recorded_level", "recorded_instrument_type",
    "measured_level", "measured_instrument_type", "route_id", "route_authority",
    "raw_value", "measurement_as_of",
    "first_seen", "last_seen", "runs_seen", "consecutive_runs", "due_since",
    "first_run_id", "last_run_id", "last_observation_snapshot_id",
    "resolved_on", "resolution",
)
RUN_FIELDS = ("run_id", "run_started_at", "observation_snapshot_id", "read_on")


def empty() -> dict:
    return {"version": VERSION, "runs": [], "disagreements": []}


def load(path: Path) -> dict:
    """The queue at `path`, or an empty one if there is no file yet."""
    if not path.exists() or not path.read_text().strip():
        return empty()
    return yaml.safe_load(path.read_text()) or empty()


def dump(doc: Mapping) -> str:
    """The queue as YAML: block style at the top, one line per run and per entry, so a week's diff
    shows one line for each disagreement that changed."""
    runs = [{k: run.get(k) for k in RUN_FIELDS} for run in doc.get("runs") or []]
    entries = [{k: entry.get(k) for k in FIELDS} for entry in doc.get("disagreements") or []]
    lines = [f"version: {doc.get('version', VERSION)}"]
    for name, items in (("runs", runs), ("disagreements", entries)):
        if not items:
            lines.append(f"{name}: []")
            continue
        lines.append(f"{name}:")
        for item in items:
            flow = yaml.safe_dump(item, default_flow_style=True, sort_keys=False, width=1 << 16,
                                  allow_unicode=True).strip()
            lines.append(f"- {flow}")
    return "\n".join(lines) + "\n"


def _number(value: object) -> object:
    """A raw value as a number where the JSON read carried it as a string (a Decimal)."""
    if isinstance(value, str):
        try:
            number = float(value)
        except ValueError:
            return value
        return int(number) if number.is_integer() else number
    return value


def _days(a: str | None, b: str | None) -> int | None:
    if not a or not b:
        return None
    return (datetime.date.fromisoformat(b[:10]) - datetime.date.fromisoformat(a[:10])).days


def _direction(row: Mapping) -> str:
    return UP if row["measured_level"] > row["recorded_level"] else DOWN


def _status(entry: Mapping) -> str:
    if entry.get("resolution"):
        return RESOLVED
    if entry["kind"] == ROUTE_DISAGREEMENT:
        return COVERAGE_QUESTION
    if entry.get("due_since"):
        return PROPOSAL_DUE if entry["direction"] == UP else INVESTIGATION_DUE
    return WATCHING


def _threshold(entry: Mapping) -> int | None:
    if entry["kind"] != TIER_CHANGE:
        return None
    return UPGRADE_RUNS if entry["direction"] == UP else DECLINE_RUNS


def _observed(row: Mapping) -> dict:
    """The fields one reconciliation row gives a disagreement it shows."""
    return {
        "kind": verdict(row),
        "direction": _direction(row),
        "recorded_level": row["recorded_level"],
        "recorded_instrument_type": row.get("recorded_instrument_type"),
        "measured_level": row["measured_level"],
        "measured_instrument_type": row.get("measured_instrument_type"),
        "route_id": row.get("route_id"),
        "route_authority": row.get("route_authority"),
        "raw_value": _number(row.get("raw_value")),
        "measurement_as_of": _as_date(row.get("measurement_as_of")),
    }


def _resolution(entry: Mapping, row: Mapping | None) -> str:
    """Why an open entry is no longer what the run sees for its product."""
    if row is None or row.get("recorded_level") is None:
        return NO_BAND
    if any(entry.get(k) != row.get(k) for k in RECORDED_KEY):
        return RECORDED_CHANGED
    if verdict(row) == BAND_MATCH:
        return MATCHED
    # Both levels present and equal, on different instruments: a route disagreement whose levels
    # came together is matched, and a tier change whose route moved to another instrument is not.
    if entry.get("measured_instrument_type") == row.get("measured_instrument_type"):
        return MATCHED
    return SUPERSEDED


def update(doc: Mapping, read: Mapping, ended: Collection[str] = (),
           now: datetime.datetime | None = None) -> tuple[dict, list[str]]:
    """Fold one reconciliation read into the queue. Returns the new queue and what changed.

    `read` is the document `build.adoption_freshness --json-out` writes: the binding, the
    snapshot and every reconciliation row of one read. `ended` names products whose service has
    ended. The input is not modified, and nothing outside the queue is.
    """
    out = {"version": VERSION,
           "runs": [dict(r) for r in doc.get("runs") or []],
           "disagreements": [dict(e) for e in doc.get("disagreements") or []]}
    binding = read.get("binding") or {}
    problems = binding_problems(binding, now)
    if problems:
        return out, [f"queue unchanged: {problems[0]}"]
    run_id = binding["run_id"]
    snapshot_id = (read.get("snapshot") or {}).get("observation_snapshot_id")
    last = out["runs"][-1] if out["runs"] else None
    if last and (last.get("run_id") == run_id or last.get("observation_snapshot_id") == snapshot_id):
        return out, [(f"queue unchanged: run {run_id} (snapshot {str(snapshot_id)[:12]}) is already "
                      f"recorded, so this read counts for nothing new")]
    started = str(binding.get("run_started_at") or "")
    today = _as_date(binding.get("read_at")) or _as_date(started)
    gap = _days(last.get("run_started_at"), started) if last else None
    previous = last.get("run_id") if last and gap is not None and gap <= MAX_WEEK_GAP_DAYS else None

    rows = {row["product_slug"]: row for row in read.get("rows") or []}
    open_by_product: dict[str, dict] = {}
    for entry in out["disagreements"]:
        if not entry.get("resolution"):
            open_by_product[entry["product_slug"]] = entry
    log: list[str] = []

    def resolve(entry: dict, why: str) -> None:
        entry["resolution"] = why
        entry["resolved_on"] = today
        entry["status"] = RESOLVED
        open_by_product.pop(entry["product_slug"], None)
        log.append(f"resolved   {entry['product_slug']} ({why})")

    for slug in sorted(set(rows) | set(open_by_product)):
        row = rows.get(slug)
        entry = open_by_product.get(slug)
        if slug in ended:
            if entry:
                resolve(entry, ENDED)
            continue
        disagrees = row is not None and verdict(row) in (TIER_CHANGE, ROUTE_DISAGREEMENT)
        if entry and not disagrees:
            unmeasured = (row is not None and row.get("measured_level") is None
                          and all(entry.get(k) == row.get(k) for k in RECORDED_KEY))
            if unmeasured:
                entry["consecutive_runs"] = 0          # measured nothing: open, but the run is broken
                continue
            resolve(entry, _resolution(entry, row))
            continue
        if not disagrees:
            continue
        seen = _observed(row)
        if entry and any(entry.get(k) != seen[k] for k in RECORDED_KEY + MEASURED_KEY):
            resolve(entry, RECORDED_CHANGED if any(entry.get(k) != seen[k] for k in RECORDED_KEY)
                    else SUPERSEDED)
            entry = None
        if entry is None:
            entry = {"product_slug": slug, **seen, "first_seen": today, "runs_seen": 0,
                     "consecutive_runs": 0, "due_since": None, "first_run_id": run_id,
                     "resolved_on": None, "resolution": None}
            out["disagreements"].append(entry)
            open_by_product[slug] = entry
            log.append(f"opened     {slug} {seen['kind']} {seen['direction']} "
                       f"(recorded {seen['recorded_level']}, measured {seen['measured_level']})")
        entry.update(seen)
        consecutive = entry.get("last_run_id") == previous and previous is not None
        entry["consecutive_runs"] = (entry.get("consecutive_runs") or 0) + 1 if consecutive else 1
        entry["runs_seen"] = (entry.get("runs_seen") or 0) + 1
        entry["last_seen"] = today
        entry["last_run_id"] = run_id
        entry["last_observation_snapshot_id"] = snapshot_id
        threshold = _threshold(entry)
        if threshold and not entry.get("due_since") and entry["consecutive_runs"] >= threshold:
            entry["due_since"] = today
            log.append(f"due        {slug} {_status(entry)} after {entry['consecutive_runs']} "
                       f"consecutive weeks")
        entry["status"] = _status(entry)

    out["runs"].append({"run_id": run_id, "run_started_at": started or None,
                        "observation_snapshot_id": snapshot_id, "read_on": today})
    out["disagreements"].sort(key=lambda e: (e["product_slug"], e["first_seen"], e["first_run_id"]))
    return out, log


def problems(doc: object) -> list[str]:
    """What is wrong with a queue file: its schema, then the invariants a schema cannot state."""
    schema = json.loads(SCHEMA_PATH.read_text())
    errors = [f"schema: {'/'.join(str(p) for p in e.absolute_path) or '(top)'}: {e.message}"
              for e in sorted(jsonschema.Draft202012Validator(schema).iter_errors(doc),
                              key=lambda e: list(e.absolute_path))]
    if errors or not isinstance(doc, Mapping):
        return errors
    run_ids = [run["run_id"] for run in doc["runs"]]
    if len(set(run_ids)) != len(run_ids):
        errors.append("runs: a run is recorded twice")
    open_products: set[str] = set()
    for i, entry in enumerate(doc["disagreements"]):
        where = f"disagreements[{i}] {entry['product_slug']}"
        resolved = entry["resolution"] is not None
        if resolved != (entry["resolved_on"] is not None):
            errors.append(f"{where}: resolution and resolved_on are set together or not at all")
        if entry["status"] != _status(entry):
            errors.append(f"{where}: status {entry['status']} does not follow from the entry, "
                          f"which reads as {_status(entry)}")
        if not resolved:
            if entry["product_slug"] in open_products:
                errors.append(f"{where}: a product has one open disagreement at a time")
            open_products.add(entry["product_slug"])
        if entry["first_seen"] > entry["last_seen"]:
            errors.append(f"{where}: first_seen is after last_seen")
        if resolved and entry["resolved_on"] < entry["last_seen"]:
            errors.append(f"{where}: resolved before it was last seen")
        if entry["consecutive_runs"] > entry["runs_seen"]:
            errors.append(f"{where}: more consecutive runs than runs seen")
        if entry["due_since"] is not None:
            if _threshold(entry) is None:
                errors.append(f"{where}: only a tier change comes due")
            elif not entry["first_seen"] <= entry["due_since"] <= entry["last_seen"]:
                errors.append(f"{where}: due_since lies outside the dates it was seen")
            elif entry["runs_seen"] < (_threshold(entry) or 0):
                errors.append(f"{where}: due after fewer runs than its threshold")
        moved = entry["measured_level"] - entry["recorded_level"]
        if moved == 0 or (moved > 0) != (entry["direction"] == UP):
            errors.append(f"{where}: direction {entry['direction']} does not match recorded "
                          f"{entry['recorded_level']} and measured {entry['measured_level']}")
        if entry["kind"] == TIER_CHANGE and entry["recorded_instrument_type"] != entry["measured_instrument_type"]:
            errors.append(f"{where}: a tier change is measured on the recorded instrument")
        for field in ("first_run_id", "last_run_id"):
            if entry[field] not in run_ids:
                errors.append(f"{where}: {field} names a run the queue does not record")
    return errors


def render(doc: Mapping) -> str:
    """What is open, by status, and every entry that is due, for the run summary."""
    entries = doc.get("disagreements") or []
    counts = {status: sum(e.get("status") == status for e in entries) for status in STATUSES}
    lines = ["  ".join(f"{status} {counts[status]}" for status in STATUSES)]
    due = [e for e in entries if e.get("status") in (PROPOSAL_DUE, INVESTIGATION_DUE)]
    for entry in sorted(due, key=lambda e: (e["status"], e["product_slug"])):
        lines.append(
            f"{entry['status']:<18} {entry['product_slug']:<34} recorded {entry['recorded_level']} "
            f"measured {entry['measured_level']} on {entry['route_id']}, since {entry['first_seen']} "
            f"({entry['consecutive_runs']} consecutive weeks)")
    if not due:
        lines.append("nothing due")
    return "\n".join(lines)


def _key(entry: Mapping) -> tuple:
    """What names one disagreement for good: its product, when it opened, and the run that opened it."""
    return (entry.get("product_slug"), entry.get("first_seen"), entry.get("first_run_id"))


def _label(key: tuple) -> str:
    return f"{key[0]} (first seen {key[1]})"


def history_problems(base: object, new: object) -> list[str]:
    """What `new` lost of `base`: the queue only grows. Every run `base` records is still the first of
    `new`'s, in order; every disagreement it records is still there; and every resolved one is
    exactly as it was. An open entry may change, because the next counted run moves it."""
    if not isinstance(base, Mapping) or not isinstance(new, Mapping):
        return []
    errors = []
    old_runs, new_runs = list(base.get("runs") or []), list(new.get("runs") or [])
    if new_runs[:len(old_runs)] != old_runs:
        errors.append("runs: the base's runs are not the first runs here, unchanged and in order; "
                      "a run once recorded is never removed or rewritten")
    kept = {_key(e): e for e in new.get("disagreements") or []}
    for entry in base.get("disagreements") or []:
        key = _key(entry)
        if key not in kept:
            errors.append(f"{_label(key)}: removed; a disagreement is marked resolved, never deleted")
        elif entry.get("resolution") and dict(kept[key]) != dict(entry):
            errors.append(f"{_label(key)}: a resolved disagreement changed; its record is kept as it was")
    return errors


def merge_edits(base: Mapping, edited: Mapping, current: Mapping) -> tuple[dict, list[str], list[str]]:
    """`current` with the edits that turned `base` into `edited` applied: a three-way merge, field
    by field. Returns the merged queue, the edits applied, and the conflicts (a field both sides
    changed to different values, a removed entry, a rewritten run). Used when `main`'s copy of the
    queue was edited by a route other than the weekly run, so the carry, which is newer, does not
    silently undo it."""
    applied: list[str] = []
    conflicts: list[str] = []
    if list(edited.get("runs") or []) != list(base.get("runs") or []):
        conflicts.append("runs: main's copy changed the runs it records")
    before = {_key(e): e for e in base.get("disagreements") or []}
    after = {_key(e): e for e in edited.get("disagreements") or []}
    out = {_key(e): dict(e) for e in current.get("disagreements") or []}
    for key in before.keys() - after.keys():
        conflicts.append(f"{_label(key)}: main's copy removed it; a disagreement is never deleted")
    for key, entry in after.items():
        was = before.get(key)
        if entry.get("resolution") or (was is not None and was.get("resolution")):
            # Resolved on main: main's record wins whole, as the history gate against main requires.
            # Sightings the carry recorded after it are not lost from the runs list, and a run that
            # still sees the disagreement opens a new entry, as any resolved entry's would.
            if key in out and out[key] != dict(entry):
                applied.append(f"{_label(key)}: taken whole from main, which resolved it as "
                               f"{entry.get('resolution')!r}" + _replaced(out[key], entry))
            elif key not in out:
                applied.append(f"{_label(key)}: added on main, resolved")
            out[key] = dict(entry)
            continue
        if was is None:
            if key not in out:
                out[key] = dict(entry)
                applied.append(f"{_label(key)}: added on main")
            elif out[key] != dict(entry):
                conflicts.append(f"{_label(key)}: added on main, and differently on the carry")
            continue
        if key not in out:
            conflicts.append(f"{_label(key)}: on main but no longer on the carry")
            continue
        for field in sorted(set(entry) | set(was)):
            if entry.get(field) == was.get(field):
                continue
            now = out[key].get(field)
            if now in (was.get(field), entry.get(field)):
                out[key][field] = entry.get(field)
                applied.append(f"{_label(key)}: {field} {was.get(field)!r} -> {entry.get(field)!r}")
            else:
                conflicts.append(f"{_label(key)}: {field} was set to {entry.get(field)!r} on main "
                                 f"and to {now!r} on the carry")
    merged = {"version": VERSION, "runs": [dict(r) for r in current.get("runs") or []],
              "disagreements": sorted(out.values(), key=lambda e: tuple(str(k) for k in _key(e)))}
    return merged, applied, conflicts


def _replaced(carry_entry: Mapping, main_entry: Mapping) -> str:
    """What the carry's own record of an entry said, where main's resolved record replaces it."""
    fields = [f for f in ("status", "last_seen", "runs_seen", "consecutive_runs", "resolution")
              if carry_entry.get(f) != main_entry.get(f)]
    if not fields:
        return ""
    return "; the carry had " + ", ".join(f"{f} {carry_entry.get(f)!r}" for f in fields)


class StartError(Exception):
    """Why a run cannot start the queue without dropping one side, or reading the wrong one."""


def _git(root: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False)


def _show(root: Path, ref: str, path: str) -> str | None:
    """A file's text at a ref, or `None` when the ref is a commit here that holds no such file.
    A ref that is not a commit here (unfetched, misspelled) raises `StartError`: reading it as "no
    file" would let a check pass, or a run start, against nothing."""
    if _git(root, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}").returncode != 0:
        raise StartError(f"{ref} is not a commit in this clone; fetch it before comparing against it")
    listed = _git(root, "ls-tree", "--name-only", ref, "--", path)
    if listed.returncode != 0:
        raise StartError(f"could not list {path} at {ref}: {listed.stderr.strip()}")
    if not listed.stdout.strip():
        return None
    done = _git(root, "show", f"{ref}:{path}")
    if done.returncode != 0:
        raise StartError(f"could not read {path} at {ref}: {done.stderr.strip()}")
    return done.stdout


def _differences(a: Mapping, b: Mapping) -> int:
    left = {_key(e): e for e in a.get("disagreements") or []}
    right = {_key(e): e for e in b.get("disagreements") or []}
    count = len(left.keys() ^ right.keys())
    for key in left.keys() & right.keys():
        count += sum(left[key].get(f) != right[key].get(f) for f in FIELDS)
    return count




def starting_queue(root: Path, carry_sha: str, main_ref: str) -> tuple[dict | None, list[str]]:
    """The queue this week's run starts from, and what it did to get there.

    With no carry branch it is `main`'s copy (or none). With one, it is the carry's, which is newer
    whenever a re-dating PR has not merged, unless `main`'s copy was edited by another route: a
    reviewer's commit on a re-dating PR, or a pull request of its own. Then `main`'s copy is not one
    the carry ever held, and its edits are merged onto the carry's queue against the version of
    the carry it was edited from (the one recording the same runs, closest to it). An edit that
    conflicts with the carry, a removed entry, or a copy that matches no version of the carry raises
    `StartError`, because going on would silently drop one side.
    """
    main_text = _show(root, main_ref, str(QUEUE_PATH))
    main_doc = yaml.safe_load(main_text) if main_text and main_text.strip() else None
    if not carry_sha:
        return main_doc, ["no carry branch: starting from main's copy" if main_doc
                          else "no carry branch and no queue on main: starting empty"]
    carry_file = CARRY_FILES[DISAGREEMENTS]
    carry_text = _show(root, carry_sha, carry_file)
    if carry_text is None:
        raise StartError(f"the carry branch's head {carry_sha[:12]} holds no {carry_file}")
    try:
        carry_doc = yaml.safe_load(carry_text)
    except yaml.YAMLError as exc:
        raise StartError(f"the carry branch's {carry_file} at {carry_sha[:12]} is not YAML: {exc}") from exc
    bad = problems(carry_doc)
    if bad:
        raise StartError(f"the carry branch's {carry_file} at {carry_sha[:12]} fails its checks: "
                         + "; ".join(bad[:5]))
    if main_doc is None or main_text == carry_text:
        return carry_doc, [f"starting from the carry branch at {carry_sha[:12]}"]
    commits = _git(root, "rev-list", carry_sha).stdout.split()
    versions = [t for t in (_show(root, c, carry_file) for c in commits) if t is not None]
    if main_text in versions:
        return carry_doc, [(f"starting from the carry branch at {carry_sha[:12]}; main holds an "
                            f"earlier version of it")]
    runs = [r.get("run_id") for r in main_doc.get("runs") or []]
    candidates = [yaml.safe_load(t) for t in versions]
    candidates = [d for d in candidates
                  if [r.get("run_id") for r in d.get("runs") or []] == runs]
    if not candidates:
        raise StartError(
            "main's copy of the queue was edited and matches no version of the carry branch: no "
            "version records the same runs, so its edits cannot be told from the carry's newer "
            "weeks. Apply the edit to the carry branch's file and push it there, then make main's "
            "copy the same (docs/operations/deploy-evaluation.md, \"The persistent disagreement "
            "queue\")")
    base = min(candidates, key=lambda d: _differences(d, main_doc))
    merged, applied, conflicts = merge_edits(base, main_doc, carry_doc)
    if conflicts:
        raise StartError("main's copy of the queue was edited, and the edits cannot be merged onto "
                         "the carry branch's newer queue: " + "; ".join(conflicts[:10]))
    bad = problems(json.loads(json.dumps(merged)))
    if bad:
        raise StartError("main's edits, merged onto the carry branch's queue, break its checks: "
                         + "; ".join(bad[:5]))
    return merged, [(f"starting from the carry branch at {carry_sha[:12]}, with "
                     f"{len(applied)} edit(s) made on main applied:")] + [f"  {a}" for a in applied]


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    update_p = sub.add_parser("update", help="fold one reconciliation read into the queue")
    update_p.add_argument("--read", type=Path, required=True,
                          help="the --json-out document of build.adoption_freshness")
    update_p.add_argument("--queue", type=Path, default=None,
                          help=f"the queue file, read and rewritten (default {QUEUE_PATH})")
    start_p = sub.add_parser(
        "start", help="write the queue this run starts from: the carry's, with main's edits merged")
    start_p.add_argument("--carry", default="", help="the carry branch's head (empty: none)")
    start_p.add_argument("--main-ref", default="origin/main")
    start_p.add_argument("--queue", type=Path, default=None)
    check_p = sub.add_parser("check", help="exit 1 if the queue file breaks its schema or invariants")
    check_p.add_argument("--queue", type=Path, default=None)
    check_p.add_argument("--base-ref", default=None,
                         help="also fail if the file lost anything this ref's copy records")
    show_p = sub.add_parser("show", help="print what is open and what is due")
    show_p.add_argument("--queue", type=Path, default=None)
    args = parser.parse_args(argv)
    base = root or ROOT
    path = args.queue or base / QUEUE_PATH

    if args.command == "update":
        read = json.loads(args.read.read_text())
        doc, log = update(load(path), read, ended_products(base))
        bad = problems(json.loads(json.dumps(doc)))
        if bad:
            for line in bad:
                print(f"ERROR: {line}")
            return 1
        text = dump(doc)
        if not path.exists() and doc == empty():
            print("\n".join(log))
            print("no queue anywhere and nothing to record: no file written")
            return 0
        if not path.exists() or path.read_text() != text:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        print("\n".join(log) if log else "no disagreement opened, moved or resolved")
        print(render(doc))
        return 0
    if args.command == "start":
        try:
            doc, log = starting_queue(base, args.carry, args.main_ref)
        except StartError as exc:
            print(f"ERROR: {exc}")
            return 1
        print("\n".join(log))
        if doc is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(dump(doc))
        return 0
    doc = load(path)
    if args.command == "check":
        bad = problems(doc) if path.exists() else []
        if args.base_ref:
            try:
                text = _show(base, args.base_ref, str(QUEUE_PATH))
            except StartError as exc:
                text, bad = None, [*bad, str(exc)]
            if text and text.strip() and not path.exists():
                bad.append(f"against {args.base_ref}: the queue file was deleted; {args.base_ref} "
                           "has it, and a disagreement is marked resolved, never deleted")
            elif text and text.strip():
                bad += [f"against {args.base_ref}: {line}"
                        for line in history_problems(yaml.safe_load(text), doc)]
        for line in bad:
            print(f"ERROR: {line}")
        print(f"{path}: {len(bad)} problem(s)")
        return 1 if bad else 0
    print(render(doc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
