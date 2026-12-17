"""Consecutive weekly runs of the adoption reconciliation, carrying the persistent disagreement queue.

Each test runs `.github/workflows/adoption-reconciliation.yml`'s own steps (`tests/bridge_harness.py`)
once per simulated week against a local bare remote, with the week's reconciliation read handed in
as a file. It asserts what the queue's carry branch, `main` and the re-dating pull requests hold
after every run: a disagreement's history runs on across weeks whose pull request is closed, never
merged, or never opened because the run failed; a run of the same read twice counts it once; a
resolved disagreement stays in the file; and the carry is deleted only once `main` holds the queue.
An edit that reached `main`'s copy by another route is merged onto the carry, never overwritten, and
one that cannot be merged, or a carry that does not parse, fails the queue part loudly while the
summary and the dates still go ahead. A run that fails after the carry write (the pull request, the
gates, a same-day re-dispatch) keeps its week on the carry.
The rules the queue applies are `tests/test_disagreement_queue.py`'s.
"""
from __future__ import annotations

import datetime
import json
import shutil

import yaml

from build import disagreement_queue as dq
from tests.bridge_harness import Remote, git

WORKFLOW, JOB = "adoption-reconciliation.yml", "reconcile"
QUEUE = "sources/snapshots/adoption_disagreements.yaml"
CARRY, CARRY_FILE = "proposals-carry/adoption-disagreements", "adoption_disagreements.yaml"
FIRST = datetime.datetime(2026, 11, 1, 3, 30, tzinfo=datetime.timezone.utc)

DATE_SHIM = """#!/bin/sh
case "$*" in
  *+%F*) [ -n "$FAKE_DATE" ] && { echo "$FAKE_DATE"; exit 0; } ;;
esac
exec {real} "$@"
"""


def _row(slug, recorded, measured, instrument="usage_volume"):
    comparable = instrument == "usage_volume"
    return {"product_slug": slug, "route_id": "pypi.downloads_30d" if comparable else "github.stargazers_count",
            "recorded_level": recorded, "recorded_instrument_type": "usage_volume",
            "measured_level": measured, "measured_instrument_type": instrument,
            "raw_value": 1000, "measurement_as_of": "2026-10-30", "route_authority": "authoritative",
            "delta": measured - recorded if comparable else None}


def _remote(tmp_path):
    def write(root):
        for path, text in (("sources/scores/widget.yaml", "adoption:\n  level: 3\n"),
                           ("sources/snapshots/observation_snapshots.yaml", "version: 1\nsnapshots: {}\n"),
                           ("sources/verification_queue.yaml", "holds: []\n"),
                           ("sources/allowlists/hand_dated_adoption.txt", "")):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text(text)
    remote = Remote(tmp_path)
    (remote.bin / "date").write_text(DATE_SHIM.replace("{real}", shutil.which("date")))
    (remote.bin / "date").chmod(0o755)
    remote.seed(write)
    return remote


def _week(remote, week, rows, binding=None, **env):
    """The run for `week` (1 is the first), reading `rows` from that week's materialization."""
    started = FIRST + datetime.timedelta(weeks=week - 1)
    now = datetime.datetime.now(datetime.timezone.utc)
    read = {"snapshot": {"observation_snapshot_id": f"snap-{week}"},
            "binding": {"binding_status": "bound", "model": "observations.product_adoption_current",
                        "materialization_id": f"mat-{week}", "run_id": f"run-{week}",
                        "materialized_at": now.isoformat(), "read_at": (started + datetime.timedelta(days=1)).isoformat(),
                        "run_trigger_type": "SCHEDULED", "run_status": "SUCCESS",
                        "run_started_at": started.isoformat()},
            "rows": rows}
    read["binding"].update(binding or {})
    path = remote.tmp / f"read-{remote.day_no + 1}.json"
    path.write_text(json.dumps(read))
    env.setdefault("FAKE_DATE", (started + datetime.timedelta(days=1)).date().isoformat())
    return remote.day(WORKFLOW, JOB, READ=str(path), GITHUB_STEP_SUMMARY=str(remote.tmp / "summary.md"), **env)


