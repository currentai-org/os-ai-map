import json

from build import check_history_capture as C

GITHUB = C.HistoryModel("currentai.osaimap_history.github_artifact_state", "currentai.signal_github.artifact_state",
                        "fetched_at")
TRIAL = C.HistoryModel("currentai.osaimap_history.product_adoption", "currentai.observations.product_adoption_current",
                       "fetched_at", status="trial")


def _answer(captured, swept):
    return lambda sql: [{"captured": captured, "swept": swept}]


def test_a_model_holding_its_upstreams_latest_sweep_is_ok():
    (finding,) = C.check((GITHUB,), query=_answer("2026-11-29", "2026-11-29"))
    assert finding.outcome == C.OK


def test_a_run_that_read_a_stale_upstream_is_behind():
    (finding,) = C.check((GITHUB,), query=_answer("2026-11-22", "2026-11-29"))
    assert finding.outcome == C.BEHIND and "before the upstream's next sweep" in finding.detail


def test_a_late_upstream_is_not_a_history_failure():
    # Neither has a new date yet: the upstream did not sweep, so the model is not behind it.
    (finding,) = C.check((GITHUB,), query=_answer("2026-11-22", "2026-11-22"))
    assert finding.outcome == C.OK


def test_a_model_dated_by_anything_but_the_sweep_is_caught():
    (finding,) = C.check((GITHUB,), query=_answer("2026-11-30", "2026-11-29"))
    assert finding.outcome == C.AHEAD


def test_an_empty_model_or_upstream_is_not_ok():
    assert C.check((GITHUB,), query=_answer(None, "2026-11-29"))[0].outcome == C.BEHIND
    assert C.check((GITHUB,), query=_answer(float("nan"), "2026-11-29"))[0].outcome == C.BEHIND
    assert C.check((GITHUB,), query=_answer("2026-11-22", "NaT"))[0].outcome == C.NO_SWEEP


def test_a_failed_reading_is_unreadable_and_never_ok():
    def broken(sql):
        raise RuntimeError("Table currentai.osaimap_history.github_artifact_state not found")
    (finding,) = C.check((GITHUB,), query=broken)
    assert finding.outcome == C.UNREADABLE and "not found" in finding.detail


def test_trial_models_are_not_checked():
    assert C.check((TRIAL,), query=_answer(None, None)) == []


def test_the_query_dates_the_upstream_by_the_same_column_as_the_model():
    sql = C.capture_query(GITHUB)
    assert "max(observed_date) FROM currentai.osaimap_history.github_artifact_state" in sql
    assert "max(CAST(fetched_at AS DATE)) FROM currentai.signal_github.artifact_state" in sql


def test_timestamps_compare_by_day():
    (finding,) = C.check((GITHUB,), query=_answer("2026-11-29 00:00:00", "2026-11-29T03:12:44"))
    assert finding.outcome == C.OK


def test_every_history_table_lives_in_the_history_dataset_without_repeating_its_name():
    for model in C.HISTORY_MODELS:
        org, dataset, table = model.table.split(".")
        assert (org, dataset) == ("currentai", "osaimap_history")
        assert "history" not in table
        assert model.status in ("scheduled", "trial")


def test_the_cli_exits_1_when_any_model_is_not_ok(capsys):
    answers = iter([[{"captured": "2026-11-29", "swept": "2026-11-29"}]] +
                   [[{"captured": "2026-11-22", "swept": "2026-11-29"}]] * 20)
    assert C.main(["--json"], query=lambda sql: next(answers)) == 1
    findings = json.loads(capsys.readouterr().out)
    assert findings[0]["outcome"] == "ok" and findings[1]["outcome"] == "behind"
    assert len(findings) == sum(m.status == "scheduled" for m in C.HISTORY_MODELS)


def test_the_cli_exits_0_when_every_model_holds_its_sweep(capsys):
    assert C.main([], query=_answer("2026-11-29", "2026-11-29")) == 0
    out = capsys.readouterr().out
    assert out.count("ok  ") == len(C.HISTORY_MODELS)


def test_only_tables_that_exist_in_production_are_listed():
    # A listed table is one this check reads, so build/assets.py needs a contract for it; the two
    # trial models run in scratch and join the list when their production tables exist.
    tables = {m.table for m in C.HISTORY_MODELS}
    assert "currentai.osaimap_history.identity_candidates" not in tables
    assert "currentai.osaimap_history.product_adoption" not in tables
    assert all(m.status == "scheduled" for m in C.HISTORY_MODELS)


def test_the_history_models_are_the_contracted_mirrors():
    from build import assets
    contracted = {d["table"] for d in assets.dependencies() if d["table"].startswith("currentai.osaimap_history.")}
    assert contracted == {m.table for m in C.HISTORY_MODELS}
