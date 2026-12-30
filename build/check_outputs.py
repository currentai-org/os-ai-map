"""Build everything the repo publishes from two versions of it, and name every difference.

A change to how `sources/` is laid out, or to the build itself, is safe when nothing a reader
sees moves. This check answers that directly. It builds four surfaces and compares them:

* **website data file** -- the payload `build.serialize` writes to `build/notebook_data.json`.
* **website database** -- the tables `build.publish_neon` loads, read back from the CSVs it loads,
  with the enums, the schema version and the columns of `publish_runs`.
* **Hugging Face** -- the tables `build.export_hf` writes.
* **Artio** -- the CSVs this repo builds for the `registry` and `evaluation` datasets.

Any difference fails, including a column's type and the order of rows, and each one is reported
as the field that changed, the record it changed on, and the two values. Row order is ignored only
in the Artio tables: a warehouse table has none, and any order that matters there is a column.

Each side is a git ref or a saved file. A ref is built in a temporary worktree with that ref's own
build code, so the two sides may lay out `sources/` differently. A ref from before this module
existed is built by the current copy of it. Both sides run in the current Python environment.

    uv run python -m build.check_outputs origin/main                  # main against this checkout
    uv run python -m build.check_outputs origin/main my-branch        # one ref against another
    uv run python -m build.check_outputs --save before.json.gz        # save this checkout's build
    uv run python -m build.check_outputs before.json.gz               # compare with a saved build

Exit status: 0 when the two are identical, 1 when they differ, 2 when a side could not be built.

## What is left out, because it names the build and not its content

The payload's `generated` date, the values in the `IDENTITY_COLUMNS` (the columns themselves are
compared), the values in the database's `publish_runs` row other than its schema version, and the
Hugging Face manifest and card. Product freshness dates are
compared: a layout change that moved one would show visitors a different date.

## What it cannot see

A source field that no surface publishes: the `comments` of an organization or a category, and a
product's `version_in_identity`, `artifact_exceptions` and the quoted evidence under `end_of_life`.
The two adoption tables in `evaluation` are built from the committed baseline of measurements, not
from the live ones. Nothing here reads the deployed website, dataset or warehouse, and nothing is
published.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FORMAT = 2
SAVED_SUFFIX = ".json.gz"

WEBSITE_FILE = "website data file"
WEBSITE_DB = "website database"
HUGGING_FACE = "Hugging Face"
ARTIO = "Artio"

#: Stamped from the commit or the clock, so they differ between any two builds.
IDENTITY_COLUMNS = frozenset({"declaration_version_id", "source_git_sha", "evaluated_at"})
#: The payload's `generated`, and the commit the Hugging Face history labels its last row with.
PINNED_DATE = "2000-01-01"
PINNED_HEAD = "unreleased"

#: Each command writes its CSVs into the directory given to `--out`.
ARTIO_COMMANDS: tuple[tuple[str, ...], ...] = (
    ("build.serialize_registry",),
    ("build.serialize_rubric",),
    ("build.serialize_routing",),
    ("build.serialize_scores",),
    ("build.axis_assessments", "--allow-dirty"),
    ("build.axis_scoring_trace", "--allow-dirty"),
)

#: Mappings in the payload whose keys are slugs, so a key there names a record and not a field.
SLUG_MAPS = frozenset({"categories", "organizations", "descriptions.categories",
                       "aliases.organizations", "aliases.products"})
#: The columns that say which record a row belongs to, most specific first.
RECORD_COLUMNS = ("product_slug", "slug", "product_id", "category_slug", "cat_id", "alias")
#: Leftover rows are paired across records only below this many, because it compares every pair.
MAX_CROSS_PAIRING = 400


class CannotBuild(RuntimeError):
    """One side of the comparison could not be built or read."""


@dataclass(frozen=True)
class Difference:
    """One thing that differs. `field` is what to look at; `record` is where."""

    surface: str
    field: str
    record: str
    before: str
    after: str


# --- building ----------------------------------------------------------------------------------

def read_csv(path: Path) -> dict:
    """A CSV as `{columns, rows}`, with the values of the identity columns blanked."""
    csv.field_size_limit(sys.maxsize)
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        rows = [["" if name in IDENTITY_COLUMNS else value
                 for name, value in zip(header, row, strict=True)] for row in reader]
    return {"columns": [[name, ""] for name in header], "rows": rows}


def artio_tables(out: Path) -> dict[str, dict]:
    """Every CSV the repo builds for the platform, by running the commands that write them."""
    from build import adoption_measurements, adoption_reconciliation, serialize_evaluation
    from build.observation_snapshot import rows_from_parquet

    def run(command: tuple[str, ...]) -> None:
        done = subprocess.run([sys.executable, "-m", *command, "--out", str(out)], cwd=ROOT,
                              capture_output=True, text=True)
        if done.returncode:
            raise CannotBuild(f"{' '.join(command)} failed:\n{done.stderr or done.stdout}")

    with ThreadPoolExecutor() as pool:
        list(pool.map(run, ARTIO_COMMANDS))
    measurements, reconciliation = serialize_evaluation.build_tables(
        rows_from_parquet(), allow_dirty=True)
    serialize_evaluation.write_csv(measurements, adoption_measurements.COLUMNS,
                                   out / "product_adoption_measurements.csv")
    serialize_evaluation.write_csv(reconciliation, adoption_reconciliation.COLUMNS,
                                   out / "adoption_reconciliation.csv")
    return {path.stem: read_csv(path) for path in sorted(out.glob("*.csv"))}


def website_tables(payload: dict, out: Path) -> dict[str, dict]:
    """The database tables as they are loaded: each CSV, with its declared column types."""
    from build.neon_schema import SITE_TABLES, write_site_csvs

    write_site_csvs(payload, out)
    return {name: {**read_csv(out / f"{name}.csv"),
                   "columns": [list(column) for column in spec.columns],
                   "constraints": list(spec.constraints)}
            for name, spec in SITE_TABLES.items()}


def website_contract() -> dict:
    """What the database promises its reader beyond the tables' own columns and rows."""
    from build.neon_schema import ENUMS, SCHEMA_VERSION
    from build.publish_neon import RUN_COLUMNS

    return {"schema_version": SCHEMA_VERSION, "enums": ENUMS, "publish_runs columns": RUN_COLUMNS}