def _queue(text):
    return {(e["product_slug"], e["first_seen"]): e for e in (yaml.safe_load(text) or {}).get("disagreements", [])}


def _main_files(remote):
    return _files(remote, "main")


def _carried(remote):
    return _queue(remote.show(CARRY, CARRY_FILE))


def _files(remote, branch):
    return git(remote.bare, "ls-tree", "-r", "--name-only", remote.head(branch)).splitlines()


def _commit(remote, branch, path, text):
    """A person commits `text` to `path` on `branch`, by a route other than the weekly run."""
    work = remote.tmp / f"edit-{remote.head(branch)[:8]}"
    git(remote.tmp, "clone", "-q", "-b", branch, str(remote.bare), str(work), env=remote.env)
    (work / path).write_text(text)
    git(work, "commit", "-qam", "A person's edit", env=remote.env)
    git(work, "push", "-q", "origin", f"HEAD:refs/heads/{branch}", env=remote.env)


def _edit_main(remote, edit):
    doc = yaml.safe_load(remote.show("main", QUEUE))
    edit(doc)
    _commit(remote, "main", QUEUE, dq.dump(doc))


def _pr_queue(remote, date):
    branch = f"adoption-freshness/{date}"
    assert branch in [pr["head"] for pr in remote.prs()], remote.prs()
    return remote.show(branch, QUEUE)


UP, DOWN = _row("climbing", 3, 4), _row("fading", 4, 3)
STARS, BACK = _row("starry", 4, 3, "stars_fallback"), _row("settled", 3, 4)


def test_the_queue_runs_on_across_weeks_whose_pull_requests_close_fail_or_never_merge(tmp_path):
    remote = _remote(tmp_path)

    ok, log = _week(remote, 1, [UP, DOWN, STARS, BACK])
    assert ok, log
    week1 = _carried(remote)
    assert {k[0]: e["status"] for k, e in week1.items()} == {
        "climbing": "watching", "fading": "watching", "starry": "coverage_question", "settled": "watching"}
    assert _pr_queue(remote, "2026-11-02") == remote.show(CARRY, CARRY_FILE)   # delivered, and carried
    assert QUEUE not in _main_files(remote)

    # Week 2: the week-1 pull request is never merged. The queue carries on from the carry branch.
    ok, log = _week(remote, 2, [UP, DOWN, STARS, _row("settled", 3, 3)])
    assert ok, log
    week2 = _carried(remote)
    climbing = week2[("climbing", "2026-11-02")]
    assert (climbing["status"], climbing["consecutive_runs"], climbing["last_seen"]) == ("proposal_due", 2, "2026-11-09")
    settled = week2[("settled", "2026-11-02")]
    assert (settled["status"], settled["resolution"], settled["resolved_on"]) == (
        "resolved", "measured_band_matched", "2026-11-09")
    assert _pr_queue(remote, "2026-11-09") == remote.show(CARRY, CARRY_FILE)

    # Week 3: the carry write is declined, so the run fails before any PR and changes nothing.
    head, prs = remote.head(CARRY), len(remote.prs())
    remote.block(CARRY)
    ok, log = _week(remote, 3, [UP, DOWN, STARS])
    remote.block(CARRY, False)
    assert not ok and f"::error::Could not update {CARRY}" in log, log
    assert remote.head(CARRY) == head and len(remote.prs()) == prs

    # Week 3, dispatched again once the branch accepts writes: the read counts now, and only now.
    ok, log = _week(remote, 3, [UP, DOWN, STARS], FAKE_DATE="2026-11-17")
    assert ok, log
    week3 = _carried(remote)
    assert week3[("climbing", "2026-11-02")]["consecutive_runs"] == 3
    assert week3[("fading", "2026-11-02")]["runs_seen"] == 3
    assert week3[("settled", "2026-11-02")] == settled          # a resolved entry is kept as it was

    # The week-3 PR merges. The same read, dispatched again, counts nothing, and with main holding
    # the queue the carry goes and no PR opens.
    remote.merge("adoption-freshness/2026-11-17")
    assert _queue(remote.show("main", QUEUE)) == week3
    prs = len(remote.prs())
    ok, log = _week(remote, 3, [UP, DOWN, STARS], FAKE_DATE="2026-11-18")
    assert ok, log
    assert "already recorded" in log
    assert remote.head(CARRY) == "" and len(remote.prs()) == prs

    # Week 4 starts from main's copy and carries the run on.
    ok, log = _week(remote, 4, [UP, DOWN, STARS])
    assert ok, log
    week4 = _carried(remote)
    assert week4[("climbing", "2026-11-02")]["consecutive_runs"] == 4
    assert week4[("fading", "2026-11-02")]["status"] == "watching"
    assert set(week4) == set(week1)                              # nothing was ever dropped
    assert remote.show("main", "sources/scores/widget.yaml") == "adoption:\n  level: 3"


