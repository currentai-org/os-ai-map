"""Consecutive weekly runs of the adoption reconciliation, carrying the persistent disagreement queue.

Each test runs `.github/workflows/adoption-reconciliation.yml`'s own steps (`tests/bridge_harness.py`)
once per simulated week against a local bare remote, with the week's reconciliation read handed in
as a file. It asserts what the queue's carry branch, `main` and the re-dating pull requests hold
after every run: a disagreement's history runs on across weeks whose pull request is closed, never
merged, or never opened because the run failed; a run of the same read twice counts it once; a
resolved disagreement stays in the file; and the carry is deleted only once `main` holds the queue.
The rules the queue applies are `tests/test_disagreement_queue.py`'s.
"""
from __future__ import annotations

import datetime
import json
import shutil

import yaml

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


def _week(remote, week, rows, **env):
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
    path = remote.tmp / f"read-{remote.day_no + 1}.json"
    path.write_text(json.dumps(read))
    env.setdefault("FAKE_DATE", (started + datetime.timedelta(days=1)).date().isoformat())
    return remote.day(WORKFLOW, JOB, READ=str(path), GITHUB_STEP_SUMMARY=str(remote.tmp / "summary.md"), **env)


def _queue(text):
    return {(e["product_slug"], e["first_seen"]): e for e in (yaml.safe_load(text) or {}).get("disagreements", [])}


def _main_files(remote):
    return git(remote.bare, "ls-tree", "-r", "--name-only", remote.head("main")).splitlines()


def _carried(remote):
    return _queue(remote.show(CARRY, CARRY_FILE))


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