def hugging_face_tables(sources: dict, payload: dict) -> dict[str, dict]:
    from build.export_hf import current_tables, history_tables

    history, _provenance = history_tables(payload, payload["version"], PINNED_HEAD, verify=False)
    tables = current_tables(sources, payload) | history
    return {name: {"columns": [[field.name, str(field.type)] for field in table.schema],
                   "rows": json.loads(json.dumps([list(row.values()) for row in table.to_pylist()],
                                                 default=str))}
            for name, table in tables.items()}


def build_checkout() -> dict:
    """Every surface, built from the checkout this module is running in. Publishes nothing."""
    from build.freshness_payload import resolve_freshness
    from build.serialize import build_payload
    from build.validate import load_sources

    if (ROOT / "data" / "products").is_dir():
        from build import convert_layout  # here, because a ref from before it has no such module

        differing, _, _ = convert_layout.generate(ROOT, write=False)
        if differing:
            raise CannotBuild(f"{len(differing)} file(s) in sources/ are out of date with data/. "
                              f"Run `uv run python -m build.convert_layout generate` first.")
    sources = load_sources(ROOT)
    frozen = json.loads((ROOT / "sources" / "snapshots" / "long_tail.json").read_text())
    payload = build_payload(sources, frozen, generated=PINNED_DATE,
                            freshness=resolve_freshness(ROOT))
    # Inside the repo because two of the commands print their output path relative to it.
    (ROOT / "dist").mkdir(exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="check-outputs-", dir=ROOT / "dist"))
    try:
        database = website_tables(payload, scratch / "website")
        artio = artio_tables(scratch / "artio")
    finally:
        shutil.rmtree(scratch)
    # Through JSON, so a build made here compares equal to the same build saved and read back.
    return json.loads(json.dumps({
        "format": FORMAT,
        "file": payload,
        "contract": website_contract(),
        "tables": {WEBSITE_DB: database,
                   HUGGING_FACE: hugging_face_tables(sources, payload),
                   ARTIO: artio},
    }))


