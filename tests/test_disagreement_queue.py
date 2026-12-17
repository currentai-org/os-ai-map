"""The persistent disagreement queue records every disagreement run after run, and changes nothing else.

`build/disagreement_queue.py` folds each weekly reconciliation read into
`sources/snapshots/adoption_disagreements.yaml`. These pin what it may count (a bound read of a
SCHEDULED run, once per run), how a disagreement's run of consecutive weeks is counted and broken,
when a tier change comes due under the weekly thresholds, that a route disagreement never does,
why an entry is resolved, and that a resolved entry is kept. The negative property matters as much:
the queue is the only thing it writes, so no status in it ever re-bands an axis or moves a date.

The workflow half, the queue carried on its branch across runs whose pull requests fail, close or
never merge, is `tests/test_disagreement_queue_days.py`.
"""

from __future__ import annotations

import copy
import datetime
import json
from pathlib import Path

import pytest
import yaml

from build import adoption_freshness as af
from build import disagreement_queue as dq
from build import proposals

_UTC = datetime.timezone.utc
NOW = datetime.datetime(2026, 12, 14, 6, 0, tzinfo=_UTC)
ROUTE = "pypi.downloads_30d"
STARS = "github.stargazers_count"


@pytest.fixture(autouse=True)
def _pin_the_clock(monkeypatch):
    monkeypatch.setattr(af, "_utcnow", lambda: NOW)


def _row(slug="widget", recorded=3, measured=4, recorded_instrument="usage_volume",
         measured_instrument="usage_volume", route=ROUTE, as_of="2026-12-10"):
    """One reconciliation row as `build.adoption_freshness --json-out` writes it."""
    comparable = (measured is not None and recorded is not None
                  and measured_instrument == recorded_instrument)
    return {
        "product_slug": slug, "category_slug": "cat", "route_id": route,
        "recorded_level": recorded, "recorded_instrument_type": recorded_instrument,
        "measured_level": measured,
        "measured_instrument_type": measured_instrument if measured is not None else None,
        "raw_value": "1234", "measurement_as_of": f"{as_of} 00:00:00+00:00",
        "route_authority": "authoritative",
        "delta": (measured - recorded) if comparable else None,
    }


def _week(n: int) -> datetime.datetime:
    """The Sunday materialization of week `n`, the last of them a day before NOW."""
    return datetime.datetime(2026, 12, 13, 3, 30, tzinfo=_UTC) - datetime.timedelta(weeks=12 - n)


def _day(n: int) -> str:
    """The date week `n`'s read ran on, the Monday after its materialization."""
    return (_week(n) + datetime.timedelta(days=1)).date().isoformat()


def _read(rows, week=12, run=None, snapshot=None, **binding):
    started = _week(week)
    return {
        "snapshot": {"observation_snapshot_id": snapshot or f"snap-{week}"},
        "binding": {
            "binding_status": "bound", "model": "observations.product_adoption_current",
            "materialization_id": f"mat-{week}", "run_id": run or f"run-{week}",
            "materialized_at": NOW.isoformat(), "read_at": (started + datetime.timedelta(days=1)).isoformat(),
            "run_trigger_type": "SCHEDULED", "run_status": "SUCCESS",
            "run_started_at": started.isoformat(), **binding,
        },
        "rows": rows,
    }


def _runs(weeks_of_rows, start=1, doc=None, ended=()):
    """Fold a read per consecutive week, `start` onwards. Returns the queue."""
    doc = doc or dq.empty()
    for offset, rows in enumerate(weeks_of_rows):
        doc, _ = dq.update(doc, _read(rows, week=start + offset), ended)
    return doc


def _entries(doc, slug="widget"):
    return [e for e in doc["disagreements"] if e["product_slug"] == slug]


def _open(doc, slug="widget"):
    [entry] = [e for e in _entries(doc, slug) if e["resolution"] is None]
    return entry


