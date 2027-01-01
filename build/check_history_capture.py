"""Did every history model capture its upstream's latest sweep?

Why it exists. Each upstream feed keeps one sweep and replaces it at the next (daily for
`signal_packages`, Sunday for the others), and a history model adds that sweep under its date
(daily at 08:00 UTC). A sweep not captured before the next one is gone for good, and the
platform sends no notice when a scheduled model run fails or reads a stale upstream. Ruling
R-2026-11-28-d makes this check the notice: `.github/workflows/history-capture.yml` runs it Sunday
and Wednesday at 10:00 UTC, and a failure opens an issue through `report-failure.yml`.

What it compares. For each model in `currentai.osaimap_history` (R-2026-11-28-a), the latest
`observed_date` it holds against the latest sweep date its upstream holds, taken from the same
upstream column the model dates its rows by (R-2026-12-31-a). It compares each model with its own
upstream, never with the calendar, so:

  * a successful run that read a stale upstream is caught: the model's date is behind;
  * an upstream sweep that ran late or not at all is not reported as a history failure: the model
    is not behind an upstream that has nothing newer;
  * `goodailist_repo_catalog`, dated by the catalog's own update time, needs no exception: when the
    site did not update, the upstream has no newer date either.

Outcomes, one per model: `ok`; `behind` (the model's latest date is older than its upstream's);
`unreadable` (a query failed, including a table that does not exist yet); `no_sweep` (the upstream
holds no dated row). Every outcome but `ok` exits 1. A model whose latest date is NEWER than its
upstream's is reported as `ahead` and also fails: it means the model is dated by something other
than the upstream sweep, which R-2026-12-31-a forbids.

The two models in trial (R-2026-11-28-e, -f) run in scratch, so they have no production table to
check. Each is added to `HISTORY_MODELS` when its review passes and it is created here. A model
listed with `status="trial"` would be skipped, but none is.

Usage:
    uv run python -m build.check_history_capture          # exits 1 on any model not ok
    uv run python -m build.check_history_capture --json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from dataclasses import asdict, dataclass

OK, BEHIND, AHEAD, UNREADABLE, NO_SWEEP = "ok", "behind", "ahead", "unreadable", "no_sweep"


@dataclass(frozen=True)
class HistoryModel:
    table: str
    upstream: str
    #: The upstream column whose date is the sweep date. The model's `observed_date` is that date.
    sweep_column: str
    #: "scheduled" models are checked; "trial" models wait on their review.
    status: str = "scheduled"


#: The production history models. Each table name is its upstream's dataset (without `signal_`)
#: and table, per the naming rules in docs/architecture/data-architecture.md 11.1a: the dataset is
#: `osaimap_history`, so the table does not repeat its name.
HISTORY_MODELS: tuple[HistoryModel, ...] = (
    HistoryModel("currentai.osaimap_history.github_artifact_state", "currentai.signal_github.artifact_state", "fetched_at"),
    HistoryModel("currentai.osaimap_history.packages_package_metadata", "currentai.signal_packages.package_metadata",
                 "fetched_at"),
    HistoryModel("currentai.osaimap_history.huggingface_artifact_state", "currentai.signal_huggingface.artifact_state",
                 "fetched_at"),
    HistoryModel("currentai.osaimap_history.goodailist_repo_catalog", "currentai.signal_goodailist.repo_catalog",
                 "source_updated_at"),
    HistoryModel("currentai.osaimap_history.openrouter_models", "currentai.signal_openrouter.models", "fetched_at"),
    HistoryModel("currentai.osaimap_history.hfhub_model_universe", "currentai.signal_hfhub.model_universe", "fetched_at"),
    # `identity_candidates` (dated by `identity.candidates.first_seen`) and `product_adoption` (its
    # capture-date column settled by the R-2026-11-28-f trial) run in scratch first. Each joins this
    # list, with its dependency contract, only once its production table exists: a name listed here
    # is a table this check reads, and build/assets.py requires a contract for every one.
)


@dataclass(frozen=True)
class Finding:
    table: str
    upstream: str
    outcome: str
    captured: str | None = None
    swept: str | None = None
    detail: str = ""


def capture_query(model: HistoryModel) -> str:
    return (
        f"SELECT (SELECT max(observed_date) FROM {model.table}) AS captured, "
        f"(SELECT max(CAST({model.sweep_column} AS DATE)) FROM {model.upstream}) AS swept"
    )


def _day(value: object) -> str | None:
    """A warehouse date as YYYY-MM-DD, or None for a null in any of the forms pandas returns."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    text = str(value)
    return None if text in ("NaT", "nan", "None", "") else text[:10]


def judge(model: HistoryModel, captured: object, swept: object) -> Finding:
    captured_day, swept_day = _day(captured), _day(swept)
    def finding(outcome: str, detail: str = "") -> Finding:
        return Finding(model.table, model.upstream, outcome, captured_day, swept_day, detail)

    if swept_day is None:
        return finding(NO_SWEEP, "the upstream holds no dated row")
    if captured_day is None:
        return finding(BEHIND, f"the model holds no date; its upstream holds {swept_day}")
    if captured_day < swept_day:
        return finding(BEHIND, f"the model's latest date is {captured_day}; its upstream swept {swept_day}. "
                               "Re-run the model before the upstream's next sweep, or the week is lost")
    if captured_day > swept_day:
        return finding(AHEAD, f"the model holds {captured_day}, newer than its upstream's {swept_day}: it is not "
                              "dated by the upstream sweep")
    return finding(OK)


def check(models: tuple[HistoryModel, ...] = HISTORY_MODELS, query=None) -> list[Finding]:
    """One finding per scheduled model. `query` takes SQL and returns rows as dicts."""
    if query is None:
        from build.warehouse import query
    findings = []
    for model in models:
        if model.status != "scheduled":
            continue
        try:
            rows = query(capture_query(model))
        except Exception as exc:  # a missing table and a dropped connection both stop the reading
            findings.append(Finding(model.table, model.upstream, UNREADABLE, detail=f"{type(exc).__name__}: {exc}"))
            continue
        row = rows[0] if rows else {}
        findings.append(judge(model, row.get("captured"), row.get("swept")))
    return findings


def main(argv: list[str] | None = None, query=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", action="store_true", help="print the findings as JSON")
    args = parser.parse_args(argv)
    findings = check(query=query)
    if args.json:
        print(json.dumps([asdict(f) for f in findings], indent=2))
    else:
        for f in findings:
            mark = "ok  " if f.outcome == OK else "FAIL"
            print(f"{mark} {f.table:52} captured={f.captured} swept={f.swept} {f.outcome} {f.detail}".rstrip())
        trial = [m.table for m in HISTORY_MODELS if m.status != "scheduled"]
        if trial:
            print(f"not checked, in trial: {', '.join(trial)}")
    failed = [f for f in findings if f.outcome != OK]
    print(f"{len(findings) - len(failed)}/{len(findings)} history models hold their upstream's latest sweep",
          file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
