"""Convert products, organizations and categories between sources/ and data/, in both directions.

`sources/` keeps each product's place in a category list and an organization list. `data/` keeps it
in the product's own file (docs/reference/data-format.md, which also says where each field goes).

    uv run python -m build.convert_layout to-data --out /tmp/new        # sources/ -> /tmp/new/data/
    uv run python -m build.convert_layout to-sources --root /tmp/new --out /tmp/old   # and back
    uv run python -m build.convert_layout generate      # rewrite this checkout's sources/ from data/
    uv run python -m build.convert_layout hand-edits    # fail if generating would undo an edit

Text is moved, not rewritten. Every field that is the same in both layouts is copied as it stands in
the file, with its line breaks, quoting and YAML comments. Only the fields that change shape are
written afresh.

**Nothing is written unless everything converts.** `to-data` checks its result against the new
format, converts it back and compares, so a field or a YAML comment with no place stops the run and
is named. `to-sources` checks the result against the older schemas. It leaves out what the older
layout never had, such as release dates and past owners, and lists each one. A file already in the
output that the run would not write also stops it: those two never delete. Nor do they change a
record already there, unless `--overwrite` is given: it may hold an edit that the other layout
hasn't got yet, or can't hold.

**`generate` is how the build reads `data/`.** Once `data/products/` exists, the products,
organizations and categories in `sources/` are generated files: CI rewrites them before it reads
them, and `regenerate.yml` commits them after a merge. A record removed from `data/` then loses its
file in `sources/` too. Until `data/products/` exists, `generate` does nothing.

**`hand-edits` runs before it in `regenerate.yml`.** A pull request checked before the switch can
merge after it and change a generated file. Generating would undo that without a word, so the
command names the file and fails instead.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

import jsonschema
import yaml

from build import data_format

ROOT = Path(__file__).resolve().parents[1]
DIRECTORIES = ("products", "organizations", "categories")

#: Who commits the generated files, and the first line of that commit in `regenerate.yml`. Other bots
#: share the address, so only the two together say that a commit is that workflow's.
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"
BOT_SUBJECT = "chore(build): regenerate notebook data, notebooks, README badges [bot]"

#: Product fields that `sources/` never had. Any other field without a place there stops the run.
NEW_PRODUCT_FIELDS = frozenset({"openness_rules", "unscored", "main_model", "checklist", "tags"})
NEW_ARTIFACT_FIELDS = frozenset({"release_date", "main_product"})
NEW_CATEGORY_FIELDS = frozenset({"preferred_signals"})
#: Product fields that hold what `sources/` keeps in a list, in `steward` or in one field per kind.
RESHAPED = frozenset({"category", "display_order", "organizations", "artifacts"})

#: Directory -> slug -> the text of that record's file.
Tree = dict[str, dict[str, str]]


class CannotConvert(ValueError):
    """Everything that has no place in the other layout, one line each."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


# --- a YAML file as text ----------------------------------------------------------------------


def split_fields(text: str) -> dict[str, str]:
    """Each top-level field's lines. Comment lines above a field, at the margin, belong to it."""
    node = yaml.compose(text, Loader=yaml.CSafeLoader)
    if not isinstance(node, yaml.MappingNode) or node.flow_style:
        raise ValueError("not a list of fields, one per line")
    lines = (text if text.endswith("\n") else text + "\n").splitlines(keepends=True)
    starts = []
    for key, _ in node.value:
        start, floor = key.start_mark.line, starts[-1][1] + 1 if starts else 0
        while start > floor and (lines[start - 1].startswith("#") or not lines[start - 1].strip()):
            start -= 1
        starts.append((start, key.start_mark.line, key.value))
    if starts and starts[0][0] != 0:
        raise ValueError("something other than a comment comes before the first field")
    ends = [start for start, _, _ in starts[1:]] + [len(lines)]
    return {name: "".join(lines[start:end])
            for (start, _, name), end in zip(starts, ends, strict=True)}


def yaml_comments(text: str) -> list[str]:
    """Every `# comment` in the file, which parsing would drop. Not the `comments` field."""
    if "#" not in text:
        return []
    found, position = [], 0
    for token in yaml.scan(text, Loader=yaml.CSafeLoader):
        between = text[position:token.start_mark.index]
        if isinstance(token, yaml.ScalarToken) and token.style in ("|", ">"):
            # A comment may follow the `|` itself, and the token includes it.
            between += text[token.start_mark.index:].split("\n", 1)[0]
        found += [line.strip() for line in between.splitlines() if "#" in line]
        position = max(position, token.end_mark.index)
    return found