def test_a_disagreement_is_kept_in_the_persistent_queue_run_after_run():
    rows = [_row("up", 3, 4), _row("down", 4, 3), _row("same", 3, 3),
            _row("stars", 4, 3, measured_instrument="stars_fallback", route=STARS),
            _row("abstained", 3, None)]
    doc = _runs([rows])
    assert {e["product_slug"]: (e["kind"], e["direction"], e["status"]) for e in doc["disagreements"]} == {
        "up": ("tier_change", "up", "watching"),
        "down": ("tier_change", "down", "watching"),
        "stars": ("route_disagreement", "down", "coverage_question"),
    }
    up = _open(doc, "up")
    assert (up["first_seen"], up["last_seen"], up["runs_seen"], up["consecutive_runs"]) == (
        _day(1), _day(1), 1, 1)
    assert up["raw_value"] == 1234 and up["measurement_as_of"] == "2026-12-10"
    assert doc["runs"] == [{"run_id": "run-1", "run_started_at": _week(1).isoformat(),
                            "observation_snapshot_id": "snap-1", "read_on": _day(1)}]

    doc = _runs([rows], start=2, doc=doc)
    up = _open(doc, "up")
    assert (up["first_seen"], up["last_seen"], up["runs_seen"], up["consecutive_runs"]) == (
        _day(1), _day(2), 2, 2)
    assert dq.problems(json.loads(json.dumps(doc))) == []


@pytest.mark.parametrize("binding", [
    {"binding_status": "unbound", "reason": "the frozen baseline records no source run"},
    {"run_trigger_type": "MANUAL"},
    {"run_status": "FAILED"},
    {"materialized_at": (NOW - datetime.timedelta(days=30)).isoformat()},
])
def test_a_read_that_could_not_date_an_axis_changes_nothing(binding):
    before = _runs([[_row()]])
    after, log = dq.update(before, _read([_row(), _row("other", 2, 4)], week=2, **binding))
    assert after == before
    assert log and log[0].startswith("queue unchanged")


@pytest.mark.parametrize("same", ["run", "snapshot"])
def test_a_second_read_of_the_same_run_counts_nothing(same):
    doc = _runs([[_row()]])
    again = _read([_row(), _row("other", 2, 4)], week=2,
                  run="run-1" if same == "run" else None,
                  snapshot="snap-1" if same == "snapshot" else None)
    after, log = dq.update(doc, again)
    assert after == doc and "already recorded" in log[0]


def test_a_higher_band_comes_due_for_a_proposal_on_the_second_consecutive_week():
    doc = _runs([[_row(measured=4)]])
    assert _open(doc)["status"] == "watching" and _open(doc)["due_since"] is None
    doc = _runs([[_row(measured=5)]], start=2, doc=doc)     # higher again, by more: the same one
    entry = _open(doc)
    assert (entry["status"], entry["consecutive_runs"], entry["measured_level"]) == ("proposal_due", 2, 5)
    assert entry["due_since"] == entry["last_seen"]
    assert len(_entries(doc)) == 1


def test_a_lower_band_comes_due_for_an_investigation_only_after_eight_consecutive_weeks():
    doc = _runs([[_row(recorded=4, measured=3)]] * (dq.DECLINE_RUNS - 1))
    assert _open(doc)["status"] == "watching"
    assert _open(doc)["consecutive_runs"] == dq.DECLINE_RUNS - 1
    doc = _runs([[_row(recorded=4, measured=3)]], start=dq.DECLINE_RUNS, doc=doc)
    assert _open(doc)["status"] == "investigation_due"


def test_a_route_disagreement_is_a_coverage_question_however_long_it_lasts():
    stars = _row(recorded=4, measured=3, measured_instrument="stars_fallback", route=STARS)
    doc = _runs([[stars]] * 10)
    entry = _open(doc)
    assert (entry["status"], entry["consecutive_runs"], entry["due_since"]) == ("coverage_question", 10, None)


def test_a_missed_week_or_an_unmeasured_week_breaks_the_run_but_not_the_entry():
    doc = _runs([[_row(recorded=4, measured=3)]] * 3)
    doc, _ = dq.update(doc, _read([_row(recorded=4, measured=None)], week=4))
    entry = _open(doc)
    assert (entry["consecutive_runs"], entry["runs_seen"], entry["resolution"]) == (0, 3, None)
    doc, _ = dq.update(doc, _read([_row(recorded=4, measured=3)], week=5))
    assert _open(doc)["consecutive_runs"] == 1
    doc, _ = dq.update(doc, _read([_row(recorded=4, measured=3)], week=6))
    assert _open(doc)["consecutive_runs"] == 2
    doc, _ = dq.update(doc, _read([_row(recorded=4, measured=3)], week=8))   # week 7 never counted
    assert (_open(doc)["consecutive_runs"], _open(doc)["runs_seen"]) == (1, 6)


