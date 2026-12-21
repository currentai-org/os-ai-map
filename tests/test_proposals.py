import json
from datetime import date

import pytest
import yaml

from build import proposals
from tests.test_reverify import _SOURCE_RECIPE, _score_with_sources, _src

TODAY = date(2026, 11, 23)


def _proposal(**kw):
    base = {
        "proposal_id": "redate:p:openness:2026-11-22",
        "kind": "redate",
        "product_slug": "p",
        "axis": "openness",
        "observed_at": "2026-11-22",
        "producer": {"model": "currentai.proposals.redate", "revision": "r1"},
        "evidence": [{"url": "https://a/LICENSE", "outcome": "unchanged"}],
    }
    return {**base, **kw}


def _corpus(tmp_path):
    return _score_with_sources(tmp_path, [
        _src("https://a/LICENSE", "a" * 64, ["license"]),
        _src("https://a/README", "b" * 64, ["source"]),
    ], recipe=_SOURCE_RECIPE)


def _same_bytes(url, **kw):
    return {"url": url, "http_status": 200,
            "content_sha256": "a" * 64 if url.endswith("LICENSE") else "b" * 64}


def _openness(root):
    return yaml.safe_load((root / "sources" / "scores" / "p.yaml").read_text())["openness"]


def _outcomes(report):
    return [(p["proposal_id"], p["outcome"]) for p in report["proposals"]]


def test_a_confirmed_proposal_is_applied_from_the_appliers_own_reading(tmp_path):
    root = _corpus(tmp_path)
    report = proposals.apply_redate(root, [_proposal()], TODAY, fetch=_same_bytes)
    assert _outcomes(report) == [("redate:p:openness:2026-11-22", "applied")]
    assert str(_openness(root)["last_verified"]) == "2026-11-23"


def test_the_proposals_evidence_decides_nothing(tmp_path):
    # The producer says every source was unchanged; the applier's fetch finds drift.
    root = _corpus(tmp_path)
    before = (root / "sources" / "scores" / "p.yaml").read_text()

    def drifted(url, **kw):
        return {"url": url, "http_status": 200, "content_sha256": "c" * 64}

    report = proposals.apply_redate(root, [_proposal()], TODAY, fetch=drifted)
    assert _outcomes(report) == [("redate:p:openness:2026-11-22", "not_confirmed")]
    assert "drifted" in report["proposals"][0]["reason"]
    assert (root / "sources" / "scores" / "p.yaml").read_text() == before


def test_an_axis_verified_since_the_observation_is_current_and_not_fetched(tmp_path):
    root = _corpus(tmp_path)

    def no_fetch(url, **kw):
        raise AssertionError("a current axis must not be re-read")

    report = proposals.apply_redate(root, [_proposal(observed_at="2026-08-13")], TODAY, fetch=no_fetch)
    assert _outcomes(report) == [("redate:p:openness:2026-11-22", "already_current")]


def test_reading_the_same_rows_again_applies_nothing_twice(tmp_path):
    root = _corpus(tmp_path)
    proposals.apply_redate(root, [_proposal()], TODAY, fetch=_same_bytes)
    after_first = (root / "sources" / "scores" / "p.yaml").read_text()
    report = proposals.apply_redate(root, [_proposal()], TODAY, fetch=_same_bytes)
    assert _outcomes(report) == [("redate:p:openness:2026-11-22", "already_current")]
    assert (root / "sources" / "scores" / "p.yaml").read_text() == after_first


def test_proposals_for_one_axis_share_one_reading(tmp_path):
    root = _corpus(tmp_path)
    fetched = []

    def counting(url, **kw):
        fetched.append(url)
        return _same_bytes(url)

    rows = [_proposal(), _proposal(proposal_id="other-producer", producer={"model": "scout"})]
    report = proposals.apply_redate(root, rows, TODAY, fetch=counting)
    assert sorted(o for _pid, o in _outcomes(report)) == ["applied", "applied"]
    assert sorted(fetched) == ["https://a/LICENSE", "https://a/README"]
    assert len(report["products"]) == 1


@pytest.mark.parametrize("row, reason", [
    (_proposal(axis="adoption"), "limited to openness"),
    (_proposal(product_slug="absent"), "no score file"),
    (_proposal(observed_at="2026-99-99"), "observed_at"),
    (_proposal(evidence=[]), "evidence"),
    ({**_proposal(), "score": 9}, "Additional properties"),
])
def test_rows_the_handler_refuses_are_rejected_with_a_reason(tmp_path, row, reason):
    root = _corpus(tmp_path)
    before = (root / "sources" / "scores" / "p.yaml").read_text()
    report = proposals.apply_redate(root, [row], TODAY, fetch=_same_bytes)
    [outcome] = report["proposals"]
    assert outcome["outcome"] == "rejected"
    assert reason in outcome["reason"]
    assert (root / "sources" / "scores" / "p.yaml").read_text() == before


def test_a_redate_for_an_ended_product_is_rejected_unread(tmp_path):
    """An ended product is outside routine re-verification (R-2026-12-14-a), whatever a producer
    proposes: nothing is fetched and the record stands as it was."""
    root = _corpus(tmp_path)
    (root / "sources" / "products").mkdir(exist_ok=True)
    (root / "sources" / "products" / "p.yaml").write_text(yaml.safe_dump({"name": "p", "end_of_life": {
        "source": "https://example.com/s", "shows": "gone",
        "ended": {"confirmed": "2026-11-01", "source": "https://example.com/g",
                  "shows": "retired", "accessed": "2026-11-01"}}}))
    before = (root / "sources" / "scores" / "p.yaml").read_text()

    def no_fetch(url, **kw):
        raise AssertionError("an ended product must not be fetched")

    report = proposals.apply_redate(root, [_proposal()], TODAY, fetch=no_fetch)
    [outcome] = report["proposals"]
    assert (outcome["outcome"], outcome["reason"]) == (
        "rejected", "the product has ended; its record is not re-verified")
    assert (root / "sources" / "scores" / "p.yaml").read_text() == before


def _hold(root, since="2026-11-20"):
    """Put p's openness on hold the way a re-read does: undated, with the condition queued."""
    path = root / "sources" / "scores" / "p.yaml"
    score = yaml.safe_load(path.read_text())
    score["openness"].pop("last_verified", None)
    path.write_text(yaml.safe_dump(score, sort_keys=False))
    (root / "sources" / "verification_queue.yaml").write_text(yaml.safe_dump({"held": {"p": {
        "openness": {"because": "page rights undocumented", "since": since}}}}))


