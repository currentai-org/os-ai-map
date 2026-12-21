"""The proposals bridge: platform proposals in, one labeled pull request per kind out.

Why it exists. Platform models and agents can observe, compare and rank, but nothing on the
platform can write to this repository, and ADR-004 says only a deterministic script writes to
`sources/` and only a person merges. So platform producers write rows to a proposals table, and
this module, run daily by `.github/workflows/proposals.yml`, reads them, applies each with the
repository's own tooling, and writes the report the workflow turns into the pull request body.

A proposal is a request, never the change. Nothing in a row is copied into `sources/`: the
handler for each kind re-derives what it writes, so a wrong or stale proposal costs a fetch and
nothing else. There are two kinds. `new-candidate` proposes a product the map does not hold; its
handler, `build.candidates`, resolves the artifacts against their own registries and appends an
unscored tail row the way `docs/workflows/discover-candidates.md` does. `redate` re-reads the product's cited sources
with `build.reverify.reverify_product` and stamps only what that independent reading confirms,
under the same rules and refusals as the weekly re-verification (ruling R-2026-11-21-b; the
refusal of #445 and the capability machine lane of R-2026-12-13-a bind here too, and a single
proposal can date a capability axis only against a peer already confirmed that day). What the
producer says it saw is shown to the reviewer and decides nothing.

State is derived, never stored. A `redate` proposal whose axis already carries a
`last_verified` on or after the proposal's `observed_at` is current and is skipped, so the same
row read on consecutive days, or after its pull request merged, applies nothing twice.

Every proposal ends in exactly one outcome, and the report counts them apart:

    applied          the applier's own reading confirmed it and the file changed
    not_confirmed    the applier read the sources and could not confirm it; nothing written
    already_current  the axis was verified on or after the observation; nothing to do
    rejected         the row fails the schema, names no known product, or asks for an axis
                     the handler refuses

Usage:
    uv run python -m build.proposals apply --kind redate --report proposals-report.json
    uv run python -m build.proposals apply --kind new-candidate --report proposals-report.json
    uv run python -m build.proposals apply --kind redate --from-file proposals.jsonl --dry-run
    uv run python -m build.proposals summarize proposals-report.json   # the PR body
    uv run python -m build.proposals label redate                      # the PR's one label
    uv run python -m build.proposals review-commits --kind redate \
        --base origin/main --branch origin/proposals/redate              # hold a reviewed branch
    uv run python -m build.proposals inspect --branch proposals/redate    # the SHA to lease against
    uv run python -m build.proposals push --branch proposals/redate --expect <sha> --source HEAD \
        --url 'https://x-access-token:{token}@github.com/<repo>.git' --token-env GH_TOKEN
    uv run python -m build.proposals read --kind redate --carry carry.jsonl --out read.jsonl
    uv run python -m build.proposals carry --kind redate --file read.jsonl \
        --branch proposals-carry/redate --expect <sha> --url <remote> --sha-out carry.sha
    uv run python -m build.proposals retain --file read.jsonl --report proposals-report.json \
        --out carry.jsonl                                               # what the carry keeps

The table's columns, how a producer assigns `proposal_id`, and how to switch the bridge on are
in `docs/operations/proposals-bridge.md`. The row shape is `docs/schemas/proposal.schema.json`.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import jsonschema
import yaml

from build import candidates, reverify
from build.check_freshness import held_axes, parse_date
from build.vocabulary import ended_products

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "docs" / "schemas" / "proposal.schema.json"

#: The platform proposals table. Its contract and read-only mirror are in
#: warehouse/dependencies.yaml and warehouse/models/proposals/proposals.sql.
TABLE = "currentai.proposals.proposals"

#: The ADR-004 label each kind's pull request carries. A kind with no label here cannot be
#: applied: ADR-004 allows a bot PR exactly one label, from a closed list.
KIND_LABELS: dict[str, str] = {"redate": "freshness", candidates.KIND: candidates.LABEL}

#: The label a person puts on a reviewed proposals pull request to let the next run replace it.
#: The workflow's SUPERSEDE_LABEL and the runbook name the same one (tests/test_proposals.py).
SUPERSEDE_LABEL = "proposals-supersede"

#: The columns a kind reads beyond the common ones. The table adds a column for every kind that
#: needs one, NULL in the other kinds' rows; reading a kind's own columns only means a column
#: added for a new kind cannot break the read of an older one before the platform has it.
KIND_COLUMNS: dict[str, tuple[str, ...]] = {
    "redate": ("product_slug", "axis"),
    candidates.KIND: ("category_slug", "artifacts"),
}

APPLIED, NOT_CONFIRMED, ALREADY_CURRENT, REJECTED = (
    "applied", "not_confirmed", "already_current", "rejected")
OUTCOMES = (APPLIED, NOT_CONFIRMED, ALREADY_CURRENT, REJECTED)

_TABLE_RE = re.compile(r"^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*$")


@dataclass(frozen=True)
class Outcome:
    proposal_id: str
    product_slug: str
    axis: str
    producer: str
    outcome: str
    reason: str = ""
    #: What the producer said it saw, as it wrote it. Shown to the reviewer as an untrusted
    #: observation; nothing in the applier reads it.
    evidence: object = None


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text())


def read_file(path: Path) -> list[dict]:
    """Proposals from a JSON Lines file, one proposal per line, in the schema's shape."""
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _present(value: object) -> bool:
    """False for None and for the NaN pandas uses for a null in a text column."""
    return value is not None and not (isinstance(value, float) and math.isnan(value))