def test_a_due_status_stays_until_the_disagreement_is_resolved():
    doc = _runs([[_row()]] * 2)
    assert _open(doc)["status"] == "proposal_due"
    doc, _ = dq.update(doc, _read([_row(measured=None)], week=3))
    assert _open(doc)["status"] == "proposal_due"
    doc, _ = dq.update(doc, _read([_row(measured=3)], week=4))
    [entry] = _entries(doc)
    assert (entry["status"], entry["resolution"], entry["due_since"]) == (
        "resolved", "measured_band_matched", _day(2))


@pytest.mark.parametrize("later,resolution,reopens", [
    (_row(recorded=3, measured=3), "measured_band_matched", False),
    (_row(recorded=4, measured=4), "recorded_band_changed", False),
    (_row(recorded=2, measured=4), "recorded_band_changed", True),
    (_row(recorded=3, measured=2), "superseded", True),
    (_row(recorded=3, measured=4, measured_instrument="stars_fallback", route=STARS), "superseded", True),
    (_row(recorded=3, measured=3, measured_instrument="stars_fallback", route=STARS), "superseded", False),
    (_row(recorded=4, measured=None), "recorded_band_changed", False),
    (_row(recorded=None, measured=4), "no_recorded_band", False),
    (None, "no_recorded_band", False),
])
def test_a_resolved_disagreement_is_kept_not_deleted(later, resolution, reopens):
    doc = _runs([[_row()]] * 2)
    doc, _ = dq.update(doc, _read([later] if later else [], week=3))
    first = _entries(doc)[0]
    assert (first["status"], first["resolution"], first["resolved_on"]) == ("resolved", resolution, _day(3))
    assert first["runs_seen"] == 2 and first["due_since"] is not None    # its history stays as it was
    assert len(_entries(doc)) == (2 if reopens else 1)
    if reopens:
        assert _open(doc)["first_seen"] == _day(3) and _open(doc)["consecutive_runs"] == 1
    for week in (4, 5):                                                   # and stays, run after run
        doc, _ = dq.update(doc, _read([], week=week))
        assert _entries(doc)[0] == first
    assert dq.problems(json.loads(json.dumps(doc))) == []


def test_a_route_disagreement_whose_levels_meet_is_resolved_as_matched():
    stars = dict(recorded_instrument="usage_volume", measured_instrument="stars_fallback", route=STARS)
    doc = _runs([[_row(recorded=4, measured=3, **stars)]])
    doc, _ = dq.update(doc, _read([_row(recorded=4, measured=4, **stars)], week=2))
    assert _entries(doc)[0]["resolution"] == "measured_band_matched"


def test_an_ended_product_is_resolved_and_not_reopened():
    doc = _runs([[_row()]])
    doc = _runs([[_row()]] * 2, start=2, doc=doc, ended={"widget"})
    [entry] = _entries(doc)
    assert entry["resolution"] == "product_ended" and entry["runs_seen"] == 1


def test_the_update_changes_nothing_it_was_handed():
    doc = _runs([[_row()]])
    read = _read([_row(measured=3)], week=2)
    frozen = (copy.deepcopy(doc), copy.deepcopy(read))
    dq.update(doc, read)
    assert (doc, read) == frozen


def test_the_command_writes_the_queue_and_nothing_else(tmp_path):
    scores = tmp_path / "sources" / "scores"
    scores.mkdir(parents=True)
    score = scores / "widget.yaml"
    score.write_text("adoption:\n  level: 3\n  last_verified: '2026-11-01'\n")
    (tmp_path / "sources" / "products").mkdir()
    read = tmp_path / "read.json"
    read.write_text(json.dumps(_read([_row(), _row("other", 2, 4)])))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert dq.main(["update", "--read", str(read)], root=tmp_path) == 0
    after = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    queue = tmp_path / dq.QUEUE_PATH
    assert set(after) - set(before) == {queue}
    assert all(after[p] == before[p] for p in before)
    assert dq.main(["check"], root=tmp_path) == 0
    text = queue.read_text()
    assert dq.main(["update", "--read", str(read)], root=tmp_path) == 0   # the same run again
    assert queue.read_text() == text


