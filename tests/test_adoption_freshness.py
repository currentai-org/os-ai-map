"""Adoption's date comes from the measurement that earned it, and a disagreement earns nothing.

The safety property the whole mechanism rests on is negative: a run that measures a different
band from the one recorded must leave the stored date exactly where it is. It is asserted here
three ways — the planner does not emit a change for it, the writer refuses one if handed it, and
the file on disk is unchanged after a run that queued the product. A date that moved on a
disagreement would be a freshness claim made by the very run that failed to confirm it.

The second property is that a match is not an agreement. A measurement read from a table nobody
can attribute to a run proves nothing about whether a collector ran, so an unbound read dates
nothing at all and still emits its queue. These pin the three ways a read fails to bind.

The third is that a match on part of what the record sums is not an agreement either. A route
sums one artifact kind, so a record whose figure sums PyPI and npm can share the PyPI route's band
while the route read only part of it (ezkl and supermemory, #1217; R-2026-10-16-a). These pin
which channels a record sums (cited counts endpoints of artifacts the product declares as shipping
channels), that a channel the route does not sum or the snapshot did not observe declines the
match, and that a record the route covers still dates.

The gate half is the other side of the same rule. A derived date is supported by the observation
rather than by a citation, so these also pin what makes a derivation unusable: a date that is not
the observation's, a snapshot nothing recorded, a window the date falls outside, a route the
tables do not compile, a level the score no longer carries, a measurement the ledger does not
record, and the field appearing on an axis that does not derive.
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path

import pytest
import yaml

from build import adoption_freshness as af
from build.check_redate import axis_violations
from build.check_verification import invariant
from build.observation_snapshot import load_ledger, observed_window, record_snapshot
from build.read_binding import bound_read

SNAPSHOT = "a" * 64
OTHER_SNAPSHOT = "b" * 64
RUN = "980a87f1-3274-408e-928e-70eee35dd8a2"

#: The clock every test in this module runs against, pinned two days after `BOUND`'s
#: materialization. The binding age check reads the real clock otherwise, which would make every
#: fixture below start failing on a wall-clock date rather than on a code change.
NOW = datetime.datetime(2026, 9, 22, tzinfo=datetime.timezone.utc)


@pytest.fixture(autouse=True)
def _pin_the_clock(monkeypatch):
    monkeypatch.setattr(af, "_utcnow", lambda: NOW)
ROUTE = "pypi.downloads_30d"
_UTC = datetime.timezone.utc

#: A read that named one materialization at both ends of its bracket.
BOUND = {
    "binding_status": "bound",
    "model": "observations.product_adoption_current",
    "model_id": "model-1",
    "materialization_id": "mat-1",
    "run_id": RUN,
    "materialized_at": "2026-09-20T03:30:26Z",
    "read_at": "2026-09-20T05:00:00+00:00",
    "run_trigger_type": "SCHEDULED",
    "run_status": "SUCCESS",
    "run_started_at": "2026-09-20T03:30:16Z",
}
#: A read that straddled a refresh: two materializations, so neither one served the rows.
UNSTABLE = {
    "binding_status": "unstable",
    "model": "observations.product_adoption_current",
    "materialization_id_before": "mat-1",
    "materialization_id_after": "mat-2",
}

LEDGER = {
    SNAPSHOT: {
        "observed_from": "2026-08-16",
        "observed_to": "2026-08-24",
        "source_runs": {
            RUN: {
                "trigger_type": "SCHEDULED",
                "status": "SUCCESS",
                "started_at": "2026-09-20T03:30:16Z",
            }
        },
        "agreements": {
            "widget": {
                "source_run_id": RUN,
                "route_id": ROUTE,
                "measured_level": 3,
                "measurement_as_of": "2026-08-20",
            }
        },
    }
}


def _row(
    slug="widget",
    recorded=3,
    measured=3,
    recorded_instrument="usage_volume",
    measured_instrument="usage_volume",
    route=ROUTE,
    as_of="2026-08-20",
):
    """One reconciliation row, with `delta` computed the way the reconciliation computes it."""
    comparable = (
        measured is not None
        and recorded is not None
        and measured_instrument == recorded_instrument
    )
    return {
        "product_slug": slug,
        "category_slug": "cat",
        "route_id": route,
        "recorded_level": recorded,
        "recorded_instrument_type": recorded_instrument,
        "measured_level": measured,
        "measured_instrument_type": measured_instrument if measured is not None else None,
        "channel": "pypi",
        "raw_value": 1234,
        "measurement_as_of": datetime.datetime.fromisoformat(as_of).replace(tzinfo=_UTC),
        "route_authority": "authoritative",
        "delta": (measured - recorded) if comparable else None,
        "observation_snapshot_id": SNAPSHOT,
        "status": "source_unavailable",
    }


def _corpus(tmp_path: Path, blocks: dict[str, dict]) -> Path:
    (tmp_path / "sources" / "scores").mkdir(parents=True)
    for slug, adoption in blocks.items():
        (tmp_path / "sources" / "scores" / f"{slug}.yaml").write_text(
            yaml.safe_dump(
                {
                    "product": slug,
                    "openness": {"score": 5, "class": "open_source", "sources": []},
                    "adoption": {"level": 3, "signal_type": "usage_volume", **adoption},
                    "capability": {"score": 3, "basis": "feature_matrix", "sources": []},
                }
            )
        )
    return tmp_path


def _adoption(root: Path, slug: str) -> dict:
    return yaml.safe_load((root / "sources" / "scores" / f"{slug}.yaml").read_text())["adoption"]


# ── what a run earns ────────────────────────────────────────────────────────────────────────


def test_a_star_match_is_not_dated_while_a_package_contradicts_the_note(tmp_path):
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": [],
                                         "signal_type": "stars_fallback"}})
    found = {"widget": ["pypi:widget"]}
    changes, declined = af.plan([_row()], BOUND, root=root, contradicted=found)
    assert changes == []
    assert "pypi:widget exists" in declined[0]
    changes, _ = af.plan([_row()], BOUND, root=root, contradicted={"other": ["pypi:other"]})
    assert [c.product_slug for c in changes] == ["widget"]


def test_a_bound_match_takes_the_observation_date(tmp_path):
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    changes, _ = af.plan([_row()], BOUND, root=root)
    assert [(c.product_slug, c.was, c.now) for c in changes] == [
        ("widget", "2026-08-01", "2026-08-20")
    ]
    af.apply(changes, root=root)
    block = _adoption(root, "widget")
    assert block["last_verified"] == "2026-08-20"
    assert block["derived_from"] == {
        "observation_snapshot_id": SNAPSHOT,
        "source_run_id": RUN,
        "route_id": ROUTE,
        "measured_level": 3,
        "measurement_as_of": "2026-08-20",
        "raw_value": 1234,
    }


def test_the_writer_writes_the_date_and_its_derivation_and_nothing_else(tmp_path):
    """A run confirms a band and never sets one: only a person moves `level` (adoption.md). So the
    score after a write differs from the one before in the adoption date and its `derived_from`
    alone, and the level a person recorded is the level it still records."""
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    path = root / "sources" / "scores" / "widget.yaml"
    before = yaml.safe_load(path.read_text())
    changes, _ = af.plan([_row()], BOUND, root=root)
    assert af.apply(changes, root=root) == 1
    after = yaml.safe_load(path.read_text())
    assert after["adoption"]["last_verified"] == "2026-08-20"
    for document in (before, after):
        document["adoption"].pop("last_verified", None)
        document["adoption"].pop(af.DERIVATION_FIELD, None)
    assert after == before


def test_the_date_is_the_observation_not_the_run(tmp_path):
    """The run executes today; the figure it read was observed in August."""
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    changes, _ = af.plan([_row(as_of="2026-08-20")], BOUND, root=root)
    af.apply(changes, root=root)
    assert _adoption(root, "widget")["last_verified"] == "2026-08-20"
    assert _adoption(root, "widget")["last_verified"] != datetime.date.today().isoformat()


def test_the_date_is_not_an_accessed_date(tmp_path):
    """A citation read after the observation does not lend its date to the axis."""
    root = _corpus(
        tmp_path,
        {"widget": {"last_verified": "2026-08-01",
                    "sources": [{"url": "https://pypistats.org/api/packages/w/recent",
                                 "accessed": "2026-09-17"}]}},
    )
    changes, _ = af.plan([_row(as_of="2026-08-20")], BOUND, root=root)
    af.apply(changes, root=root)
    assert _adoption(root, "widget")["last_verified"] == "2026-08-20"


def test_a_stored_date_is_never_moved_backwards(tmp_path):
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-09-10", "sources": []}})
    changes, declined = af.plan([_row(as_of="2026-08-20")], BOUND, root=root)
    assert changes == []
    assert any("newer than the observation" in line for line in declined)
    assert _adoption(root, "widget")["last_verified"] == "2026-09-10"


def test_an_unchanged_derivation_is_not_rewritten(tmp_path):
    root = _corpus(
        tmp_path,
        {"widget": {"last_verified": "2026-08-20",
                    "derived_from": af.derivation(_row(), BOUND),
                    "sources": []}},
    )
    changes, _ = af.plan([_row(as_of="2026-08-20")], BOUND, root=root)
    assert changes == []


def test_a_later_run_over_the_same_observations_rewrites_nothing(tmp_path):
    """Same snapshot, same band, a new materialization: the date is already the right date."""
    root = _corpus(
        tmp_path,
        {"widget": {"last_verified": "2026-08-20",
                    "derived_from": af.derivation(_row(), {**BOUND, "run_id": "an-older-run"}),
                    "sources": []}},
    )
    changes, _ = af.plan([_row(as_of="2026-08-20")], BOUND, root=root)
    assert changes == []
    assert _adoption(root, "widget")["derived_from"]["source_run_id"] == "an-older-run"


def test_a_derivation_without_its_count_is_rewritten_once_to_carry_it(tmp_path):
    """Derivations written before `raw_value` was recorded pick it up on the next agreeing run,
    so the published page can show the count; after that the same measurement rewrites nothing."""
    older = {k: v for k, v in af.derivation(_row(), BOUND).items() if k != "raw_value"}
    root = _corpus(
        tmp_path,
        {"widget": {"last_verified": "2026-08-20", "derived_from": older, "sources": []}},
    )
    changes, _ = af.plan([_row(as_of="2026-08-20")], BOUND, root=root)
    assert [c.product_slug for c in changes] == ["widget"]
    af.apply(changes, root=root)
    assert _adoption(root, "widget")["derived_from"]["raw_value"] == 1234
    again, _ = af.plan([_row(as_of="2026-08-20")], BOUND, root=root)
    assert again == []


# ── a match is not an agreement without a run ───────────────────────────────────────────────


def test_an_unbound_read_dates_nothing(tmp_path):
    """The frozen baseline names no run, so the same match that would date an axis does not."""
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    changes, declined = af.plan([_row()], af.BASELINE_BINDING, root=root)
    assert changes == []
    assert any("not an agreement" in line for line in declined)
    assert any("records no source run" in line for line in declined)
    assert _adoption(root, "widget")["last_verified"] == "2026-08-01"
    assert "derived_from" not in _adoption(root, "widget")


def test_an_unbound_read_still_emits_the_queue():
    """The comparison is worth running unbound — the queue is what it is for."""
    rows = [_row(recorded=3, measured=5), _row(slug="gadget")]
    assert af.plan(rows, af.BASELINE_BINDING)[0] == []
    entries = af.queue(rows)
    assert [e["product_slug"] for e in entries] == ["widget"]


def test_a_refresh_landing_mid_read_dates_nothing(tmp_path):
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    changes, declined = af.plan([_row()], UNSTABLE, root=root)
    assert changes == []
    assert any("mid-read" in line for line in declined)


def test_a_missing_binding_is_not_a_binding():
    assert af.binding_problems(None)
    assert af.binding_problems({})
    assert af.binding_problems({"binding_status": "bound", "model": "m"})
    assert af.binding_problems({"binding_status": "who-knows"})
    assert af.binding_problems(BOUND) == []


def test_a_materialization_older_than_the_window_dates_nothing(tmp_path):
    """A SUCCESS/SCHEDULED run stays SUCCESS/SCHEDULED forever, so trigger and status alone
    cannot tell this cycle's measurement from one that stopped happening months ago. Without the
    age check a stalled refresh reads exactly like a healthy one that found no change, and keeps
    earning dates off a table nobody rebuilt.
    """
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    stale = {**BOUND, "materialized_at": "2026-06-01T03:30:26Z"}

    problems = af.binding_problems(stale, NOW)
    assert problems and str(af.MAX_BINDING_AGE_DAYS) in problems[0]

    changes, declined = af.plan([_row(as_of="2026-08-20")], stale, root=root)
    assert changes == []
    assert declined
    assert _adoption(root, "widget")["last_verified"] == "2026-08-01"


def test_a_binding_that_cannot_say_when_it_was_built_dates_nothing():
    """Refused rather than waved through. A binding with no `materialized_at` cannot show it is
    current, and treating an absent timestamp as acceptable is how an age check comes to pass on
    everything it is meant to catch.
    """
    undated = {k: v for k, v in BOUND.items() if k != "materialized_at"}
    problems = af.binding_problems(undated, NOW)
    assert problems and "cannot be checked" in problems[0]

    unparseable = {**BOUND, "materialized_at": "last Tuesday"}
    assert af.binding_problems(unparseable, NOW)


def test_the_age_check_passes_a_fresh_materialization():
    """The boundary in the direction that matters: a read inside the window is not refused, so
    the gate cannot pass its own tests by rejecting everything.
    """
    assert af.binding_problems(BOUND, NOW) == []
    edge = {**BOUND, "materialized_at": "2026-09-09T03:30:26Z"}  # 13 days before NOW
    assert af.binding_problems(edge, NOW) == []


def test_a_table_a_person_refreshed_dates_nothing_and_still_queues(tmp_path):
    """A MANUAL run is somebody pressing refresh, and adoption's date is not supposed to be that.

    The whole point of moving adoption's freshness onto the weekly cadence is that the date stops
    being a person's act. A bound read of a table a person materialized is still a bound read —
    the rows are attributable — so this is not a gap in the binding; it is the cadence rule, and
    it is the reason a cron that never fires cannot quietly produce dates by hand instead.
    """
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    manual = {**BOUND, "run_trigger_type": "MANUAL"}
    problems = af.binding_problems(manual)
    assert problems and "MANUAL" in problems[0]

    changes, declined = af.plan([_row(as_of="2026-08-20")], manual, root=root)
    assert changes == []
    assert any("weekly cadence" in line for line in declined)
    assert _adoption(root, "widget")["last_verified"] == "2026-08-01"
    # The comparison is still worth having: the queue is what the week produces either way.
    assert af.queue([_row(recorded=3, measured=5)])[0]["product_slug"] == "widget"


def test_a_run_that_has_not_succeeded_dates_nothing():
    """A materialization exists mid-run too, and a run still going has measured nothing yet."""
    for status in ("RUNNING", "FAILED"):
        problems = af.binding_problems({**BOUND, "run_status": status})
        assert problems and status in problems[0]


def test_a_bound_read_carries_the_trigger_of_the_run_that_served_it(monkeypatch):
    """The trigger comes from the control plane, not from the caller's assumption about it."""
    monkeypatch.setenv("OSO_API_KEY", "test")
    scheduled = bound_read(lambda: [{"product_slug": "widget"}],
                           graphql=_graphql("mat-1", "mat-1"))
    assert scheduled.binding["run_trigger_type"] == "SCHEDULED"
    assert af.binding_problems({**scheduled.binding, "read_at": "2026-09-20T05:00:00+00:00"}) == []

    by_hand = bound_read(lambda: [{"product_slug": "widget"}],
                         graphql=_graphql("mat-1", "mat-1", trigger="MANUAL"))
    assert by_hand.binding["run_trigger_type"] == "MANUAL"
    assert af.binding_problems({**by_hand.binding, "read_at": "2026-09-20T05:00:00+00:00"})


