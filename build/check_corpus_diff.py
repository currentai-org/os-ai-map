"""The semantic-diff gate: what a PR does to the published narrative.

Serializes the payload FRESH from the source files at both the base ref and the PR's tree
and reports, per category, the stage, gap set, product count, and tier deltas. A stage
move fails the gate unless --allow-stage-move is passed (CI passes it when the PR carries
the `stage-move` label), so a stage can only move on purpose. Separately, every axis
assessment row belonging to a product whose source files the PR did not touch must be
byte-identical before and after; a change there is a silent rewrite and fails the gate. A
hold in `sources/verification_queue.yaml` is part of the assessment row and is edited there rather
than in the score file, so a changed hold authorizes a change to that one row, `product|axis`, and
to no other axis of the product. Two changes of a category, detected from the diff, are not
rewrites of its products: a renamed category file (the `category_slug` column alone is exempt)
and a taxonomy status moved from preliminary to published (a row of a product already on the
category's roster at the base may appear, exactly as the base would publish it, and nothing
else). Neither touches the stage, gap or tier half of the gate.

Both sides are built in memory by `build.serialize.build_payload` (no file is written), so
the committed `build/notebook_data.json` is never read. That copy used to be the `after`
side, but the contributor checklist forbids editing it on a product PR, so it was identical
to the base copy on every such PR and the payload diff was always empty - the gate was blind
to exactly the stage, gap and tier moves it exists to catch (#497). Serializing both sides
from source, the way the untouched-row half already did, is what makes the diff real; it also
keeps a no-op PR comparing equal, since the same serializer runs on each side.

This replaces the corpus-wide digest pins that used to live in tests/ (build/goldens.py):
they caught silent rewrites by hashing everything, which made every product PR collide.
This gate catches the same class of change per row and per PR instead.

Touched products are identified from the committed diff (`git diff --name-only base...HEAD`),
so running this gate against uncommitted work will misreport every newly added product's rows
as silent rewrites, even though the product is present in the working tree. Commit your work
before running check_corpus_diff, or the review sheet will contain false positives.

Output: a markdown review sheet (--sheet PATH, default stdout) meant for the PR body or the
job summary. It is the reviewer's first read.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from build import convert_layout

ROOT = Path(__file__).resolve().parents[1]
_PRODUCT_PATH = re.compile(
    r"^(?:sources/(?:scores|products)|data/products/[a-z0-9])/([a-z0-9][a-z0-9-]*)\.yaml$")


@dataclass
class CategoryDelta:
    stage_before: int | None
    stage_after: int | None
    gaps_before: list[str]
    gaps_after: list[str]
    products_added: list[str]
    products_removed: list[str]
    tier_changes: list[tuple[str, str | None, str | None]] = field(default_factory=list)

    @property
    def stage_moved(self) -> bool:
        return self.stage_before != self.stage_after or sorted(self.gaps_before) != sorted(self.gaps_after)


@dataclass
class CorpusDiff:
    categories: dict[str, CategoryDelta]

    @property
    def stage_moves(self) -> list[str]:
        return [f"{c}: {d.stage_before} -> {d.stage_after}, gaps {d.gaps_before} -> {d.gaps_after}"
                for c, d in sorted(self.categories.items()) if d.stage_moved]


def _index(payload: dict) -> dict[str, dict]:
    return payload.get("categories") or {}


def diff_payloads(before: dict, after: dict) -> CorpusDiff:
    out: dict[str, CategoryDelta] = {}
    b_cats, a_cats = _index(before), _index(after)
    for cid in sorted(set(b_cats) | set(a_cats)):
        b, a = b_cats.get(cid, {}), a_cats.get(cid, {})
        b_prod = {p["slug"]: p for p in b.get("products", [])}
        a_prod = {p["slug"]: p for p in a.get("products", [])}
        tiers = [(s, b_prod[s].get("tier"), a_prod[s].get("tier"))
                 for s in sorted(set(b_prod) & set(a_prod))
                 if b_prod[s].get("tier") != a_prod[s].get("tier")]
        out[cid] = CategoryDelta(
            stage_before=(b.get("stage") or {}).get("num"),
            stage_after=(a.get("stage") or {}).get("num"),
            gaps_before=list(b.get("gaps") or []),
            gaps_after=list(a.get("gaps") or []),
            products_added=sorted(set(a_prod) - set(b_prod)),
            products_removed=sorted(set(b_prod) - set(a_prod)),
            tier_changes=tiers,
        )
    return CorpusDiff(categories=out)


def products_from_paths(paths: list[str]) -> set[str]:
    return {m.group(1) for p in paths for m in [_PRODUCT_PATH.match(p)] if m}


def touched_products(root: Path, base_ref: str) -> set[str]:
    return products_from_paths(_changed_paths(root, base_ref))


def touched_axes(root: Path, base_ref: str) -> set[str]:
    """`product|axis` rows whose hold changed between the merge base and HEAD."""
    if _QUEUE_PATH not in _changed_paths(root, base_ref):
        return set()
    base = subprocess.run(["git", "merge-base", base_ref, "HEAD"], cwd=root,
                          capture_output=True, text=True, check=True).stdout.strip()
    return held_axes_changed(_show(root, base, _QUEUE_PATH), _show(root, "HEAD", _QUEUE_PATH))


def _changed_paths(root: Path, base_ref: str) -> list[str]:
    return subprocess.run(["git", "diff", "--name-only", f"{base_ref}...HEAD"],
                          cwd=root, capture_output=True, text=True, check=True).stdout.split()


# A hold is written in the verification queue, not in the score file, and it is part of the
# assessment row for one axis (status, hold_reason, held_since). Editing it is as deliberate as
# editing the score file and shows in the diff under that product and axis, so it authorizes a
# change to that row and nothing else: an adoption hold does not license a rewrite of the same
# product's openness or capability row. The older whole-product shape (`slug: {because, since}`)
# holds every axis, so an edit to one is keyed `slug|*` and covers them all.
_QUEUE_PATH = "sources/verification_queue.yaml"
ALL_AXES = "*"


def _show(root: Path, ref: str, path: str) -> str:
    result = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=root, capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else ""


def _holds_by_axis(text: str) -> dict[str, dict]:
    held = (yaml.safe_load(text) or {}).get("held") or {}
    out: dict[str, dict] = {}
    for slug, entry in held.items():
        entry = entry or {}
        whole_product = "because" in entry
        for axis, spec in ({ALL_AXES: entry} if whole_product else entry).items():
            out[f"{slug}|{axis}"] = spec
    return out


def held_axes_changed(before_text: str, after_text: str) -> set[str]:
    """`product|axis` keys whose hold differs between two versions of the verification queue."""
    before, after = _holds_by_axis(before_text), _holds_by_axis(after_text)
    return {key for key in set(before) | set(after) if before.get(key) != after.get(key)}


# Columns axis_assessments.canonical_row serializes that are commit-scoped identity, not
# content: declaration_version_id and source_git_sha are derived from the ref being read
# (build.declaration_version.resolve), so they differ between the base ref and HEAD by
# construction. Comparing them here would flag every row as "changed" regardless of
# whether anything a human wrote actually changed - which is what broke PR #461 (whylabs,
# zed, zvec, all of them). This gate cares about content, so those two columns are
# projected out before the comparison; everything else in axis_assessments.COLUMNS still
# has to match exactly.
_IDENTITY_COLUMNS = frozenset({"declaration_version_id", "source_git_sha"})


def _without_category(serialized: str, renamed: set[str]) -> str:
    """`serialized` with `category_slug` dropped, but only when it names a renamed category.

    The row is deterministic JSON, so this parses and re-dumps rather than editing the string:
    a first draft did a substring replace against a format this function had guessed at, which
    matched nothing and would have left the gate looking fixed while changing nothing.

    Scoped to the renamed slugs on purpose. A product that moved between two categories that
    still exist shows a changed row, which is exactly what this gate is for.
    """
    row = json.loads(serialized)
    if row.get("category_slug") in renamed:
        row.pop("category_slug")
    return json.dumps(row, separators=(",", ":"), sort_keys=True)


def content_row(row) -> str:
    """Canonicalize one axis-assessment row for CONTENT comparison, excluding identity columns.

    Same shape as `axis_assessments.canonical_row` (flat, deterministic JSON), minus
    `_IDENTITY_COLUMNS`. A row missing a column reads as `None`, matching `canonical_row`.
    """
    from build.axis_assessments import COLUMNS

    return json.dumps(
        {k: row.get(k) for k in COLUMNS if k not in _IDENTITY_COLUMNS},
        separators=(",", ":"), sort_keys=True,
    )


def _payload_at(tree: Path) -> dict:
    """The published payload, serialized fresh in memory from the source files at `tree`.

    Returns the dict `build/notebook_data.json` is dumped from, without writing it: the gate
    is side-effect-free and never reads the committed copy. `generated`/`version`/`released`
    and per-product `freshness` are left out because `diff_payloads` compares only the
    per-category stage, gaps, product set and tiers - none of those fields - so this gate does
    not depend on git-log freshness (and so does not need a full-depth checkout for the payload
    half, only for the touched-row worktree read)."""
    from build.serialize import build_payload
    from build.validate import load_sources

    sources = load_sources(tree)
    frozen = json.loads((tree / "sources" / "snapshots" / "long_tail.json").read_text())
    return build_payload(sources, frozen)


def _rows(rows) -> dict[str, str]:
    """Axis-assessment rows keyed by product|axis, content-canonicalized (identity columns
    projected out for the reason `content_row` documents: they differ across refs by
    construction)."""
    return {f"{r['product_slug']}|{r['axis']}": content_row(r) for r in rows}


def _snapshot_at(root: Path, ref: str | None) -> tuple[dict, dict[str, str]]:
    """(payload, content-canonicalized rows) built fresh from the tree at `ref`.

    `ref is None` reads the working tree in place; otherwise a detached worktree at `ref`
    keeps the read honest without touching the checkout. Both halves are serialized from the
    SAME ref, so a no-op PR compares equal and only a real source change shows."""
    from build import axis_assessments
    if ref is None:
        return _payload_at(root), _rows(axis_assessments.resolve(root, allow_dirty=True))
    with _worktree_at(root, ref) as tmp:
        return _payload_at(tmp), _rows(axis_assessments.resolve(tmp, allow_dirty=True))


@contextmanager
def _worktree_at(root: Path, ref: str):
    """A temporary detached worktree at `ref`, which keeps a read honest without touching the
    checkout. Removed on exit, whatever happened inside."""
    tmp = root / ".ccd-worktree"
    subprocess.run(["git", "worktree", "add", "--detach", str(tmp), ref], cwd=root, check=True,
                   capture_output=True)
    try:
        # The commit may not carry its generated files yet (build/convert_layout.py).
        convert_layout.generate(tmp)
        yield tmp
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(tmp)], cwd=root, check=True,
                       capture_output=True)


def renamed_categories(root: Path, base_ref: str) -> set[str]:
    """Slugs of categories whose FILE was renamed in this PR, as `{old, new}` pairs flattened.

    A category rename moves `category_slug` on every row of that category while touching none
    of those products' files, which is a silent rewrite by this gate's definition and is not
    one: the products did not change, their category's name did. Detected from the diff rather
    than declared, so nobody can exempt a product by claiming a rename that did not happen.
    """
    out = subprocess.run(["git", "diff", "--name-status", "--find-renames", f"{base_ref}...HEAD"],
                         cwd=root, capture_output=True, text=True, check=True).stdout
    slugs: set[str] = set()
    for line in out.splitlines():
        parts = line.split("\t")
        if not parts[0].startswith("R") or len(parts) != 3:
            continue
        old_path, new_path = parts[1], parts[2]
        for folder in ("sources/categories/", "data/categories/"):
            if old_path.startswith(folder) and new_path.startswith(folder):
                slugs |= {Path(old_path).stem, Path(new_path).stem}
    return slugs


def published_categories(root: Path, base_ref: str) -> dict[str, set[str]]:
    """Categories whose taxonomy status moved from `preliminary` to `published` in this PR, each
    mapped to the product roster its category file carried at the base.

    A preliminary category's products are payload-invisible, so they have no assessment rows at
    the base. Publishing the category makes every one of their rows appear while touching none
    of their files, which is a silent rewrite by this gate's definition and is not one: the
    products did not change, their category's visibility did. Detected from the committed
    taxonomy at both refs rather than declared, so nobody can exempt a product by claiming a
    publish that did not happen. Read at `base_ref` itself, the tree the `before` rows are
    serialized from, so the status and roster describe the same side the rows do.

    The roster is the base's, not HEAD's: a product added to the category in the same PR has no
    research behind it that predates the publish, so it is not exempt through this path (adding
    it touches its own files, which exempts it the ordinary way).
    `build.taxonomy.category_statuses` is the one owner of what a status entry means.
    """
    from build.taxonomy import category_statuses

    tax = "sources/taxonomy.yaml"
    before = category_statuses(yaml.safe_load(_show(root, base_ref, tax)) or {})
    after = category_statuses(yaml.safe_load(_show(root, "HEAD", tax)) or {})
    out: dict[str, set[str]] = {}
    for cid, status in after.items():
        if status != "published" or before.get(cid) != "preliminary":
            continue
        doc = yaml.safe_load(_show(root, base_ref, f"sources/categories/{cid}.yaml")) or {}
        out[cid] = {s for s in doc.get("products") or [] if isinstance(s, str)}
    return out


def as_published_rows(root: Path, base_ref: str, published: set[str]) -> dict[str, str]:
    """The rows the base would carry for `published` categories had they been published there.

    Serialized from the tree at `base_ref` with only those categories' taxonomy status set to
    `published`, and nothing else changed. A row that appears with a publication must equal its
    counterpart here, so the exemption covers the category's visibility and not a change to a
    product's record made without touching its files (an edit to a shared input, or an
    uncommitted one in the tree the gate reads).
    """
    from build import axis_assessments

    with _worktree_at(root, base_ref) as tmp:
        path = tmp / "sources" / "taxonomy.yaml"
        taxonomy = yaml.safe_load(path.read_text()) or {}
        for arc in taxonomy.get("arcs") or []:
            for group in arc.get("groups") or []:
                for entry in group.get("categories") or []:
                    if isinstance(entry, dict) and entry.get("name") in published:
                        entry["status"] = "published"
        path.write_text(yaml.safe_dump(taxonomy, sort_keys=False, allow_unicode=True))
        rows = _rows(axis_assessments.resolve(tmp, allow_dirty=True))
    return {k: v for k, v in rows.items() if json.loads(v).get("category_slug") in published}


def _publication_check(key: str, serialized: str, published: dict[str, set[str]],
                       as_published: dict[str, str]) -> str | None:
    """Why a row new in this PR is not covered by a publication, or None when it is.

    Covered means: its category is one the PR published, its product was on that category's
    roster at the base, and the row is exactly what the base yields for it once published.
    """
    slug = key.split("|", 1)[0]
    cid = json.loads(serialized).get("category_slug") if published else None
    if cid not in published or slug not in published[cid]:
        return f"{key} appeared but sources/{{scores,products}}/{slug}.yaml did not change"
    if as_published.get(key) != serialized:
        return (f"{key} appeared with the publication of {cid} but differs from its record at the "
                f"base, and sources/{{scores,products}}/{slug}.yaml did not change")
    return None


def compare_rows(before: dict[str, str], after: dict[str, str], touched: set[str],
                 renamed: set[str] | None = None, touched_axes: set[str] | None = None,
                 published: dict[str, set[str]] | None = None,
                 as_published: dict[str, str] | None = None) -> list[str]:
    """Rows belonging to products the PR did not touch must be byte-identical.

    `touched` is products whose score or product file changed; every row of theirs may change.
    `touched_axes` is `product|axis` rows whose hold changed; only those rows may change, or
    every row of the product for a whole-product hold (`product|*`).

    `renamed` names categories whose file moved in this PR. For a product sitting in one, the
    `category_slug` column is projected out of BOTH sides before comparing - that column is
    what the rename legitimately changed - and every other column is still compared exactly,
    so a silent rewrite of anything else about those products still fails.

    `published` maps each category this PR moved from preliminary to published to its roster at
    the base, and `as_published` holds the rows the base yields for them once published. A row
    of one of those products, in that category, may APPEAR, because a preliminary category's
    products carry no rows, provided it equals its `as_published` counterpart. A row that already
    existed, or one that disappears, is still compared exactly, and so is a row that appears for a
    product not on the base roster.
    """
    renamed = renamed or set()
    touched_axes = touched_axes or set()
    published = published or {}
    as_published = as_published or {}
    if renamed:
        before = {k: _without_category(v, renamed) for k, v in before.items()}
        after = {k: _without_category(v, renamed) for k, v in after.items()}
        as_published = {k: _without_category(v, renamed) for k, v in as_published.items()}
    out = []
    for key in sorted(set(before) | set(after)):
        slug = key.split("|", 1)[0]
        if slug in touched or key in touched_axes or f"{slug}|{ALL_AXES}" in touched_axes:
            continue
        if key in before and key not in after:
            out.append(f"{key} disappeared but sources/{{scores,products}}/{slug}.yaml did not change")
        elif key not in before and key in after:
            reason = _publication_check(key, after[key], published, as_published)
            if reason:
                out.append(reason)
        elif before[key] != after[key]:
            out.append(f"{key} changed but sources/{{scores,products}}/{slug}.yaml did not")
    return out


def render_sheet(diff: CorpusDiff, row_changes: list[str]) -> str:
    lines = ["## Review sheet", "", "| category | stage | gaps | products | tier changes |", "|---|---|---|---|---|"]
    for cid, d in sorted(diff.categories.items()):
        stage = f"{d.stage_before} -> {d.stage_after}" if d.stage_moved else f"{d.stage_after}"
        gaps = f"{d.gaps_before} -> {d.gaps_after}" if d.stage_moved else f"{d.gaps_after}"
        n = f"+{len(d.products_added)} / -{len(d.products_removed)}"
        tiers = "; ".join(f"{s}: {b} -> {a}" for s, b, a in d.tier_changes) or "none"
        if d.products_added or d.products_removed or d.stage_moved or d.tier_changes:
            lines.append(f"| {cid} | {stage} | {gaps} | {n} | {tiers} |")
    lines += ["", f"stage moves: {', '.join(diff.stage_moves) or 'none'}", ""]
    lines.append("untouched-product row changes: " + ("none" if not row_changes else ""))
    lines += [f"- {c}" for c in row_changes]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None, root: Path | None = None) -> int:
    root = root or ROOT
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True, help="git ref of the base (e.g. origin/main); touched products are identified from git diff base...HEAD, so commit your work first")
    p.add_argument("--allow-stage-move", action="store_true")
    p.add_argument("--sheet", type=Path, default=None)
    args = p.parse_args(argv)

    before_payload, before_rows = _snapshot_at(root, args.base)
    after_payload, after_rows = _snapshot_at(root, None)
    diff = diff_payloads(before_payload, after_payload)
    touched = touched_products(root, args.base)
    published = published_categories(root, args.base)
    as_published = as_published_rows(root, args.base, set(published)) if published else {}
    row_changes = compare_rows(before_rows, after_rows, touched,
                               renamed=renamed_categories(root, args.base),
                               touched_axes=touched_axes(root, args.base),
                               published=published, as_published=as_published)
    sheet = render_sheet(diff, row_changes)
    (args.sheet.write_text(sheet) if args.sheet else print(sheet))

    rc = 0
    if diff.stage_moves and not args.allow_stage_move:
        print("stage moved without the stage-move label:", *diff.stage_moves, sep="\n  ")
        rc = 1
    if row_changes:
        print("silent rewrites of untouched products:", *row_changes, sep="\n  ")
        rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
