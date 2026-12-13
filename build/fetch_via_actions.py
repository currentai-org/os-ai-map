"""Fetch cited sources through the fetch-sources workflow, for a session that cannot reach them.

A cloud agent session reaches GitHub only for the repositories attached to it. For every other
github.com and api.github.com URL its network proxy answers 403, so the daily agent leg of
re-verification could not confirm any source on those hosts: eleven products went undated on
2026-12-12 for that reason alone (#1180). `.github/workflows/fetch-sources.yml` runs
`build.fetch_source` on a runner, where GitHub is reachable, and uploads each body with its JSON
line. This module dispatches that workflow, waits for the run, and hands back the runner's
records with the bodies saved where a local fetch would have saved them.

`build.fetch_source` calls it from the command line for each URL the proxy blocked, so a
caller keeps using one command. A digest here is still a real fetch by `build.fetch_source`,
taken on the runner; nothing the dispatcher sends becomes a digest. Each body is checked
against its digest before it is saved, so a `shows` quoted from the saved file is quoted from
the response the digest belongs to.

It never raises. A failed dispatch, a run that fails or times out, or a body that does not
match its digest comes back as a record without a digest that says what went wrong, which is
what a blocked fetch already was.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

WORKFLOW = "fetch-sources.yml"
DEFAULT_REPO = "currentai-org/os-ai-map"
# The workflow refuses more than 60 URLs in one run.
MAX_URLS = 60
# The workflow's label rule, so a label made here is never refused there.
LABEL = re.compile(r"[A-Za-z0-9._-]{1,60}")
# The workflow's URL rule. It refuses the whole run if any one URL breaks it, so a URL that does
# is failed here on its own rather than sent, and the rest of its batch still goes.
WORKFLOW_URL = re.compile(r"https://[^\s\"'`<>/?#@]+(?:[/?#][^\s\"'`<>]*)?")
REFUSED_URL = (
    "the fetch-sources workflow takes only https URLs without spaces, quotes, backticks, angle "
    "brackets or a user name or password before the host"
)
# A `gh api` call that fails (a 502, a dropped connection) is tried this many times in all, so one
# bad response does not throw away a run that is still going and will upload its artifact.
ATTEMPTS = 3

Gh = Callable[[list[str]], bytes]


def _gh(args: list[str]) -> bytes:
    """Run `gh api` and return its stdout as bytes; raise on a non-zero exit."""
    result = subprocess.run(["gh", "api", *args], capture_output=True, timeout=120)
    if result.returncode != 0:
        detail = result.stderr.decode(errors="replace").strip() or result.stdout.decode(errors="replace").strip()
        raise RuntimeError(f"gh api {args[-1] if args else ''}: {detail[:300]}")
    return result.stdout


def can_dispatch() -> bool:
    """Only outside GitHub Actions, so the workflow's own fetch can never dispatch itself, and
    only where the `gh` command exists."""
    return not os.environ.get("GITHUB_ACTIONS") and shutil.which("gh") is not None


def repository() -> str:
    """The repository to dispatch in: GITHUB_REPOSITORY if set, else the origin remote's last
    two path parts (a session's origin can be a local proxy URL ending in owner/repo), else
    the Gap Map's own."""
    env = os.environ.get("GITHUB_REPOSITORY")
    if env:
        return env
    try:
        url = subprocess.run(
            ["git", "remote", "get-url", "origin"], capture_output=True, text=True, timeout=10
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        url = ""
    match = re.search(r"([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$", url)
    return f"{match.group(1)}/{match.group(2)}" if match else DEFAULT_REPO


def new_label() -> str:
    label = f"fs-{datetime.now(timezone.utc):%Y%m%d%H%M%S}-{secrets.token_hex(3)}"
    assert LABEL.fullmatch(label)
    return label


def failed(url: str, error: str, refused: bool = False) -> dict:
    """The record for a URL the workflow could not fetch: blocked here, unfetched there.

    `refused` marks a URL the workflow would turn away, which is never sent, so a retry will not
    fetch it either. It stays `transient` all the same: here, as in `fetch_source`, the flag means
    the record says nothing about whether the fact exists, never that it is absent."""
    retry = (
        "The workflow refuses this URL, so a retry will not fetch it; cite it in a form the "
        "workflow takes." if refused else "Retry later."
    )
    return {
        "url": url,
        "http_status": None,
        "transient": True,
        "session_blocked": True,
        "via_actions_error": error,
        "note": (
            "This session's proxy blocks this GitHub URL and the fetch-sources workflow did not "
            f"fetch it either ({error}). {retry} Do NOT record this as evidence and do NOT "
            "read it as an absence."
        ),
    }


def _call(gh: Gh, args: list[str], sleep, delay: float) -> bytes:
    """`gh(args)`, tried up to ATTEMPTS times; the last failure is raised."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return gh(args)
        except (RuntimeError, OSError, subprocess.SubprocessError):
            if attempt == ATTEMPTS:
                raise
            sleep(delay)
    raise AssertionError("unreachable")


def _find_run(
    repo: str, label: str, gh: Gh, deadline: float, poll: float, sleep, now
) -> tuple[dict | None, str | None]:
    """The dispatched run once it has completed, or None at the deadline, with the error of the
    last poll if that poll failed. A dispatch returns no run id, so the run is found by the
    title the workflow gives it, which names the label.

    A poll that fails is skipped, not fatal: the run carries on whether or not one listing of it
    came back, so polling continues until the deadline. Its error is kept, so a cause that never
    clears (a rate limit, an expired token) is named in the timeout rather than hidden by it."""
    title = f"fetch-sources {label}"
    path = f"repos/{repo}/actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch&per_page=30"
    last_error = None
    while now() < deadline:
        try:
            runs = json.loads(gh([path]) or b"{}").get("workflow_runs", [])
            last_error = None
        except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as exc:
            runs = []
            last_error = str(exc)
        run = next((r for r in runs if r.get("display_title") == title), None)
        if run and run.get("status") == "completed":
            return run, None
        sleep(poll)
    return None, last_error


def _records_from_artifact(
    archive: bytes, run_id: int, body_dir: Path | None
) -> dict[str, dict]:
    """The runner's JSON lines, keyed by URL, with each body checked and saved locally.

    Only members named by a JSON line are read, and by name, so nothing in the archive is ever
    extracted to a path of its own choosing."""
    from build.fetch_source import body_filename  # here, not at the top: fetch_source imports this module

    out: dict[str, dict] = {}
    with zipfile.ZipFile(io.BytesIO(archive)) as zf:
        names = set(zf.namelist())
        for line in zf.read("results.jsonl").decode().splitlines():
            if not line.strip():
                continue
            record = json.loads(line)
            if not isinstance(record, dict):
                continue
            url = record.get("url")
            if not isinstance(url, str):
                continue
            record["fetched_via"] = f"fetch-sources workflow run {run_id}"
            remote = record.pop("body_path", None)
            if remote is None:
                # A digest is only taken with the body it was computed from. The workflow runs
                # fetch_source with --keep-error-bodies, so every digest it records, a 404's
                # included, comes with its body; one that does not is not taken on the runner's
                # word. A record with no digest (transient, bot wall) passes as it is.
                if record.get("content_sha256") is not None:
                    out[url] = failed(url, f"run {run_id} uploaded no body for it")
                else:
                    out[url] = record
                continue
            member = remote.removeprefix("out/") if isinstance(remote, str) else None
            if member not in names:
                out[url] = failed(url, f"run {run_id} uploaded no body for it")
                continue
            body = zf.read(member)
            if hashlib.sha256(body).hexdigest() != record.get("content_sha256"):
                out[url] = failed(url, f"run {run_id} uploaded a body that does not match its digest")
                continue
            # Saved locally on the same terms as fetch_source saves its own: an error page's
            # status is the finding and nothing is quoted from it, so it is checked, not kept.
            status = record.get("http_status")
            if body_dir is not None and isinstance(status, int) and status < 400:
                body_dir.mkdir(parents=True, exist_ok=True)
                path = body_dir / body_filename(url)
                path.write_bytes(body)
                record["body_path"] = str(path)
            out[url] = record
    return out


def fetch_via_workflow(
    urls: list[str],
    body_dir: Path | None = None,
    wait: float = 900.0,
    poll: float = 10.0,
    gh: Gh = _gh,
    sleep=time.sleep,
    now=time.monotonic,
    repo: str | None = None,
    log=lambda message: print(message, file=sys.stderr),
) -> dict[str, dict]:
    """One record per URL given, keyed by URL: the runner's record, or a `failed` one."""
    repo = repo or repository()
    out: dict[str, dict] = {}
    unique = []
    for url in dict.fromkeys(urls):
        if WORKFLOW_URL.fullmatch(url):
            unique.append(url)
        else:
            out[url] = failed(url, REFUSED_URL, refused=True)
    for start in range(0, len(unique), MAX_URLS):
        chunk = unique[start : start + MAX_URLS]
        label = new_label()
        log(f"fetch_source: {len(chunk)} URL(s) blocked here; fetching through {WORKFLOW} ({label})")
        try:
            gh([
                "-X", "POST", f"repos/{repo}/actions/workflows/{WORKFLOW}/dispatches",
                "-f", "ref=main",
                "-f", f"inputs[urls]={' '.join(chunk)}",
                "-f", f"inputs[label]={label}",
            ])
            run, poll_error = _find_run(repo, label, gh, now() + wait, poll, sleep, now)
            if run is None:
                cause = f"; the last poll failed: {poll_error}" if poll_error else ""
                raise RuntimeError(f"run {label} did not finish within {wait:.0f}s{cause}")
            if run.get("conclusion") != "success":
                raise RuntimeError(f"run {run.get('id')} ended {run.get('conclusion')}")
            artifacts = json.loads(_call(gh, [f"repos/{repo}/actions/runs/{run['id']}/artifacts"], sleep, poll))
            artifact = next(
                (a for a in artifacts.get("artifacts", []) if a.get("name") == f"fetched-sources-{label}"),
                None,
            )
            if artifact is None:
                raise RuntimeError(f"run {run['id']} uploaded no artifact")
            archive = _call(gh, [f"repos/{repo}/actions/artifacts/{artifact['id']}/zip"], sleep, poll)
            fetched = _records_from_artifact(archive, run["id"], body_dir)
        except (RuntimeError, OSError, subprocess.SubprocessError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            log(f"fetch_source: the fetch-sources workflow did not deliver: {exc}")
            fetched = {}
            error = str(exc)
        else:
            error = f"run {run['id']} returned no record for it"
        for url in chunk:
            out[url] = fetched.get(url) or failed(url, error)
    return out