def test_a_stored_date_whose_run_was_not_the_scheduled_one_fails_the_gate():
    """Months later the control plane may no longer answer for the run, so the ledger does.

    Three states are distinguished, because they are different faults: a ledger that records
    nothing about the run (a date nobody can classify), a run it records as MANUAL (a person's
    date), and a run it records as unsuccessful.
    """
    block = {
        "level": 3,
        "last_verified": "2026-08-20",
        "derived_from": af.derivation(_row(), BOUND),
    }
    assert af.derivation_problems("widget", block, LEDGER, {ROUTE}) == []

    entry = dict(LEDGER[SNAPSHOT])
    nothing_recorded = {SNAPSHOT: {k: v for k, v in entry.items() if k != "source_runs"}}
    assert any("records nothing about run" in problem
               for problem in af.derivation_problems("widget", block, nothing_recorded, {ROUTE}))

    by_hand = {SNAPSHOT: {**entry, "source_runs": {
        RUN: {"trigger_type": "MANUAL", "status": "SUCCESS", "started_at": "2026-09-20T03:30:16Z"}}}}
    assert any("weekly cadence" in problem
               for problem in af.derivation_problems("widget", block, by_hand, {ROUTE}))

    failed = {SNAPSHOT: {**entry, "source_runs": {
        RUN: {"trigger_type": "SCHEDULED", "status": "FAILED", "started_at": "2026-09-20T03:30:16Z"}}}}
    assert any("did not succeed" in problem
               for problem in af.derivation_problems("widget", block, failed, {ROUTE}))