def written(field: str, value: object) -> str:
    return yaml.safe_dump({field: value}, sort_keys=False, allow_unicode=True, width=105)


# --- sources/ -> data/ ------------------------------------------------------------------------


def _members(tree: Tree, directory: str, problems: list[str]) -> dict[str, list[tuple[str, int]]]:
    """Product slug -> every list in `directory` it is in, with its position there."""
    found = defaultdict(list)
    for slug, text in tree[directory].items():
        try:
            listed = data_format.parse_yaml(text)["products"] or []
        except (KeyError, TypeError, yaml.YAMLError) as e:
            problems.append(f"{directory}/{slug}: no list of products can be read: {e}")
            continue
        if not isinstance(listed, list) or not all(isinstance(p, str) for p in listed):
            problems.append(f"{directory}/{slug}: `products` isn't a list of slugs")
            continue
        for position, product in enumerate(listed, 1):
            found[product].append((slug, position))
            if product not in tree["products"]:
                problems.append(f"{directory}/{slug}: lists {product!r}, which has no product file")
    return found


def _product_to_data(text: str, placed: dict, types: dict[str, str]) -> str:
    """One product file. `placed` holds the fields that come from the lists."""
    record, fields = data_format.parse_yaml(text), split_fields(text)
    if "type" not in record:
        raise ValueError("no `type`")
    organizations = [{"name": placed.pop("owner"), "role": "owner"}]
    if "steward" in record:
        organizations.append({"name": record["steward"], "role": "steward"})
    reshaped = [field for field in fields if field == "steward" or field in types]
    for field in reshaped:
        if beside := yaml_comments(fields[field]):
            raise ValueError(f"the YAML comment {beside[0]!r} at `{field}` has no place")
        if field in types and not (isinstance(record[field], list)
                                   and all(isinstance(entry, dict) for entry in record[field])):
            raise ValueError(f"`{field}` isn't a list of artifacts")
    artifacts = [{"type": types[field], **entry}
                 for field in reshaped if field in types for entry in record[field]]
    out = []
    for field, lines in fields.items():
        if field not in reshaped:
            out.append(lines)
        elif artifacts and field in types:
            out.append(written("artifacts", artifacts))
            artifacts = []
        if field == "type":
            out += [written(name, value) for name, value in placed.items()]
            out.append(written("organizations", organizations))
    return "".join(out)


def to_data(sources: Tree, context: dict) -> tuple[Tree, list[str]]:
    """`sources/` in the new layout, with the format's warnings. `context` is `data_format.load`'s."""
    problems: list[str] = []
    data: Tree = {directory: {} for directory in DIRECTORIES}
    owners = _members(sources, "organizations", problems)
    categories = _members(sources, "categories", problems)
    types = {source.artifact_kind: source.artifact_type
             for source in data_format.artifact_sources(context["artifact_types"])
             if source.artifact_kind not in (None, "homepage")}

    for slug, text in sources["products"].items():
        lists = {"organization": owners[slug], "category": categories[slug]}
        wrong = [f"products/{slug}: in {len(found)} {name} lists, not one"
                 for name, found in lists.items() if len(found) != 1]
        problems += wrong
        if wrong:
            continue
        [(owner, _)], [(category, position)] = owners[slug], categories[slug]
        placed = {"owner": owner, "category": category, "display_order": position * 10}
        if slug not in context["scored"]:
            placed["unscored"] = True
        try:
            data["products"][slug] = _product_to_data(text, placed, types)
        except (ValueError, yaml.YAMLError) as e:
            problems.append(f"products/{slug}: {e}")

    for directory in ("organizations", "categories"):
        for slug, text in sources[directory].items():
            try:
                fields = split_fields(text)
            except (ValueError, yaml.YAMLError) as e:
                problems.append(f"{directory}/{slug}: {e}")
                continue
            if beside := yaml_comments(fields.pop("products", "")):
                problems.append(f"{directory}/{slug}: the YAML comment {beside[0]!r} at `products` "
                                f"has no place")
            data[directory][slug] = "".join(fields.values())
    if problems:
        raise CannotConvert(problems)

    back, left_out, warnings = to_sources(data, context)
    problems = left_out + [
        f"{directory}/{slug}: doesn't convert back to the same content"
        for directory in DIRECTORIES for slug, text in sources[directory].items()
        if content(directory, text) != content(directory, back[directory][slug])]
    if problems:
        raise CannotConvert(problems)
    return data, warnings


