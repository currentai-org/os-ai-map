"""Consecutive daily runs of the bridge workflows, publication failing on some of them.

Each test runs the workflow's own steps (`tests/bridge_harness.py`) once per simulated day against a
local bare remote, with one way of failing to publish switched on for several days in a row, and
asserts what the carry branch, the rolling branch and its pull request hold after every day: a
candidate, or a counter reading, is never dropped while it is not on main, is delivered once
publication succeeds, and leaves the carry only when main has it or it is definitively rejected.
That a concurrent push is never overwritten or deleted is `tests/test_proposals.py`'s lease tests.
"""
import json

import pytest
import yaml

from tests.bridge_harness import Remote
from tests.test_candidates import _corpus as _registry, _github, _proposal as _candidate

BRANCH, CARRY = "proposals/new-candidate", "proposals-carry/new-candidate"
REGISTRY = "sources/registry/orchestration_agents.yaml"

AGED = _candidate({"github": "aged/agedkit"}, created_at="2026-12-01 09:00:00")
OTHER = _candidate({"github": "other/otherkit"}, created_at="2026-12-02 09:00:00")
OK = {"/repos/aged/agedkit": _github("aged/agedkit"), "/repos/other/otherkit": _github("other/otherkit"),
      "/repos/known/known": _github("known/known")}


def _bridge(tmp_path):
    remote = Remote(tmp_path)
    remote.seed(_registry)
    return remote


def _run(remote, window, http=None, **env):
    path = remote.tmp / f"window-{remote.day_no + 1}.jsonl"
    path.write_text("".join(json.dumps(p) + "\n" for p in window))
    return remote.day("proposals.yml", "bridge", KIND="new-candidate", WINDOW=str(path),
                      HTTP=json.dumps(http or OK), **env)


def _carried(remote):
    return {json.loads(line)["proposal_id"] for line in remote.show(CARRY, "carry.jsonl").splitlines()
            if line.strip()}


def _delivered(remote):
    """The registry slugs on the branch of the one open pull request."""
    [pr] = remote.prs()
    assert pr["head"] == BRANCH
    rows = (yaml.safe_load(remote.show(BRANCH, REGISTRY)) or {}).get("products") or []
    return {row["slug"] for row in rows} - {"tail-one", "lone-tool"}


def _fail(remote, failure, window):
    """One day on which publication fails the given way. The run must fail visibly."""
    env = {}
    if failure in ("pr-create", "pr-edit"):
        env["GH_FAIL"] = failure
    elif failure == "branch-push":
        remote.block(BRANCH)
    elif failure == "carry-write":
        remote.block(CARRY)
    elif failure == "carry-lease":
        env["RACE_CARRY"] = "1"
    ok, log = _run(remote, window, **env)
    remote.block(BRANCH, False)
    remote.block(CARRY, False)
    assert not ok, log
    assert WHY[failure] in log, log                   # it failed the way this day was meant to
    return log


#: What the run logs when publication fails each way.
WHY = {"pr-create": "HTTP 502: gh pr create failed", "pr-edit": "HTTP 502: gh pr edit failed",
       "branch-push": f"::error::Could not push {BRANCH}",
       "carry-write": f"::error::Could not update {CARRY}",
       "carry-lease": f"::notice::Did not update {CARRY}"}


@pytest.mark.parametrize("failure", ["pr-create", "pr-edit", "branch-push", "carry-write", "carry-lease"])
def test_a_candidate_survives_days_of_failed_publication_and_is_delivered_once_it_succeeds(tmp_path, failure):
    """AGED is in the read window on day 0 only. Publication then fails three days running, while
    OTHER enters the window. Both are delivered on the first day publication succeeds, are still in
    the rebuilt pull request the day after, and leave the carry only once that pull request merges."""
    remote = _bridge(tmp_path)
    if failure == "pr-create":
        log = _fail(remote, failure, [AGED])      # the branch is pushed, the pull request is not opened
        assert "HTTP 502: gh pr create failed" in log
        assert remote.prs() == []
    else:
        ok, log = _run(remote, [AGED])
        assert ok, log
        assert _delivered(remote) == {"agedkit"}
    assert _carried(remote) == {AGED["proposal_id"]}

    for _day in range(3):
        _fail(remote, failure, [OTHER])
        carried = _carried(remote)
        assert AGED["proposal_id"] in carried                        # not on main, so never dropped
        if failure in ("carry-write", "carry-lease"):
            assert carried == {AGED["proposal_id"]}                  # the write that failed changed nothing
        else:
            assert carried == {AGED["proposal_id"], OTHER["proposal_id"]}  # stored before publishing

    ok, log = _run(remote, [OTHER])                    # publication works again
    assert ok, log
    assert _delivered(remote) == {"agedkit", "otherkit"}
    assert _carried(remote) == {AGED["proposal_id"], OTHER["proposal_id"]}
    ok, log = _run(remote, [])                         # neither is in the window any more
    assert ok, log
    assert _delivered(remote) == {"agedkit", "otherkit"}
    assert _carried(remote) == {AGED["proposal_id"], OTHER["proposal_id"]}

    remote.merge(BRANCH)
    ok, log = _run(remote, [])                         # both come back already current
    assert ok, log
    assert remote.head(CARRY) == "" and remote.prs() == []