def test_the_ledger_keeps_the_trigger_of_every_run_that_ever_dated_a_product(tmp_path):
    """A later run must not erase the run an older agreement still points at."""
    from build.observation_snapshot import load_ledger, record_snapshot

    path = tmp_path / "observation_snapshots.yaml"
    record = {"observation_snapshot_id": SNAPSHOT, "observation_content_digest": "d" * 64,
              "canonicalization_version": 1, "row_count": 2,
              "observed_from": "2026-08-16", "observed_to": "2026-08-24"}
    first = {"run-a": {"trigger_type": "SCHEDULED", "status": "SUCCESS",
                       "started_at": "2026-09-13T03:30:16Z"}}
    second = {"run-b": {"trigger_type": "SCHEDULED", "status": "SUCCESS",
                        "started_at": "2026-09-20T03:30:16Z"}}
    record_snapshot(record, agreements={"widget": {"source_run_id": "run-a"}},
                    source_runs=first, path=path)
    record_snapshot(record, agreements={"gadget": {"source_run_id": "run-b"}},
                    source_runs=second, path=path)
    runs = load_ledger(path)[SNAPSHOT]["source_runs"]
    assert set(runs) == {"run-a", "run-b"}


def test_the_writer_refuses_a_date_with_no_source_run(tmp_path):
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    forged = af.Change(
        "widget", "2026-08-01", "2026-08-20",
        {k: v for k, v in af.derivation(_row(), BOUND).items() if k != "source_run_id"},
    )
    with pytest.raises(ValueError, match="no source run behind it"):
        af.apply([forged], root=root)
    assert _adoption(root, "widget")["last_verified"] == "2026-08-01"


def _graphql(*materialization_ids, trigger="SCHEDULED", status="SUCCESS"):
    """A control plane that names these materializations, one per call, in order.

    It answers the run query too, since a bound bracket looks the run up to learn how it was
    started; `trigger` and `status` are what it reports for every run it is asked about.
    """
    calls = iter(materialization_ids)

    def graphql(query, variables, token):
        if "runs(" in query:
            return {"runs": {"edges": [{"node": {
                "id": variables["w"]["id"]["eq"],
                "triggerType": trigger,
                "runType": trigger,
                "status": status,
                "startedAt": "2026-09-20T03:30:16Z",
            }}]}}
        mid = next(calls)
        return {
            "dataModels": {
                "edges": [
                    {
                        "node": {
                            "id": "model-1",
                            "name": "product_adoption_current",
                            "dataset": {"name": "observations"},
                            "materializations": {
                                "edges": [
                                    {
                                        "node": {
                                            "id": mid,
                                            "runId": f"run-of-{mid}",
                                            "createdAt": "2026-09-20T03:30:26Z",
                                        }
                                    }
                                ]
                            },
                        }
                    }
                ]
            }
        }

    return graphql


def test_a_read_served_by_one_materialization_is_bound_to_its_run(monkeypatch):
    monkeypatch.setenv("OSO_API_KEY", "test")
    read = bound_read(lambda: [{"product_slug": "widget"}], graphql=_graphql("mat-1", "mat-1"))
    assert read.binding["binding_status"] == "bound"
    assert read.binding["run_id"] == "run-of-mat-1"
    assert af.binding_problems({**read.binding, "read_at": "2026-09-20T05:00:00+00:00"}) == []


def test_a_read_that_straddled_two_materializations_claims_no_run(monkeypatch):
    monkeypatch.setenv("OSO_API_KEY", "test")
    read = bound_read(lambda: [{"product_slug": "widget"}], graphql=_graphql("mat-1", "mat-2"))
    assert read.binding["binding_status"] == "unstable"
    assert "run_id" not in read.binding
    assert af.plan([_row()], read.binding)[0] == []


# ── the safety property: a disagreement earns nothing ───────────────────────────────────────


# ── holds ───────────────────────────────────────────────────────────────────────────────────

QUEUE = """\
# a comment the release must keep
version: 1

held:
  gadget:
    adoption:
      because: Waits for a scheduled read of the re-banded level.
      since: '2026-10-07'
      settled_by: scheduled_reconciliation
    capability:
      because: A peer is unconfirmed.
      since: '2026-09-29'
  widget:
    adoption:
      because: >-
        Waits for a scheduled read of the re-banded level, folded
        across two lines.
      since: '2026-10-07'
      settled_by: scheduled_reconciliation
  zebra:
    adoption:
      because: Whether the package is the product is a person's call.
      since: '2026-09-29'
"""


def _queued(tmp_path: Path) -> Path:
    root = _corpus(tmp_path, {s: {"sources": []} for s in ("gadget", "widget", "zebra")})
    (root / "sources" / "verification_queue.yaml").write_text(QUEUE)
    return root


def _held(root: Path) -> dict:
    return yaml.safe_load((root / "sources" / "verification_queue.yaml").read_text())["held"]


def test_a_held_axis_whose_hold_asks_another_question_is_not_dated(tmp_path):
    root = _queued(tmp_path)
    changes, declined = af.plan([_row(slug="zebra")], BOUND, root=root)
    assert changes == []
    assert any(line.startswith("zebra:") and "held" in line for line in declined)
    assert "last_verified" not in _adoption(root, "zebra")


def test_a_scheduled_agreement_dates_the_axis_and_releases_the_hold_it_settles(tmp_path):
    root = _queued(tmp_path)
    changes, _ = af.plan([_row(slug="widget"), _row(slug="gadget")], BOUND, root=root)
    assert [(c.product_slug, c.releases_hold) for c in changes] == [("gadget", True), ("widget", True)]
    af.apply(changes, root=root)
    assert _adoption(root, "widget")["last_verified"] == "2026-08-20"
    assert _adoption(root, "gadget")["last_verified"] == "2026-08-20"
    held = _held(root)
    assert "widget" not in held
    assert held["gadget"] == {"capability": {"because": "A peer is unconfirmed.", "since": "2026-09-29"}}
    assert "adoption" in held["zebra"]


