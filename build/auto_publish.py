"""Decide whether a kind of decision may publish without a person right now (ADR-007).

Whatever publishes automatically runs this immediately before it writes, and writes only on exit 0:

    uv run python -m build.auto_publish check recheck

It says yes only when all three hold:

* `methods/automation.yaml` switches the kind on;
* no open issue in the repository carries the stop label;
* every closed issue with that label was closed by a person, so a bot can't lift a stop.

Anything it can't read is a no. A stop is an issue because anyone with the Triage role can make one
from a phone, and it records who stopped publishing, when and why. Automation stops itself with:

    uv run python -m build.auto_publish stop --reason "3 of 20 samples were wrong"

Exit status: 0 allowed (or the stop was filed), 1 not allowed, 2 the stop couldn't be filed.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import yaml

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path("methods/automation.yaml")
REPOSITORY = "currentai-org/os-ai-map"
PAGE = 100

#: (method, path under /repos/<repository>, body) -> decoded JSON. Raises on any failure.
Api = Callable[[str, str, dict | None], object]


def github(method: str, path: str, body: dict | None = None) -> object:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "os-ai-map"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        f"https://api.github.com/repos/{REPOSITORY}/{path}", method=method, headers=headers,
        data=None if body is None else json.dumps(body).encode())
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def load_config(root: Path = ROOT) -> dict:
    return yaml.safe_load((root / CONFIG).read_text(encoding="utf-8"))


def stops(label: str, api: Api) -> list[str]:
    """Every stop in force, described. An issue a bot closed is still a stop."""
    found, page = [], 1
    while True:
        issues = api("GET", f"issues?labels={quote(label)}&state=all&per_page={PAGE}&page={page}", None)
        if not isinstance(issues, list):
            raise ValueError("GitHub's answer is not a list of issues")
        for issue in issues:
            name = f"#{issue['number']} {issue['title']}"
            if issue["state"] == "open":
                found.append(f"{name} is open")
                continue
            closer = (api("GET", f"issues/{issue['number']}", None).get("closed_by") or {})
            if closer.get("type") != "User":
                found.append(f"{name} was not closed by a person")
        if len(issues) < PAGE:
            return found
        page += 1


def refusals(kind: str, config: dict, api: Api) -> list[str]:
    """Why `kind` may not publish now. Empty means it may."""
    entry = (config.get("kinds") or {}).get(kind)
    if entry is None:
        return [f"{kind!r} is not a kind in {CONFIG}"]
    if entry.get("automatic") is not True:
        return [f"{kind!r} is not switched on in {CONFIG}"]
    label = config.get("stop_label")
    if not label:
        return [f"{CONFIG} names no stop label"]
    try:
        return stops(label, api)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return [f"could not read the stop switch: {error}"]


def file_stop(reason: str, config: dict, api: Api) -> str:
    """Open a stop issue, and confirm that it carries the label that makes it one."""
    label = config["stop_label"]
    issue = api("POST", "issues", {
        "title": "Automatic publishing is stopped",
        "labels": [label],
        "body": f"{reason}\n\nNothing publishes automatically while this is open. A person closes it to start "
                "again, after the steps in docs/operations/automatic-publishing.md.",
    })
    if label not in {item["name"] for item in issue["labels"]}:
        raise ValueError(f"issue #{issue['number']} was opened without the {label!r} label, so it stops nothing")
    return issue["html_url"]


def main(argv: list[str] | None = None, api: Api = github, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check", help="exit 0 only if this kind may publish now").add_argument("kind")
    commands.add_parser("stop", help="stop every kind").add_argument("--reason", required=True)
    args = parser.parse_args(argv)
    config = load_config(root)
    if args.command == "stop":
        try:
            print(f"stopped: {file_stop(args.reason, config, api)}")
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"auto_publish: the stop was NOT filed: {error}", file=sys.stderr)
            return 2
        return 0
    why = refusals(args.kind, config, api)
    for line in why:
        print(f"auto_publish: {line}", file=sys.stderr)
    if not why:
        print(f"auto_publish: {args.kind} may publish")
    return 1 if why else 0


if __name__ == "__main__":
    raise SystemExit(main())