def row_to_proposal(row: dict) -> dict:
    """A flat warehouse row as a proposal in the schema's shape.

    The table stores `producer` as two columns and `evidence` as JSON text, because a nested
    column is awkward to write from a SQL model. An `evidence` value that is not valid JSON is
    passed through as the string, so the schema rejects the row rather than this crashing.
    """
    producer = {"model": row.get("producer_model")}
    if _present(row.get("producer_revision")):
        producer["revision"] = str(row["producer_revision"])
    evidence = row.get("evidence")
    if isinstance(evidence, str):
        try:
            evidence = json.loads(evidence)
        except json.JSONDecodeError:
            pass
    proposal = {
        "proposal_id": row.get("proposal_id"),
        "kind": row.get("kind"),
        "observed_at": str(row.get("observed_at"))[:10] if _present(row.get("observed_at")) else None,
        "producer": producer,
        "evidence": evidence,
    }
    # A kind's own fields, present only when the row carries them: the schema refuses a field
    # of the other kind, and a NULL column in the flat table is that field's absence.
    for key in ("product_slug", "axis", "category_slug"):
        if _present(row.get(key)):
            proposal[key] = row[key]
    if _present(row.get("artifacts")):
        artifacts = row["artifacts"]
        if isinstance(artifacts, str):
            try:
                artifacts = json.loads(artifacts)
            except json.JSONDecodeError:
                pass
        proposal["artifacts"] = artifacts
    if _present(row.get("created_at")):
        proposal["created_at"] = str(row["created_at"])
    return proposal


def table_query(table: str, kind: str, since_days: int) -> str:
    """The read of one kind's recent rows. Refuses a table name that is not org.dataset.table."""
    if not _TABLE_RE.match(table):
        raise ValueError(f"not a three-part table name: {table!r}")
    if kind not in KIND_LABELS:
        raise ValueError(f"unknown proposal kind: {kind!r}")
    own = "".join(f"{column}, " for column in KIND_COLUMNS[kind])
    return (
        f"SELECT proposal_id, kind, {own}CAST(observed_at AS VARCHAR) AS observed_at, "
        "producer_model, producer_revision, evidence, CAST(created_at AS VARCHAR) AS created_at "
        f"FROM {table} WHERE kind = '{kind}' "
        f"AND created_at >= current_timestamp - INTERVAL '{int(since_days)}' DAY "
        "ORDER BY created_at, proposal_id"
    )


def read_table(table: str, kind: str, since_days: int) -> list[dict]:
    from build.warehouse import query

    return [row_to_proposal(row) for row in query(table_query(table, kind, since_days))]


def schema_error(proposal: object, schema: dict) -> str | None:
    """Why a row fails the schema, or None. The best single error, not the whole cascade.

    Formats are checked, so `observed_at: 2026-99-99` is refused here rather than matching the
    pattern and failing later as a crash.
    """
    error = jsonschema.exceptions.best_match(
        jsonschema.Draft202012Validator(
            schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
        ).iter_errors(proposal))
    if error is None:
        return None
    where = "/".join(str(p) for p in error.absolute_path)
    return f"{where}: {error.message}" if where else error.message


def _producer_label(proposal: dict) -> str:
    producer = proposal.get("producer") if isinstance(proposal.get("producer"), dict) else {}
    model = str(producer.get("model") or "?")
    return f"{model}@{producer['revision']}" if producer.get("revision") else model


def _last_verified(root: Path, slug: str, axis: str) -> date | None:
    score = yaml.safe_load((root / "sources" / "scores" / f"{slug}.yaml").read_text()) or {}
    block = score.get(axis)
    if isinstance(block, dict) and block.get("last_verified"):
        return parse_date(block["last_verified"])
    return None


