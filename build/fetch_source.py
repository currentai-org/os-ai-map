"""Fetch a cited source the way the sampled re-fetch will fetch it again.

The re-read pass records `http_status` and `content_sha256` for every source behind a
claimed `last_verified`, and `build/check_refetch.py` later re-fetches a sample and compares
the digest. A digest that matches is the proof that the original fetch was real.

That comparison only means something if both fetches are the same operation. A digest taken
with `curl` and re-checked with `requests` differs for reasons that have nothing to do with
whether anybody read the page — a different Accept-Encoding, a different User-Agent served a
different body. Every such difference reads as drift, and a gate whose confirmations are
drowned in false drift stops being read.

So this module does not describe how to fetch. It imports `USER_AGENT` and re-uses the same
`requests` call, and a change there changes both sides at once.

Usage:
    uv run python -m build.fetch_source https://example.com/page
    uv run python -m build.fetch_source --body-dir /tmp/scratch <url> [<url> ...]

In a cloud session the network proxy blocks github.com and api.github.com for every repository
not attached to the session, and for paths that name no repository (an organization page,
`/orgs/...`). A URL it blocks comes back `session_blocked`, and from the command
line it is then fetched through the fetch-sources workflow (`--via-actions`, default `auto`; see
build/fetch_via_actions.py). Its record carries `fetched_via`, and its body is saved in
--body-dir like any other.

Whatever goes to the workflow can be seen by anyone who can read this repository's Actions: its
URL, as the run's input, for as long as the run is kept (90 days by default), and its body and
record as an artifact for 3 days. Send it public evidence only: `--via-actions always` sends every
URL given, so never use it on a URL that carries a credential or that only a credential can read.
See the header of .github/workflows/fetch-sources.yml.

Prints one JSON object per URL: url, http_status, content_sha256, bytes, content_type,
final_url (after redirects), and body_path when --body-dir is given. `unauthenticated_retry:
true` means GitHub rejected GITHUB_TOKEN and the read recorded is the anonymous one. Never
raises on a dead source — an unreachable URL is a finding to record, not a crash.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from urllib.parse import quote

import requests

from build import fetch_via_actions
from build.check_refetch import (
    BACKOFF,
    NEVER_FETCHABLE,
    bot_wall,
    RETRIES,
    TRANSIENT,
    USER_AGENT,  # noqa: F401 — re-exported by import on purpose; a private copy would drift
    canonical,
    http_get,
)

# TRANSIENT means "not now" rather than "not here". A single un-retried 429 in the pilot was
# promoted into the justification for a confirmation — the agent read the rate limit as
# evidence that no download figure existed, banded the axis on a fallback signal, and marked
# it confirmed. The figure was there; one retry would have found it.
#
# This is the failure mode worth building a mechanism against, because a transient failure and
# an absent fact look identical at the call site and only one of them is a finding.
#
# The set, the retry count and the request itself now all live in check_refetch beside
# USER_AGENT and `canonical`, so the writer and the gate cannot drift apart on any of them.



def fetch(
    url: str,
    timeout: float = 20.0,
    body_dir: Path | None = None,
    retries: int = RETRIES,
    backoff: float = BACKOFF,
    sleep=time.sleep,
    keep_error_bodies: bool = False,
) -> dict:
    """Fetch one URL and return what the score file needs to record about it.

    One request, one digest, one body. If `body_dir` is given the bytes that were hashed are
    the bytes written, so a `shows` extract quoted from the file is an extract from the
    response the digest belongs to. Fetching a second time to save the body would break that.

    A transient status is retried, and if it survives the retries the record says
    `transient: true` and carries NO digest. That absence is deliberate: a caller cannot
    accidentally record a rate-limit page as the evidence for a claim, and cannot read the
    failure as proof that the fact is missing. Retry, then report — never infer.
    """
    requested = url
    url = canonical(url)
    record: dict = {"url": url}
    if url != requested:
        record["rewritten_from"] = requested

    try:
        response = http_get(url, timeout=timeout, retries=retries, backoff=backoff, sleep=sleep)
    except requests.RequestException as exc:
        # http_get raises a redirect to an unparseable URL as InvalidURL, so it lands here as
        # one failed fetch rather than a crash that loses the whole batch. A URL requests
        # refuses is sent once, not retried.
        record["http_status"] = None
        record["transient"] = True
        record["error"] = f"{type(exc).__name__}: {exc}"
        record["attempts"] = 1 if isinstance(exc, NEVER_FETCHABLE) else retries + 1
        return record

    attempts = getattr(response, "attempts", 1)
    record["http_status"] = response.status_code
    record["attempts"] = attempts
    if getattr(response, "auth_dropped", False) is True:
        # GitHub rejected GITHUB_TOKEN (#1048); what follows is the unauthenticated read.
        record["unauthenticated_retry"] = True

    if getattr(response, "session_blocked", False) is True:
        # This session's proxy refused a GitHub URL; the host was never asked. `main` sends
        # these to the fetch-sources workflow. No digest, for the same reason as below.
        record["transient"] = True
        record["session_blocked"] = True
        record["bytes"] = len(response.content)
        record["note"] = (
            "This session's network proxy blocks this GitHub URL, so GitHub was never asked. "
            "Fetch it through the fetch-sources workflow: `build.fetch_source` does that by "
            "default from the command line. Do NOT record this as evidence and do NOT read it "
            "as an absence."
        )
        return record

    if response.status_code in TRANSIENT:
        # No digest, on purpose. See the docstring.
        record["transient"] = True
        record["bytes"] = len(response.content)
        record["note"] = (
            f"HTTP {response.status_code} after {attempts} attempts. The host declined to "
            f"answer; this says nothing about whether the fact exists. Retry later or defer "
            f"the axis. Do NOT record this as evidence and do NOT read it as an absence."
        )
        return record

    # A bot wall answers 200, so the TRANSIENT branch above never sees it. Recording a digest
    # here is how two sources came to share one on 2026-08-13: the wall is byte-identical
    # whatever you asked for, and a score note then cited it as proof PyPI had stopped serving
    # a description. Same treatment as a 429 — no digest, and a note saying not to read it as
    # evidence or as an absence.
    wall = bot_wall(response)
    if wall:
        record["transient"] = True
        record["bytes"] = len(response.content)
        record["note"] = (
            f"HTTP {response.status_code} but the body is a bot-challenge page "
            f"(matched {wall!r}) rather than the document. The host declined to serve it; "
            f"this says nothing about whether the fact exists. Retry later, or cite a source "
            f"the host will serve — for PyPI that is https://pypi.org/pypi/<name>/json. Do "
            f"NOT record this as evidence and do NOT read it as an absence."
        )
        return record

    record["content_sha256"] = hashlib.sha256(response.content).hexdigest()
    record["bytes"] = len(response.content)
    record["content_type"] = response.headers.get("Content-Type", "")
    record["final_url"] = response.url
    if response.url != url:
        record["redirected"] = True

    # An error page is not saved by default: nothing is quoted from it, and its status is the
    # finding. The fetch-sources workflow keeps it all the same, so the session that dispatched
    # the run can check a 404's digest against the bytes it was taken from before recording it.
    if body_dir is not None and (response.status_code < 400 or keep_error_bodies):
        body_dir.mkdir(parents=True, exist_ok=True)
        path = body_dir / body_filename(url)
        path.write_bytes(response.content)
        record["body_path"] = str(path)
    return record


def body_filename(url: str) -> str:
    """The file a fetched body is saved under: the quoted URL, cut to a readable length, plus a
    digest of the whole URL. The cut alone named two URLs sharing their first 150 quoted
    characters alike, so the second fetch overwrote the first's body and a check read the wrong
    page. Hub record URLs that differ only in their trailing `expand[]` fields are that case."""
    return f"{quote(url, safe='')[:120]}.{hashlib.sha256(url.encode()).hexdigest()[:16]}.body"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("urls", nargs="+")
    parser.add_argument("--timeout", type=float, default=20.0)
    parser.add_argument(
        "--body-dir",
        help="write each body here, so `shows` can be quoted from what was actually served",
    )
    parser.add_argument(
        "--keep-error-bodies",
        action="store_true",
        help="also save the body of a 4xx or 5xx response (the fetch-sources workflow passes this)",
    )
    parser.add_argument(
        "--via-actions",
        choices=("auto", "never", "always"),
        default="auto",
        help=(
            "auto (default): a GitHub URL this session's proxy blocks is fetched through the "
            "fetch-sources workflow; never: report it blocked; always: fetch every URL there. "
            "Anyone who can read this repository's Actions sees what the workflow was sent and "
            "fetched, so send it public URLs only"
        ),
    )
    parser.add_argument(
        "--actions-wait",
        type=float,
        default=900.0,
        help="seconds to wait for each fetch-sources run (default 900)",
    )
    args = parser.parse_args()

    body_dir = Path(args.body_dir) if args.body_dir else None
    via = args.via_actions
    unsent = None
    if via != "never" and not fetch_via_actions.can_dispatch():
        unsent = "inside GitHub Actions" if os.environ.get("GITHUB_ACTIONS") else "no gh command"
        via = "never"

    if via == "always":
        records = [{"url": canonical(url), "session_blocked": True} for url in args.urls]
    else:
        records = [fetch(url, args.timeout, body_dir, keep_error_bodies=args.keep_error_bodies)
                   for url in args.urls]

    blocked = [r["url"] for r in records if r.get("session_blocked")]
    if blocked and unsent:
        print(f"fetch_source: {len(blocked)} URL(s) blocked here were not sent to the fetch-sources "
              f"workflow ({unsent})", file=sys.stderr)
    if blocked and via != "never":
        fetched = fetch_via_actions.fetch_via_workflow(blocked, body_dir, wait=args.actions_wait)
        records = [fetched.get(r["url"], r) if r.get("session_blocked") else r for r in records]

    for record in records:
        print(json.dumps(record))
    return 0


if __name__ == "__main__":
    sys.exit(main())