def test_releasing_a_hold_leaves_every_other_line_of_the_queue_alone(tmp_path):
    root = _queued(tmp_path)
    changes, _ = af.plan([_row(slug="widget")], BOUND, root=root)
    af.apply(changes, root=root)
    after = (root / "sources" / "verification_queue.yaml").read_text()
    widget = QUEUE[QUEUE.index("  widget:\n"):QUEUE.index("  zebra:\n")]
    assert after == QUEUE.replace(widget, "")


def test_an_unbound_read_releases_nothing(tmp_path):
    root = _queued(tmp_path)
    changes, _ = af.plan([_row(slug="widget")], UNSTABLE, root=root)
    assert changes == []
    assert (root / "sources" / "verification_queue.yaml").read_text() == QUEUE


def test_a_disagreement_releases_nothing(tmp_path):
    root = _queued(tmp_path)
    changes, _ = af.plan([_row(slug="widget", measured=2)], BOUND, root=root)
    assert changes == []
    assert "widget" in _held(root)


def test_the_writer_refuses_to_date_a_held_axis_it_was_not_asked_to_release(tmp_path):
    root = _queued(tmp_path)
    derived = af.derivation(_row(slug="zebra"), BOUND)
    with pytest.raises(ValueError, match="held adoption axis"):
        af.apply([af.Change("zebra", None, "2026-08-20", derived, releases_hold=True)], root=root)
    with pytest.raises(ValueError, match="held adoption axis"):
        af.apply([af.Change("widget", None, "2026-08-20", af.derivation(_row(slug="widget"), BOUND))], root=root)
    assert "last_verified" not in _adoption(root, "zebra")
    assert "last_verified" not in _adoption(root, "widget")
    assert (root / "sources" / "verification_queue.yaml").read_text() == QUEUE


def test_a_whole_product_hold_holds_adoption_and_is_never_released():
    text = "held:\n  widget:\n    because: Retiring.\n    since: '2026-09-01'\n"
    assert af.release_holds(text, []) == text
    with pytest.raises(ValueError):
        af.release_holds(text, ["widget"])


def test_a_disagreement_does_not_advance_the_date(tmp_path):
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    rows = [_row(recorded=3, measured=5)]
    changes, _ = af.plan(rows, BOUND, root=root)
    assert changes == []
    af.apply(changes, root=root)
    block = _adoption(root, "widget")
    assert block["last_verified"] == "2026-08-01"
    assert "derived_from" not in block


def test_a_disagreement_is_raised_as_a_tier_change(tmp_path):
    entries = af.queue([_row(recorded=3, measured=5)])
    assert [e["kind"] for e in entries] == [af.TIER_CHANGE]
    line = af.render_queue(entries)
    assert "widget" in line and "recorded 3" in line and "measured 5" in line
    assert ROUTE in line


def _ended_product(root: Path, slug: str) -> None:
    (root / "sources" / "products").mkdir(exist_ok=True)
    (root / "sources" / "products" / f"{slug}.yaml").write_text(yaml.safe_dump({
        "name": slug, "end_of_life": {
            "source": "https://example.com/s", "shows": "gone",
            "ended": {"confirmed": "2026-08-01", "source": "https://example.com/g",
                      "shows": "retired", "accessed": "2026-08-01"}}}))


def test_an_ended_product_is_neither_dated_nor_queued(tmp_path):
    """A service that is gone has no usage to re-band and no date to earn (R-2026-12-14-a): a
    matching measurement is declined and a falling one is not a tier change to re-score."""
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    _ended_product(root, "widget")
    changes, declined = af.plan([_row()], BOUND, root=root)
    assert changes == []
    assert declined == ["widget: the product has ended; its record stands as it was last checked "
                        "and is not re-dated"]
    assert af.queue([_row(recorded=3, measured=1)], ended={"widget"}) == []
    assert [e["kind"] for e in af.queue([_row(recorded=3, measured=1)])] == [af.TIER_CHANGE]


def test_the_writer_refuses_a_change_that_is_not_an_agreement(tmp_path):
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    forged = af.Change(
        "widget", "2026-08-01", "2026-08-20", af.derivation(_row(), BOUND),
        verdict=af.TIER_CHANGE,
    )
    with pytest.raises(ValueError, match="confirms nothing"):
        af.apply([forged], root=root)
    assert _adoption(root, "widget")["last_verified"] == "2026-08-01"


def test_the_writer_refuses_a_date_that_is_not_the_observation_date(tmp_path):
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    forged = af.Change(
        "widget", "2026-08-01", datetime.date.today().isoformat(),
        af.derivation(_row(), BOUND),
    )
    with pytest.raises(ValueError, match="derive from"):
        af.apply([forged], root=root)


def test_the_writer_refuses_a_score_re_banded_since_the_measurement(tmp_path):
    """The plan was built against level 3; by the time it writes, a person has said 4."""
    root = _corpus(tmp_path, {"widget": {"level": 4, "last_verified": "2026-08-01",
                                         "sources": []}})
    change = af.Change("widget", "2026-08-01", "2026-08-20", af.derivation(_row(), BOUND))
    with pytest.raises(ValueError, match="is not that band"):
        af.apply([change], root=root)
    assert _adoption(root, "widget")["last_verified"] == "2026-08-01"


def test_dating_a_grandfathered_axis_deletes_its_allowlist_line_and_only_that(tmp_path):
    """The hand-dated allowlist drains the way the queue does: in the change that dates."""
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []},
                              "gadget": {"last_verified": "2026-08-01", "sources": []}})
    path = root / af.HAND_DATED_PATH
    path.parent.mkdir(parents=True)
    path.write_text("# header\nwidget|2026-08-01\ngadget|2026-08-01\n")
    changes, _ = af.plan([_row(slug="widget")], BOUND, root=root)
    af.apply(changes, root=root)
    assert path.read_text() == "# header\ngadget|2026-08-01\n"
    assert af.hand_dated_allowlist(root) == {"gadget|2026-08-01"}


def test_dating_an_unlisted_axis_leaves_the_allowlist_alone(tmp_path):
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    path = root / af.HAND_DATED_PATH
    path.parent.mkdir(parents=True)
    path.write_text("# header\ngadget|2026-08-01\n")
    changes, _ = af.plan([_row(slug="widget")], BOUND, root=root)
    af.apply(changes, root=root)
    assert path.read_text() == "# header\ngadget|2026-08-01\n"


# ── instruments ─────────────────────────────────────────────────────────────────────────────


def test_a_cross_instrument_match_never_dates_an_axis(tmp_path):
    """Equal numbers on two different instruments are a coincidence, not a confirmation."""
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    rows = [_row(recorded=3, measured=3, recorded_instrument="reported_traction",
                 measured_instrument="stars_fallback", route="github.stargazers_count")]
    assert af.verdict(rows[0]) == af.NOT_COMPARED
    changes, _ = af.plan(rows, BOUND, root=root)
    assert changes == []


def test_a_cross_instrument_difference_is_queued_as_a_route_disagreement():
    rows = [_row(recorded=4, measured=1, recorded_instrument="reported_traction",
                 measured_instrument="stars_fallback", route="github.stargazers_count")]
    entries = af.queue(rows)
    assert [e["kind"] for e in entries] == [af.ROUTE_DISAGREEMENT]
    assert "instruments differ" in af.render_queue(entries)


def test_an_unmeasured_row_is_neither_dated_nor_queued(tmp_path):
    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    rows = [_row(measured=None, measured_instrument=None)]
    assert af.queue(rows) == []
    assert af.plan(rows, BOUND, root=root)[0] == []


# ── channel coverage: a match on part of what the record sums ───────────────────────────────

