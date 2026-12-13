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
from pathlib import Path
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


WORKFLOW_FILE = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "fetch-sources.yml"


def test_the_module_copies_the_workflows_own_rules():
    """The label rule, the URL rule, the URL limit and the run and artifact names are copies of
    the workflow's. Changing one side without the other fails here, not on a live dispatch."""
    text = WORKFLOW_FILE.read_text()
    assert f're.fullmatch(r"{fetch_via_actions.LABEL.pattern}", label)' in text
    assert f're.fullmatch(r"{fetch_via_actions.WORKFLOW_URL.pattern}", u)' in text
    assert f"1 <= len(urls) <= {fetch_via_actions.MAX_URLS}" in text
    assert "run-name: fetch-sources ${{ inputs.label }}" in text
    assert "name: fetched-sources-${{ inputs.label }}" in text


def test_inside_github_actions_nothing_is_dispatched(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert not fetch_via_actions.can_dispatch()


def test_the_cli_replaces_only_the_blocked_records(monkeypatch, capsys):
    blocked = {"url": "https://github.com/a/b", "session_blocked": True, "transient": True}
    plain = {"url": "https://example.com/x", "http_status": 200, "content_sha256": "1" * 64}
    monkeypatch.setattr(fetch_source, "fetch", lambda url, timeout, body_dir, **kw: blocked if "github" in url else plain)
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
    monkeypatch.setattr(fetch_source, "fetch", lambda url, timeout, body_dir, **kw: blocked)
    monkeypatch.setattr(fetch_via_actions, "fetch_via_workflow", Mock(side_effect=AssertionError))
    monkeypatch.setattr(sys, "argv", ["fetch_source", "--via-actions", "never", "https://github.com/a/b"])
    assert fetch_source.main() == 0
    assert json.loads(capsys.readouterr().out)["session_blocked"] is True


class FlakyGh(FakeGh):
    """FakeGh whose first answer to each listed kind of call is a failure, as `gh api` gives on a 502."""

    def __init__(self, archive: bytes, fail_on: tuple[str, ...]):
        super().__init__(archive)
        self.fail_on = set(fail_on)

    def __call__(self, args: list[str]) -> bytes:
        for kind in list(self.fail_on):
            if kind in args[-1]:
                self.fail_on.discard(kind)
                self.calls.append(args)
                raise RuntimeError(f"gh api {args[-1]}: HTTP 502")
        return super().__call__(args)


def test_one_failed_poll_or_download_does_not_drop_the_batch(tmp_path):
    url = "https://api.github.com/repos/a/b"
    body = b"{}"
    digest = hashlib.sha256(body).hexdigest()
    gh = FlakyGh(
        artifact({"bodies/x.body": body},
                 [{"url": url, "http_status": 200, "content_sha256": digest, "body_path": "out/bodies/x.body"}]),
        fail_on=("/runs?", "/artifacts", "/zip"),
    )
    out = fetch_via_actions.fetch_via_workflow([url], tmp_path, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert out[url]["content_sha256"] == digest
    assert not gh.fail_on


def test_a_download_that_keeps_failing_still_fails_cleanly():
    url = "https://github.com/a/b"
    gh = FlakyGh(artifact({}, []), fail_on=())
    real = gh.__call__

    def always_fail_zip(args):
        if args[-1].endswith("/zip"):
            raise RuntimeError("gh api zip: HTTP 502")
        return real(args)

    zips = []

    def counted(args):
        if args[-1].endswith("/zip"):
            zips.append(args)
        return always_fail_zip(args)

    out = fetch_via_actions.fetch_via_workflow([url], None, gh=counted, sleep=Mock(), repo="o/r", log=Mock())
    assert "HTTP 502" in out[url]["via_actions_error"]
    # Three tries in all: enough to ride out one bad response, few enough that a download that
    # is really gone costs two short waits, not ten.
    assert len(zips) == 3


def test_a_poll_that_keeps_failing_is_named_in_the_timeout():
    def gh(args):
        if args[:2] == ["-X", "POST"]:
            return b""
        raise RuntimeError("gh api runs: HTTP 403: API rate limit exceeded")

    clock = iter(range(0, 10_000, 100))
    out = fetch_via_actions.fetch_via_workflow(
        ["https://github.com/a/b"], None, wait=300, gh=gh, sleep=Mock(), now=lambda: next(clock),
        repo="o/r", log=Mock(),
    )
    error = out["https://github.com/a/b"]["via_actions_error"]
    assert "did not finish" in error
    assert "the last poll failed" in error and "rate limit" in error


def test_a_poll_error_that_cleared_is_not_blamed_for_the_timeout():
    polls = iter([RuntimeError("HTTP 502")] + [json.dumps({"workflow_runs": []}).encode()] * 100)

    def gh(args):
        if args[:2] == ["-X", "POST"]:
            return b""
        answer = next(polls)
        if isinstance(answer, Exception):
            raise answer
        return answer

    clock = iter(range(0, 10_000, 100))
    out = fetch_via_actions.fetch_via_workflow(
        ["https://github.com/a/b"], None, wait=300, gh=gh, sleep=Mock(), now=lambda: next(clock),
        repo="o/r", log=Mock(),
    )
    error = out["https://github.com/a/b"]["via_actions_error"]
    assert "did not finish" in error and "last poll failed" not in error


def test_a_url_the_workflow_would_refuse_is_failed_alone():
    good = "https://github.com/a/b"
    bad = ["http://github.com/c/d", "https://github.com/e/f'g", "https://github.com/h/<i>"]
    gh = FakeGh(artifact({}, []))
    out = fetch_via_actions.fetch_via_workflow([good, *bad], None, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    dispatch = next(c for c in gh.calls if c[:2] == ["-X", "POST"])
    assert f"inputs[urls]={good}" in dispatch
    for url in bad:
        assert "content_sha256" not in out[url]
        assert out[url]["via_actions_error"] == fetch_via_actions.REFUSED_URL
        assert "Retry later" not in out[url]["note"] and "a retry will not fetch it" in out[url]["note"]
    assert set(out) == {good, *bad}


def test_a_url_with_a_user_name_or_password_is_never_sent():
    # The workflow would send it as a credential and upload what came back where anyone who can
    # read the repository's Actions can download it; it is refused here and there alike.
    good = "https://www.npmjs.com/package/@modelcontextprotocol/sdk"
    bad = ["https://user:secret@github.com/a/b", "https://token@api.github.com/repos/a/b"]
    for url in bad:
        assert not fetch_via_actions.WORKFLOW_URL.fullmatch(url)
    assert fetch_via_actions.WORKFLOW_URL.fullmatch(good)
    gh = FakeGh(artifact({}, [{"url": good, "http_status": 404}]))
    out = fetch_via_actions.fetch_via_workflow([*bad, good], None, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    dispatch = next(c for c in gh.calls if c[:2] == ["-X", "POST"])
    assert f"inputs[urls]={good}" in dispatch
    for url in bad:
        assert "user name or password" in out[url]["via_actions_error"]


def test_only_refused_urls_dispatch_nothing():
    gh = Mock()
    out = fetch_via_actions.fetch_via_workflow(["http://github.com/a/b"], None, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    gh.assert_not_called()
    assert out["http://github.com/a/b"]["via_actions_error"] == fetch_via_actions.REFUSED_URL


def test_an_artifact_without_results_fails_every_url():
    urls = ["https://github.com/a/b", "https://github.com/c/d"]
    gh = FakeGh(zip_without_results())
    out = fetch_via_actions.fetch_via_workflow(urls, None, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert all("content_sha256" not in r and "results.jsonl" in r["via_actions_error"] for r in out.values())


def zip_without_results() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("bodies/x.body", b"{}")
    return buffer.getvalue()


def test_a_record_whose_body_is_missing_is_failed(tmp_path):
    url = "https://api.github.com/repos/a/b"
    gh = FakeGh(artifact({}, [{"url": url, "http_status": 200, "content_sha256": "0" * 64,
                                "body_path": "out/bodies/missing.body"}]))
    out = fetch_via_actions.fetch_via_workflow([url], tmp_path, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert "uploaded no body" in out[url]["via_actions_error"]


def test_a_success_with_a_digest_but_no_body_is_failed(tmp_path):
    # Every record the runner keeps is checked against the body it was hashed from; one that
    # names no body at all is not let through on the runner's word.
    url = "https://api.github.com/repos/a/b"
    gh = FakeGh(artifact({}, [{"url": url, "http_status": 200, "content_sha256": "0" * 64}]))
    out = fetch_via_actions.fetch_via_workflow([url], tmp_path, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert "content_sha256" not in out[url]
    assert "uploaded no body" in out[url]["via_actions_error"]
    assert out[url]["transient"] is True
    assert not list(tmp_path.iterdir())


def test_a_status_without_one_is_failed_too():
    url = "https://api.github.com/repos/a/b"
    gh = FakeGh(artifact({}, [{"url": url, "content_sha256": "0" * 64}]))
    out = fetch_via_actions.fetch_via_workflow([url], None, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert "content_sha256" not in out[url]
    assert "uploaded no body" in out[url]["via_actions_error"]


def test_an_error_status_comes_back_with_its_checked_digest_but_no_saved_body(tmp_path):
    # A 404 is evidence (a missing LICENSE, a removed page), and check_verification wants its
    # digest. The workflow keeps error bodies, so the digest is checked against the bytes like
    # any other; the body itself is not saved, as fetch_source saves none for an error page.
    url = "https://api.github.com/repos/a/gone/license"
    body = b'{"message":"Not Found","status":"404"}'
    digest = hashlib.sha256(body).hexdigest()
    gh = FakeGh(artifact({"bodies/x.body": body},
                         [{"url": url, "http_status": 404, "content_sha256": digest, "body_path": "out/bodies/x.body"}]))
    out = fetch_via_actions.fetch_via_workflow([url], tmp_path, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert out[url]["http_status"] == 404
    assert out[url]["content_sha256"] == digest
    assert "body_path" not in out[url] and "via_actions_error" not in out[url]
    assert not list(tmp_path.iterdir())


def test_an_error_status_without_its_body_is_failed():
    url = "https://api.github.com/repos/a/gone/license"
    gh = FakeGh(artifact({}, [{"url": url, "http_status": 404, "content_sha256": "0" * 64}]))
    out = fetch_via_actions.fetch_via_workflow([url], None, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert "content_sha256" not in out[url]
    assert "uploaded no body" in out[url]["via_actions_error"]


def test_a_malformed_line_or_body_path_fails_that_url_and_nothing_raises():
    good, odd = "https://api.github.com/repos/a/b", "https://api.github.com/repos/c/d"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("results.jsonl", "\n".join([
            json.dumps(["not", "an", "object"]),
            json.dumps({"url": odd, "http_status": 200, "content_sha256": "0" * 64, "body_path": 7}),
            json.dumps({"url": good, "http_status": 503, "transient": True}),
        ]) + "\n")
    gh = FakeGh(buffer.getvalue())
    out = fetch_via_actions.fetch_via_workflow([good, odd], None, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert "uploaded no body" in out[odd]["via_actions_error"]
    assert out[good]["transient"] is True and "via_actions_error" not in out[good]


def test_fetch_source_keeps_an_error_body_only_when_asked(tmp_path, monkeypatch):
    url = "https://api.github.com/repos/a/gone/license"
    page = response(b'{"message":"Not Found"}', 404, url)
    monkeypatch.setattr(fetch_source, "http_get", lambda *a, **k: page)
    plain = fetch(url, body_dir=tmp_path / "plain")
    kept = fetch(url, body_dir=tmp_path / "kept", keep_error_bodies=True)
    assert "body_path" not in plain and not (tmp_path / "plain").exists()
    assert Path(kept["body_path"]).read_bytes() == b'{"message":"Not Found"}'
    assert kept["content_sha256"] == plain["content_sha256"]


def test_the_workflow_keeps_error_bodies_and_logs_no_records():
    text = WORKFLOW_FILE.read_text()
    assert "--keep-error-bodies" in text
    assert "cat out/results.jsonl" not in text


def test_the_workflow_reads_its_urls_from_the_event_not_the_step_environment():
    # GitHub prints a step's `env:` at the top of its log, so a URL passed there is in the
    # public log before any rule can refuse it.
    text = WORKFLOW_FILE.read_text()
    assert "URLS: ${{ inputs.urls }}" not in text
    assert 'os.environ["GITHUB_EVENT_PATH"]' in text
    assert "inputs.urls" not in text.split("jobs:", 1)[1]


def test_a_url_python_cannot_parse_fails_on_its_own_and_gets_no_token(monkeypatch):
    from build import fetch_source
    from build.check_refetch import _headers, token_host

    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    url = "https://[github.com]/a"
    assert token_host(url) is None and "Authorization" not in _headers(url)
    waits = []
    record = fetch_source.fetch(url, 5, None, sleep=waits.append)
    assert record["http_status"] is None and record["transient"] is True
    assert record["error"].startswith("InvalidURL")
    assert waits == [] and record["attempts"] == 1  # a URL requests refuses is sent once


def test_a_redirect_to_an_unparseable_url_fails_that_fetch_only(monkeypatch):
    import requests

    from build import fetch_source

    def redirect_to_garbage(adapter, request, **kwargs):
        resp = requests.Response()
        resp.request, resp.url, resp.status_code = request, request.url, 302
        resp.headers["Location"] = "https://[bad/x"
        resp.raw, resp._content = io.BytesIO(b""), b""
        return resp

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", redirect_to_garbage)
    record = fetch_source.fetch("https://example.com/a", 5, None, sleep=lambda s: None)
    assert record["http_status"] is None and record["attempts"] == 1
    assert record["error"].startswith("InvalidURL: ValueError")


def test_the_weekly_refetch_reads_a_redirect_to_an_unparseable_url_as_unreachable(monkeypatch):
    # check_refetch's own callers of http_get catch only RequestException, so the ValueError
    # requests lets out here used to crash refetch.yml rather than mark one source.
    import requests

    from build import check_refetch

    def redirect_to_garbage(adapter, request, **kwargs):
        resp = requests.Response()
        resp.request, resp.url, resp.status_code = request, request.url, 302
        resp.headers["Location"] = "https://[bad/x"
        resp.raw, resp._content = io.BytesIO(b""), b""
        return resp

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", redirect_to_garbage)
    source = check_refetch.Source(product="p", axis="openness", url="https://example.com/a",
                                  digest="0" * 64, status=200, accessed=None)
    outcome, detail = check_refetch.refetch(source, 5, sleep=lambda s: None)
    assert outcome == "unreachable" and detail.startswith("InvalidURL")


def test_the_token_goes_only_where_both_parsers_agree_on_a_github_host(monkeypatch):
    from build.check_refetch import _headers, token_host

    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    for url in ["https://api.github.com/repos/a/b", "https://github.com/a/b",
                "https://raw.githubusercontent.com/a/b/main/README.md"]:
        assert token_host(url) and _headers(url)["Authorization"] == "Bearer tok"
    # urlparse reads github.com in the first; urllib3, which requests connects through,
    # connects to evil.example. User-info of any kind gets no token either.
    for url in ["https://evil.example\\@github.com/x", "https://github.com\\@evil.example/x",
                "https://user:pw@github.com/a/b", "https://tok@api.github.com/repos/a/b",
                "https://example.com/a", "https://github.com.evil.example/a"]:
        assert token_host(url) is None and "Authorization" not in _headers(url)


class _Wire:
    """Stands in for the network under requests, recording what each request carried."""

    def __init__(self, answers):
        self.answers = answers  # (predicate on the prepared request, status, location or None)
        self.seen = []

    def send(self, adapter, request, **kwargs):
        import requests

        self.seen.append((request.url, request.headers.get("Authorization"),
                          request.headers.get("Accept-Encoding")))
        status, location = next((st, loc) for pred, st, loc in self.answers if pred(request))
        resp = requests.Response()
        resp.request, resp.url, resp.status_code = request, request.url, status
        resp.raw, resp._content = io.BytesIO(b""), b"page"
        if location:
            resp.headers["Location"] = location
        return resp


def test_http_get_drops_the_token_when_github_redirects_off_its_host(monkeypatch):
    # requests drops Authorization when a redirect changes the host. Exercised end to end
    # through http_get, so a change in requests or in how http_get follows redirects fails here.
    import requests

    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    wire = _Wire([(lambda r: "api.github.com" in r.url, 302, "https://example.com/elsewhere"),
                  (lambda r: True, 200, None)])
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", lambda self, req, **kw: wire.send(self, req, **kw))
    assert http_get("https://api.github.com/repos/a/b", sleep=Mock()).status_code == 200
    assert wire.seen[0][:2] == ("https://api.github.com/repos/a/b", "Bearer tok")
    assert wire.seen[1][:2] == ("https://example.com/elsewhere", None)


def test_the_encoding_retry_drops_the_token_on_a_redirect_too(monkeypatch):
    import requests

    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    wire = _Wire([(lambda r: "api.github.com" in r.url and r.headers.get("Accept-Encoding") != "gzip", 403, None),
                  (lambda r: "api.github.com" in r.url, 302, "https://example.com/elsewhere"),
                  (lambda r: True, 200, None)])
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", lambda self, req, **kw: wire.send(self, req, **kw))
    assert http_get("https://api.github.com/repos/a/b", sleep=Mock()).status_code == 200
    assert [w[1] for w in wire.seen] == ["Bearer tok", "Bearer tok", None]
    assert wire.seen[1][2] == "gzip" and wire.seen[2][0] == "https://example.com/elsewhere"


def test_http_get_sends_no_token_to_a_backslash_authority(monkeypatch):
    import requests

    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    wire = _Wire([(lambda r: True, 200, None)])
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", lambda self, req, **kw: wire.send(self, req, **kw))
    http_get("https://evil.example\\@github.com/x", sleep=Mock())
    assert all(auth is None for _url, auth, _enc in wire.seen)


def test_the_token_does_not_follow_a_redirect_off_its_host():
    # check_refetch sends GITHUB_TOKEN only to GITHUB_HOSTS and lets requests follow redirects.
    # requests drops Authorization when a redirect changes the host; pin that, so an upgrade that
    # changed it would fail here rather than send the token to whatever host GitHub redirects to.
    import requests

    strip = requests.Session().should_strip_auth
    assert strip("https://api.github.com/repos/a/b", "https://example.com/x")
    assert strip("https://github.com/a/b/archive/main.zip", "https://codeload.github.com/a/b/zip/main")
    assert strip("https://github.com/a/b", "https://raw.githubusercontent.com/a/b/main/README.md")
    assert strip("https://api.github.com/repos/a/b", "http://api.github.com/repos/a/b")
    assert not strip("https://api.github.com/repos/a/b", "https://api.github.com/repositories/1")


def test_a_runner_side_transient_record_comes_back_as_it_is():
    url = "https://api.github.com/repos/a/b"
    gh = FakeGh(artifact({}, [{"url": url, "http_status": 503, "transient": True}]))
    out = fetch_via_actions.fetch_via_workflow([url], None, gh=gh, sleep=Mock(), repo="o/r", log=Mock())
    assert out[url]["transient"] is True and out[url]["http_status"] == 503
    assert out[url]["fetched_via"] == "fetch-sources workflow run 7"
    assert "content_sha256" not in out[url]


def test_without_gh_the_blocked_urls_are_reported_as_unsent(monkeypatch, capsys):
    blocked = {"url": "https://github.com/a/b", "session_blocked": True, "transient": True}
    monkeypatch.setattr(fetch_source, "fetch", lambda url, timeout, body_dir, **kw: blocked)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(fetch_via_actions.shutil, "which", lambda name: None)
    monkeypatch.setattr(fetch_via_actions, "fetch_via_workflow", Mock(side_effect=AssertionError))
    monkeypatch.setattr(sys, "argv", ["fetch_source", "https://github.com/a/b"])
    assert fetch_source.main() == 0
    captured = capsys.readouterr()
    record = json.loads(captured.out)
    assert record["session_blocked"] is True and "via_actions_error" not in record
    assert "were not sent to the fetch-sources workflow (no gh command)" in captured.err


def test_always_sends_every_url_without_fetching_here(monkeypatch, capsys):
    monkeypatch.setattr(fetch_source, "fetch", Mock(side_effect=AssertionError))
    monkeypatch.setattr(fetch_via_actions, "can_dispatch", lambda: True)
    sent = {}

    def fake(urls, body_dir, wait):
        sent["urls"] = urls
        return {u: {"url": u, "http_status": 200, "content_sha256": "3" * 64} for u in urls}

    monkeypatch.setattr(fetch_via_actions, "fetch_via_workflow", fake)
    monkeypatch.setattr(sys, "argv", ["fetch_source", "--via-actions", "always", "https://example.com/x"])
    assert fetch_source.main() == 0
    assert sent["urls"] == ["https://example.com/x"]
    assert json.loads(capsys.readouterr().out)["content_sha256"] == "3" * 64