def content(directory: str, text: str) -> tuple:
    """What a file in `sources/` says, apart from its layout. The order of an organization's
    products carries no meaning (docs/reference/data-format.md)."""
    record = data_format.parse_yaml(text)
    if directory == "organizations":
        record["products"] = sorted(record.get("products") or [])
    return record, sorted(yaml_comments(text))


# --- data/ -> sources/ ------------------------------------------------------------------------


def _product_to_sources(text: str, sources: tuple[data_format.Source, ...],
                        left_out: list[str]) -> str:
    """One product file. Adds what the older layout can't hold to `left_out`."""
    record, fields = data_format.parse_yaml(text), split_fields(text)
    # `unscored` says that there is no score file, which is just as plain in the older layout.
    left_out += [f"`{field}`" for field in fields if field in NEW_PRODUCT_FIELDS - {"unscored"}]
    steward = []
    for link in record["organizations"]:
        if "end_date" in link:
            left_out.append(f"{link['name']} as {link['role']} until {link['end_date']}")
            continue
        if "start_date" in link:
            left_out.append(f"the start date of {link['name']} as {link['role']}")
        if link["role"] == "steward":
            steward.append(link["name"])
    if len(steward) > 1:
        raise ValueError(f"{' and '.join(steward)} are both steward, and the older layout holds one")

    kinds: dict[str, list[dict]] = {}
    for artifact in record.get("artifacts") or []:
        kind = data_format.source_of(artifact["type"], artifact["url"], sources).artifact_kind
        if kind in (None, "homepage"):
            left_out.append(f"artifact {artifact['url']}")
            continue
        left_out += [f"`{field}` of {artifact['url']}"
                     for field in artifact if field in NEW_ARTIFACT_FIELDS]
        kinds.setdefault(kind, []).append(
            {k: v for k, v in artifact.items() if k != "type" and k not in NEW_ARTIFACT_FIELDS})

    out = []
    for field, lines in fields.items():
        if field == "artifacts":
            out += [written(kind, entries) for kind, entries in kinds.items()]
        elif field not in RESHAPED | NEW_PRODUCT_FIELDS:
            out.append(lines)
        if field == "type" and steward:
            out.append(written("steward", steward[0]))
    return "".join(out)


def _with_products(text: str, products: list[str], drop: frozenset[str]) -> str:
    """An organization or category file with its list put back, above `comments` or at the end."""
    fields = {field: lines for field, lines in split_fields(text).items() if field not in drop}
    comments = fields.pop("comments", "")
    return "".join(fields.values()) + written("products", products) + comments


def to_sources(data: Tree, context: dict) -> tuple[Tree, list[str], list[str]]:
    """`data/` in the older layout, what that leaves out, and the format's warnings."""
    problems: list[str] = []
    records: dict = {}
    for directory in DIRECTORIES:
        records[directory] = {}
        for slug, text in data[directory].items():
            try:
                records[directory][slug] = data_format.parse_yaml(text)
            except yaml.YAMLError as e:
                problems.append(f"{directory}/{slug}: {e}")
    if problems:
        raise CannotConvert(problems)
    problems, warnings = data_format.check(context | records)
    if problems:
        raise CannotConvert(problems)

    rosters: dict = {"organizations": defaultdict(list), "categories": defaultdict(list)}
    for slug, product in records["products"].items():
        if category := product.get("category"):
            order = product.get("display_order")
            rosters["categories"][category].append((order is None, order or 0, slug))
        owner = next(link["name"] for link in product["organizations"]
                     if link["role"] == "owner" and "end_date" not in link)
        rosters["organizations"][owner].append((slug,))

    types = data_format.artifact_sources(context["artifact_types"])
    result: Tree = {directory: {} for directory in DIRECTORIES}
    left_out: list[str] = []
    for directory in DIRECTORIES:
        schema = jsonschema.Draft7Validator(json.loads(
            (data_format.SCHEMAS / f"{data_format.RECORDS[directory]}.schema.json").read_text()))
        for slug, text in data[directory].items():
            missing: list[str] = []
            try:
                if directory == "products":
                    converted = _product_to_sources(text, types, missing)
                else:
                    new = NEW_CATEGORY_FIELDS if directory == "categories" else frozenset()
                    missing += [f"`{field}`" for field in records[directory][slug] if field in new]
                    products = [entry[-1] for entry in sorted(rosters[directory][slug])]
                    converted = _with_products(text, products, new)
                problems += [f"{directory}/{slug}: {e.message}"
                             for e in schema.iter_errors(data_format.parse_yaml(converted))]
            except (ValueError, yaml.YAMLError) as e:
                problems.append(f"{directory}/{slug}: {e}")
                continue
            # Compared as whole files, so no way of dropping a comment goes unlisted.
            dropped = Counter(yaml_comments(text)) - Counter(yaml_comments(converted))
            missing += [f"the YAML comment {comment!r}" for comment in dropped.elements()]
            result[directory][slug] = converted
            left_out += [f"{directory}/{slug}: {item}" for item in missing]
    if problems:
        raise CannotConvert(problems)
    return result, left_out, warnings