#: The compiled routes these tests plan against, in the shape `compiled_routes` returns.
ROUTES = {
    route_id: {"route_id": route_id, "artifact_kind": kind, "metric_type": metric,
               "instrument_type": instrument}
    for route_id, kind, metric, instrument in (
        (ROUTE, "pypi", "downloads", "usage_volume"),
        ("npm.downloads_30d", "npm", "downloads", "usage_volume"),
        ("huggingface_model.downloads_30d", "huggingface_model", "downloads", "usage_volume"),
        ("github.stargazers_count", "github", "stars", "stars_fallback"),
    )
}
PYPISTATS = "https://pypistats.org/api/packages/{}/recent"
NPM_POINT = "https://api.npmjs.org/downloads/point/last-month/{}"


def _declares(root: Path, slug: str, **artifacts: list) -> None:
    """A product file declaring `artifacts`, each a URL or a `{url, not_primary_channel}` entry."""
    (root / "sources" / "products").mkdir(exist_ok=True)
    blocks = {kind: [entry if isinstance(entry, dict) else {"url": entry} for entry in entries]
              for kind, entries in artifacts.items()}
    (root / "sources" / "products" / f"{slug}.yaml").write_text(
        yaml.safe_dump({"name": slug, "type": "software", **blocks}))


def _cites(*urls: str) -> dict:
    return {"last_verified": "2026-08-01",
            "sources": [{"url": url, "shows": "a figure"} for url in urls]}


def _observed(slug: str, *artifacts: tuple[str, str]) -> list[dict]:
    """One download observation per `(artifact_kind, artifact_id)`."""
    return [{"product_slug": slug, "artifact_kind": kind, "artifact_id": ident,
             "metric_type": "downloads"} for kind, ident in artifacts]


def test_a_match_on_one_of_two_summed_channels_is_declined(tmp_path):
    """ezkl: the record sums PyPI and npm; the route read PyPI alone and matched the band."""
    root = _corpus(tmp_path, {"ezkl": _cites(PYPISTATS.format("ezkl"),
                                             NPM_POINT.format("@ezkljs/engine"))})
    _declares(root, "ezkl", pypi=["https://pypi.org/project/ezkl/"],
              npm=["https://www.npmjs.com/package/@ezkljs/engine"])
    seen = _observed("ezkl", ("pypi", "ezkl"), ("npm", "@ezkljs/engine"))
    changes, declined = af.plan([_row(slug="ezkl")], BOUND, root=root, observations=seen,
                                routes=ROUTES)
    assert changes == []
    assert declined == [(
        "ezkl: route pypi.downloads_30d does not sum npm @ezkljs/engine, which the record sums. "
        "A precise count from a partial channel is undercoverage (R-2026-10-16-a), so the match "
        "is not dated"
    )]
    assert _adoption(root, "ezkl")["last_verified"] == "2026-08-01"


def test_a_single_channel_record_still_dates(tmp_path):
    root = _corpus(tmp_path, {"widget": _cites(PYPISTATS.format("widget"))})
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/"])
    changes, declined = af.plan([_row()], BOUND, root=root,
                                observations=_observed("widget", ("pypi", "widget")),
                                routes=ROUTES)
    assert [c.product_slug for c in changes] == ["widget"]
    assert declined == []


def test_a_declaration_the_record_does_not_cite_is_not_a_channel_it_sums(tmp_path):
    """rf-detr, tabpfn: the package fetches the checkpoints, so the record bands on PyPI alone
    and the declared Hub repository is not part of its figure. Declarations alone would decline
    it; the citations say what the figure covers."""
    root = _corpus(tmp_path, {"widget": _cites(PYPISTATS.format("widget"))})
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/"],
              huggingface_model=["https://huggingface.co/acme/widget-base"])
    changes, declined = af.plan([_row()], BOUND, root=root,
                                observations=_observed("widget", ("pypi", "widget")),
                                routes=ROUTES)
    assert [c.product_slug for c in changes] == ["widget"]
    assert declined == []


def test_a_route_that_sums_both_channels_still_dates(tmp_path):
    """Two PyPI packages, both declared and both cited: the PyPI route sums the two of them."""
    root = _corpus(tmp_path, {"widget": _cites(PYPISTATS.format("widget"),
                                               PYPISTATS.format("Widget_GPU"))})
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/",
                                    "https://pypi.org/project/widget-gpu/"])
    seen = _observed("widget", ("pypi", "widget"), ("pypi", "widget-gpu"))
    changes, declined = af.plan([_row()], BOUND, root=root, observations=seen, routes=ROUTES)
    assert [c.product_slug for c in changes] == ["widget"]
    assert declined == []


def test_a_declared_channel_the_snapshot_never_observed_declines(tmp_path):
    """supermemory: the record sums npm and PyPI, and the snapshot holds no npm observation."""
    root = _corpus(tmp_path, {"supermemory": _cites(NPM_POINT.format("supermemory"),
                                                    PYPISTATS.format("supermemory"))})
    _declares(root, "supermemory", npm=["https://www.npmjs.com/package/supermemory"],
              pypi=["https://pypi.org/project/supermemory"])
    changes, declined = af.plan(
        [_row(slug="supermemory")], BOUND, root=root,
        observations=_observed("supermemory", ("pypi", "supermemory")), routes=ROUTES)
    assert changes == []
    assert declined == [(
        "supermemory: route pypi.downloads_30d does not sum npm supermemory (this snapshot holds "
        "no observation of it), which the record sums. A precise count from a partial channel is "
        "undercoverage (R-2026-10-16-a), so the match is not dated"
    )]


def test_an_unobserved_channel_of_the_routes_own_kind_declines(tmp_path):
    """The reconciliation abstains on a short sum, so this cannot reach the planner as a match;
    if it ever did, missing evidence still goes to a person."""
    root = _corpus(tmp_path, {"widget": _cites(PYPISTATS.format("widget"),
                                               PYPISTATS.format("widget-gpu"))})
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/",
                                    "https://pypi.org/project/widget-gpu/"])
    changes, declined = af.plan([_row()], BOUND, root=root,
                                observations=_observed("widget", ("pypi", "widget")),
                                routes=ROUTES)
    assert changes == []
    assert len(declined) == 1 and "pypi widget-gpu (this snapshot holds no observation" in declined[0]


def test_a_partial_channel_match_releases_no_hold(tmp_path):
    """A hold a scheduled agreement would settle is not settled by a route that read part of the
    record: the decline writes nothing, the date included, and the queue keeps the hold."""
    root = _queued(tmp_path)
    (root / "sources" / "scores" / "widget.yaml").write_text(yaml.safe_dump({
        "product": "widget",
        "adoption": {"level": 3, "signal_type": "usage_volume",
                     "sources": [{"url": PYPISTATS.format("widget")},
                                 {"url": NPM_POINT.format("widget")}]}}))
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/"],
              npm=["https://www.npmjs.com/package/widget"])
    changes, declined = af.plan([_row()], BOUND, root=root,
                                observations=_observed("widget", ("pypi", "widget")),
                                routes=ROUTES)
    assert changes == []
    assert declined[0].startswith("widget: route pypi.downloads_30d does not sum npm widget")
    assert (root / "sources" / "verification_queue.yaml").read_text() == QUEUE


#: The same routes, each topping out at level 5, as `compiled_routes` attaches it.
TOPPED = {route_id: {**route, "top_level": 5} for route_id, route in ROUTES.items()}


def test_a_partial_channel_match_at_the_top_band_dates(tmp_path):
    """ag-ui: PyPI alone already reads level 5, and adding npm can only raise the sum."""
    root = _corpus(tmp_path, {"ag-ui": {**_cites(PYPISTATS.format("ag-ui-protocol"),
                                                 NPM_POINT.format("@ag-ui/core")), "level": 5}})
    _declares(root, "ag-ui", pypi=["https://pypi.org/project/ag-ui-protocol/"],
              npm=["https://www.npmjs.com/package/@ag-ui/core"])
    seen = _observed("ag-ui", ("pypi", "ag-ui-protocol"), ("npm", "@ag-ui/core"))
    changes, declined = af.plan([_row(slug="ag-ui", recorded=5, measured=5)], BOUND, root=root,
                                observations=seen, routes=TOPPED)
    assert [c.product_slug for c in changes] == ["ag-ui"]
    assert declined == []