def test_the_file_reads_back_as_it_was_written():
    doc = _runs([[_row(), _row("stars", 4, 3, measured_instrument="stars_fallback", route=STARS)]] * 2)
    text = dq.dump(doc)
    assert yaml.safe_load(text) == json.loads(json.dumps(doc))
    assert len(text.splitlines()) == 3 + len(doc["runs"]) + len(doc["disagreements"])  # one line each


def _broken(mutate):
    doc = json.loads(json.dumps(_runs([[_row(), _row("down", 4, 3)]] * 2)))
    mutate(doc)
    return dq.problems(doc)


@pytest.mark.parametrize("mutate,expected", [
    (lambda d: d["disagreements"].append(dict(d["disagreements"][0])), "one open disagreement at a time"),
    (lambda d: d["disagreements"][-1].update(status="watching"), "does not follow from the entry"),
    (lambda d: d["disagreements"][-1].update(direction="down"), "does not match recorded"),
    (lambda d: d["disagreements"][-1].update(last_run_id="run-99"), "names a run the queue does not record"),
    (lambda d: d["disagreements"][-1].update(resolved_on="2026-12-20"), "set together or not at all"),
    (lambda d: d["disagreements"][-1].update(first_seen="2027-01-01"), "first_seen is after last_seen"),
    (lambda d: d["disagreements"][-1].update(consecutive_runs=9), "more consecutive runs than runs seen"),
    (lambda d: d["disagreements"][-1].update(runs_seen=1, consecutive_runs=1), "fewer runs than its threshold"),
    (lambda d: d["disagreements"][-1].update(recorded_level=7), "schema"),
    (lambda d: d["runs"].append(dict(d["runs"][0])), "a run is recorded twice"),
])
def test_the_gate_refuses_a_queue_that_breaks_its_invariants(mutate, expected):
    found = _broken(mutate)
    assert any(expected in line for line in found), found


def test_the_check_command_fails_a_broken_queue_and_passes_an_absent_one(tmp_path):
    assert dq.main(["check"], root=tmp_path) == 0
    queue = tmp_path / dq.QUEUE_PATH
    queue.parent.mkdir(parents=True)
    queue.write_text(dq.dump(_runs([[_row()]] * 2)))
    assert dq.main(["check"], root=tmp_path) == 0
    queue.write_text(queue.read_text().replace("status: proposal_due", "status: watching"))
    assert dq.main(["check"], root=tmp_path) == 1


def test_ci_and_the_weekly_gates_run_the_check():
    root = Path(__file__).resolve().parents[1]
    for workflow in ("validate.yml", "adoption-reconciliation.yml"):
        assert "uv run python -m build.disagreement_queue check" in (
            root / ".github" / "workflows" / workflow).read_text(), workflow


def test_the_queue_on_this_checkout_is_sound():
    path = Path(__file__).resolve().parents[1] / dq.QUEUE_PATH
    if not path.exists():
        pytest.skip("no weekly run has delivered the queue to this checkout yet")
    assert dq.problems(yaml.safe_load(path.read_text())) == []


def test_the_workflow_names_the_queue_and_its_carry_the_modules_own_way():
    root = Path(__file__).resolve().parents[1]
    job = yaml.safe_load((root / ".github/workflows/adoption-reconciliation.yml").read_text())["jobs"]["reconcile"]
    assert job["env"]["QUEUE"] == str(dq.QUEUE_PATH)
    assert job["env"]["QUEUE_CARRY"] == proposals.CARRY_PREFIX + proposals.DISAGREEMENTS
    run = "\n".join(step.get("run", "") for step in job["steps"])
    assert dq.CARRY_FILES[dq.DISAGREEMENTS] == proposals.carry_file(proposals.DISAGREEMENTS)
    assert 'disagreement_queue start --carry "$QUEUE_SHA"' in run
    assert f"--kind {proposals.DISAGREEMENTS}" in run