def apply_redate(root: Path, proposals: list[dict], today: date, *, dry_run: bool = False,
                 fetch=None, pace: float = 0.0, body_dir: Path | None = None,
                 schema: dict | None = None) -> dict:
    """Apply `redate` proposals and return the report.

    Proposals for the same product and axis share one reading: the product is re-read once, and
    each of them takes the outcome that reading gives. Rows of another kind are left for that
    kind's run and are not counted here.
    """
    schema = schema or load_schema()
    ended = ended_products(root)
    held = held_axes(root)
    outcomes: list[Outcome] = []
    due: dict[tuple[str, str], list[dict]] = {}
    seen_ids: set[str] = set()
    for proposal in proposals:
        if not isinstance(proposal, dict) or proposal.get("kind") != "redate":
            continue
        pid = str(proposal.get("proposal_id") or "")
        if pid and pid in seen_ids:
            continue
        seen_ids.add(pid)
        slug, axis = str(proposal.get("product_slug") or ""), str(proposal.get("axis") or "")

        def reject(reason: str) -> None:
            outcomes.append(Outcome(pid, slug, axis, _producer_label(proposal), REJECTED, reason,
                                    proposal.get("evidence")))

        error = schema_error(proposal, schema)
        if error:
            reject(f"schema: {error}")
            continue
        refusal = reverify.axes_refusal((axis,))
        if refusal:
            reject(refusal)
            continue
        if not (root / "sources" / "scores" / f"{slug}.yaml").exists():
            reject("no score file for this product")
            continue
        # An ended product is outside routine re-verification: its record stands as it was
        # last checked (docs/reference/identity.md, "A product that has ended"). A producer
        # that still proposes one is reading a roster without the lifecycle on it.
        if slug in ended:
            reject("the product has ended; its record is not re-verified")
            continue
        # A held axis is undated by design and released only by a person's re-read that settles
        # the hold's condition (docs/reference/evidence-and-freshness.md). A re-date cannot do
        # that, so it is refused here rather than read as not confirmed: an unconfirmed proposal
        # is carried and tried again every day, and this one could never succeed.
        if (slug, axis) in held:
            reject(f"the axis is held in sources/verification_queue.yaml (since {held[(slug, axis)]}); "
                   "a hold is released by a re-read that settles it, not by a re-date")
            continue
        verified = _last_verified(root, slug, axis)
        if verified is not None and verified >= parse_date(proposal["observed_at"]):
            outcomes.append(Outcome(pid, slug, axis, _producer_label(proposal), ALREADY_CURRENT,
                                    f"last_verified {verified.isoformat()}", proposal["evidence"]))
            continue
        due.setdefault((slug, axis), []).append(proposal)

    products: list[dict] = []
    body_dir = body_dir or Path(tempfile.mkdtemp(prefix="os-ai-map-proposals-"))
    kwargs = {"pace": pace, "body_dir": body_dir}
    if fetch is not None:
        kwargs["fetch"] = fetch
    # Capability peers go first, and a peer this run re-dates is passed on, as in
    # `reverify.reverify_batch`, so a dependent is not held back by a peer it sorts ahead of.
    keys = sorted(due)
    order = reverify.dependency_order(root, [slug for slug, axis in keys if axis == "capability"])
    rank = {slug: i for i, slug in enumerate(order)}
    keys.sort(key=lambda k: (k[1] == "capability", rank.get(k[0], 0), k))
    peer_dates: dict[str, date] = {}
    for slug, axis in keys:
        group = due[(slug, axis)]
        result = reverify.reverify_product(root, slug, today, axes=(axis,), peer_dates=peer_dates, **kwargs)
        if not dry_run:
            reverify.apply(root, slug, result, today)
        if "capability" in result.stamped:
            peer_dates[slug] = today
        products.append({
            "slug": slug, "stamped": result.stamped, "drifted": result.drifted,
            "refuted": result.refuted, "transient": result.transient, "skipped": result.skipped,
            "unchanged": result.unchanged,
            "reconfirmed_by_shows": result.reconfirmed_by_shows,
            "reconfirmed_by_spdx": result.reconfirmed_by_spdx,
            "reconfirmed_by_record": result.reconfirmed_by_record,
            "disagreed": result.disagreed,
        })
        confirmed = axis in result.stamped
        reason = "" if confirmed else _unconfirmed_reason(result)
        for proposal in group:
            outcomes.append(Outcome(str(proposal["proposal_id"]), slug, axis,
                                    _producer_label(proposal),
                                    APPLIED if confirmed else NOT_CONFIRMED, reason,
                                    proposal["evidence"]))

    return {
        "kind": "redate",
        "label": KIND_LABELS["redate"],
        "today": today.isoformat(),
        "dry_run": dry_run,
        "proposals": [o.__dict__ for o in outcomes],
        "products": products,
    }


def _unconfirmed_reason(result: reverify.ProductResult) -> str:
    parts = [f"{len(items)} {name}" for name, items in (
        ("drifted", result.drifted), ("refuted", result.refuted),
        ("transient", result.transient)) if items]
    # A skip carries its reason, which for a capability axis names the lane rule it failed; the
    # agent lane reads it from the pull request, so a bare count would lose it.
    parts += [f"skipped: {reason}" for _axis, reason in result.skipped]
    # Every axis the re-verifier does not read is reported as a skip with its reason, so an empty
    # result means it read sources and none of them settled anything either way.
    return ", ".join(parts) or "no source behind the axis was re-read"


def apply_new_candidate(root: Path, proposals: list[dict], today: date, **kwargs) -> dict:
    """Apply `new-candidate` proposals; see `build.candidates`."""
    return candidates.apply_new_candidate(root, proposals, today, schema=load_schema(),
                                          schema_error=schema_error, **kwargs)


HANDLERS = {"redate": apply_redate, candidates.KIND: apply_new_candidate}


#: Lines per collapsed list in the pull request body. GitHub refuses a body over 65,536
#: characters, and the run's report artifact holds every line.
LIST_CAP = 200


def _capped(rows: list[str]) -> list[str]:
    if len(rows) <= LIST_CAP:
        return rows
    return rows[:LIST_CAP] + [f"... and {len(rows) - LIST_CAP} more, in the run's report artifact"]


def _evidence_lines(proposal: dict) -> list[str]:
    head = f"{proposal['proposal_id']} ({proposal['producer']}, {proposal['outcome']})"
    evidence = proposal.get("evidence")
    if not isinstance(evidence, list):
        return [head, f"    unreadable: {evidence!r}"]
    rows = [head]
    for item in evidence:
        if isinstance(item, dict):
            digest = f" sha256={item['content_sha256'][:12]}" if item.get("content_sha256") else ""
            rows.append(f"    {item.get('outcome', '?'):9} {item.get('url', '?')}{digest}")
        else:
            rows.append(f"    unreadable: {item!r}")
    return rows