def test_an_unobserved_channel_at_the_top_band_still_dates(tmp_path):
    """model-context-protocol: npm unobserved, but no npm figure could lower a level-5 sum."""
    root = _corpus(tmp_path, {"mcp": {**_cites(PYPISTATS.format("mcp"),
                                               NPM_POINT.format("@modelcontextprotocol/sdk")),
                                      "level": 5}})
    _declares(root, "mcp", pypi=["https://pypi.org/project/mcp/"],
              npm=["https://www.npmjs.com/package/@modelcontextprotocol/sdk"])
    changes, declined = af.plan([_row(slug="mcp", recorded=5, measured=5)], BOUND, root=root,
                                observations=_observed("mcp", ("pypi", "mcp")), routes=TOPPED)
    assert [c.product_slug for c in changes] == ["mcp"]
    assert declined == []


def test_below_the_top_band_the_partial_channel_match_is_still_declined(tmp_path):
    root = _corpus(tmp_path, {"widget": {**_cites(PYPISTATS.format("widget"),
                                                  NPM_POINT.format("widget")), "level": 4}})
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/"],
              npm=["https://www.npmjs.com/package/widget"])
    seen = _observed("widget", ("pypi", "widget"), ("npm", "widget"))
    changes, declined = af.plan([_row(recorded=4, measured=4)], BOUND, root=root,
                                observations=seen, routes=TOPPED)
    assert changes == []
    assert declined[0].startswith("widget: route pypi.downloads_30d does not sum npm widget")


def test_an_observation_of_a_kind_identity_does_not_know_is_ignored():
    """A new collector's kind must not stop the run: only download kinds are folded."""
    seen = af.observed_artifacts(
        _observed("widget", ("pypi", "Widget_GPU"))
        + [{"product_slug": "widget", "artifact_kind": "go_module",
            "artifact_id": "example.com/widget", "metric_type": "downloads"}]
    )
    assert seen == {"widget": {("pypi", "downloads", "widget-gpu")}}


def test_another_kind_is_never_covered_even_without_observations(tmp_path):
    """A caller with no observation rows still cannot date a match the route only partly read."""
    root = _corpus(tmp_path, {"ezkl": _cites(PYPISTATS.format("ezkl"),
                                             NPM_POINT.format("@ezkljs/engine"))})
    _declares(root, "ezkl", pypi=["https://pypi.org/project/ezkl/"],
              npm=["https://www.npmjs.com/package/@ezkljs/engine"])
    changes, declined = af.plan([_row(slug="ezkl")], BOUND, root=root, routes=ROUTES)
    assert changes == []
    assert "does not sum npm @ezkljs/engine, which the record sums" in declined[0]


def test_an_undeclared_or_non_primary_citation_is_not_a_channel(tmp_path):
    """A cited package the product does not declare is one no route can read, and the corpus
    cites those mostly to say they were left out; one declared `not_primary_channel` is out of
    the route's sum by that declaration. Neither declines."""
    root = _corpus(tmp_path, {"widget": _cites(PYPISTATS.format("widget"),
                                               PYPISTATS.format("widget-core"),
                                               NPM_POINT.format("@acme/widget-embed"))})
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/"],
              npm=[{"url": "https://www.npmjs.com/package/@acme/widget-embed",
                    "not_primary_channel": "An embeddable widget, not the product."}])
    changes, declined = af.plan([_row()], BOUND, root=root,
                                observations=_observed("widget", ("pypi", "widget")),
                                routes=ROUTES)
    assert [c.product_slug for c in changes] == ["widget"]
    assert declined == []


def test_a_hub_listing_sums_the_checkpoints_the_product_declares(tmp_path):
    root = _corpus(tmp_path, {"widget": _cites(
        PYPISTATS.format("widget"),
        "https://huggingface.co/api/models?author=acme&search=widget&expand[]=downloads")})
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/"],
              huggingface_model=["https://huggingface.co/acme/widget-base"])
    seen = _observed("widget", ("pypi", "widget"), ("huggingface_model", "acme/widget-base"))
    changes, declined = af.plan([_row()], BOUND, root=root, observations=seen, routes=ROUTES)
    assert changes == []
    assert "does not sum the huggingface_model artifacts it declares (a listing)" in declined[0]


def test_a_stars_route_is_not_asked_about_download_channels(tmp_path):
    """A stars band sums stars; a download figure cited beside it is context, not its sum."""
    root = _corpus(tmp_path, {"widget": {**_cites(PYPISTATS.format("widget")),
                                         "signal_type": "stars_fallback"}})
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/"],
              github=["https://github.com/acme/widget"])
    row = _row(recorded_instrument="stars_fallback", measured_instrument="stars_fallback",
               route="github.stargazers_count")
    changes, declined = af.plan([row], BOUND, root=root, routes=ROUTES)
    assert [c.product_slug for c in changes] == ["widget"]
    assert declined == []


def test_a_record_that_sums_no_download_channel_never_compiles_the_routes(tmp_path, monkeypatch):
    def refuse(root):
        raise AssertionError("compiled the routing tables for a record that sums no channel")

    monkeypatch.setattr(af, "compiled_routes", refuse)
    root = _corpus(tmp_path, {"widget": _cites("https://example.com/announcement")})
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/"])
    assert [c.product_slug for c in af.plan([_row()], BOUND, root=root)[0]] == ["widget"]


@pytest.mark.parametrize(
    ("url", "channels"),
    [
        ("https://pypistats.org/api/packages/ezkl/recent", [("pypi", "ezkl")]),
        ("https://pypistats.org/api/packages/dolma/overall?mirrors=true", [("pypi", "dolma")]),
        ("https://pypistats.org/packages/daytona", [("pypi", "daytona")]),
        ("https://pepy.tech/projects/torch", [("pypi", "torch")]),
        ("https://api.npmjs.org/downloads/point/last-month/@ezkljs/engine",
         [("npm", "@ezkljs/engine")]),
        ("https://api.npmjs.org/downloads/point/last-month/@ezkljs%2Fengine",
         [("npm", "@ezkljs/engine")]),
        ("https://api.npmjs.org/downloads/range/last-month/@a2ui/web_core", [("npm", "@a2ui/web_core")]),
        ("https://api.npmjs.org/downloads/point/last-week/left-pad,right-pad",
         [("npm", "left-pad"), ("npm", "right-pad")]),
        ("https://crates.io/api/v1/crates/tenuo/downloads", [("crates", "tenuo")]),
        ("https://huggingface.co/api/models/openbmb/VoxCPM2", [("huggingface_model", "openbmb/VoxCPM2")]),
        ("https://huggingface.co/api/models/a/b?expand[]=downloads", [("huggingface_model", "a/b")]),
        ("https://huggingface.co/api/models?author=google&search=tabfm", [("huggingface_model", None)]),
        ("https://huggingface.co/api/datasets/lmlmcat/cmmlu", [("huggingface_dataset", "lmlmcat/cmmlu")]),
        ("https://huggingface.co/api/datasets?author=harborframework", [("huggingface_dataset", None)]),
        ("https://hub.docker.com/v2/repositories/langflowai/langflow/", [("docker", "langflowai/langflow")]),
        # Identity and metadata pages, and an install count, are not a download figure.
        ("https://pypi.org/pypi/supermemory/json", []),
        ("https://pypi.org/project/ezkl/", []),
        ("https://registry.npmjs.org/supermemory/latest", []),
        ("https://www.npmjs.com/package/supermemory", []),
        ("https://huggingface.co/openbmb/VoxCPM2", []),
        ("https://formulae.brew.sh/api/formula/ollama.json", []),
        ("https://hub.docker.com/v2/repositories/latitudedata/?page_size=25", []),
        (None, []),
    ],
)
def test_which_cited_urls_read_a_download_figure(url, channels):
    assert af.cited_download_channels(url) == channels