def test_a_carry_edited_mid_run_is_never_overwritten_and_the_next_run_builds_on_it(tmp_path):
    remote = _remote(tmp_path)
    ok, log = _week(remote, 1, [UP, DOWN])
    assert ok, log
    ok, log = _week(remote, 2, [UP, DOWN], RACE_CARRY="1")
    assert not ok and f"::notice::Did not update {CARRY}" in log, log
    edited = remote.head(CARRY)
    assert _carried(remote)[("climbing", "2026-11-02")]["runs_seen"] == 1   # the edit stands

    ok, log = _week(remote, 2, [UP, DOWN], FAKE_DATE="2026-11-10")
    assert ok, log
    assert remote.head(CARRY) != edited
    assert _carried(remote)[("climbing", "2026-11-02")]["status"] == "proposal_due"


def _resolve_fading(resolved_on):
    """A person resolves the open `fading` entry by hand: the recorded band was changed."""
    def edit(doc):
        entry = next(e for e in doc["disagreements"]
                     if e["product_slug"] == "fading" and e["resolution"] is None)
        entry.update(resolution="recorded_band_changed", resolved_on=resolved_on, status="resolved")
    return edit


def _passes_the_pull_request_gates(before, after):
    """What `validate.yml` checks on a pull request that changes the queue from `before`."""
    assert dq.problems(json.loads(json.dumps(after))) == []
    assert dq.history_problems(before, after) == []


def _delivered_in_full(remote, date):
    """The run's PR carries the carry's queue, and that queue keeps everything main has."""
    delivered = _pr_queue(remote, date)
    assert _queue(delivered) == _carried(remote)
    assert dq.history_problems(yaml.safe_load(remote.show("main", QUEUE)), yaml.safe_load(delivered)) == []


def test_a_reviewers_resolution_on_a_weekly_pull_request_merged_late_is_kept(tmp_path):
    remote = _remote(tmp_path)
    for week in (1, 2):                                   # week 1's PR stays open; the carry moves on
        ok, log = _week(remote, week, [UP, DOWN])
        assert ok, log
    branch = "adoption-freshness/2026-11-02"
    doc = yaml.safe_load(remote.show(branch, QUEUE))
    _resolve_fading("2026-11-03")(doc)                    # a reviewer's commit on week 1's PR
    _passes_the_pull_request_gates(None, doc)             # main has no queue yet
    _commit(remote, branch, QUEUE, dq.dump(doc))
    remote.merge(branch)
    resolved = _queue(remote.show("main", QUEUE))[("fading", "2026-11-02")]

    for week, date in ((3, "2026-11-16"), (4, "2026-11-23")):
        ok, log = _week(remote, week, [UP, DOWN], DATES="sources/scores/widget.yaml")
        assert ok, log
        carried = _carried(remote)
        assert carried[("fading", "2026-11-02")] == resolved          # main's record, whole
        assert carried[("fading", "2026-11-16")]["runs_seen"] == week - 2   # the decline, seen again
        assert carried[("climbing", "2026-11-02")]["consecutive_runs"] == week   # no week lost
        _delivered_in_full(remote, date)