def test_a_redate_for_a_held_axis_is_rejected_unread_and_not_carried(tmp_path):
    """A hold is released by a re-read that settles it, never by a re-date. Reported as not
    confirmed, the proposal was carried and retried every day (101-billion-arabic-words, naab and
    wura on #1327, with the reason "no recorded dimension to confirm")."""
    root = _corpus(tmp_path)
    _hold(root)
    before = (root / "sources" / "scores" / "p.yaml").read_text()

    def no_fetch(url, **kw):
        raise AssertionError("a held axis must not be fetched")

    report = proposals.apply_redate(root, [_proposal()], TODAY, fetch=no_fetch)
    [outcome] = report["proposals"]
    assert outcome["outcome"] == "rejected"
    assert "held in sources/verification_queue.yaml (since 2026-11-20)" in outcome["reason"]
    assert (root / "sources" / "scores" / "p.yaml").read_text() == before


def test_rows_of_another_kind_are_left_for_that_kinds_run(tmp_path):
    root = _corpus(tmp_path)
    report = proposals.apply_redate(root, [_proposal(kind="registry_row")], TODAY, fetch=_same_bytes)
    assert report["proposals"] == [] and report["products"] == []


def test_a_dry_run_reports_the_outcome_and_writes_nothing(tmp_path):
    root = _corpus(tmp_path)
    before = (root / "sources" / "scores" / "p.yaml").read_text()
    report = proposals.apply_redate(root, [_proposal()], TODAY, fetch=_same_bytes, dry_run=True)
    assert _outcomes(report) == [("redate:p:openness:2026-11-22", "applied")]
    assert (root / "sources" / "scores" / "p.yaml").read_text() == before


def test_a_warehouse_row_becomes_a_proposal_that_passes_the_schema():
    row = {
        "proposal_id": "x", "kind": "redate", "product_slug": "p", "axis": "openness",
        "observed_at": "2026-11-22", "producer_model": "m", "producer_revision": float("nan"),
        "evidence": json.dumps([{"url": "https://a/LICENSE", "outcome": "verified"}]),
        "created_at": "2026-11-22 06:00:00.000 UTC",
    }
    proposal = proposals.row_to_proposal(row)
    assert proposal["producer"] == {"model": "m"}
    assert proposals.schema_error(proposal, proposals.load_schema()) is None


def test_unparseable_evidence_is_rejected_by_the_schema_not_a_crash():
    row = {"proposal_id": "x", "kind": "redate", "product_slug": "p", "axis": "openness",
           "observed_at": "2026-11-22", "producer_model": "m", "evidence": "{not json"}
    assert proposals.schema_error(proposals.row_to_proposal(row), proposals.load_schema())


def test_the_table_query_refuses_anything_but_a_three_part_name():
    sql = proposals.table_query("currentai.proposals.redate", "redate", 7)
    assert "FROM currentai.proposals.redate WHERE kind = 'redate'" in sql
    assert "INTERVAL '7' DAY" in sql
    with pytest.raises(ValueError):
        proposals.table_query("currentai.proposals.redate; DROP TABLE x", "redate", 7)
    with pytest.raises(ValueError):
        proposals.table_query("currentai.proposals.redate", "anything", 7)


def test_every_kind_the_schema_allows_has_a_handler_and_an_adr_004_label():
    kinds = set(proposals.load_schema()["properties"]["kind"]["enum"])
    assert kinds == set(proposals.HANDLERS) == set(proposals.KIND_LABELS)
    assert set(proposals.KIND_LABELS.values()) <= {"tail-batch", "freshness", "promotion", "re-band"}


def test_the_summary_counts_every_outcome_and_lists_what_was_not_applied(tmp_path):
    root = _corpus(tmp_path)
    rows = [_proposal(), _proposal(proposal_id="bad", axis="adoption")]
    report = proposals.apply_redate(root, rows, TODAY, fetch=_same_bytes)
    text = proposals.summary_markdown(report)
    assert "2 proposal(s) read from `currentai.proposals.redate@r1`" in text
    assert "**1 applied.**" in text and "**1 rejected.**" in text
    assert "**0 not confirmed.**" in text and "**0 already current.**" in text
    assert "rejected       p" in text and "bad" in text
    assert "Deterministic re-verification of the 1 product(s) the proposals named" in text
    assert "oldest" not in text


def test_the_cli_applies_a_file_and_summarizes_the_saved_report(tmp_path, capsys):
    # A current axis keeps the CLI path off the network: nothing is due, so nothing is fetched.
    root = _corpus(tmp_path)
    rows = tmp_path / "proposals.jsonl"
    rows.write_text(json.dumps(_proposal(observed_at="2026-08-01")) + "\n")
    saved = tmp_path / "report.json"
    assert proposals.main(["apply", "--kind", "redate", "--from-file", str(rows),
                           "--report", str(saved), "--today", "2026-11-23"], root=root) == 0
    assert "already_current=1" in capsys.readouterr().out
    assert proposals.main(["summarize", str(saved)], root=root) == 0
    assert "**1 already current.**" in capsys.readouterr().out
    assert proposals.main(["label", "redate"], root=root) == 0
    assert capsys.readouterr().out.strip() == "freshness"


def test_the_summary_shows_what_producers_reported_as_untrusted_and_unread(tmp_path):
    root = _corpus(tmp_path)
    rows = [_proposal(evidence=[{"url": "https://a/LICENSE", "outcome": "unchanged",
                                 "content_sha256": "a" * 64}]),
            _proposal(proposal_id="bad", evidence="{not json")]
    report = proposals.apply_redate(root, rows, TODAY, fetch=_same_bytes)
    by_id = {p["proposal_id"]: p for p in report["proposals"]}
    assert by_id["redate:p:openness:2026-11-22"]["evidence"][0]["url"] == "https://a/LICENSE"
    text = proposals.summary_markdown(report)
    shown = text[text.index("What the producers reported"):]
    assert "untrusted; the applier did not read it" in shown
    assert "unchanged https://a/LICENSE sha256=aaaaaaaaaaaa" in shown
    assert "bad (currentai.proposals.redate@r1, rejected)" in shown
    assert "unreadable: '{not json'" in shown


def test_long_lists_are_capped_and_point_at_the_report():
    many = [{"proposal_id": f"p{i}", "product_slug": "p", "axis": "openness", "producer": "m",
             "outcome": "rejected", "reason": "x", "evidence": []} for i in range(proposals.LIST_CAP + 5)]
    text = proposals.summary_markdown({"kind": "redate", "proposals": many, "products": []})
    assert "... and 5 more, in the run's report artifact" in text