# --- files ------------------------------------------------------------------------------------


def read_sources(root: Path) -> Tree:
    tree: Tree = {}
    strays = []
    for directory in DIRECTORIES:
        paths = sorted((root / "sources" / directory).iterdir())
        strays += [f"{p.relative_to(root)}: not a .yaml file" for p in paths if p.suffix != ".yaml"]
        tree[directory] = {p.stem: p.read_text(encoding="utf-8")
                           for p in paths if p.suffix == ".yaml"}
    if strays:
        raise CannotConvert(strays)
    return tree


def read_data(root: Path) -> Tree:
    return {directory: {p.stem: p.read_text(encoding="utf-8")
                        for p in sorted((root / "data" / directory).rglob("*.yaml"))}
            for directory in DIRECTORIES}


def write(tree: Tree, base: Path, overwrite: bool = False) -> int:
    """Write a tree under `base`, which is named data or sources. Returns how many files changed.
    A file already there with other text stops the run, unless `overwrite` is set."""
    targets = {}
    for directory, files in tree.items():
        sharded = base.name == "data" and directory in data_format.SHARDED
        for slug, text in files.items():
            targets[base / directory / (slug[0] if sharded else "") / f"{slug}.yaml"] = text
    extra = [p for directory in tree for p in sorted((base / directory).rglob("*"))
             if p.is_file() and p not in targets]
    if extra:
        raise CannotConvert([f"{p}: already there, and this run would not write it" for p in extra])
    changed = {p: text for p, text in targets.items()
               if not p.exists() or p.read_text(encoding="utf-8") != text}
    if not overwrite and (existing := sorted(p for p in changed if p.exists())):
        raise CannotConvert([f"{p}: already there and says something else. --overwrite replaces it, "
                             f"with any edit made there" for p in existing])
    for path, text in changed.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return len(changed)


def generates(root: Path = ROOT) -> bool:
    """Whether `data/` holds the products, which makes their files in `sources/` generated ones."""
    return (root / "data" / "products").is_dir()


def record_path(root: Path, directory: str, slug: str) -> Path:
    """The file to edit for one product, organization or category, whether or not it exists yet.

    Its file in `sources/` is what everything reads. Once that is a generated file, an edit there
    would be overwritten, so a command that writes asks here, and `generate` brings the copy up to
    date afterwards.
    """
    if not generates(root):
        return root / "sources" / directory / f"{slug}.yaml"
    shard = slug[:1] if directory in data_format.SHARDED else ""
    return root / "data" / directory / shard / f"{slug}.yaml"


def _load_data(root: Path, context_root: Path) -> tuple[Tree, dict]:
    """`data/` under `root` as text, and the scores, ladders and artifact types to read it with."""
    _, unreadable = data_format.load(root)
    if root != context_root:  # a converted copy holds no list of artifact types of its own
        unreadable = [e for e in unreadable if not e.startswith("data/artifact_types.yaml")]
    if unreadable:
        raise CannotConvert(unreadable)
    return read_data(root), data_format.load(context_root)[0]


def _generated(root: Path) -> tuple[dict[Path, str], dict[Path, str], list[str], list[str]]:
    """The files `data/` generates and the ones that are there, as path -> text, with what the older
    layout leaves out and the warnings."""
    data, context = _load_data(root, root)
    # Every product has a score file or says it has none, so a `data/` holding only some of the
    # products is caught here, before the files of all the others are removed.
    lost = sorted(context["scored"] - data["products"].keys())
    if lost:
        raise CannotConvert([f"sources/scores/{slug}.yaml: no product file in data/products/"
                             for slug in lost])
    tree, left_out, warnings = to_sources(data, context)
    base = root / "sources"
    wanted = {base / directory / f"{slug}.yaml": text
              for directory, files in tree.items() for slug, text in files.items()}
    present = {path: path.read_text(encoding="utf-8")
               for directory in DIRECTORIES for path in (base / directory).glob("*.yaml")}
    return wanted, present, left_out, warnings