def summary_markdown(report: dict) -> str:
    """The pull request body: proposals by outcome, the applier's own reading, then what the
    producers reported, labeled as untrusted."""
    if report.get("kind") == candidates.KIND:
        return candidates.summary_markdown(report)
    proposals = report["proposals"]
    counts = {name: sum(p["outcome"] == name for p in proposals) for name in OUTCOMES}
    producers = sorted({p["producer"] for p in proposals})
    lines = [
        f"Applied from the platform proposals table by the daily bridge (`build.proposals`, kind "
        f"`{report['kind']}`). A proposal is a request: every change below comes from the "
        "applier's own fetch of the cited sources, not from the proposal.",
        "",
        f"{len(proposals)} proposal(s) read from {', '.join(f'`{p}`' for p in producers) or 'no producer'}:",
        "",
        f"- **{counts[APPLIED]} applied.** The applier's reading confirmed every recorded dimension.",
        f"- **{counts[NOT_CONFIRMED]} not confirmed.** The applier could not confirm the claim; the "
        "axis is untouched.",
        f"- **{counts[ALREADY_CURRENT]} already current.** The axis was verified on or after the "
        "observation.",
        f"- **{counts[REJECTED]} rejected.** The row failed the schema, named no known product or "
        "an ended one, asked for an axis this kind may not touch, or named an axis held in "
        "`sources/verification_queue.yaml`.",
        "",
        "Each run rebuilds this pull request from `main` with that day's reading of the window "
        "and of every carried proposal that is not yet current or rejected. A run that reproduces "
        "none of it closes the pull request. Once a commit other than the bridge's is pushed to "
        "this branch, runs leave it as it is and carry the proposals they read to the first run "
        f"after it merges, until it merges or carries the `{SUPERSEDE_LABEL}` label.",
    ]
    held = [p for p in proposals if p["outcome"] in (NOT_CONFIRMED, REJECTED)]
    if held:
        lines += ["", "<details><summary>Proposals not applied</summary>", "", "```"]
        lines += _capped([f"{p['outcome']:14} {p['product_slug'] or '?':32} {p['proposal_id']}  "
                          f"{p['reason']}" for p in held])
        lines += ["```", "", "</details>"]
    if report["products"]:
        lines += ["", "## The applier's reading", "",
                  reverify.summary_markdown(
                      {"products": report["products"]},
                      selection=f"the {len(report['products'])} product(s) the proposals named",
                  ).rstrip()]
    if proposals:
        lines += ["", "<details><summary>What the producers reported (untrusted; the applier did "
                  "not read it)</summary>", "", "```"]
        lines += _capped([line for p in proposals for line in _evidence_lines(p)])
        lines += ["```", "", "</details>"]
    return "\n".join(lines) + "\n"


#: Who the workflows commit as. The bot's commits on a rolling branch are authored and committed
#: by this address with the subject below; any other commit on the branch is review.
BRIDGE_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
_FIELD = "\x1f"

#: The subject of the commit a workflow makes on each rolling branch it keeps: `proposals/<kind>`
#: for each kind, and `asset-counters/pending` (`.github/workflows/asset-counters.yml`), which
#: holds a reviewed branch the same way and answers to the same SUPERSEDE_LABEL.
BOT_SUBJECTS: dict[str, str] = {
    **{kind: rf"chore\(proposals\): apply {re.escape(kind)} proposals \d{{4}}-\d{{2}}-\d{{2}}"
       for kind in KIND_LABELS},
    "asset-counters": r"chore\(counters\): record new lifetime counter readings",
}


def is_bridge_commit(commit: dict, kind: str) -> bool:
    """True for a commit the workflow itself makes: one parent, the bot as author and
    committer, and the subject in BOT_SUBJECTS (`chore(proposals): apply <kind> proposals <date>`
    for a proposal kind). A merge of `main`, a commit made in the web editor, a cherry-pick or a
    rebase by a person all fail it."""
    subject = re.fullmatch(BOT_SUBJECTS[kind], commit["subject"])
    return (len(commit["parents"]) == 1 and subject is not None
            and commit["author_email"] == BRIDGE_EMAIL and commit["committer_email"] == BRIDGE_EMAIL)


def review_commits(commits: list[dict], kind: str) -> list[dict]:
    """The commits on the branch that are not the bot's own: a person's or an agent's review.

    The workflow holds the branch when this is not empty, because rebuilding it from `main`
    would throw the review away (it did on 2026-12-16, to #1224)."""
    return [c for c in commits if not is_bridge_commit(c, kind)]


def branch_commits(base: str, branch: str, cwd: Path | None = None) -> list[dict]:
    """Every commit reachable from `branch` and not from `base`, newest first. A ref that does
    not resolve raises, so a branch the run could not read is never taken for an unreviewed one."""
    fmt = _FIELD.join(["%H", "%P", "%ae", "%ce", "%s"])
    out = subprocess.run(["git", "log", f"--format={fmt}", f"{base}..{branch}", "--"],
                         cwd=cwd, check=True, capture_output=True, text=True).stdout
    commits = []
    for line in out.splitlines():
        sha, parents, author, committer, subject = line.split(_FIELD, 4)
        commits.append({"sha": sha, "parents": parents.split(), "author_email": author,
                        "committer_email": committer, "subject": subject})
    return commits


# The rolling branches are replaced only from the state a run inspected. A run reads a branch's
# head, decides from it (review or not), works for minutes, then pushes; a review pushed in
# between must not be overwritten, and a branch that advanced must not be deleted. So every
# mutation is a compare-and-swap against the SHA the run read: `--force-with-lease` with that
# exact value, or with an empty one for a branch that did not exist, which the server checks
# atomically. A lease the remote refuses stops the run and pushes nothing; only a token the
# remote refuses moves on to the next token, under the same lease.