def save(built: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # mtime=0, so the same build always saves to the same bytes.
    path.write_bytes(gzip.compress(json.dumps(built, ensure_ascii=False).encode(), mtime=0))


def load(path: Path) -> dict:
    try:
        built = json.loads(gzip.decompress(path.read_bytes()))
    except (OSError, EOFError, ValueError) as error:
        raise CannotBuild(f"could not read {path}: {error}") from error
    if built.get("format") != FORMAT:
        raise CannotBuild(f"{path} was saved in format {built.get('format')}, and this version "
                          f"reads {FORMAT}. Build it again from its commit.")
    return built


def build_ref(ref: str) -> dict:
    """Every surface at `ref`, built by that ref's own code in a temporary worktree."""
    found = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}"],
                           cwd=ROOT, capture_output=True, text=True)
    if found.returncode:
        raise CannotBuild(f"{ref!r} is neither a git ref nor an existing {SAVED_SUFFIX} file")
    # A directory of its own for each ref, so both sides can build at the same time.
    with tempfile.TemporaryDirectory(prefix="check-outputs-") as tmp:
        tree, saved = Path(tmp) / "tree", Path(tmp) / f"ref{SAVED_SUFFIX}"
        subprocess.run(["git", "worktree", "add", "--detach", str(tree), found.stdout.strip()],
                       cwd=ROOT, check=True, capture_output=True)
        try:
            module = tree / "build" / Path(__file__).name
            if not module.exists():
                shutil.copy(__file__, module)
            if (tree / "data" / "products").is_dir():
                # The commit may not carry its generated files yet (build/convert_layout.py).
                done = subprocess.run([sys.executable, "-m", "build.convert_layout", "generate"],
                                      cwd=tree, capture_output=True, text=True)
                if done.returncode:
                    raise CannotBuild(f"could not generate sources/ at {ref}:\n"
                                      f"{done.stdout or done.stderr}")
            done = subprocess.run([sys.executable, "-m", "build.check_outputs", "--save", str(saved)],
                                  cwd=tree, capture_output=True, text=True)
            if done.returncode:
                raise CannotBuild(f"could not build {ref}:\n{done.stderr or done.stdout}")
            return load(saved)
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", str(tree)], cwd=ROOT,
                           check=True, capture_output=True)


def resolve(side: str | None) -> dict:
    """A side of the comparison: this checkout, a saved build, or a git ref."""
    if side is None:
        try:
            return build_checkout()
        except CannotBuild:
            raise
        except Exception as error:  # a broken build must not exit 1, which means "they differ"
            raise CannotBuild(f"could not build this checkout: {error!r}") from error
    if side.endswith(SAVED_SUFFIX):
        return load(Path(side))
    return build_ref(side)


# --- comparing ---------------------------------------------------------------------------------

def show(value: object) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return text if text else "(empty)"


def same(before: object, after: object) -> bool:
    """Equal in value and in type, at every depth: `1`, `1.0` and `true` are three values."""
    return json.dumps(before) == json.dumps(after)


def compare_nested(surface: str, before: object, after: object, field: str = "",
                   record: str = "") -> list[Difference]:
    """Walk nested data. `field` is the path with no slugs in it; `record` is the slugs."""
    def differ(name: str, old: object, new: object, where: str = record) -> Difference:
        return Difference(surface, name or "(top level)", where, show(old), show(new))

    if same(before, after):
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        out = []
        for key in [*before, *(k for k in after if k not in before)]:
            path, where = f"{field}.{key}" if field else str(key), record
            if field in SLUG_MAPS:
                path, where = f"{field}[]", f"{record} {key}".strip()
            if key not in after:
                out.append(differ(path, before[key], "(absent)", where))
            elif key not in before:
                out.append(differ(path, "(absent)", after[key], where))
            else:
                out += compare_nested(surface, before[key], after[key], path, where)
        shared = [k for k in before if k in after]
        if shared != [k for k in after if k in before]:
            out.append(differ(f"{field} (order of keys)", shared, [k for k in after if k in before]))
        return out
    if isinstance(before, list) and isinstance(after, list):
        old, new = by_slug(before), by_slug(after)
        if old is not None and new is not None:
            out = []
            for slug in [*old, *(s for s in new if s not in old)]:
                where = f"{record} {slug}".strip()
                if slug not in new:
                    out.append(differ(f"{field}[]", "(present)", "(absent)", where))
                elif slug not in old:
                    out.append(differ(f"{field}[]", "(absent)", "(present)", where))
                else:
                    out += compare_nested(surface, old[slug], new[slug], f"{field}[]", where)
            shared = [s for s in old if s in new]
            if shared != [s for s in new if s in old]:
                out.append(differ(f"{field} (order)", shared, [s for s in new if s in old]))
            return out
        if len(before) == len(after):
            return [d for i, pair in enumerate(zip(before, after))
                    for d in compare_nested(surface, *pair, f"{field}[]", f"{record} #{i + 1}".strip())]
    return [differ(field, before, after)]