def generate(root: Path = ROOT, write: bool = True) -> tuple[list[Path], list[str], list[str]]:
    """Make `sources/` under `root` say what `data/` says: (files that differed, what the older
    layout leaves out, warnings). With `write=False` only the differences are reported."""
    if not generates(root):
        return [], [], []
    wanted, present, left_out, warnings = _generated(root)
    differing = sorted(path for path in wanted.keys() | present.keys()
                       if wanted.get(path) != present.get(path))
    for path in differing if write else ():
        if path in wanted:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(wanted[path], encoding="utf-8")
        else:
            path.unlink()
    return differing, left_out, warnings


def hand_edits(root: Path = ROOT) -> list[Path]:
    """Generated files that a commit other than the bot's changed, and that generating would undo.

    Read against the bot's last commit of generated files, so the checkout needs its history. Before
    the first one, every file that says something other than `data/` counts.
    """
    if not generates(root):
        return []

    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                              text=True).stdout

    directories = [f"sources/{directory}" for directory in DIRECTORIES]
    wanted, present, _, _ = _generated(root)
    paths = wanted.keys() | present.keys()
    last = git("log", "-1", "--format=%H", "--fixed-strings", "--all-match", f"--author={BOT_EMAIL}",
               f"--grep={BOT_SUBJECT}", "--", *directories).strip()
    if last:
        changed = git("diff", "--name-only", "--no-renames", "-z", last, "HEAD", "--", *directories)
        paths &= {root / path for path in changed.split("\0") if path}

    def says(files: dict[Path, str], path: Path) -> tuple | None:
        return content(path.parent.name, files[path]) if path in files else None

    return sorted(path for path in paths if says(wanted, path) != says(present, path))


def _hand_edits_command(root: Path) -> int:
    edited = hand_edits(root)
    for path in edited:
        print("EDITED BY HAND:", path.relative_to(root))
    if edited:
        print("\nThese files are generated from data/, and generating them now would undo a change that "
              "was merged into them. Make the change in data/. If data/ is already right, run the "
              "regenerate workflow by hand with discard_edits on.")
    return 1 if edited else 0


def _generate_command(root: Path, check: bool) -> int:
    if not generates(root):
        print("data/ holds no products, so sources/ is edited by hand. Nothing to generate.")
        return 0
    differing, left_out, _ = generate(root, write=not check)
    for item in left_out:
        print("LEFT OUT:", item)
    for path in differing if check else ():
        print("OUT OF DATE:", path.relative_to(root))
    print(f"\n{len(differing)} file(s) in sources/ {'differ from' if check else 'updated from'} "
          f"data/, {len(left_out)} item(s) left out")
    return 1 if check and differing else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("direction", choices=("to-data", "to-sources", "generate", "hand-edits"))
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="directory to read data/ or sources/ from (default: this repository)")
    parser.add_argument("--out", type=Path,
                        help="directory to write data/ or sources/ into (only for to-data and to-sources)")
    parser.add_argument("--check", action="store_true",
                        help="with generate: write nothing, and fail if sources/ is out of date")
    parser.add_argument("--overwrite", action="store_true",
                        help="with to-data and to-sources: replace records already in the output")
    args = parser.parse_args(argv)
    if args.direction.startswith("to-") != bool(args.out):
        parser.error("to-data and to-sources need --out, and the others work in place")
    if args.check and args.direction != "generate":
        parser.error("--check goes with generate")
    if args.overwrite and not args.out:
        parser.error("--overwrite goes with to-data and to-sources")
    left_out: list[str] = []
    try:
        if args.direction == "generate":
            return _generate_command(args.root, args.check)
        if args.direction == "hand-edits":
            return _hand_edits_command(args.root)
        # The scores, the ladders and the list of artifact types stay where they are.
        if args.direction == "to-data":
            tree, warnings = to_data(read_sources(args.root), data_format.load(ROOT)[0])
        else:
            tree, left_out, warnings = to_sources(*_load_data(args.root, ROOT))
        changed = write(tree, args.out / args.direction.removeprefix("to-"), args.overwrite)
    except CannotConvert as e:
        for problem in e.problems:
            print("ERROR:", problem)
        print(f"\n{len(e.problems)} error(s). Nothing was written.")
        return 1
    for item in left_out:
        print("LEFT OUT:", item)
    for warning in warnings:
        print("WARNING:", warning)
    counts = ", ".join(f"{len(files)} {directory}" for directory, files in tree.items())
    print(f"\n{counts}: {changed} file(s) written, {len(left_out)} item(s) left out, "
          f"{len(warnings)} warning(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