PUSHED, LEASE_REJECTED, AUTH_FAILED, PUSH_FAILED = "pushed", "lease_rejected", "auth_failed", "failed"

#: Exit codes of `push`, which the workflows branch on.
PUSH_EXIT = {PUSHED: 0, PUSH_FAILED: 1, LEASE_REJECTED: 3, AUTH_FAILED: 4}

# A ref the remote refused because it is not at the value the lease expected: git's own check
# (`stale info`, or `fetch first` when the lease named no value) or the server's (it moved during
# the push itself).
_LEASE_REASONS = re.compile(
    r"stale info|fetch first|non-fast-forward|cannot lock ref|incorrect old value|failed to update ref",
    re.I)
# A push the remote refused before any ref was considered, because of who was pushing.
_AUTH_PATTERNS = re.compile(
    r"authentication failed|permission to \S+ denied|returned error: 40[13]|could not read (username|password)"
    r"|terminal prompts disabled|invalid username or password|write access to repository not granted"
    r"|bad credentials", re.I)


def classify_push(returncode: int, stdout: str, stderr: str, ref: str) -> str:
    """What a `git push --porcelain` of `ref` came to: PUSHED, LEASE_REJECTED, AUTH_FAILED or
    PUSH_FAILED. A refusal is AUTH_FAILED only when no ref was reported and the remote said the
    credential was the problem; anything else that failed, a hook or a protected branch included,
    is PUSH_FAILED, so an unrecognized failure is never retried under another token."""
    if returncode == 0:
        return PUSHED
    for line in stdout.splitlines():
        fields = line.split("\t")
        if len(fields) >= 3 and fields[0] == "!" and fields[1].endswith(":" + ref):
            return LEASE_REJECTED if _LEASE_REASONS.search(fields[2]) else PUSH_FAILED
    return AUTH_FAILED if _AUTH_PATTERNS.search(stderr) else PUSH_FAILED