def by_slug(items: list) -> dict[str, object] | None:
    """The list keyed by `slug`, or None when its items do not each have their own."""
    if not items or not all(isinstance(i, dict) and "slug" in i for i in items):
        return None
    keyed = {i["slug"]: i for i in items}
    return keyed if len(keyed) == len(items) else None


def likeness(before: list, after: list) -> float:
    """The share of the filled-in columns on which two rows agree."""
    filled = [(b, a) for b, a in zip(before, after) if b not in (None, "") or a not in (None, "")]
    return sum(same(b, a) for b, a in filled) / len(filled) if filled else 0.0


def pair_rows(before: list[list], after: list[list]) -> tuple[list[tuple[list, list]], list, list]:
    """(pairs, removed, added): each row with its closest counterpart that is at least half alike."""
    ranked = sorted(((likeness(b, a), -i, -j) for i, b in enumerate(before)
                     for j, a in enumerate(after)), reverse=True)
    left, right, pairs = set(range(len(before))), set(range(len(after))), []
    for score, i, j in ranked:
        if score < 0.5:
            break
        if -i in left and -j in right:
            left.remove(-i)
            right.remove(-j)
            pairs.append((before[-i], after[-j]))
    return pairs, [before[i] for i in sorted(left)], [after[j] for j in sorted(right)]


def leftover(rows: list[list], other: list[list]) -> tuple[list[list], list[str]]:
    """(rows with no identical row in `other`, the rest in order as text)."""
    available = Counter(json.dumps(r) for r in other)
    unmatched, matched = [], []
    for row in rows:
        key = json.dumps(row)
        if available[key]:
            available[key] -= 1
            matched.append(key)
        else:
            unmatched.append(row)
    return unmatched, matched


def compare_table(surface: str, table: str, before: dict, after: dict,
                  names: dict[str, str]) -> list[Difference]:
    """Compare one table. `names` turns the website's numeric ids into slugs for the report."""
    out = []
    old_types = {name: kind for name, kind in before["columns"]}
    new_types = {name: kind for name, kind in after["columns"]}
    for name in [*old_types, *(n for n in new_types if n not in old_types)]:
        old, new = old_types.get(name, "(absent)"), new_types.get(name, "(absent)")
        if old != new:
            out.append(Difference(surface, f"{table}.{name}", "column", old or "(present)",
                                  new or "(present)"))
    shared = [name for name in old_types if name in new_types]
    new_order = [name for name in new_types if name in old_types]
    if shared != new_order:
        out.append(Difference(surface, f"{table} (order of columns)", "table", show(shared),
                              show(new_order)))
    if before.get("constraints") != after.get("constraints"):
        out.append(Difference(surface, f"{table} (constraints)", "table",
                              show(before.get("constraints")), show(after.get("constraints"))))

    def project(side: dict) -> list[list]:
        at = {name: i for i, (name, _kind) in enumerate(side["columns"])}
        return [[row[at[name]] for name in shared] for row in side["rows"]]

    old_rows, new_rows = project(before), project(after)
    removed, old_kept = leftover(old_rows, new_rows)
    added, new_kept = leftover(new_rows, old_rows)
    if surface != ARTIO and old_kept != new_kept:
        moved = next(i for i, (b, a) in enumerate(zip(old_kept, new_kept)) if b != a)
        out.append(Difference(surface, f"{table} (order of rows)", "table",
                              old_kept[moved], new_kept[moved]))
    if not removed and not added:
        return out

    anchor = shared.index(next((c for c in RECORD_COLUMNS if c in shared), shared[0]))

    def record(row: list) -> str:
        return names.get(str(row[anchor]), show(row[anchor]))

    groups: dict[str, tuple[list, list]] = defaultdict(lambda: ([], []))
    for side, rows in enumerate((removed, added)):
        for row in rows:
            groups[show(row[anchor])][side].append(row)
    pairs, removed, added = [], [], []
    for old_group, new_group in groups.values():
        found, gone, fresh = pair_rows(old_group, new_group)
        pairs += found
        removed += gone
        added += fresh
    if len(removed) <= MAX_CROSS_PAIRING and len(added) <= MAX_CROSS_PAIRING:
        found, removed, added = pair_rows(removed, added)
        pairs += found
    for old_row, new_row in pairs:
        out += [Difference(surface, f"{table}.{name}", record(old_row), show(b), show(a))
                for name, b, a in zip(shared, old_row, new_row) if not same(b, a)]
    out += [Difference(surface, f"{table} (row)", record(r), show(r), "(absent)") for r in removed]
    out += [Difference(surface, f"{table} (row)", record(r), "(absent)", show(r)) for r in added]
    return out


