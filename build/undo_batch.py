"""Undo an automatic batch, or one item of it (ADR-007).

An automatic batch is one commit on `main` whose message has a line naming it:

    Automatic-batch: recheck/2027-01-15

    uv run python -m build.undo_batch list
    uv run python -m build.undo_batch undo recheck/2027-01-15 --reason "read a cached page"
    uv run python -m build.undo_batch undo product/2027-01-20 --item some-product --reason "duplicate"

It changes files in the checkout and commits nothing. What it does to each file the batch touched:

* **A product the batch added** loses its category, which takes it off the public map. Its record,
  score file and organization stay, and `sources/automatic_undos.yaml` gains an entry.
* **A file the batch changed** goes back to what it was. An edit made since then is kept. If the two
  overlap, nothing at all is written and the file is named, because a person has to choose.
* **Any other file** is left alone and named: other added files, the measurement history in
  `sources/snapshots/`, and the candidate rows in `sources/registry/`, since a product taken off the
  map is not a candidate again.

`--item` limits this to files named after that product. Exit status: 0 done, 1 refused.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
UNDOS = Path("sources/automatic_undos.yaml")
TRAILER = re.compile(r"^Automatic-batch: (\S+)\s*$", re.MULTILINE)
PRODUCTS = "data/products/"
#: Where a batch's change to an existing file is undone. A change anywhere else is only named.
RESTORED = (PRODUCTS, "data/organizations/", "sources/scores/", "sources/allowlists/",
            "sources/verification_queue.yaml", "sources/org_handles.yaml")


class Refused(RuntimeError):
    """The undo can't be done safely. Nothing has been written."""


def git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if done.returncode:
        raise Refused(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def batches(root: Path) -> dict[str, str]:
    """Batch name to commit, newest first. Two commits claiming one name are refused on use."""
    found: dict[str, str] = {}
    log = git(root, "log", "--first-parent", "--grep=^Automatic-batch: ", "--format=%H%x00%B%x01")
    for record in filter(None, (part.strip() for part in log.split("\x01"))):
        commit, _, message = record.partition("\0")
        for name in TRAILER.findall(message):
            found[name] = f"{found[name]} {commit}" if name in found else commit
    return found


def off_map(text: str) -> str:
    """A product's file without its category and its place in it. Every other byte is kept."""
    return re.sub(r"^(?:category|display_order):[^\n]*\n", "", text, flags=re.MULTILINE)


def restore(root: Path, commit: str, path: str) -> str:
    """`path` with the batch's change taken out and every later edit kept."""
    current = root / path
    if not current.exists():
        raise Refused(f"{path}: the batch changed it and it has been removed since")
    with tempfile.TemporaryDirectory() as scratch:
        batch, before = Path(scratch, "batch"), Path(scratch, "before")
        batch.write_text(git(root, "show", f"{commit}:{path}"), encoding="utf-8")
        before.write_text(git(root, "show", f"{commit}^:{path}"), encoding="utf-8")
        merged = subprocess.run(["git", "merge-file", "-p", str(current), str(batch), str(before)],
                                capture_output=True, text=True)
    if merged.returncode:
        raise Refused(f"{path}: edited since the batch in the same place, so a person has to choose")
    return merged.stdout


def plan(root: Path, commit: str, items: list[str]) -> tuple[dict[str, str], list[str], list[str]]:
    """(new text by path, products taken off the map, files left alone). Reads only."""
    writes: dict[str, str] = {}
    removed: list[str] = []
    left: list[str] = []
    seen: set[str] = set()
    conflicts: list[str] = []
    changes = git(root, "diff", "--name-status", "--no-renames", f"{commit}^", commit)
    for line in changes.splitlines():
        status, path = line.split("\t", 1)
        slug = Path(path).stem
        if items and slug not in items:
            continue
        try:
            if status == "A" and path.startswith(PRODUCTS):
                seen.add(slug)
                if not (root / path).exists():
                    raise Refused(f"{path}: the batch added it and it has been removed since")
                text = (root / path).read_text(encoding="utf-8")
                if off_map(text) != text:
                    writes[path] = off_map(text)
                    removed.append(slug)
            elif status == "M" and path.startswith(RESTORED):
                seen.add(slug)
                text = restore(root, commit, path)
                if text != (root / path).read_text(encoding="utf-8"):
                    writes[path] = text
            else:
                left.append(path)
        except Refused as refusal:
            conflicts.append(str(refusal))
    if conflicts:
        raise Refused("\n".join(conflicts))
    missing = sorted(set(items) - seen)
    if missing:
        raise Refused(f"the batch neither added nor changed: {', '.join(missing)}")
    return writes, removed, left


def undo(root: Path, batch: str, items: list[str], reason: str, today: date) -> tuple[list[str], list[str]]:
    commits = batches(root).get(batch, "").split()
    if len(commits) != 1:
        raise Refused(f"{len(commits)} commits are named {batch!r}. See `build.undo_batch list`")
    return undo_commit(root, commits[0], batch, items, reason, today)


def undo_commit(root: Path, commit: str, batch: str, items: list[str], reason: str,
                today: date) -> tuple[list[str], list[str]]:
    if git(root, "status", "--porcelain"):
        raise Refused("the checkout has uncommitted changes")
    writes, removed, left = plan(root, commit, items)
    if removed:
        text = (root / UNDOS).read_text(encoding="utf-8")
        entries = yaml.safe_load(text)["undone"] + [
            {"product": slug, "batch": batch, "date": today.isoformat(), "reason": reason} for slug in removed]
        header = text[:text.index("\nundone:") + 1]
        writes[str(UNDOS)] = header + yaml.safe_dump({"undone": entries}, sort_keys=False, allow_unicode=True,
                                                     width=110)
    for path, text in writes.items():
        (root / path).write_text(text, encoding="utf-8")
    return sorted(writes), left


def main(argv: list[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="every automatic batch, newest first")
    one = commands.add_parser("undo", help="undo a batch, or --item of it, in the checkout")
    one.add_argument("batch")
    one.add_argument("--item", action="append", default=[], help="a product slug; repeat for more")
    one.add_argument("--reason", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            print("\n".join(f"{name}  {commit}" for name, commit in batches(root).items()) or "no automatic batches")
            return 0
        written, left = undo(root, args.batch, args.item, args.reason, date.today())
    except Refused as refusal:
        print(f"undo_batch: nothing was changed.\n{refusal}", file=sys.stderr)
        return 1
    print("\n".join([f"{len(written)} file(s) changed:", *written]))
    if left:
        print("\n".join([f"{len(left)} file(s) left as they are:", *left]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