# ── Holding a reviewed branch ────────────────────────────────────────────────────────────
# On 2026-12-16 the daily run rebuilt proposals/new-candidate from main and force-pushed it
# over the review commits on #1224. The workflow now asks `review-commits` first, and holds the
# branch when the answer is not empty.

WORKFLOW = proposals.ROOT / ".github" / "workflows" / "proposals.yml"
BRIDGE_DOC = proposals.ROOT / "docs" / "operations" / "proposals-bridge.md"


def _commit(subject="chore(proposals): apply new-candidate proposals 2026-12-16", parents=("a",),
            author=proposals.BRIDGE_EMAIL, committer=proposals.BRIDGE_EMAIL):
    return {"sha": "f" * 40, "parents": list(parents), "author_email": author,
            "committer_email": committer, "subject": subject}


def test_the_bridges_own_commit_is_not_review():
    assert proposals.review_commits([_commit()], "new-candidate") == []
    assert proposals.review_commits([], "new-candidate") == []


@pytest.mark.parametrize("commit", [
    _commit(subject="Review the 2026-12-16 additions: keep 16 of 27 new rows",
            author="noreply@anthropic.com", committer="noreply@anthropic.com"),
    _commit(subject="Merge main into proposals/new-candidate", parents=("a", "b"),
            author="noreply@anthropic.com", committer="noreply@anthropic.com"),
    _commit(committer="noreply@github.com"),           # the bridge's commit, rebased by a person
    _commit(subject="chore(proposals): apply redate proposals 2026-12-16"),  # the other kind's
    _commit(subject="chore(proposals): apply new-candidate proposals 2026-12-16 (edited)"),
], ids=["review", "merge-of-main", "rebased", "other-kind", "edited-subject"])
def test_any_other_commit_on_the_branch_is_review(commit):
    assert proposals.review_commits([_commit(), commit], "new-candidate") == [commit]


def _git(cwd, *args, email=proposals.BRIDGE_EMAIL):
    import subprocess
    env = {"GIT_AUTHOR_NAME": "n", "GIT_AUTHOR_EMAIL": email, "GIT_COMMITTER_NAME": "n",
           "GIT_COMMITTER_EMAIL": email, "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_CONFIG_NOSYSTEM": "1", "PATH": __import__("os").environ["PATH"]}
    subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True)


def test_the_cli_reads_the_branch_with_git_and_prints_only_review_commits(tmp_path, capsys):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "base", email="maintainer@example.org")
    _git(tmp_path, "checkout", "-q", "-b", "proposals/new-candidate")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m",
         "chore(proposals): apply new-candidate proposals 2026-12-16")
    args = ["review-commits", "--kind", "new-candidate", "--base", "main",
            "--branch", "proposals/new-candidate"]
    assert proposals.main(args, root=tmp_path) == 0
    assert capsys.readouterr().out == ""

    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "Drop two rows under the ledger",
         email="reviewer@example.org")
    assert proposals.main(args, root=tmp_path) == 0
    [line] = capsys.readouterr().out.splitlines()
    assert line.endswith("reviewer@example.org: Drop two rows under the ledger")


def test_a_branch_that_cannot_be_read_stops_the_run_rather_than_reading_as_unreviewed(tmp_path):
    import subprocess
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(tmp_path, "commit", "-q", "--allow-empty", "-m", "base")
    with pytest.raises(subprocess.CalledProcessError):
        proposals.branch_commits("main", "origin/proposals/redate", cwd=tmp_path)


def _job(workflow=WORKFLOW):
    return yaml.safe_load(workflow.read_text())["jobs"]


def _runs(job) -> str:
    return "\n".join(step.get("run", "") for step in job["steps"])


def test_the_workflow_checks_for_review_before_it_replaces_or_closes_anything():
    job = _job()["bridge"]
    run = _runs(job)
    inspect = run.index('EXPECTED="$(uv run python -m build.proposals inspect --branch "$BRANCH")"')
    check = run.index("build.proposals review-commits")
    assert inspect < check
    assert '--branch "$EXPECTED"' in run[check:check + 200]
    for action in ("gh pr close", "build.proposals push", "gh pr edit", "gh pr create",
                   "build.proposals apply"):
        assert check < run.index(action), action
    # The commit the workflow makes is the one review_commits recognizes as the bridge's.
    assert f'git config user.email "{proposals.BRIDGE_EMAIL}"' in run
    assert 'git commit -m "chore(proposals): apply $KIND proposals $(date -u +%F)"' in run


def test_the_supersede_label_is_the_one_the_runbook_documents():
    job = _job()["bridge"]
    label = job["env"]["SUPERSEDE_LABEL"]
    assert label == proposals.SUPERSEDE_LABEL
    assert f"`{label}`" in BRIDGE_DOC.read_text()
    # Both kinds' pull request bodies tell the reviewer the same.
    redate_body = proposals.summary_markdown({"kind": "redate", "proposals": [], "products": []})
    candidate_body = proposals.candidates.summary_markdown({"kind": "new-candidate", "proposals": [],
                                                            "rows": []})
    for body in (redate_body, candidate_body):
        assert f"carries the `{label}` label" in body
    assert 'gh pr edit "$OPEN" --remove-label "$SUPERSEDE_LABEL"' in _runs(job)
    # The asset-counters branch answers to the same label: one say-so for every rolling branch.
    assert _job(COUNTERS)["capture"]["env"]["SUPERSEDE_LABEL"] == label


# Lease-protected mutation. #1243 checked the branch for review, then spent minutes applying and
# gating, then pushed with a bare --force: a review pushed in between was still overwritten, and
# the no-changes path's `gh pr close --delete-branch` could delete a branch that had advanced.
# Every push and delete now names the SHA the run inspected, and a refused lease is never retried
# under another token.

COUNTERS = proposals.ROOT / ".github" / "workflows" / "asset-counters.yml"


@pytest.mark.parametrize("workflow", [WORKFLOW, COUNTERS], ids=["proposals", "asset-counters"])
def test_no_rolling_branch_is_force_pushed_without_a_lease_or_deleted_unchecked(workflow):
    run = _runs(next(iter(_job(workflow).values())))
    assert "--force " not in run and "--force\n" not in run and "--delete-branch" not in run
    assert "--force-with-lease" not in run          # one place builds the lease: build.proposals push
    commands, current = [], ""
    for line in run.splitlines():
        current += line.strip() + " "
        if not line.rstrip().endswith("\\"):
            commands.append(current)
            current = ""
    mutations = [c for c in commands if ("build.proposals push" in c or c.startswith("lease --"))
                 and '"$@"' not in c]
    assert mutations
    for command in mutations:
        assert "--expect" in command, command