def test_a_transient_registry_failure_is_retried_on_every_run_and_never_taken_for_a_rejection(tmp_path):
    """FLAKY's registry answers 503, 429, 503 and 502 on four consecutive days, then 200. It stays
    carried, unapplied, every day until it resolves, and is delivered then. GONE (404) and KNOWN
    (already on the map) are definitive, and leave the carry on the first run."""
    remote = _bridge(tmp_path)
    flaky = _candidate({"github": "flaky/flakykit"}, created_at="2026-12-01 09:00:00")
    gone = _candidate({"github": "gone/gonekit"}, created_at="2026-12-01 09:00:00")
    known = _candidate({"github": "known/known"}, created_at="2026-12-01 09:00:00")
    window = [flaky, gone, known]
    for status in (503, 429, 503, 502):
        ok, log = _run(remote, window, http={**OK, "/repos/flaky/flakykit": [status, None]})
        assert ok, log
        assert _carried(remote) == {flaky["proposal_id"]}
        assert remote.prs() == [] and remote.head(BRANCH) == ""
        window = []                                    # only the first day's window holds them
    ok, log = _run(remote, [], http={**OK, "/repos/flaky/flakykit": _github("flaky/flakykit")})
    assert ok, log
    assert _delivered(remote) == {"flakykit"}
    assert _carried(remote) == {flaky["proposal_id"]}
    remote.merge(BRANCH)
    ok, log = _run(remote, [], http={**OK, "/repos/flaky/flakykit": _github("flaky/flakykit")})
    assert ok, log
    assert remote.head(CARRY) == ""


# The asset-counters workflow: the platform serves only its latest reading and replaces it on the
# Sunday sweep, so a reading must reach the carry on a day it is served.

PENDING, COUNTER_CARRY = "asset-counters/pending", "proposals-carry/asset-counters"
HISTORY = "sources/snapshots/asset_counters.csv"
HEADER = "source,product_slug,artifact_id,observed_at,counter,asset_count,captured_on\n"
R1, R2, R3 = "2026-12-06 00:00:00", "2026-12-13 00:00:00", "2026-12-20 00:00:00"


COUNTER_WHY = {"capture": "the warehouse did not answer",
               "branch-push": f"::error::Could not push {PENDING}",
               "carry-write": f"::error::Could not update {COUNTER_CARRY}",
               "carry-lease": f"::notice::Did not update {COUNTER_CARRY}"}


def _reading(observed, counter):
    return {"product_slug": "a", "artifact_id": "o/a", "observed_at": observed, "counter": counter,
            "asset_count": 1}


def _counters(tmp_path):
    def write(root):
        (root / "sources" / "snapshots").mkdir(parents=True)
        (root / HISTORY).write_text(HEADER + "github_release,a,o/a,2026-11-29 00:00:00,10,1,2026-11-30\n")
    remote = Remote(tmp_path)
    remote.seed(write)
    return remote


def _capture(remote, fresh, **env):
    return remote.day("asset-counters.yml", "capture", FRESH=json.dumps(fresh), **env)


def _observed(text):
    return {line.split(",")[3] for line in text.splitlines()[1:] if line.strip()}


@pytest.mark.parametrize("failure", ["capture", "branch-push", "carry-write", "carry-lease"])
def test_counter_readings_survive_days_of_failed_runs_and_are_delivered(tmp_path, failure):
    """R1 is captured and carried on day 0. Then three failing days: R2 is served on all of them,
    and, for a failed push, the sweep replaces it with R3 on the third. Every reading captured on a
    day it was served reaches the pending pull request once a run succeeds, and the carry empties
    only after that merges."""
    remote = _counters(tmp_path)
    ok, log = _capture(remote, [_reading(R1, 12)])
    assert ok, log
    assert _observed(remote.show(COUNTER_CARRY, "asset_counters.csv")) == {R1}
    served = [[_reading(R2, 15)], [_reading(R2, 15)],
              [_reading(R3, 19)] if failure == "branch-push" else [_reading(R2, 15)]]
    expected = {R1}
    for fresh in served:
        env = {}
        if failure == "capture":
            env["LIVE_FAIL"] = "1"
        elif failure == "branch-push":
            remote.block(PENDING)
        elif failure == "carry-write":
            remote.block(COUNTER_CARRY)
        elif failure == "carry-lease":
            env["RACE_CARRY"] = "1"
        before = remote.head(PENDING)
        ok, log = _capture(remote, fresh, **env)
        remote.block(PENDING, False)
        remote.block(COUNTER_CARRY, False)
        assert not ok, log
        assert COUNTER_WHY[failure] in log, log
        assert remote.head(PENDING) == before                    # the pending branch is untouched
        if failure == "branch-push":
            expected |= {r["observed_at"] for r in fresh}        # carried before the push failed
        assert _observed(remote.show(COUNTER_CARRY, "asset_counters.csv")) == expected

    last = [_reading(R3, 19)] if failure == "branch-push" else [_reading(R2, 15)]
    ok, log = _capture(remote, last)
    assert ok, log
    delivered = {"2026-11-29 00:00:00", R1, R2} | ({R3} if failure == "branch-push" else set())
    assert _observed(remote.show(PENDING, HISTORY)) == delivered
    assert [pr["head"] for pr in remote.prs()] == [PENDING]
    assert _observed(remote.show(COUNTER_CARRY, "asset_counters.csv")) == delivered - {"2026-11-29 00:00:00"}

    remote.merge(PENDING)
    ok, log = _capture(remote, [])
    assert ok, log
    assert remote.head(COUNTER_CARRY) == "" and remote.prs() == []