def test_every_download_route_is_one_the_endpoint_table_can_name():
    """A route added for a new download kind with no counts endpoint here would sum a channel no
    record could be seen to sum, and the rule would pass every match on it unread."""
    from build.serialize_registry import ARTIFACT_KINDS

    assert af.DOWNLOAD_KINDS <= set(ARTIFACT_KINDS)
    routes = af.compiled_routes()
    download_kinds = {r["artifact_kind"] for r in routes.values() if r["metric_type"] == "downloads"}
    assert download_kinds and download_kinds <= af.DOWNLOAD_KINDS
    # The top-band exception needs each download route's ladder top; a route without one would
    # quietly never get it.
    assert all(isinstance(r["top_level"], int) for r in routes.values()
               if r["artifact_kind"] in af.DOWNLOAD_KINDS), routes


def test_the_declines_are_named_in_the_report_and_the_file(tmp_path, monkeypatch, capsys):
    """The re-dating PR body is the CLI's output, so a decline it does not print is invisible."""
    root = _corpus(tmp_path, {"ezkl": _cites(PYPISTATS.format("ezkl"),
                                             NPM_POINT.format("@ezkljs/engine")),
                              "widget": _cites(PYPISTATS.format("widget"))})
    _declares(root, "ezkl", pypi=["https://pypi.org/project/ezkl/"],
              npm=["https://www.npmjs.com/package/@ezkljs/engine"])
    _declares(root, "widget", pypi=["https://pypi.org/project/widget/"])
    seen = (_observed("ezkl", ("pypi", "ezkl"), ("npm", "@ezkljs/engine"))
            + _observed("widget", ("pypi", "widget")))
    monkeypatch.setattr(af, "_reconciliation_rows",
                        lambda live, dirty: ([_row(slug="ezkl"), _row()], seen, dict(BOUND)))
    monkeypatch.setattr(af, "snapshot_record", lambda obs: {
        "observation_snapshot_id": SNAPSHOT, "observed_from": "2026-08-16",
        "observed_to": "2026-08-24", "row_count": len(obs)})
    monkeypatch.setattr(af, "compiled_routes", lambda root=None: ROUTES)
    declined_path = tmp_path / "declined.md"
    assert af.main(["--declined", str(declined_path)], root=root) == 0
    out = capsys.readouterr().out
    assert "dates earned            1\n" in out and "matches not dated       1\n" in out
    report = out[out.index("\nmatches not dated\n"):]
    assert "ezkl: route pypi.downloads_30d does not sum npm @ezkljs/engine" in report
    assert declined_path.read_text().startswith("ezkl: route pypi.downloads_30d does not sum")


def test_the_declines_and_the_queue_are_written_with_json_too(tmp_path, monkeypatch, capsys):
    root = _corpus(tmp_path, {"ezkl": _cites(PYPISTATS.format("ezkl"),
                                             NPM_POINT.format("@ezkljs/engine"))})
    _declares(root, "ezkl", pypi=["https://pypi.org/project/ezkl/"],
              npm=["https://www.npmjs.com/package/@ezkljs/engine"])
    seen = _observed("ezkl", ("pypi", "ezkl"), ("npm", "@ezkljs/engine"))
    monkeypatch.setattr(af, "_reconciliation_rows",
                        lambda live, dirty: ([_row(slug="ezkl")], seen, dict(BOUND)))
    monkeypatch.setattr(af, "snapshot_record", lambda obs: {
        "observation_snapshot_id": SNAPSHOT, "observed_from": "2026-08-16",
        "observed_to": "2026-08-24", "row_count": len(obs)})
    monkeypatch.setattr(af, "compiled_routes", lambda root=None: ROUTES)
    declined_path, queue_path = tmp_path / "declined.md", tmp_path / "queue.md"
    assert af.main(["--json", "--declined", str(declined_path), "--queue", str(queue_path)],
                   root=root) == 0
    document = json.loads(capsys.readouterr().out)
    assert document["declined"][0].startswith("ezkl: route pypi.downloads_30d does not sum")
    assert declined_path.read_text().startswith("ezkl: route pypi.downloads_30d does not sum")
    assert queue_path.exists()


def test_an_unbound_read_summarizes_its_declines_rather_than_listing_each():
    unbound = ["the read recorded no binding, so no run can be attributed to it"]
    lines = [f"{slug}: the route measured the recorded band, but {unbound[0]}. An unbound "
             f"observation is not an agreement (§4.3), so nothing is dated"
             for slug in ("a", "b")] + ["c: the product has ended; its record stands"]
    assert af.render_declined(lines, unbound).splitlines() == [
        f"2 match(es) not dated because {unbound[0]}",
        "c: the product has ended; its record stands",
    ]
    assert af.render_declined([], unbound).startswith("none")


# ── what the gates ask of a derived date ────────────────────────────────────────────────────


def _dated(level=3, **derived) -> dict:
    block = {"level": level, "last_verified": "2026-08-20", "sources": []}
    if derived:
        block["derived_from"] = derived
    return {"widget": {"adoption": block}}


def _derivation(**overrides) -> dict:
    return {"observation_snapshot_id": SNAPSHOT, "source_run_id": RUN, "route_id": ROUTE,
            "measured_level": 3, "measurement_as_of": "2026-08-20", **overrides}


def test_a_derived_date_needs_no_citation_read_since():
    """The axis cites nothing fresh, and that is the point: the observation is the support."""
    assert invariant(_dated(**_derivation()), {}, {}, {}, LEDGER) == []


def test_a_date_with_no_derivation_still_needs_a_citation():
    problems = invariant(_dated(), {}, {}, {}, LEDGER)
    assert any("no source was accessed on or after" in p for p in problems)


def test_a_derived_date_outside_its_snapshot_window_fails():
    scores = _dated(**_derivation(measurement_as_of="2026-09-30"))
    scores["widget"]["adoption"]["last_verified"] = "2026-09-30"
    problems = invariant(scores, {}, {}, {}, LEDGER)
    assert any("outside snapshot" in p for p in problems)


def test_a_derivation_naming_an_unrecorded_snapshot_fails():
    problems = invariant(_dated(**_derivation(observation_snapshot_id=OTHER_SNAPSHOT)),
                         {}, {}, {}, LEDGER)
    assert any("is not in" in p for p in problems)


def test_a_derived_date_that_is_not_the_observation_date_fails():
    problems = invariant(_dated(**_derivation(measurement_as_of="2026-08-18")), {}, {}, {}, LEDGER)
    assert any("is not the observation date" in p for p in problems)


def test_an_incomplete_derivation_fails():
    problems = invariant(_dated(**_derivation(route_id="")), {}, {}, {}, LEDGER)
    assert any("records no route_id" in p for p in problems)


def test_a_derivation_with_no_source_run_fails():
    problems = invariant(_dated(**_derivation(source_run_id="")), {}, {}, {}, LEDGER)
    assert any("records no source_run_id" in p for p in problems)


def test_only_adoption_may_derive_its_date():
    scores = {"widget": {"capability": {"score": 3, "last_verified": "2026-08-20",
                                        "derived_from": _derivation(), "sources": []}}}
    problems = invariant(scores, {}, {}, {}, LEDGER)
    assert any("which only adoption may derive" in p for p in problems)


def test_a_re_banded_score_loses_its_derived_confirmation():
    """A person moves the level to 4. The run that agreed with 3 does not date 4."""
    problems = invariant(_dated(level=4, **_derivation()), {}, {}, {}, LEDGER)
    assert any("re-banded score is not confirmed" in p for p in problems)