def test_any_queue_is_carried_and_only_an_empty_file_deletes_the_carry(tmp_path):
    text = dq.dump(_runs([[]]))                            # a run, and no disagreement at all
    assert proposals.carried_count(proposals.DISAGREEMENTS, text) > 0
    assert proposals.carried_count(proposals.DISAGREEMENTS, "") == 0
    assert proposals.carried_count(proposals.COUNTERS, "source,product_slug\n") == 0


# ── Nothing lost: the history gate, and main's edits merged rather than overwritten ──────────

def _plain(doc):
    return json.loads(json.dumps(doc))


def test_a_queue_that_only_grew_keeps_its_history():
    base = _plain(_runs([[_row(), _row("down", 4, 3)]] * 2))
    later, _ = dq.update(base, _read([_row(measured=3), _row("down", 4, 3)], week=3))
    later, _ = dq.update(later, _read([_row("down", 4, 3)], week=4))
    assert dq.history_problems(base, _plain(later)) == []


@pytest.mark.parametrize("mutate,expected", [
    (lambda d: d["runs"].pop(), "the base's runs are not the first runs here"),
    (lambda d: d["runs"][0].update(read_on="2026-01-01"), "the base's runs are not the first runs here"),
    (lambda d: d["disagreements"].pop(0), "removed; a disagreement is marked resolved, never deleted"),
    (lambda d: d["disagreements"][-1].update(resolution="superseded"), "a resolved disagreement changed"),
])
def test_the_history_gate_refuses_a_queue_that_lost_anything(mutate, expected):
    base = _plain(_runs([[_row(), _row("down", 4, 3)]] * 2))
    base, _ = dq.update(base, _read([_row(measured=3), _row("down", 4, 3)], week=3))
    base = _plain(base)
    new = copy.deepcopy(base)
    mutate(new)
    assert any(expected in line for line in dq.history_problems(base, new))


def _repo(tmp_path, text):
    import subprocess
    queue = tmp_path / dq.QUEUE_PATH
    queue.parent.mkdir(parents=True)
    queue.write_text(text)
    env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.org", "HOME": str(tmp_path), "PATH": "/usr/bin:/bin"}
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "base"]):
        subprocess.run(["git", *args], cwd=tmp_path, env=env, check=True, capture_output=True)
    return queue


def test_check_against_a_base_ref_fails_a_deleted_file_and_a_ref_it_cannot_read(tmp_path, capsys):
    queue = _repo(tmp_path, dq.dump(_runs([[_row()]] * 2)))
    queue.unlink()                                            # a pull request deletes the queue
    assert dq.main(["check"], root=tmp_path) == 0             # no file is sound on its own...
    assert dq.main(["check", "--base-ref", "HEAD"], root=tmp_path) == 1   # ...but the base has one
    assert "the queue file was deleted" in capsys.readouterr().out
    queue.write_text(dq.dump(_runs([[_row()]] * 2)))
    assert dq.main(["check", "--base-ref", "origin/nowhere"], root=tmp_path) == 1   # fails closed
    assert "origin/nowhere is not a commit in this clone" in capsys.readouterr().out


def test_a_ref_without_the_file_reads_as_no_file_and_a_missing_ref_raises(tmp_path):
    _repo(tmp_path, "x: 1\n")
    assert dq._show(tmp_path, "HEAD", "no/such/file.yaml") is None
    assert dq._show(tmp_path, "HEAD", str(dq.QUEUE_PATH)) == "x: 1\n"
    with pytest.raises(dq.StartError, match="not a commit"):
        dq._show(tmp_path, "refs/heads/missing", str(dq.QUEUE_PATH))
    with pytest.raises(dq.StartError, match="not a commit"):
        dq.starting_queue(tmp_path, "", "origin/main")       # an unfetched main is not "no queue"


def test_check_against_a_base_ref_fails_a_copy_that_dropped_a_week(tmp_path):
    two = _runs([[_row()]] * 2)
    queue = _repo(tmp_path, dq.dump(two))
    three, _ = dq.update(two, _read([_row()], week=3))
    queue.write_text(dq.dump(three))
    assert dq.main(["check", "--base-ref", "HEAD"], root=tmp_path) == 0
    queue.write_text(dq.dump(_runs([[_row()]])))             # a conflict resolved to an older copy
    assert dq.main(["check"], root=tmp_path) == 0             # sound on its own...
    assert dq.main(["check", "--base-ref", "HEAD"], root=tmp_path) == 1   # ...but it lost a week