def test_the_close_path_deletes_the_branch_under_the_lease_before_it_closes():
    run = _runs(_job()["bridge"])
    delete = run.index('lease --branch "$BRANCH" --expect "$EXPECTED" --delete')
    assert delete < run.index('gh pr comment "$OPEN"') < run.index('gh pr close "$OPEN"')


def test_the_asset_counters_workflow_holds_a_reviewed_branch_and_carries_its_readings():
    job = _job(COUNTERS)["capture"]
    steps = {step.get("name"): step for step in job["steps"]}
    inspect = steps["Inspect the pending branch and the carry, and fold in what they hold"]["run"]
    check = inspect.index("build.proposals review-commits --kind asset-counters")
    assert inspect.index('LEASE="$(uv run python -m build.proposals inspect --branch "$BRANCH")"') < check
    assert 'CARRY_SHA="$(uv run python -m build.proposals inspect --branch "$CARRY")"' in inspect
    # A held branch is neither folded in nor built on; the carry always is.
    assert check < inspect.index('if [ -z "$HELD" ]; then') < inspect.index("--union pending.csv")
    assert "--carry carry-in.csv" in inspect
    assert job["env"]["CARRY"] == proposals.CARRY_PREFIX + proposals.COUNTERS
    assert "git checkout" not in inspect           # a reviewed branch is never built on
    # Every reading main lacks is on the carry before the pending branch is touched, held or not.
    names = [step.get("name") for step in job["steps"]]
    carry = steps["Keep every reading not yet on main on the carry branch"]
    update = steps["Update the one pending counters PR"]
    assert names.index("Capture any new readings") < names.index(carry["name"]) < names.index(update["name"])
    assert "if" not in carry
    assert "--delta main.csv --out carry-out.csv" in carry["run"]
    assert "build.proposals carry --kind asset-counters" in carry["run"]
    assert '--expect "$CARRY_SHA"' in carry["run"]
    assert update["if"] == "env.HELD != '1'"
    assert "MODE" not in _runs(job)
    assert 'git checkout -B "$BRANCH"\n' in update["run"]
    assert '--expect "$LEASE"' in update["run"]
    assert 'git commit -m "chore(counters): record new lifetime counter readings"' in update["run"]
    assert proposals.is_bridge_commit(
        _commit(subject="chore(counters): record new lifetime counter readings"), "asset-counters")
    # The whole history, or a shallow main would read as the branch's own commits.
    assert job["steps"][0]["with"]["fetch-depth"] == 0


def _remote(tmp_path):
    """A bare remote with main and a bridge branch on it, and the bridge's clone of it."""
    remote, bridge = tmp_path / "remote.git", tmp_path / "bridge"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    _git(tmp_path, "clone", "-q", str(remote), str(bridge))
    _git(bridge, "commit", "-q", "--allow-empty", "-m", "base", email="maintainer@example.org")
    _git(bridge, "push", "-q", "origin", "HEAD:refs/heads/main")
    _git(bridge, "commit", "-q", "--allow-empty", "-m",
         "chore(proposals): apply new-candidate proposals 2026-12-16")
    _git(bridge, "push", "-q", "origin", "HEAD:refs/heads/proposals/new-candidate")
    _git(bridge, "reset", "-q", "--hard", "HEAD~1")
    return remote, bridge


def _head(remote, branch="proposals/new-candidate"):
    import subprocess
    out = subprocess.run(["git", "ls-remote", str(remote), f"refs/heads/{branch}"],
                         capture_output=True, text=True, check=True).stdout
    return out.split("\t")[0]


def _review_lands(tmp_path, remote):
    """A reviewer clones the branch and pushes a review commit, as during a bridge run."""
    reviewer = tmp_path / "reviewer"
    _git(tmp_path, "clone", "-q", "-b", "proposals/new-candidate", str(remote), str(reviewer))
    _git(reviewer, "commit", "-q", "--allow-empty", "-m", "Drop two rows under the ledger",
         email="reviewer@example.org")
    _git(reviewer, "push", "-q", "origin", "HEAD:refs/heads/proposals/new-candidate")
    return _head(remote)


def _denied_then(url_ok):
    """A runner that refuses the first token the way GitHub does and runs git for the rest."""
    import subprocess

    def run(cmd, **kw):
        if "denied.invalid" in cmd[-2]:
            return subprocess.CompletedProcess(cmd, 128, "", (
                "remote: Permission to currentai-org/os-ai-map.git denied to someone.\n"
                "fatal: unable to access 'https://github.com/currentai-org/os-ai-map.git/': "
                "The requested URL returned error: 403\n"))
        return subprocess.run(cmd, **kw)
    return [("GH_TOKEN", "https://x-access-token:t0k@denied.invalid/r.git"), ("WORKFLOW_TOKEN", url_ok)], run


def test_a_review_pushed_between_inspection_and_push_is_not_overwritten(tmp_path):
    remote, bridge = _remote(tmp_path)
    inspected = proposals.remote_head("proposals/new-candidate", str(remote), cwd=bridge)
    assert proposals.review_commits(
        proposals.branch_commits("main", inspected, cwd=bridge), "new-candidate") == []
    reviewed = _review_lands(tmp_path, remote)
    _git(bridge, "commit", "-q", "--allow-empty", "-m",
         "chore(proposals): apply new-candidate proposals 2026-12-17")

    status, _ = proposals.lease_push("proposals/new-candidate", inspected, "HEAD",
                                     [("GH_TOKEN", str(remote))], cwd=bridge)
    assert status == proposals.LEASE_REJECTED
    assert _head(remote) == reviewed
    # The workflow-token fallback cannot bypass the lease: a refused token moves on to the next
    # one, and that one is refused by the lease too.
    remotes, run = _denied_then(str(remote))
    status, log = proposals.lease_push("proposals/new-candidate", inspected, "HEAD", remotes,
                                       cwd=bridge, run=run)
    assert status == proposals.LEASE_REJECTED
    assert _head(remote) == reviewed
    assert "t0k" not in "\n".join(log)


