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

The table's columns, how a producer assigns `proposal_id`, and how to switch the bridge on are
in `docs/operations/proposals-bridge.md`. The row shape is `docs/schemas/proposal.schema.json`.
"""
from __future__ import annotations

import argparse
import json
import math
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
from build.check_freshness import parse_date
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
    return ", ".join(parts) or "no recorded dimension to confirm"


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
        f"- **{counts[REJECTED]} rejected.** The row failed the schema, named no known product, or "
        "asked for an axis this kind may not touch.",
        "",
        "Each run rebuilds this pull request from `main` with that day's reading. A run that "
        "reproduces none of it closes the pull request. Once a commit other than the bridge's is "
        f"pushed to this branch, runs leave it as it is until it merges or carries the "
        f"`{SUPERSEDE_LABEL}` label.",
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


#: Who the workflow commits as. The bridge's one commit on `proposals/<kind>` is authored and
#: committed by this address with the subject below; any other commit on the branch is review.
BRIDGE_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
_FIELD = "\x1f"


def is_bridge_commit(commit: dict, kind: str) -> bool:
    """True for the commit the workflow itself makes: one parent, the bot as author and
    committer, and the subject `chore(proposals): apply <kind> proposals <date>`. A merge of
    `main`, a commit made in the web editor, a cherry-pick or a rebase by a person all fail it."""
    pattern = rf"chore\(proposals\): apply {re.escape(kind)} proposals \d{{4}}-\d{{2}}-\d{{2}}"
    subject = re.fullmatch(pattern, commit["subject"])
    return (len(commit["parents"]) == 1 and subject is not None
            and commit["author_email"] == BRIDGE_EMAIL and commit["committer_email"] == BRIDGE_EMAIL)


def review_commits(commits: list[dict], kind: str) -> list[dict]:
    """The commits on the branch that are not the bridge's own: a person's or an agent's review.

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
    review_p.add_argument("--kind", required=True, choices=sorted(KIND_LABELS))
    review_p.add_argument("--base", required=True, help="the base ref, e.g. origin/main")
    review_p.add_argument("--branch", required=True, help="the fetched branch, e.g. origin/proposals/redate")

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