def lease_push(branch: str, expect: str, source: str | None, remotes: list[tuple[str, str]], *,
               cwd: Path | None = None, run=subprocess.run) -> tuple[str, list[str]]:
    """Set `refs/heads/<branch>` on the remote to `source` (delete it when `source` is None), only
    if it is still at `expect` ("" for: does not exist). `remotes` is the ordered list of
    (label, url) to try, one per token; the next is tried only after AUTH_FAILED. Returns the
    status and the lines to log, with every url's credential redacted."""
    ref = f"refs/heads/{branch}"
    refspec = f"{source}:{ref}" if source is not None else f":{ref}"
    log: list[str] = []
    status = PUSH_FAILED
    for i, (label, url) in enumerate(remotes):
        userinfo = re.search(r"//([^@/]*)@", url)
        secret = userinfo.group(1).partition(":")[2] if userinfo else ""

        def redact(text: str) -> str:
            return text.replace(secret, "***") if secret else text

        if userinfo is not None and not secret:
            status = AUTH_FAILED          # an empty token: the secret is not set
            log.append(f"{label}: no token")
        else:
            done = run(["git", "push", "--porcelain", f"--force-with-lease={ref}:{expect}", url, refspec],
                       cwd=cwd, capture_output=True, text=True,
                       env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
            status = classify_push(done.returncode, done.stdout or "", done.stderr or "", ref)
            log += [f"{label}: {redact(line)}" for line in
                    ((done.stdout or "") + (done.stderr or "")).splitlines() if line.strip()]
        if status != AUTH_FAILED or i == len(remotes) - 1:
            return status, log
        log.append(f"{label} could not push {branch}; trying {remotes[i + 1][0]} under the same lease")
    return status, log


def remote_head(branch: str, remote: str = "origin", cwd: Path | None = None) -> str:
    """The SHA `refs/heads/<branch>` has on the remote, fetched so the run can read it, or "" when
    the branch does not exist. Anything else raises: a branch the run could not read is never
    taken for an absent one. The SHA returned is the one the run then leases against."""
    listed = subprocess.run(["git", "ls-remote", "--exit-code", "--heads", remote, f"refs/heads/{branch}"],
                            cwd=cwd, capture_output=True, text=True)
    if listed.returncode == 2:
        return ""
    if listed.returncode != 0:
        raise subprocess.CalledProcessError(listed.returncode, listed.args, listed.stdout, listed.stderr)
    local = f"refs/inspected/{branch}"
    subprocess.run(["git", "fetch", "--quiet", "--no-tags", remote, f"+refs/heads/{branch}:{local}"],
                   cwd=cwd, check=True, capture_output=True, text=True)
    return subprocess.run(["git", "rev-parse", "--verify", f"{local}^{{commit}}"], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


# Proposals are carried until they are settled, not left to the read window. Every run, held or
# not, first stores what it read (the window and the carry together) as `carry.jsonl` on
# `proposals-carry/<kind>`, before it changes anything else, so a run that stops on a refused lease
# or fails later has lost nothing. A held run stops there. A run that is not held applies the batch
# and then keeps on the carry every proposal that is not yet settled (`retain`): one that was
# applied stays until `main` has it and it comes back already current, one that could not be
# confirmed stays to be tried again, and only an already-current or rejected one is dropped. So a
# proposal that has aged out of the window is still in the next day's rebuilt pull request, and in
# every one after, until that pull request merges. Replaying is safe because state is derived.
#
# The asset-counters workflow keeps its own carry the same way, `proposals-carry/asset-counters`,
# holding every lifetime counter reading it captured that `main` does not have yet (see
# `build.snapshot_counters`). The weekly adoption reconciliation keeps the persistent disagreement
# queue on `proposals-carry/adoption-disagreements` until `main` holds the same queue (see
# `build.disagreement_queue`).

#: The prefix of a carry branch, and the one file on it. Proposal kinds carry JSON Lines; the
#: asset-counters workflow carries the readings not yet on `main`, as `build.snapshot_counters`
#: writes them, and the adoption reconciliation carries its disagreement queue, as
#: `build.disagreement_queue` writes it.
CARRY_PREFIX = "proposals-carry/"
CARRY_FILE = "carry.jsonl"
COUNTERS = "asset-counters"
DISAGREEMENTS = "adoption-disagreements"
CARRY_FILES: dict[str, str] = {COUNTERS: "asset_counters.csv", DISAGREEMENTS: "adoption_disagreements.yaml"}

#: The outcomes that settle a proposal for good: `main` already has it, or it is refused.
SETTLED = (ALREADY_CURRENT, REJECTED)


def carry_file(kind: str) -> str:
    """The one file on a kind's carry branch."""
    return CARRY_FILES.get(kind, CARRY_FILE)


def carried_count(kind: str, text: str) -> int:
    """How many proposals, or readings, a carry file holds (a CSV's header is not one). For the
    disagreement queue it is the file's lines: any queue at all is carried, and the workflow empties
    the file to delete the branch once `main` holds the same queue."""
    lines = [line for line in text.splitlines() if line.strip()]
    return max(len(lines) - 1, 0) if carry_file(kind).endswith(".csv") else len(lines)


def merge_proposals(*batches: list[dict]) -> list[dict]:
    """The proposals of every batch, one per `proposal_id` (the first seen), in the table's
    order: `created_at`, then `proposal_id`."""
    seen: dict[str, dict] = {}
    for batch in batches:
        for proposal in batch:
            seen.setdefault(str(proposal.get("proposal_id")), proposal)
    return sorted(seen.values(), key=lambda p: (str(p.get("created_at") or ""), str(p.get("proposal_id"))))


def write_jsonl(path: Path, proposals_: list[dict]) -> None:
    path.write_text("".join(json.dumps(p, sort_keys=True) + "\n" for p in proposals_))


def retain(proposals_: list[dict], report: dict) -> list[dict]:
    """The proposals the carry keeps after a run that applied them: every one of the report's kind
    whose outcome did not settle it. An applied one stays until `main` has it (it is in the open
    pull request, which the next run rebuilds from `main`), and one that could not be confirmed
    stays to be tried again. For `redate`, one proposal per product and axis is kept, the latest
    observed: they share one reading, and a confirmed later one makes every earlier one current."""
    outcome = {str(p["proposal_id"]): p["outcome"] for p in report["proposals"]}
    kept = [p for p in proposals_ if isinstance(p, dict) and p.get("kind") == report["kind"]
            and outcome.get(str(p.get("proposal_id"))) not in SETTLED]
    if report["kind"] == "redate":
        latest: dict[tuple[str, str], dict] = {}
        for p in kept:
            key = (str(p.get("product_slug")), str(p.get("axis")))
            if key not in latest or str(p.get("observed_at")) >= str(latest[key].get("observed_at")):
                latest[key] = p
        kept = [p for p in kept if latest[(str(p.get("product_slug")), str(p.get("axis")))] is p]
    return kept


def carry_commit(path: Path, parent: str, kind: str, today: date, cwd: Path | None = None) -> str:
    """A commit whose tree is the kind's carry file alone, on top of `parent` (the carry branch's
    head, or "" for a new one), made as the bot. Built with plumbing, so the checkout is not
    touched."""
    env = {**os.environ, "GIT_AUTHOR_NAME": "github-actions[bot]",
           "GIT_AUTHOR_EMAIL": BRIDGE_EMAIL, "GIT_COMMITTER_NAME": "github-actions[bot]",
           "GIT_COMMITTER_EMAIL": BRIDGE_EMAIL}

    def git(*args: str, stdin: str | None = None) -> str:
        return subprocess.run(["git", *args], cwd=cwd, env=env, input=stdin, check=True,
                              capture_output=True, text=True).stdout.strip()

    blob = git("hash-object", "-w", "--", str(Path(path).resolve()))
    tree = git("mktree", stdin=f"100644 blob {blob}\t{carry_file(kind)}\n")
    count = carried_count(kind, Path(path).read_text())
    if kind == COUNTERS:
        message = f"chore(counters): carry {count} lifetime counter readings {today.isoformat()}"
    elif kind == DISAGREEMENTS:
        message = f"chore(reconciliation): carry the adoption disagreement queue {today.isoformat()}"
    else:
        message = f"chore(proposals): carry {count} {kind} proposals {today.isoformat()}"
    return git("commit-tree", tree, *(["-p", parent] if parent else []), "-m", message)


UNCHANGED = "unchanged"


def persist_carry(kind: str, path: Path, branch: str, expect: str, remotes: list[tuple[str, str]],
                  today: date, *, cwd: Path | None = None, run=subprocess.run) -> tuple[str, str, list[str]]:
    """Make the carry branch hold exactly `path`, leased on `expect` (the head the run read, or
    the commit its last carry write made; "" for none). A file with nothing in it deletes the
    branch; a file the branch already holds changes nothing. Returns (status, the branch's head
    afterwards, the lines to log): UNCHANGED, or a `lease_push` status, with the head left at
    `expect` unless the push went through."""
    text = Path(path).read_text() if Path(path).exists() else ""
    empty = carried_count(kind, text) == 0
    if expect:
        held = subprocess.run(["git", "show", f"{expect}:{carry_file(kind)}"], cwd=cwd,
                              capture_output=True, text=True)
        if held.returncode == 0 and (held.stdout == text or (empty and not held.stdout.strip())):
            return UNCHANGED, expect, [f"{branch} already holds this carry"]
    elif empty:
        return UNCHANGED, "", [f"nothing to carry and no {branch}"]
    if empty:
        status, log = lease_push(branch, expect, None, remotes, cwd=cwd, run=run)
        return status, "" if status == PUSHED else expect, log
    commit = carry_commit(Path(path), expect, kind, today, cwd=cwd)
    status, log = lease_push(branch, expect, commit, remotes, cwd=cwd, run=run)
    return status, commit if status == PUSHED else expect, log


def _remotes(args: argparse.Namespace) -> list[tuple[str, str]]:
    """One (label, url) per --token-env when the url names a {token}, else the url alone."""
    if "{token}" in args.url:
        return [(name, args.url.replace("{token}", os.environ.get(name, "")))
                for name in args.token_env]
    return [("remote", args.url)]


def _report_push(status: str, log: list[str], what: str, branch: str, expect: str) -> int:
    """Print the log and the GitHub Actions annotation for a push's status; return its exit code."""
    for line in log:
        print(line)
    expected = expect[:12] or "absent"
    if status == PUSHED:
        if any(line.endswith("under the same lease") for line in log):
            print(f"::warning::The first token could not {what} {branch}; a later one did, "
                  "so CI on an open pull request may wait for approval.")
    elif status == LEASE_REJECTED:
        print(f"::notice::Did not {what} {branch}: it is no longer at {expected}, the state "
              "this run inspected, so someone pushed to it since. Nothing was overwritten; the next "
              "run reads it again.")
    elif status == AUTH_FAILED:
        print(f"::error::No token could {what} {branch}.")
    elif status != UNCHANGED:
        print(f"::error::Could not {what} {branch}, for a reason other than the lease or a "
              "credential; no other token was tried.")
    return 0 if status == UNCHANGED else PUSH_EXIT[status]


def _push_command(args: argparse.Namespace, root: Path) -> int:
    """`push`: one remote per token, in order, all under the lease. Prints the GitHub Actions
    annotations the workflows rely on, and exits with PUSH_EXIT[status]."""
    remotes = _remotes(args)
    if not remotes:
        print("::error::--url names a {token} but no --token-env was given")
        return PUSH_EXIT[PUSH_FAILED]
    status, log = lease_push(args.branch, args.expect, None if args.delete else args.source, remotes,
                             cwd=root)
    return _report_push(status, log, "delete" if args.delete else "push", args.branch, args.expect)


def _carry_command(args: argparse.Namespace, root: Path) -> int:
    """`carry`: make the carry branch hold the file, under the lease, and write the branch's head
    afterwards to --sha-out, which the workflow leases its next carry write on."""
    remotes = _remotes(args)
    if not remotes:
        print("::error::--url names a {token} but no --token-env was given")
        return PUSH_EXIT[PUSH_FAILED]
    today = parse_date(args.today) if args.today else date.today()
    status, head, log = persist_carry(args.kind, args.file, args.branch, args.expect, remotes, today,
                                      cwd=root)
    code = _report_push(status, log, "update", args.branch, args.expect)
    if code == 0:
        if args.sha_out:
            args.sha_out.write_text(head + "\n")
        text = args.file.read_text() if args.file.exists() else ""
        print(f"{args.branch}: {carried_count(args.kind, text)} carried"
              + ("" if head else " (no branch)"))
    return code


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    root = root or ROOT
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    apply_p = sub.add_parser("apply", help="read proposals of one kind and apply them")
    apply_p.add_argument("--kind", required=True, choices=sorted(HANDLERS))
    source = apply_p.add_mutually_exclusive_group()
    source.add_argument("--from-table", metavar="ORG.DATASET.TABLE", default=TABLE,
                        help=f"the proposals table (default {TABLE})")
    source.add_argument("--from-file", type=Path, metavar="JSONL")
    apply_p.add_argument("--since-days", type=int, default=7,
                         help="with --from-table, read rows created in the last N days (default 7)")
    apply_p.add_argument("--report", type=Path, default=None)
    apply_p.add_argument("--dry-run", action="store_true")
    apply_p.add_argument("--today", default=None)
    apply_p.add_argument("--pace", type=float, default=1.0, help="seconds between fetches")

    summarize_p = sub.add_parser("summarize", help="print the PR body of a saved report")
    summarize_p.add_argument("report", type=Path)

    label_p = sub.add_parser("label", help="print the ADR-004 label a kind's PR carries")
    label_p.add_argument("kind", choices=sorted(KIND_LABELS))

    review_p = sub.add_parser(
        "review-commits",
        help="print the commits on a kind's branch that the bridge did not make (none: safe to rebuild)")
    review_p.add_argument("--kind", required=True, choices=sorted(BOT_SUBJECTS),
                          help="a proposal kind, or asset-counters for asset-counters/pending")
    review_p.add_argument("--base", required=True, help="the base ref, e.g. origin/main")
    review_p.add_argument("--branch", required=True,
                          help="the fetched branch or the SHA `inspect` printed")

    read_p = sub.add_parser(
        "read", help="write one kind's proposals from the table, with a carried file, as JSON Lines")
    read_p.add_argument("--kind", required=True, choices=sorted(HANDLERS))
    read_source = read_p.add_mutually_exclusive_group()
    read_source.add_argument("--from-table", metavar="ORG.DATASET.TABLE", default=TABLE)
    read_source.add_argument("--from-file", type=Path, metavar="JSONL")
    read_p.add_argument("--since-days", type=int, default=7)
    read_p.add_argument("--carry", type=Path, default=None,
                        help="proposals carried from held runs (JSON Lines); a missing file is none")
    read_p.add_argument("--out", type=Path, required=True)

    inspect_p = sub.add_parser(
        "inspect", help="print a branch's SHA on the remote (empty if absent) and fetch it")
    inspect_p.add_argument("--branch", required=True)
    inspect_p.add_argument("--remote", default="origin")

    push_p = sub.add_parser(
        "push", help="set a branch on the remote only if it is still at the inspected SHA")
    push_p.add_argument("--branch", required=True)
    push_p.add_argument("--expect", required=True,
                        help="the SHA `inspect` printed; empty for a branch that did not exist")
    target = push_p.add_mutually_exclusive_group(required=True)
    target.add_argument("--source", help="the commit to push, e.g. HEAD")
    target.add_argument("--delete", action="store_true", help="delete the branch instead")
    push_p.add_argument("--url", required=True,
                        help="the remote; a {token} in it is replaced by each --token-env in turn")
    push_p.add_argument("--token-env", action="append", default=[],
                        help="an environment variable holding a token, tried in order; the next is "
                             "tried only when the remote refuses the credential")

    carry_p = sub.add_parser("carry-commit", help="commit a carry file for a kind's carry branch")
    carry_p.add_argument("--kind", required=True, choices=sorted([*HANDLERS, *CARRY_FILES]))
    carry_p.add_argument("--file", type=Path, required=True)
    carry_p.add_argument("--parent", default="", help="the carry branch's head, empty if none")
    carry_p.add_argument("--today", default=None)

    persist_p = sub.add_parser(
        "carry", help="make a carry branch hold a file, leased on the SHA the run read")
    persist_p.add_argument("--kind", required=True, choices=sorted([*HANDLERS, *CARRY_FILES]))
    persist_p.add_argument("--file", type=Path, required=True,
                           help="what the branch should hold; nothing in it deletes the branch")
    persist_p.add_argument("--branch", required=True)
    persist_p.add_argument("--expect", required=True,
                           help="the SHA `inspect` printed, or the last --sha-out; empty for none")
    persist_p.add_argument("--url", required=True)
    persist_p.add_argument("--token-env", action="append", default=[])
    persist_p.add_argument("--sha-out", type=Path, default=None,
                           help="write the branch's head afterwards here (empty if deleted)")
    persist_p.add_argument("--today", default=None)

    retain_p = sub.add_parser(
        "retain", help="write the read proposals that a saved report did not settle, for the carry")
    retain_p.add_argument("--file", type=Path, required=True, help="the proposals the run read")
    retain_p.add_argument("--report", type=Path, required=True)
    retain_p.add_argument("--out", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.command == "summarize":
        print(summary_markdown(json.loads(args.report.read_text())), end="")
        return 0
    if args.command == "label":
        print(KIND_LABELS[args.kind])
        return 0
    if args.command == "review-commits":
        for c in review_commits(branch_commits(args.base, args.branch, cwd=root), args.kind):
            print(f"{c['sha'][:10]} {c['author_email']}: {c['subject']}")
        return 0

    if args.command == "inspect":
        print(remote_head(args.branch, args.remote, cwd=root))
        return 0
    if args.command == "carry-commit":
        today = parse_date(args.today) if args.today else date.today()
        print(carry_commit(args.file, args.parent, args.kind, today, cwd=root))
        return 0
    if args.command == "push":
        return _push_command(args, root)
    if args.command == "carry":
        return _carry_command(args, root)
    if args.command == "retain":
        read = read_file(args.file) if args.file.exists() else []
        kept = retain(read, json.loads(args.report.read_text()))
        write_jsonl(args.out, kept)
        print(f"carrying {len(kept)} of {len(read)} proposal(s): the rest are already current or rejected")
        return 0
    if args.command == "read":
        window = (read_file(args.from_file) if args.from_file
                  else read_table(args.from_table, args.kind, args.since_days))
        carried = read_file(args.carry) if args.carry and args.carry.exists() else []
        merged = merge_proposals(carried, window)
        write_jsonl(args.out, merged)
        print(f"read {len(window)} proposal(s) from the window and {len(carried)} carried; "
              f"{len(merged)} after removing duplicates")
        return 0

    proposals = (read_file(args.from_file) if args.from_file
                 else read_table(args.from_table, args.kind, args.since_days))
    today = parse_date(args.today) if args.today else date.today()
    report = HANDLERS[args.kind](root, proposals, today, dry_run=args.dry_run, pace=args.pace)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2))
    counts = {name: sum(p["outcome"] == name for p in report["proposals"]) for name in OUTCOMES}
    print(" ".join(f"{name}={count}" for name, count in counts.items()))
    for p in report["proposals"]:
        if p["outcome"] == REJECTED:
            print(f"  REJECTED {p['proposal_id']}: {p['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