def test_a_branch_that_advanced_is_not_deleted(tmp_path):
    remote, bridge = _remote(tmp_path)
    inspected = proposals.remote_head("proposals/new-candidate", str(remote), cwd=bridge)
    reviewed = _review_lands(tmp_path, remote)
    status, _ = proposals.lease_push("proposals/new-candidate", inspected, None,
                                     [("GH_TOKEN", str(remote))], cwd=bridge)
    assert status == proposals.LEASE_REJECTED
    assert _head(remote) == reviewed
    # Unmoved, the same delete goes through.
    status, _ = proposals.lease_push("proposals/new-candidate", reviewed, None,
                                     [("GH_TOKEN", str(remote))], cwd=bridge)
    assert status == proposals.PUSHED and _head(remote) == ""


def test_a_branch_created_after_an_inspection_that_found_none_is_not_overwritten(tmp_path):
    remote, bridge = _remote(tmp_path)
    assert proposals.remote_head("proposals/redate", str(remote), cwd=bridge) == ""
    _git(bridge, "push", "-q", str(remote), "HEAD:refs/heads/proposals/redate")
    created = _head(remote, "proposals/redate")
    _git(bridge, "commit", "-q", "--allow-empty", "-m", "chore(proposals): apply redate proposals 2026-12-17")
    status, _ = proposals.lease_push("proposals/redate", "", "HEAD", [("GH_TOKEN", str(remote))], cwd=bridge)
    assert status == proposals.LEASE_REJECTED and _head(remote, "proposals/redate") == created


def test_an_auth_failure_still_falls_back_to_the_next_token_under_the_lease(tmp_path, capsys):
    remote, bridge = _remote(tmp_path)
    inspected = proposals.remote_head("proposals/new-candidate", str(remote), cwd=bridge)
    _git(bridge, "commit", "-q", "--allow-empty", "-m",
         "chore(proposals): apply new-candidate proposals 2026-12-17")
    remotes, run = _denied_then(str(remote))
    status, log = proposals.lease_push("proposals/new-candidate", inspected, "HEAD", remotes,
                                       cwd=bridge, run=run)
    assert status == proposals.PUSHED
    assert _head(remote) != inspected
    assert any(line.endswith("under the same lease") for line in log)
    assert all("t0k" not in line for line in log)


def test_the_push_cli_exits_3_on_a_refused_lease_and_tries_no_other_token(tmp_path, capsys,
                                                                          monkeypatch):
    remote, bridge = _remote(tmp_path)
    inspected = proposals.remote_head("proposals/new-candidate", str(remote), cwd=bridge)
    _review_lands(tmp_path, remote)
    args = ["push", "--branch", "proposals/new-candidate", "--expect", inspected, "--source", "HEAD",
            "--url", str(remote)]
    assert proposals.main(args, root=bridge) == 3
    assert "::notice::Did not push proposals/new-candidate" in capsys.readouterr().out
    # An unset token is a refused credential: with no token at all, nothing is pushed.
    monkeypatch.delenv("GH_FETCH", raising=False)
    args = ["push", "--branch", "proposals/new-candidate", "--expect", inspected, "--delete",
            "--url", "https://x-access-token:{token}@example.invalid/r.git", "--token-env", "GH_FETCH"]
    assert proposals.main(args, root=bridge) == 4


@pytest.mark.parametrize("rc,out,err,expected", [
    (0, "", "", proposals.PUSHED),
    (1, "To r\n!\tHEAD:refs/heads/b\t[rejected] (stale info)\nDone\n", "", proposals.LEASE_REJECTED),
    (1, "!\tHEAD:refs/heads/b\t[rejected] (fetch first)\n", "", proposals.LEASE_REJECTED),
    (1, "!\t(delete):refs/heads/b\t[rejected] (stale info)\n", "", proposals.LEASE_REJECTED),
    (1, "!\tHEAD:refs/heads/b\t[remote rejected] (cannot lock ref 'refs/heads/b': is at 1 but "
        "expected 2)\n", "", proposals.LEASE_REJECTED),
    (1, "!\tHEAD:refs/heads/b\t[remote rejected] (protected branch hook declined)\n", "",
     proposals.PUSH_FAILED),
    (128, "", "fatal: Authentication failed for 'https://github.com/o/r.git/'\n", proposals.AUTH_FAILED),
    (128, "", "remote: Write access to repository not granted.\nfatal: unable to access: The "
              "requested URL returned error: 403\n", proposals.AUTH_FAILED),
    (128, "", "fatal: could not read Username for 'https://github.com': terminal prompts disabled\n",
     proposals.AUTH_FAILED),
    (128, "", "fatal: unable to access: Could not resolve host: github.com\n", proposals.PUSH_FAILED),
], ids=["ok", "stale", "fetch-first", "stale-delete", "server-race", "hook", "auth", "403",
        "no-credential", "network"])
def test_a_push_is_classified_so_only_a_refused_credential_falls_back(rc, out, err, expected):
    assert proposals.classify_push(rc, out, err, "refs/heads/b") == expected


# Held proposals are carried. Before, a held run left its proposals in the table and warned from the
# fifth day; the bridge reads seven days and the table keeps fourteen, and the new-candidate
# producer proposes an artifact only on the day the feed first sees it, so a long hold lost them.