def test_an_open_entry_resolved_on_main_while_the_carry_is_ahead_is_kept(tmp_path):
    remote = _remote(tmp_path)
    ok, log = _week(remote, 1, [UP, DOWN])
    assert ok, log
    remote.merge("adoption-freshness/2026-11-02")
    ok, log = _week(remote, 2, [UP, DOWN])                 # week 2's PR open: the carry is ahead
    assert ok, log
    before = yaml.safe_load(remote.show("main", QUEUE))
    after = yaml.safe_load(remote.show("main", QUEUE))
    _resolve_fading("2026-11-12")(after)                  # a person's own pull request to main
    _passes_the_pull_request_gates(before, after)
    _edit_main(remote, _resolve_fading("2026-11-12"))
    resolved = _queue(remote.show("main", QUEUE))[("fading", "2026-11-02")]

    ok, log = _week(remote, 3, [UP, DOWN], DATES="sources/scores/widget.yaml")
    assert ok, log
    assert "fading (first seen 2026-11-02): taken whole from main" in log, log
    assert "the carry had" in log and "runs_seen 2" in log, log    # what the carry's record said
    for week, date in ((3, "2026-11-16"), (4, "2026-11-23")):
        if week == 4:
            ok, log = _week(remote, week, [UP, DOWN], DATES="sources/scores/widget.yaml")
            assert ok, log
        carried = _carried(remote)
        assert carried[("fading", "2026-11-02")] == resolved
        assert carried[("climbing", "2026-11-02")]["consecutive_runs"] == week
        _delivered_in_full(remote, date)


def test_a_late_resolution_on_main_is_recovered_from_run_after_run_with_no_hand_repair(tmp_path):
    """A reviewer re-bands `fading` and resolves its entry on week 1's PR, which merges after week 2
    ran, so the carry is ahead of main. The next run reconciles the two and passes its gates; later
    evidence that `fading` disagrees again opens a fresh entry and leaves the resolved one alone;
    every run succeeds, and every merge keeps the history main had."""
    remote = _remote(tmp_path)
    prs = lambda: sorted(pr["head"] for pr in remote.prs())          # noqa: E731
    pr_of = "adoption-freshness/{}".format
    first = ("fading", "2026-11-02")

    def merge(date):
        before = yaml.safe_load(remote.show("main", QUEUE)) if QUEUE in _main_files(remote) else None
        remote.merge(pr_of(date))
        assert dq.history_problems(before, yaml.safe_load(remote.show("main", QUEUE))) == []

    # Weeks 1 and 2: `fading` reads a band below its recorded 4, and week 1's PR waits for review.
    for week, date in ((1, "2026-11-02"), (2, "2026-11-09")):
        ok, log = _week(remote, week, [UP, DOWN])
        assert ok, log
        assert prs() == [pr_of(d) for d in ("2026-11-02", "2026-11-09")[:week]]
        assert _carried(remote)[first]["runs_seen"] == week
    assert QUEUE not in _main_files(remote)

    # The reviewer re-bands `fading` to 3 and resolves its entry on week 1's PR, which then merges.
    doc = yaml.safe_load(remote.show(pr_of("2026-11-02"), QUEUE))
    _resolve_fading("2026-11-10")(doc)
    _passes_the_pull_request_gates(None, doc)
    _commit(remote, pr_of("2026-11-02"), QUEUE, dq.dump(doc))
    merge("2026-11-02")
    resolved = _queue(remote.show("main", QUEUE))[first]
    assert _carried(remote)[first]["resolution"] is None and _carried(remote)[first]["runs_seen"] == 2

    # Week 3: the route now measures the new recorded band. The run takes main's resolution whole
    # over the carry's open entry, passes its gates, and delivers the queue.
    ok, log = _week(remote, 3, [UP, _row("fading", 3, 3)], DATES="sources/scores/widget.yaml")
    assert ok, log
    assert "fading (first seen 2026-11-02): taken whole from main" in log, log
    week3 = _carried(remote)
    assert week3[first] == resolved
    assert [k for k in week3 if k[0] == "fading"] == [first]                 # nothing open for it
    assert week3[("climbing", "2026-11-02")]["consecutive_runs"] == 3         # week 2 kept
    assert prs() == [pr_of("2026-11-09"), pr_of("2026-11-16")]
    _delivered_in_full(remote, "2026-11-16")
    merge("2026-11-16")                     # week 2's PR is stale; the newer one merges (runbook)

    # Weeks 4 and 5: `fading` reads below its new band. A fresh entry opens and runs on; the
    # resolved one is never reopened or changed.
    for week, date in ((4, "2026-11-23"), (5, "2026-11-30")):
        ok, log = _week(remote, week, [UP, _row("fading", 3, 2)], DATES="sources/scores/widget.yaml")
        assert ok, log
        carried = _carried(remote)
        assert carried[first] == resolved
        fresh = carried[("fading", "2026-11-23")]
        assert (fresh["recorded_level"], fresh["measured_level"], fresh["direction"]) == (3, 2, "down")
        assert (fresh["runs_seen"], fresh["consecutive_runs"], fresh["status"]) == (week - 3, week - 3, "watching")
        assert fresh["resolution"] is None and fresh["first_run_id"] == "run-4"
        assert carried[("climbing", "2026-11-02")]["consecutive_runs"] == week
        assert pr_of(date) in prs()
        _delivered_in_full(remote, date)
        merge(date)

    # With main holding the newest queue, the same read again counts nothing and the carry goes.
    ok, log = _week(remote, 5, [UP, _row("fading", 3, 2)], FAKE_DATE="2026-12-01")
    assert ok, log
    assert "already recorded" in log
    assert remote.head(CARRY) == "" and pr_of("2026-12-01") not in prs()
    final = _queue(remote.show("main", QUEUE))
    assert final[first] == resolved and final[("fading", "2026-11-23")]["runs_seen"] == 2


