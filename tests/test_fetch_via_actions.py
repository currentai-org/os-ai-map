"""Tests for fetching blocked GitHub sources through the fetch-sources workflow.

Two things matter. A 403 from the session's own proxy is not retried, because no retry changes
it and six attempts cost about thirty seconds a URL. And a record that comes back from the
runner is only accepted with a body that matches its digest, so a `shows` quoted from the saved
file is quoted from the response that digest belongs to.
"""

import hashlib
import io
import json
import sys
import zipfile
from unittest.mock import Mock, patch

from build import fetch_source, fetch_via_actions
from build.check_refetch import http_get, session_blocked
from build.fetch_source import body_filename, fetch

PROXY_BODY = (
    b'{"message":"GitHub access to this repository is not enabled for this session. If this '
    b'session has an add_repo tool ..."}'
)


def response(content: bytes, status: int, url: str):
    return Mock(content=content, status_code=status, url=url, headers={"Content-Type": "application/json"})


def test_the_session_proxy_403_is_recognized_only_on_github_hosts():
    assert session_blocked("https://api.github.com/repos/a/b", response(PROXY_BODY, 403, ""))
    assert session_blocked("https://github.com/a/b", response(PROXY_BODY, 403, ""))
    assert not session_blocked("https://example.com/x", response(PROXY_BODY, 403, ""))
    assert not session_blocked("https://github.com/a/b", response(b"Forbidden", 403, ""))
    assert not session_blocked("https://github.com/a/b", response(PROXY_BODY, 200, ""))


ORG_PATH_BODY = (
    b'{"message":"This GitHub API path is not available: sessions are bound to their configured '
    b'repositories. Use repository-scoped endpoints (repos/{owner}/{repo}/...)."}'
)


def test_the_org_path_refusal_is_recognized_too():
    assert session_blocked("https://api.github.com/orgs/a/repos", response(ORG_PATH_BODY, 403, ""))
    assert session_blocked("https://github.com/a", response(ORG_PATH_BODY, 403, ""))
    assert not session_blocked("https://example.com/a", response(ORG_PATH_BODY, 403, ""))


def test_a_session_proxy_403_is_not_retried():
    sleep = Mock()
    url = "https://api.github.com/repos/a/b"
    with patch("build.check_refetch.requests.get", return_value=response(PROXY_BODY, 403, url)) as get:
        result = http_get(url, retries=5, sleep=sleep)
    assert get.call_count == 1
    sleep.assert_not_called()
    assert result.session_blocked is True


def test_a_plain_github_403_is_still_retried():
    sleep = Mock()
    url = "https://api.github.com/repos/a/b"
    with patch("build.check_refetch.requests.get", return_value=response(b"rate limited", 403, url)) as get:
        http_get(url, retries=2, sleep=sleep)
    assert get.call_count > 1


def test_a_blocked_fetch_records_no_digest():
    url = "https://github.com/a/b"
    with patch("build.check_refetch.requests.get", return_value=response(PROXY_BODY, 403, url)):
        record = fetch(url)
    assert record["session_blocked"] is True
    assert record["transient"] is True
    assert "content_sha256" not in record