def test_carried_proposals_outlive_the_read_window_and_replay_once_unheld(tmp_path, monkeypatch):
    remote, bridge = _remote(tmp_path)
    a = _proposal(proposal_id="redate:p:openness:2026-11-01", created_at="2026-11-01 09:00:00")
    b = _proposal(proposal_id="redate:p:openness:2026-11-09", created_at="2026-11-09 09:00:00")
    c = _proposal(proposal_id="redate:p:openness:2026-11-20", created_at="2026-11-20 09:00:00")
    windows = iter([[a], [b, a], [c]])           # what the table holds inside each day's window
    monkeypatch.setattr(proposals, "read_table", lambda table, kind, days: next(windows))
    branch = "proposals-carry/redate"

    def held_run(day):
        sha = proposals.remote_head(branch, str(remote), cwd=bridge)
        carry = tmp_path / "carry-in.jsonl"
        if sha:
            import subprocess
            carry.write_text(subprocess.run(["git", "show", f"{sha}:carry.jsonl"], cwd=bridge,
                                            capture_output=True, text=True, check=True).stdout)
        out = tmp_path / "read.jsonl"
        assert proposals.main(["read", "--kind", "redate", "--carry", str(carry), "--out", str(out)],
                              root=bridge) == 0
        commit = proposals.carry_commit(out, sha, "redate", date(2026, 11, day), cwd=bridge)
        assert proposals.lease_push(branch, sha, commit, [("t", str(remote))], cwd=bridge)[0] == \
            proposals.PUSHED
        return out

    held_run(2)
    held_run(10)
    # a has left the window by now; the carry still holds it, once.
    sha = proposals.remote_head(branch, str(remote), cwd=bridge)
    import subprocess
    carried = subprocess.run(["git", "show", f"{sha}:carry.jsonl"], cwd=bridge, capture_output=True,
                             text=True, check=True).stdout
    (tmp_path / "carry-in.jsonl").write_text(carried)
    out = tmp_path / "replay.jsonl"
    assert proposals.main(["read", "--kind", "redate", "--carry", str(tmp_path / "carry-in.jsonl"),
                           "--out", str(out)], root=bridge) == 0
    replay = proposals.read_file(out)
    assert [p["proposal_id"] for p in replay] == [a["proposal_id"], b["proposal_id"], c["proposal_id"]]
    # Replayed through the applier, each is applied or found current from the corpus's own state.
    root = _corpus(tmp_path / "corpus")
    report = proposals.apply_redate(root, replay, TODAY, fetch=_same_bytes)
    assert {o for _, o in _outcomes(report)} == {"applied"}
    # Applied is not settled: the carry keeps one (they share a product and axis) until main has it.
    kept = tmp_path / "kept.jsonl"
    proposals.write_jsonl(kept, proposals.retain(replay, report))
    status, sha, _ = proposals.persist_carry("redate", kept, branch, sha, [("t", str(remote))],
                                             TODAY, cwd=bridge)
    assert status == proposals.PUSHED and len(proposals.read_file(kept)) == 1
    # Merged, it comes back already current, and the carry branch is deleted under its own lease.
    report = proposals.apply_redate(root, proposals.read_file(kept), TODAY, fetch=_same_bytes)
    assert {o for _, o in _outcomes(report)} == {"already_current"}
    proposals.write_jsonl(kept, proposals.retain(proposals.read_file(kept), report))
    status, sha, _ = proposals.persist_carry("redate", kept, branch, sha, [("t", str(remote))],
                                             TODAY, cwd=bridge)
    assert (status, sha) == (proposals.PUSHED, "")
    assert proposals.remote_head(branch, str(remote), cwd=bridge) == ""


def test_the_workflow_keeps_what_it_read_before_it_mutates_and_trims_only_settled_proposals():
    job = _job()["bridge"]
    names = [step.get("name") for step in job["steps"]]
    steps = {step.get("name"): step for step in job["steps"]}
    keep = steps["Keep what was read on the carry branch"]
    assert "if" not in keep                       # held or not, before anything is applied or pushed
    assert "build.proposals carry" in keep["run"] and "--file read.jsonl" in keep["run"]
    assert '--expect "$CARRY_SHA"' in keep["run"] and "--sha-out carry.sha" in keep["run"]
    assert 'echo "CARRY_SHA=$(cat carry.sha)" >> "$GITHUB_ENV"' in keep["run"]
    assert names.index("Read the proposals, with any carried from held runs") < names.index(keep["name"])
    for name in ("Apply the proposals", "Gates on the result",
                 "Update the one rolling pull request for this kind",
                 "Carry on only what main does not have yet"):
        assert steps[name]["if"] == "env.HELD != '1'", name
        assert names.index(keep["name"]) < names.index(name), name
    assert "--carry carry-in.jsonl" in steps["Read the proposals, with any carried from held runs"]["run"]
    assert "--from-file read.jsonl" in steps["Apply the proposals"]["run"]
    # The update step no longer clears the carry; the last step keeps whatever is not settled.
    update = steps["Update the one rolling pull request for this kind"]["run"]
    assert "clear_carry" not in update and "$CARRY" not in update
    trim = steps["Carry on only what main does not have yet"]
    assert names[-1] == trim["name"]
    assert trim["run"].index("build.proposals retain") < trim["run"].index("build.proposals carry")
    assert '--expect "$CARRY_SHA"' in trim["run"]


# The carry is kept until a proposal is settled, not until it is delivered (review of 4ade4de3 on
# #1247). Clearing it once the pull request was pushed lost a proposal that had left the window:
# the next run rebuilt the pull request from main and the window alone, without it, and a transient
# failure on replay cleared it too.

def test_retain_keeps_every_proposal_that_is_not_settled():
    rows = [_proposal(proposal_id=f"r{i}", observed_at=f"2026-11-{10 + i}", product_slug=slug, axis=axis)
            for i, (slug, axis) in enumerate([("p", "openness"), ("p", "openness"), ("q", "openness"),
                                              ("r", "openness"), ("s", "openness")])]
    report = {"kind": "redate", "proposals": [
        {"proposal_id": "r0", "outcome": "applied"}, {"proposal_id": "r1", "outcome": "applied"},
        {"proposal_id": "r2", "outcome": "not_confirmed"}, {"proposal_id": "r3", "outcome": "already_current"},
        {"proposal_id": "r4", "outcome": "rejected"}]}
    # r0 and r1 share a product and axis: the later observation stands for both.
    assert [p["proposal_id"] for p in proposals.retain(rows, report)] == ["r1", "r2"]
    other = {**_proposal(proposal_id="c"), "kind": "new-candidate"}
    assert proposals.retain([other], report) == []