def slugs_by_id(built: dict) -> dict[str, str]:
    """The website's numeric product and category ids, each with the slug it stands for."""
    out = {}
    for name in ("products", "categories"):
        table = built["tables"][WEBSITE_DB].get(name)
        if table:
            columns = [column for column, _kind in table["columns"]]
            at_id, at_slug = columns.index("id"), columns.index("slug")
            out |= {row[at_id]: row[at_slug] for row in table["rows"]}
    return out


def compare(before: dict, after: dict) -> list[Difference]:
    """Every difference between two builds, in the order the surfaces are listed."""
    out = compare_nested(WEBSITE_FILE, before["file"], after["file"])
    out += compare_nested(WEBSITE_DB, before["contract"], after["contract"])
    names = slugs_by_id(before) | slugs_by_id(after)
    for surface in [*before["tables"], *(s for s in after["tables"] if s not in before["tables"])]:
        old, new = before["tables"].get(surface, {}), after["tables"].get(surface, {})
        for table in [*old, *(t for t in new if t not in old)]:
            if table not in new:
                out.append(Difference(surface, f"{table} (table)", "table", "(present)", "(absent)"))
            elif table not in old:
                out.append(Difference(surface, f"{table} (table)", "table", "(absent)", "(present)"))
            else:
                out += compare_table(surface, table, old[table], new[table], names)
    return out


# --- reporting ---------------------------------------------------------------------------------

def clip(before: str, after: str, width: int = 100) -> tuple[str, str]:
    """Both values cut to `width`, starting shortly before the first character that differs."""
    if len(before) <= width and len(after) <= width:
        return before, after
    first = next((i for i, (b, a) in enumerate(zip(before, after)) if b != a),
                 min(len(before), len(after)))
    start = max(0, first - 20)

    def cut(text: str) -> str:
        return ("…" if start else "") + text[start:start + width] + ("…" if len(text) > start + width else "")

    return cut(before), cut(after)


def render(differences: list[Difference], examples: int) -> str:
    """The differences grouped by surface and field, with up to `examples` records for each."""
    grouped: dict[str, dict[str, list[Difference]]] = defaultdict(lambda: defaultdict(list))
    for d in differences:
        grouped[d.surface][d.field].append(d)
    lines = []
    for surface, fields in grouped.items():
        lines.append(f"\n{surface}")
        for field, found in fields.items():
            lines.append(f"  {field}: {len(found):,} difference{'s' if len(found) > 1 else ''}")
            for d in found[:examples]:
                old, new = clip(d.before, d.after)
                lines.append(f"    {d.record + ': ' if d.record else ''}{old} -> {new}")
            if len(found) > examples:
                lines.append(f"    ... {len(found) - examples:,} more (--examples)")
    return "\n".join(lines)


def inventory(built: dict) -> str:
    tables = built["tables"]
    return ", ".join([f"the {WEBSITE_FILE} ({built['file']['n_total']:,} products)",
                      *(f"{len(t)} {surface} tables ({sum(len(x['rows']) for x in t.values()):,} rows)"
                        for surface, t in tables.items())])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("before", nargs="?", help=f"a git ref or a saved {SAVED_SUFFIX} file")
    parser.add_argument("after", nargs="?", help="the same; default: this checkout")
    parser.add_argument("--save", type=Path, metavar="FILE",
                        help=f"build this checkout and save it to a {SAVED_SUFFIX} file")
    parser.add_argument("--examples", type=int, default=5,
                        help="records to print for each field that differs (default: 5)")
    args = parser.parse_args(argv)
    if bool(args.save) == bool(args.before):
        parser.error("give something to compare with, or --save FILE, and not both")
    if args.save and not args.save.name.endswith(SAVED_SUFFIX):
        parser.error(f"--save needs a file name ending in {SAVED_SUFFIX}")

    try:
        if args.save:
            built = resolve(None)
            save(built, args.save)
            print(f"saved {inventory(built)} to {args.save}")
            return 0
        with ThreadPoolExecutor() as pool:
            before, after = pool.map(resolve, (args.before, args.after))
    except CannotBuild as error:
        print(error, file=sys.stderr)
        return 2

    differences = compare(before, after)
    if differences:
        print(f"{len(differences):,} differences between {args.before} and "
              f"{args.after or 'this checkout'}")
        print(render(differences, args.examples))
        return 1
    print(f"identical: {inventory(after)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