def artifact(entries: dict[str, bytes], lines: list[dict]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("results.jsonl", "\n".join(json.dumps(line) for line in lines) + "\n")
        for name, body in entries.items():
            zf.writestr(name, body)
    return buffer.getvalue()


class FakeGh:
    """Answers the four calls the dispatcher makes, and keeps what it was asked."""

    def __init__(self, archive: bytes, conclusion: str = "success"):
        self.archive = archive
        self.conclusion = conclusion
        self.calls: list[list[str]] = []
        self.label = None

    def __call__(self, args: list[str]) -> bytes:
        self.calls.append(args)
        if args[:2] == ["-X", "POST"]:
            self.label = next(a for a in args if a.startswith("inputs[label]=")).split("=", 1)[1]
            return b""
        if "/runs?" in args[0]:
            run = {"id": 7, "display_title": f"fetch-sources {self.label}", "status": "completed",
                   "conclusion": self.conclusion}
            return json.dumps({"workflow_runs": [run]}).encode()
        if args[0].endswith("/artifacts"):
            return json.dumps({"artifacts": [{"id": 9, "name": f"fetched-sources-{self.label}"}]}).encode()
        if args[0].endswith("/zip"):
            return self.archive
        raise AssertionError(args)


def test_the_runner_record_comes_back_with_its_body_saved_locally(tmp_path):
    url = "https://api.github.com/repos/a/b"
    body = b'{"license": {"spdx_id": "MIT"}}'
    digest = hashlib.sha256(body).hexdigest()
    gh = FakeGh(artifact(
        {"bodies/x.body": body},
        [{"url": url, "http_status": 200, "content_sha256": digest, "body_path": "out/bodies/x.body"}],
    ))
    out = fetch_via_actions.fetch_via_workflow([url], tmp_path, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    record = out[url]
    assert record["content_sha256"] == digest
    assert record["fetched_via"] == "fetch-sources workflow run 7"
    saved = tmp_path / body_filename(url)
    assert record["body_path"] == str(saved)
    assert saved.read_bytes() == body
    dispatch = gh.calls[0]
    assert f"inputs[urls]={url}" in dispatch
    assert "repos/o/r/actions/workflows/fetch-sources.yml/dispatches" in dispatch


def test_a_body_that_does_not_match_its_digest_is_refused(tmp_path):
    url = "https://api.github.com/repos/a/b"
    gh = FakeGh(artifact(
        {"bodies/x.body": b"something else"},
        [{"url": url, "http_status": 200, "content_sha256": "0" * 64, "body_path": "out/bodies/x.body"}],
    ))
    out = fetch_via_actions.fetch_via_workflow([url], tmp_path, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert "content_sha256" not in out[url]
    assert "does not match its digest" in out[url]["via_actions_error"]
    assert not list(tmp_path.iterdir())


def test_a_failed_run_leaves_every_url_without_a_digest():
    urls = ["https://github.com/a/b", "https://github.com/c/d"]
    gh = FakeGh(b"", conclusion="failure")
    out = fetch_via_actions.fetch_via_workflow(urls, None, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert set(out) == set(urls)
    assert all("content_sha256" not in r and "failure" in r["via_actions_error"] for r in out.values())


def test_a_run_that_never_finishes_times_out():
    gh = Mock(return_value=json.dumps({"workflow_runs": []}).encode())
    clock = iter(range(0, 10_000, 100))
    out = fetch_via_actions.fetch_via_workflow(
        ["https://github.com/a/b"], None, wait=300, gh=gh, sleep=Mock(), now=lambda: next(clock),
        repo="o/r", log=Mock(),
    )
    assert "did not finish" in out["https://github.com/a/b"]["via_actions_error"]


def test_more_than_sixty_urls_go_in_separate_runs():
    urls = [f"https://github.com/a/r{i}" for i in range(61)]
    gh = FakeGh(artifact({}, []))
    fetch_via_actions.fetch_via_workflow(urls, None, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    dispatches = [c for c in gh.calls if c[:2] == ["-X", "POST"]]
    assert len(dispatches) == 2
    assert len(next(a for a in dispatches[0] if a.startswith("inputs[urls]=")).split()) == 60


def test_labels_pass_the_workflows_own_rule():
    assert fetch_via_actions.LABEL.fullmatch(fetch_via_actions.new_label())


def test_inside_github_actions_nothing_is_dispatched(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert not fetch_via_actions.can_dispatch()


def test_the_cli_replaces_only_the_blocked_records(monkeypatch, capsys):
    blocked = {"url": "https://github.com/a/b", "session_blocked": True, "transient": True}
    plain = {"url": "https://example.com/x", "http_status": 200, "content_sha256": "1" * 64}
    monkeypatch.setattr(fetch_source, "fetch", lambda url, timeout, body_dir: blocked if "github" in url else plain)
    monkeypatch.setattr(fetch_via_actions, "can_dispatch", lambda: True)
    sent = {}

    def fake(urls, body_dir, wait):
        sent["urls"] = urls
        return {u: {"url": u, "http_status": 200, "content_sha256": "2" * 64} for u in urls}

    monkeypatch.setattr(fetch_via_actions, "fetch_via_workflow", fake)
    monkeypatch.setattr(sys, "argv", ["fetch_source", "https://example.com/x", "https://github.com/a/b"])
    assert fetch_source.main() == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert sent["urls"] == ["https://github.com/a/b"]
    assert [r["content_sha256"] for r in lines] == ["1" * 64, "2" * 64]


def test_never_keeps_the_blocked_record(monkeypatch, capsys):
    blocked = {"url": "https://github.com/a/b", "session_blocked": True, "transient": True}
    monkeypatch.setattr(fetch_source, "fetch", lambda url, timeout, body_dir: blocked)
    monkeypatch.setattr(fetch_via_actions, "fetch_via_workflow", Mock(side_effect=AssertionError))
    monkeypatch.setattr(sys, "argv", ["fetch_source", "--via-actions", "never", "https://github.com/a/b"])
    assert fetch_source.main() == 0
    assert json.loads(capsys.readouterr().out)["session_blocked"] is True