def test_an_aged_candidate_stays_in_the_rebuilt_pull_request_until_it_merges(tmp_path):
    """Held for more than the read window, replayed into an open pull request, then a second
    unheld run before that pull request merges: the candidate is still applied. A transient
    registry failure keeps its proposal too. Merged, both settle and the carry is deleted."""
    from tests.test_candidates import _corpus as _registry, _github, _http, _proposal as _candidate

    remote, bridge = _remote(tmp_path)
    branch, kind = "proposals-carry/new-candidate", "new-candidate"
    aged = _candidate({"github": "aged/tool"}, created_at="2026-12-01 09:00:00")
    flaky = _candidate({"github": "flaky/tool"}, created_at="2026-12-09 09:00:00")
    responses = {"/repos/aged/tool": _github("aged/tool"), "/repos/flaky/tool": (503, None)}

    def run(day, window, *, held, main=None):
        """One day's bridge run: read the window with the carry, keep it, then apply and trim."""
        sha = proposals.remote_head(branch, str(remote), cwd=bridge)
        carried = tmp_path / "carry-in.jsonl"
        carried.write_text(_show(bridge, sha, proposals.CARRY_FILE) if sha else "")
        read = tmp_path / "read.jsonl"
        proposals.write_jsonl(read, proposals.merge_proposals(proposals.read_file(carried), window))
        status, sha, _ = proposals.persist_carry(kind, read, branch, sha, [("t", str(remote))],
                                                 date(2026, 12, day), cwd=bridge)
        assert status in (proposals.PUSHED, proposals.UNCHANGED)
        if held:
            return None
        root = main or _registry(tmp_path / f"main-{day}")      # every run starts from main
        report = proposals.apply_new_candidate(root, proposals.read_file(read), TODAY,
                                               http=_http(responses))
        kept = tmp_path / "kept.jsonl"
        proposals.write_jsonl(kept, proposals.retain(proposals.read_file(read), report))
        status, _, _ = proposals.persist_carry(kind, kept, branch, sha, [("t", str(remote))],
                                               date(2026, 12, day), cwd=bridge)
        assert status in (proposals.PUSHED, proposals.UNCHANGED)
        return {p["proposal_id"]: p["outcome"] for p in report["proposals"]}

    run(1, [aged], held=True)
    for day in range(2, 10):                       # aged leaves the seven-day window on day 8
        run(day, [flaky] if day >= 9 else [], held=True)
    assert run(10, [flaky], held=False) == {aged["proposal_id"]: "applied",
                                             flaky["proposal_id"]: "not_confirmed"}
    # Day 11, the pull request still open and rebuilt from main: aged is not in today's window.
    assert run(11, [], held=False) == {aged["proposal_id"]: "applied",
                                        flaky["proposal_id"]: "not_confirmed"}
    # The registry answers again; the pull request merges.
    responses["/repos/flaky/tool"] = _github("flaky/tool")
    assert run(12, [], held=False)[flaky["proposal_id"]] == "applied"
    merged = _registry(tmp_path / "merged")
    proposals.apply_new_candidate(merged, [aged, flaky], TODAY, http=_http(responses))
    assert set(run(13, [], held=False, main=merged).values()) == {"already_current"}
    assert proposals.remote_head(branch, str(remote), cwd=bridge) == ""


def _show(cwd, sha, path):
    import subprocess
    return subprocess.run(["git", "show", f"{sha}:{path}"], cwd=cwd, capture_output=True, text=True,
                          check=True).stdout


def test_a_carry_write_is_leased_and_changes_nothing_it_need_not(tmp_path):
    remote, bridge = _remote(tmp_path)
    branch, path = "proposals-carry/redate", tmp_path / "c.jsonl"
    proposals.write_jsonl(path, [_proposal()])
    status, sha, _ = proposals.persist_carry("redate", path, branch, "", [("t", str(remote))], TODAY,
                                             cwd=bridge)
    assert status == proposals.PUSHED and _head(remote, branch) == sha
    # The same content again pushes nothing.
    assert proposals.persist_carry("redate", path, branch, sha, [("t", str(remote))], TODAY,
                                   cwd=bridge)[:2] == (proposals.UNCHANGED, sha)
    # A carry that moved since the run read it is neither overwritten nor deleted.
    proposals.write_jsonl(path, [_proposal(), _proposal(proposal_id="other")])
    moved = proposals.carry_commit(path, sha, "redate", TODAY, cwd=bridge)
    _git(bridge, "push", "-q", str(remote), f"{moved}:refs/heads/{branch}")
    proposals.write_jsonl(path, [])
    status, head, _ = proposals.persist_carry("redate", path, branch, sha, [("t", str(remote))], TODAY,
                                              cwd=bridge)
    assert (status, head) == (proposals.LEASE_REJECTED, sha) and _head(remote, branch) == moved


# The asset-counters branch is held like a proposals branch (the maintainer's decision recorded in
# #1246): a reviewed pending PR is not touched, and the readings captured meanwhile are kept on
# proposals-carry/asset-counters until main has them. These drive the workflow's steps, in order,
# against a local bare remote.

PENDING, COUNTER_CARRY, HISTORY = ("asset-counters/pending", "proposals-carry/asset-counters",
                                   "sources/snapshots/asset_counters.csv")


def _reading(observed, counter, slug="a", repo="o/a"):
    return {"product_slug": slug, "artifact_id": repo, "observed_at": observed, "counter": counter,
            "asset_count": 1}


def _counters_remote(tmp_path):
    from build import snapshot_counters as SC
    remote, bot = tmp_path / "remote.git", tmp_path / "bot"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(remote))
    _git(tmp_path, "clone", "-q", str(remote), str(bot))
    rows, _ = SC.merge([], {"github_release": [_reading("2026-11-29 00:00:00", 10)]}, "2026-11-30")
    SC.write_history(rows, bot / HISTORY)
    _git(bot, "add", HISTORY)
    _git(bot, "commit", "-q", "-m", "base", email="maintainer@example.org")
    _git(bot, "push", "-q", "origin", "HEAD:refs/heads/main")
    return remote, bot