def test_a_queue_that_would_fail_its_gate_goes_nowhere_and_the_dates_go_ahead(tmp_path):
    remote = _remote(tmp_path)
    ok, log = _week(remote, 1, [UP, DOWN])
    assert ok, log
    week1 = remote.show(CARRY, CARRY_FILE)
    ok, log = _week(remote, 2, [UP, DOWN])
    assert ok, log
    remote.merge("adoption-freshness/2026-11-09")
    _commit(remote, CARRY, CARRY_FILE, week1 + "\n")     # someone rolls the carry back a week by hand
    head = remote.head(CARRY)

    ok, log = _week(remote, 3, [UP, DOWN], DATES="sources/scores/widget.yaml")
    assert not ok, log
    assert "QUEUE NOT UPDATED" in log and "against origin/main: runs:" in log, log
    assert remote.head(CARRY) == head                                      # left as it was
    branch = "adoption-freshness/2026-11-16"
    assert branch in [pr["head"] for pr in remote.prs()]                   # the dates went ahead
    assert remote.show(branch, QUEUE) == remote.show("main", QUEUE)        # without the queue
    assert log.rstrip().endswith("the carry branch is unchanged.")

    # The repair the runbook gives: main holds everything, so the carry is deleted by hand.
    git(remote.bare, "update-ref", "-d", f"refs/heads/{CARRY}", env=remote.env)
    ok, log = _week(remote, 4, [UP, DOWN])
    assert ok, log
    climbing = _carried(remote)[("climbing", "2026-11-02")]
    assert (climbing["runs_seen"], climbing["consecutive_runs"]) == (3, 1)   # week 3 never counted
    assert [r["run_id"] for r in yaml.safe_load(remote.show(CARRY, CARRY_FILE))["runs"]] == [
        "run-1", "run-2", "run-4"]


def test_an_edit_on_main_that_cannot_be_merged_fails_the_queue_but_not_the_dates(tmp_path):
    remote = _remote(tmp_path)
    ok, log = _week(remote, 1, [UP, DOWN])
    assert ok, log
    remote.merge("adoption-freshness/2026-11-02")
    ok, log = _week(remote, 2, [UP, DOWN])                    # week 2's PR is never merged
    assert ok, log
    head = remote.head(CARRY)
    _edit_main(remote, lambda doc: doc["disagreements"].pop())   # someone deleted an entry on main

    ok, log = _week(remote, 3, [UP, DOWN], DATES="sources/scores/widget.yaml")
    assert not ok, log
    assert "QUEUE NOT UPDATED" in log and "never deleted" in log, log
    assert remote.head(CARRY) == head                                      # the carry is untouched
    branch = "adoption-freshness/2026-11-16"
    assert branch in [pr["head"] for pr in remote.prs()]                   # the dates went ahead
    assert remote.show(branch, "sources/scores/widget.yaml").endswith("# re-dated 2026-11-16")
    assert remote.show(branch, QUEUE) == remote.show("main", QUEUE)        # without the queue
    summary = (remote.tmp / "summary.md").read_text()
    assert "QUEUE NOT UPDATED" in summary.split("### Persistent disagreement queue")[-1]