def test_a_route_the_tables_do_not_compile_fails():
    problems = invariant(_dated(**_derivation(route_id="nonexistent.route")), {}, {}, {}, LEDGER,
                         {ROUTE})
    assert any("not a route the routing tables compile" in p for p in problems)


def test_a_date_the_ledger_does_not_record_fails():
    """Both date fields moved together and stayed inside the window; the ledger still knows."""
    scores = _dated(**_derivation(measurement_as_of="2026-08-24"))
    scores["widget"]["adoption"]["last_verified"] = "2026-08-24"
    problems = invariant(scores, {}, {}, {}, LEDGER)
    assert any("the two records of one measurement disagree" in p for p in problems)


def test_a_product_the_ledger_records_no_measurement_for_fails():
    scores = {"gadget": {"adoption": {"level": 3, "last_verified": "2026-08-20",
                                      "derived_from": _derivation(), "sources": []}}}
    problems = invariant(scores, {}, {}, {}, LEDGER)
    assert any("records no agreeing measurement for this product" in p for p in problems)


def test_the_three_hand_edits_a_self_describing_record_could_not_catch():
    """Re-band the level, rename the route, move the date a few days: each is caught."""
    scores = _dated(level=4, **_derivation(route_id="nonexistent.route",
                                           measurement_as_of="2026-08-24"))
    scores["widget"]["adoption"]["last_verified"] = "2026-08-24"
    problems = invariant(scores, {}, {}, {}, LEDGER, {ROUTE})
    assert any("re-banded score is not confirmed" in p for p in problems)
    assert any("not a route the routing tables compile" in p for p in problems)
    assert any("route_id" in p and "disagree" in p for p in problems)
    assert any("measurement_as_of" in p and "disagree" in p for p in problems)


def test_a_measured_level_of_zero_is_a_level_not_a_missing_field():
    ledger = {SNAPSHOT: {**LEDGER[SNAPSHOT],
                         "agreements": {"widget": {**LEDGER[SNAPSHOT]["agreements"]["widget"],
                                                   "measured_level": 0}}}}
    assert invariant(_dated(level=0, **_derivation(measured_level=0)), {}, {}, {}, ledger) == []


# ── the re-dating gate ──────────────────────────────────────────────────────────────────────


def test_check_redate_accepts_a_derived_move_with_no_fresh_reading():
    before = {"last_verified": "2026-08-01", "sources": [{"accessed": "2026-08-01"}]}
    after = {"level": 3, "last_verified": "2026-08-20", "derived_from": _derivation(),
             "sources": [{"accessed": "2026-08-01"}]}
    assert axis_violations("sources/scores/widget.yaml", "adoption", before, after, LEDGER) == []


def test_check_redate_rejects_a_derived_move_to_some_other_date():
    before = {"last_verified": "2026-08-01", "sources": []}
    after = {"level": 3, "last_verified": "2026-09-19", "derived_from": _derivation(),
             "sources": []}
    problems = axis_violations("sources/scores/widget.yaml", "adoption", before, after, LEDGER)
    assert any("was observed 2026-08-20" in p for p in problems)


def test_check_redate_rejects_a_derived_move_the_ledger_does_not_carry():
    before = {"last_verified": "2026-08-01", "sources": []}
    after = {"level": 3, "last_verified": "2026-08-20", "derived_from": _derivation(),
             "sources": []}
    problems = axis_violations("sources/scores/widget.yaml", "adoption", before, after, {})
    assert any("is not in" in p for p in problems)


def test_check_redate_still_requires_a_reading_where_nothing_was_derived():
    before = {"last_verified": "2026-08-01", "sources": [{"accessed": "2026-08-01"}]}
    after = {"last_verified": "2026-08-20", "sources": [{"accessed": "2026-08-01"}]}
    assert axis_violations("sources/scores/widget.yaml", "adoption", before, after, LEDGER)


# ── the snapshot ledger ─────────────────────────────────────────────────────────────────────


def _observation(stamp: str) -> dict:
    return {"observed_at": datetime.datetime.fromisoformat(stamp)}


def _record() -> dict:
    return {"observation_snapshot_id": SNAPSHOT, "observation_content_digest": "c" * 64,
            "canonicalization_version": 1, "row_count": 2,
            "observed_from": "2026-08-16", "observed_to": "2026-08-24"}


def test_a_snapshot_id_resolves_to_the_window_it_observed(tmp_path):
    rows = [_observation("2026-08-16T04:00:00"), _observation("2026-08-24T11:21:39")]
    assert observed_window(rows) == (datetime.date(2026, 8, 16), datetime.date(2026, 8, 24))


def test_recording_a_snapshot_twice_changes_nothing(tmp_path):
    path = tmp_path / "observation_snapshots.yaml"
    assert record_snapshot(_record(), path=path, recorded_at=datetime.date(2026, 9, 20)) is True
    first = path.read_text()
    assert record_snapshot(_record(), path=path, recorded_at=datetime.date(2026, 9, 27)) is False
    assert path.read_text() == first
    assert load_ledger(path)[SNAPSHOT]["observed_to"] == "2026-08-24"


def test_one_content_hash_cannot_name_two_windows(tmp_path):
    path = tmp_path / "observation_snapshots.yaml"
    record_snapshot(_record(), path=path)
    with pytest.raises(ValueError, match="cannot name two observation sets"):
        record_snapshot({**_record(), "observed_to": "2026-09-01"}, path=path)


def test_the_ledger_records_what_was_measured_for_each_product_it_dated(tmp_path):
    path = tmp_path / "observation_snapshots.yaml"
    changes, _ = af.plan([_row()], BOUND, root=_corpus(tmp_path, {"widget": {"sources": []}}))
    record_snapshot(_record(), agreements=af.agreements(changes), path=path)
    assert load_ledger(path)[SNAPSHOT]["agreements"]["widget"] == {
        "source_run_id": RUN, "route_id": ROUTE, "measured_level": 3,
        "measurement_as_of": "2026-08-20",
    }


def test_a_product_this_run_did_not_date_keeps_the_record_of_the_run_that_did(tmp_path):
    path = tmp_path / "observation_snapshots.yaml"
    first = {"widget": {"source_run_id": RUN, "route_id": ROUTE, "measured_level": 3,
                        "measurement_as_of": "2026-08-20"}}
    second = {"gadget": {"source_run_id": "a-later-run", "route_id": ROUTE, "measured_level": 5,
                         "measurement_as_of": "2026-08-22"}}
    record_snapshot(_record(), agreements=first, path=path)
    assert record_snapshot(_record(), agreements=second, path=path) is True
    assert sorted(load_ledger(path)[SNAPSHOT]["agreements"]) == ["gadget", "widget"]


def test_an_empty_observation_set_has_no_window():
    with pytest.raises(ValueError, match="no observed window"):
        observed_window([])


def test_a_written_derivation_with_its_count_satisfies_the_score_schema(tmp_path):
    """`derived_from` forbids keys the schema does not declare, so `raw_value` has to be one."""
    import json

    import jsonschema

    root = _corpus(tmp_path, {"widget": {"last_verified": "2026-08-01", "sources": []}})
    changes, _ = af.plan([_row()], BOUND, root=root)
    af.apply(changes, root=root)
    schema = json.loads((af.ROOT / "docs" / "schemas" / "score.schema.json").read_text())
    derived_schema = schema
    for key in ("adoption", "derived_from"):
        derived_schema = _find_property(derived_schema, key)
    jsonschema.validate(_adoption(root, "widget")["derived_from"], derived_schema)


def _find_property(node, key):
    """The first schema declared under `properties[key]`, wherever it sits."""
    if isinstance(node, dict):
        if isinstance(node.get("properties"), dict) and key in node["properties"]:
            return node["properties"][key]
        for value in node.values():
            found = _find_property(value, key)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node:
            found = _find_property(value, key)
            if found is not None:
                return found
    return None