def _resolved_on_main():
    """A queue with one resolved and one open entry, as a run left it."""
    doc = _runs([[_row(), _row("down", 4, 3)]] * 2)
    doc, _ = dq.update(doc, _read([_row(measured=3), _row("down", 4, 3)], week=3))
    return _plain(doc)


def test_an_edit_made_on_main_is_merged_onto_the_newer_carry():
    base = _resolved_on_main()
    edited = copy.deepcopy(base)
    edited["disagreements"][-1]["resolution"] = "recorded_band_changed"      # a person's correction
    carry, _ = dq.update(base, _read([_row("down", 4, 3)], week=4))
    merged, applied, conflicts = dq.merge_edits(base, edited, _plain(carry))
    assert conflicts == [] and len(applied) == 1
    assert [e["resolution"] for e in merged["disagreements"]] == [None, "recorded_band_changed"]
    assert merged["runs"] == _plain(carry)["runs"]
    assert _open(merged, "down")["runs_seen"] == 4                           # the carry's week stays


@pytest.mark.parametrize("edit,expected", [
    (lambda d: d["disagreements"].pop(), "removed it; a disagreement is never deleted"),
    (lambda d: d["runs"].pop(), "changed the runs it records"),
    (lambda d: d["disagreements"][0].update(due_since="2026-01-01"), "was set to"),
])
def test_an_edit_on_main_that_would_drop_either_side_is_a_conflict(edit, expected):
    base = _resolved_on_main()
    edited = copy.deepcopy(base)
    edit(edited)
    carry = _plain(dq.update(base, _read([_row("down", 4, 3)], week=4))[0])
    carry["disagreements"][0]["due_since"] = "2026-02-02"                    # and on the carry, too
    _, _, conflicts = dq.merge_edits(base, edited, carry)
    assert any(expected in line for line in conflicts), conflicts


def test_an_unbound_read_with_no_queue_anywhere_writes_no_file(tmp_path):
    (tmp_path / "sources" / "products").mkdir(parents=True)
    read = tmp_path / "read.json"
    read.write_text(json.dumps(_read([_row()], binding_status="unbound", reason="the frozen baseline")))
    assert dq.main(["update", "--read", str(read)], root=tmp_path) == 0
    assert not (tmp_path / dq.QUEUE_PATH).exists()


def test_a_renamed_route_supersedes_the_open_entry_and_starts_its_streak_again():
    """Known behavior, documented in deploy-evaluation.md: the route is part of a disagreement."""
    doc = _runs([[_row()]] * 2)
    assert _open(doc)["status"] == "proposal_due"
    doc, _ = dq.update(doc, _read([_row(route="pypi.downloads_30d_v2")], week=3))
    old, new = _entries(doc)
    assert (old["resolution"], old["runs_seen"]) == ("superseded", 2)
    assert (new["runs_seen"], new["consecutive_runs"], new["status"]) == (1, 1, "watching")


def test_an_open_entry_resolved_on_main_is_taken_whole_while_the_carry_moved_on():
    base = _plain(_runs([[_row(), _row("down", 4, 3)]]))
    edited = copy.deepcopy(base)
    entry = next(e for e in edited["disagreements"] if e["product_slug"] == "down")
    entry.update(resolution="recorded_band_changed", resolved_on="2026-11-12", status="resolved")
    assert dq.problems(edited) == [] and dq.history_problems(base, edited) == []
    carry = _plain(dq.update(base, _read([_row(), _row("down", 4, 3)], week=2))[0])

    merged, applied, conflicts = dq.merge_edits(base, edited, carry)
    assert conflicts == []
    assert any("taken whole from main" in line and "runs_seen 2" in line for line in applied), applied
    assert dq.problems(merged) == [] and dq.history_problems(edited, merged) == []
    later, _ = dq.update(merged, _read([_row(), _row("down", 4, 3)], week=3))
    later = _plain(later)
    assert dq.history_problems(edited, later) == []           # the weekly gate holds after the run
    assert _open(later, "down")["runs_seen"] == 1             # seen again: a new entry
    assert _open(later)["consecutive_runs"] == 3              # and nothing else lost