def test_a_carry_that_does_not_parse_fails_the_queue_loudly_and_the_dates_go_ahead(tmp_path):
    remote = _remote(tmp_path)
    ok, log = _week(remote, 1, [UP, DOWN])
    assert ok, log
    _commit(remote, CARRY, CARRY_FILE, "version: 1\nruns: [unclosed\n")
    head = remote.head(CARRY)

    ok, log = _week(remote, 2, [UP, DOWN], DATES="sources/scores/widget.yaml")
    assert not ok, log
    assert f"the carry branch's {CARRY_FILE}" in log and "is not YAML" in log, log
    assert remote.head(CARRY) == head
    branch = "adoption-freshness/2026-11-09"
    assert branch in [pr["head"] for pr in remote.prs()]
    assert QUEUE not in _files(remote, branch)
    assert "QUEUE NOT UPDATED" in (remote.tmp / "summary.md").read_text()


def test_an_unbound_first_read_writes_no_queue_anywhere(tmp_path):
    remote = _remote(tmp_path)
    ok, log = _week(remote, 1, [UP, DOWN], binding={"binding_status": "unbound"})
    assert ok, log
    assert "no file written" in log, log
    assert remote.head(CARRY) == "" and remote.prs() == []


def test_a_week_whose_pull_request_or_gates_fail_after_the_carry_write_is_kept(tmp_path):
    remote = _remote(tmp_path)
    ok, log = _week(remote, 1, [UP, DOWN])
    assert ok, log

    ok, log = _week(remote, 2, [UP, DOWN], GH_FAIL="pr-create")
    assert not ok and "gh pr create failed" in log, log
    assert _carried(remote)[("climbing", "2026-11-02")]["consecutive_runs"] == 2

    ok, log = _week(remote, 3, [UP, DOWN], GATE_FAIL="1")
    assert not ok and "--- Gates on the result: exit 1" in log, log
    assert "--- Open the re-dating PR" not in log
    assert _carried(remote)[("climbing", "2026-11-02")]["consecutive_runs"] == 3

    ok, log = _week(remote, 4, [UP, DOWN])
    assert ok, log
    climbing = _carried(remote)[("climbing", "2026-11-02")]
    assert (climbing["consecutive_runs"], climbing["runs_seen"]) == (4, 4)
    assert _queue(_pr_queue(remote, "2026-11-23")) == _carried(remote)


def test_a_same_day_re_dispatch_fails_at_the_dates_push_and_keeps_its_week(tmp_path):
    remote = _remote(tmp_path)
    ok, log = _week(remote, 1, [UP, DOWN])
    assert ok, log
    ok, log = _week(remote, 2, [UP, DOWN])
    assert ok, log
    first = remote.head("adoption-freshness/2026-11-09")

    # A newer read dispatched the same day: the carry takes it, then the push of the day's
    # dates branch is refused because the morning's branch already holds a different commit.
    ok, log = _week(remote, 3, [UP, DOWN], FAKE_DATE="2026-11-09")
    assert not ok and "--- Open the re-dating PR: exit 1" in log and "rejected" in log, log
    assert remote.head("adoption-freshness/2026-11-09") == first
    assert _carried(remote)[("climbing", "2026-11-02")]["consecutive_runs"] == 3

    # The next day's run counts nothing twice and delivers the newer queue.
    ok, log = _week(remote, 3, [UP, DOWN], FAKE_DATE="2026-11-10")
    assert ok, log
    assert "already recorded" in log
    assert _queue(_pr_queue(remote, "2026-11-10")) == _carried(remote)