def _counters_run(tmp_path, remote, bot, fresh, *, open_pr, label=False, before_push=None):
    """One asset-counters run, step by step as the workflow takes them."""
    from build import snapshot_counters as SC

    def csv_at(sha, path):
        out = tmp_path / "at.csv"
        out.write_text(_show(bot, sha, path))
        return SC.read_history(out)

    _git(bot, "fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
    _git(bot, "checkout", "-q", "-B", "run", "origin/main")
    lease = proposals.remote_head(PENDING, str(remote), cwd=bot)
    carry_sha = proposals.remote_head(COUNTER_CARRY, str(remote), cwd=bot)
    held = superseding = False
    if lease and open_pr and proposals.review_commits(
            proposals.branch_commits("origin/main", lease, cwd=bot), "asset-counters"):
        superseding, held = label, not label
    main_rows = SC.read_history(bot / HISTORY)
    rows = list(main_rows)
    if lease and not held:
        rows, _ = SC.union(rows, csv_at(lease, HISTORY))
    if carry_sha:
        rows, _ = SC.fold_carry(rows, csv_at(carry_sha, "asset_counters.csv"), {})
    rows, _ = SC.merge(rows, {"github_release": fresh}, "2026-12-xx")
    SC.write_history(rows, bot / HISTORY)
    carry_out = tmp_path / "carry-out.csv"
    SC.write_history(SC.delta(rows, main_rows), carry_out)
    status, _, _ = proposals.persist_carry(proposals.COUNTERS, carry_out, COUNTER_CARRY, carry_sha,
                                           [("t", str(remote))], TODAY, cwd=bot)
    assert status in (proposals.PUSHED, proposals.UNCHANGED)
    if held:
        _git(bot, "checkout", "-q", "--", HISTORY)
        return "held"
    if before_push:
        before_push()
    if rows == main_rows:
        return "nothing"
    _git(bot, "checkout", "-q", "-B", PENDING)
    _git(bot, "add", HISTORY)
    _git(bot, "commit", "-q", "-m", "chore(counters): record new lifetime counter readings")
    status, _ = proposals.lease_push(PENDING, lease, "HEAD", [("t", str(remote))], cwd=bot)
    return "superseded" if superseding and status == proposals.PUSHED else status


def _carried(remote, bot):
    sha = proposals.remote_head(COUNTER_CARRY, str(remote), cwd=bot)
    return [] if not sha else [
        line.split(",")[3] for line in _show(bot, sha, "asset_counters.csv").splitlines()[1:]]


def _pending(remote, bot):
    sha = proposals.remote_head(PENDING, str(remote), cwd=bot)
    return [line.split(",")[3] for line in _show(bot, sha, HISTORY).splitlines()[1:]]


def _review_counters(tmp_path, remote, name="reviewer"):
    reviewer = tmp_path / name
    _git(tmp_path, "clone", "-q", "-b", PENDING, str(remote), str(reviewer))
    _git(reviewer, "commit", "-q", "--allow-empty", "-m", "Re-attribute o/a", email="reviewer@example.org")
    _git(reviewer, "push", "-q", "origin", f"HEAD:refs/heads/{PENDING}")
    return reviewer, _head(remote, PENDING)


def _merge_pending(tmp_path, remote):
    merger = tmp_path / f"merger-{_head(remote, PENDING)[:8]}"
    _git(tmp_path, "clone", "-q", "-b", PENDING, str(remote), str(merger))
    _git(merger, "push", "-q", "origin", "HEAD:refs/heads/main")      # a fast-forward merge
    _git(merger, "push", "-q", "origin", f":refs/heads/{PENDING}")


def test_a_reviewed_counters_branch_is_left_alone_and_its_readings_are_carried_then_delivered(tmp_path):
    remote, bot = _counters_remote(tmp_path)
    assert _counters_run(tmp_path, remote, bot, [_reading("2026-12-06 00:00:00", 12)],
                         open_pr=True) == proposals.PUSHED
    assert _pending(remote, bot) == ["2026-11-29 00:00:00", "2026-12-06 00:00:00"]
    assert _carried(remote, bot) == ["2026-12-06 00:00:00"]       # kept until main has it
    _, reviewed = _review_counters(tmp_path, remote)
    # Two held runs: the branch is not touched, and the readings pile up on the carry, once each.
    for _day in range(2):
        assert _counters_run(tmp_path, remote, bot, [_reading("2026-12-13 00:00:00", 15)],
                             open_pr=True) == "held"
        assert _head(remote, PENDING) == reviewed
    assert _counters_run(tmp_path, remote, bot, [_reading("2026-12-13 00:00:00", 15),
                                                 _reading("2026-12-20 00:00:00", 19)],
                         open_pr=True) == "held"
    assert _head(remote, PENDING) == reviewed
    assert _carried(remote, bot) == ["2026-12-06 00:00:00", "2026-12-13 00:00:00", "2026-12-20 00:00:00"]
    # Merged: the first run after delivers the carry into a new pending branch from main, and the
    # carry keeps only what main does not have yet.
    _merge_pending(tmp_path, remote)
    assert _counters_run(tmp_path, remote, bot, [], open_pr=False) == proposals.PUSHED
    assert _pending(remote, bot) == ["2026-11-29 00:00:00", "2026-12-06 00:00:00",
                                     "2026-12-13 00:00:00", "2026-12-20 00:00:00"]
    assert _carried(remote, bot) == ["2026-12-13 00:00:00", "2026-12-20 00:00:00"]
    _merge_pending(tmp_path, remote)
    assert _counters_run(tmp_path, remote, bot, [], open_pr=False) == "nothing"
    assert proposals.remote_head(COUNTER_CARRY, str(remote), cwd=bot) == ""


def test_a_review_that_lands_mid_run_is_not_overwritten_and_the_readings_stay_carried(tmp_path):
    remote, bot = _counters_remote(tmp_path)
    _counters_run(tmp_path, remote, bot, [_reading("2026-12-06 00:00:00", 12)], open_pr=True)
    reviewed = []
    status = _counters_run(tmp_path, remote, bot, [_reading("2026-12-13 00:00:00", 15)], open_pr=True,
                           before_push=lambda: reviewed.append(_review_counters(tmp_path, remote)[1]))
    assert status == proposals.LEASE_REJECTED
    assert _head(remote, PENDING) == reviewed[0]
    assert _carried(remote, bot) == ["2026-12-06 00:00:00", "2026-12-13 00:00:00"]


def test_the_supersede_label_rebuilds_a_reviewed_counters_branch_without_losing_a_reading(tmp_path):
    remote, bot = _counters_remote(tmp_path)
    _counters_run(tmp_path, remote, bot, [_reading("2026-12-06 00:00:00", 12)], open_pr=True)
    _, reviewed = _review_counters(tmp_path, remote)
    assert _counters_run(tmp_path, remote, bot, [_reading("2026-12-13 00:00:00", 15)],
                         open_pr=True) == "held"
    assert _counters_run(tmp_path, remote, bot, [], open_pr=True, label=True) == "superseded"
    assert _head(remote, PENDING) != reviewed
    assert _pending(remote, bot) == ["2026-11-29 00:00:00", "2026-12-06 00:00:00", "2026-12-13 00:00:00"]
    import subprocess
    commits = subprocess.run(["git", "log", "--format=%s", f"origin/main..{_head(remote, PENDING)}"],
                             cwd=bot, capture_output=True, text=True, check=True).stdout.splitlines()
    assert commits == ["chore(counters): record new lifetime counter readings"]


@pytest.mark.parametrize("workflow", [WORKFLOW, COUNTERS], ids=["proposals", "asset-counters"])
def test_the_rolling_branches_are_built_and_compared_against_main_whatever_ref_is_dispatched(workflow):
    job = next(iter(_job(workflow).values()))
    assert job["steps"][0]["uses"].startswith("actions/checkout@")
    assert job["steps"][0]["with"]["ref"] == "main"
    if workflow == COUNTERS:
        run = _runs(job)
        assert "git show origin/main:sources/snapshots/asset_counters.csv > main.csv" in run
        assert "git diff --quiet origin/main -- sources/snapshots/asset_counters.csv" in run
        assert "HEAD:sources" not in run and "diff --quiet HEAD" not in run
