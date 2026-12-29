"""Check the one-file-per-product layout under data/.

A product file there names its own category, organizations and artifacts, so no roster has to be
edited beside it. The JSON Schemas in docs/schemas/data/ hold each file's shape. This module
holds the rules a schema cannot state: one owner at a time, artifact types from the shared list,
a main model that is one of the product's own artifacts, and references that resolve.
docs/reference/data-format.md is the guide.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import jsonschema
import yaml
from referencing import Registry, Resource

from build.identity import KINDS, canonical, fold_for_proposal, id_from_url
from build.rubrics import rubrics_dir
from build.validate import OPENNESS_CLASSES
from build.vocabulary import axes, parse_date

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = ROOT / "docs" / "schemas"
SCHEMA_BASE = "https://github.com/currentai-org/os-ai-map/docs/schemas/"

#: Directory under data/ -> its schema in docs/schemas/data/.
RECORDS = {
    "products": "product",
    "organizations": "organization",
    "categories": "category",
    "overrides": "override",
}
#: Split by first character, so no directory holds every file.
SHARDED = {"products", "organizations"}

# The products allowed to list no artifact, because no page of their own has been accepted. Any other
# product without one is an error. The reasons are in docs/briefs/2026-12-29-official-pages.csv.
# Remove a slug when its product gets an artifact.
NO_ARTIFACT = frozenset({"cursor", "predibase", "sarvam-2t", "snorkel-flow"})


class DuplicateKey(yaml.YAMLError):
    """A YAML mapping that gives one key twice."""


class _Loader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    """A plain safe loader keeps the last of two equal keys, so a second `category:` line would win unseen."""


def _unique_mapping(loader: _Loader, node: yaml.MappingNode) -> dict:
    keys = [loader.construct_object(k, deep=True) for k, _ in node.value]
    repeated = sorted({str(k) for k in keys if keys.count(k) > 1})
    if repeated:
        raise DuplicateKey(f"{', '.join(repeated)} is given twice")
    return loader.construct_mapping(node, deep=True)


_Loader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def parse_yaml(text: str) -> object:
    return yaml.load(text, Loader=_Loader)


def read_yaml(path: Path) -> object:
    return parse_yaml(path.read_text(encoding="utf-8"))


# --- the shared list of artifact types ------------------------------------------------------


class UrlFormat:
    """The part of a url_format that says where a URL comes from: its host, and its path up to
    the first placeholder. `https://huggingface.co/datasets/{owner}/{name}` is told apart from a
    model URL by `/datasets/`, and `https://{name}.example.org/` matches any such host."""

    def __init__(self, url_format: str) -> None:
        host, slash, path = _bare(url_format).partition("/")
        path = slash + path.split("{", 1)[0]
        pieces = re.split(r"\{[a-z_]+\}", host)
        self.host_varies = len(pieces) > 1
        self.weight = len("".join(pieces) + path)
        self._pattern = re.compile("[^/]+".join(map(re.escape, pieces)) + re.escape(path)
                                   + ("" if path else r"(?=[/?#]|$)"))

    def rest(self, url: str) -> str | None:
        """What follows the matched part, or the whole address where the host itself varies.
        None if the URL doesn't have this format."""
        match = self._pattern.match(_bare(url))
        if match is None:
            return None
        return _bare(url) if self.host_varies else _bare(url)[match.end():]


@dataclass(frozen=True)
class Source:
    """One place one artifact type comes from. No `formats` means any web page."""

    artifact_type: str
    artifact_source: str
    formats: tuple[UrlFormat, ...]
    artifact_kind: str | None

    def identifier(self, url: str) -> str | None:
        """What `url` names here, folded for comparison, or None if it names nothing."""
        kind = self.artifact_kind if self.formats else "homepage"
        if kind in KINDS:
            ident = id_from_url(kind, url)
            return None if ident is None else fold_for_proposal(kind, ident)
        rest = next((r for f in self.formats if (r := f.rest(url)) is not None), "")
        return rest.split("#")[0].split("?")[0].strip("/") or None

    def key(self, url: str) -> tuple[str, str]:
        """The artifact's identity. A web page is one artifact whatever type it is given."""
        if not self.formats:
            return ("web", self.identifier(url) or canonical("homepage", url))
        return (f"{self.artifact_source}/{self.artifact_type}", self.identifier(url) or _bare(url))


def _bare(url: str) -> str:
    """A URL without its scheme or `www.`, with the host in lower case."""
    rest = url.split("://", 1)[-1]
    host, slash, path = rest.partition("/")
    return host.lower().removeprefix("www.") + slash + path


def artifact_sources(doc: dict) -> tuple[Source, ...]:
    """Every source in a parsed artifact_types.yaml."""
    return tuple(
        Source(
            entry["artifact_type"],
            source["artifact_source"],
            tuple(UrlFormat(f)
                  for f in [source.get("url_format"), *source.get("other_url_formats", [])] if f),
            source.get("artifact_kind"),
        )
        for entry in doc["types"] for source in entry["sources"]
    )


def source_of(artifact_type: str, url: str, sources: tuple[Source, ...]) -> Source | str:
    """The source an artifact comes from, or a sentence saying why the two don't fit.

    The longest matching format decides, across every type, so a Hugging Face dataset URL is
    never taken for a model. A homepage may be any page, including one on a code host.
    """
    own = [s for s in sources if s.artifact_type == artifact_type]
    if not own:
        return f"type {artifact_type!r} is not in data/artifact_types.yaml"
    any_page = next((s for s in own if not s.formats), None)
    matches = [(f.weight, s) for s in sources for f in s.formats if f.rest(url) is not None]
    if not matches:
        return any_page or f"{url} is not a URL that type {artifact_type!r} can have"
    best = max(length for length, _ in matches)
    for length, source in matches:
        if length == best and source.artifact_type == artifact_type:
            return source
    if any_page and len(own) == 1:
        return any_page
    other = next(s.artifact_type for length, s in matches if length == best)
    return f"{url} is a {other}, not a {artifact_type}"


# --- loading --------------------------------------------------------------------------------


def load(root: Path = ROOT) -> tuple[dict, list[str]]:
    """Read data/ under `root`: records by directory and file stem, and what could not be read."""
    base = root / "data"
    data: dict = {name: {} for name in RECORDS}
    errors: list[str] = []
    for name in RECORDS:
        for path in sorted(p for p in (base / name).rglob("*") if p.is_file()):
            where = path.relative_to(root)
            if path.suffix != ".yaml":
                errors.append(f"{where}: only .yaml files are read here")
                continue
            expected = base / name / (path.stem[0] if name in SHARDED else "") / path.name
            if path != expected:
                errors.append(f"{where}: belongs at {expected.relative_to(root)}")
            try:
                data[name][path.stem] = read_yaml(path)
            except yaml.YAMLError as e:
                errors.append(f"{where}: {e}")
    try:
        data["artifact_types"] = read_yaml(base / "artifact_types.yaml")
    except (OSError, yaml.YAMLError) as e:
        errors.append(f"data/artifact_types.yaml: {e}")
    data["checklists"] = {p.stem for p in (base / "checklists").glob("*.yaml")}
    data["scored"] = {p.stem for p in (root / "sources" / "scores").glob("*.yaml")}
    data["rubrics"] = {p.stem for p in rubrics_dir(root).glob("*.yaml")}
    return data, errors


def _retrieve(uri: str) -> Resource:
    return Resource.from_contents(
        json.loads((SCHEMAS / uri.removeprefix(SCHEMA_BASE)).read_text(encoding="utf-8")))


@lru_cache(maxsize=None)
def validator(name: str) -> jsonschema.Draft7Validator:
    """The validator for docs/schemas/data/<name>.schema.json, its references resolved locally."""
    schema = json.loads((SCHEMAS / "data" / f"{name}.schema.json").read_text(encoding="utf-8"))
    return jsonschema.Draft7Validator(schema, registry=Registry(retrieve=_retrieve))


def schema_errors(name: str, record: object) -> list[str]:
    return [f"{e.json_path.removeprefix('$').removeprefix('.') or 'file'}: {e.message}"
            for e in validator(name).iter_errors(record)]


# --- rules that span fields and files -------------------------------------------------------


def organization_errors(links: list[dict]) -> list[str]:
    """One owner on any date, one current owner, and no role held twice at once."""
    errors: list[str] = []
    spans = []
    for link in links:
        dates = {}
        for field, unset in (("start_date", date.min), ("end_date", date.max)):
            value = link.get(field)
            dates[field] = parse_date(value) if value else unset
            if dates[field] is None:
                errors.append(f"{link['name']}: {field} {value!r} is not a date")
            elif value and dates[field] > date.today():
                errors.append(f"{link['name']}: {field} {value} is in the future. Record a change "
                              f"once it has happened.")
        if None in dates.values():
            continue
        start, end = dates["start_date"], dates["end_date"]
        if start >= end:
            errors.append(f"{link['name']}: end_date has to be after start_date")
        spans.append((link, start, end))
    if errors:
        return errors
    for i, (a, a_start, a_end) in enumerate(spans):
        for b, b_start, b_end in spans[i + 1:]:
            if max(a_start, b_start) >= min(a_end, b_end):
                continue
            if a["role"] == b["role"] == "owner":
                errors.append(
                    f"{a['name']} and {b['name']} are both owner at the same time. Give the "
                    f"earlier one an end_date and the later one a start_date.")
            elif a["name"] == b["name"]:
                errors.append(f"{a['name']} is listed twice for the same time. A steward is "
                              f"written only when it isn't the owner.")
    current = [link for link, _, end in spans if link["role"] == "owner" and end == date.max]
    if not current:
        errors.append("no current owner: one owner needs to have no end_date. "
                      "Use the `unknown` organization if the owner isn't known.")
    return errors


def alias_errors(directory: str, records: dict) -> list[str]:
    """An old slug resolves to exactly one record, and never to one that is still live."""
    errors = []
    claimed: dict[str, str] = {}
    for slug, record in sorted(records.items()):
        for alias in record.get("aliases") or []:
            if alias in records:
                errors.append(f"{directory}/{slug}: alias {alias!r} is still in use as a slug")
            if alias in claimed:
                errors.append(f"{directory}/{slug}: alias {alias!r} is already claimed by "
                              f"{claimed[alias]}")
            claimed[alias] = slug
    return errors


def check(data: dict, *, artifacts_required: bool = False) -> tuple[list[str], list[str]]:
    """Every error and warning in a loaded data/ tree.

    A product with no artifact is a warning unless `artifacts_required`: records converted from
    `sources/` can't show the pages that only `data/` holds.
    """
    errors: list[str] = []
    warnings: list[str] = []
    if "artifact_types" not in data:  # load() reported why
        return errors, warnings
    types_doc = data["artifact_types"]
    problems = schema_errors("artifact_types", types_doc)
    if problems:
        return [f"data/artifact_types.yaml: {p}" for p in problems], warnings
    names = [t["artifact_type"] for t in types_doc["types"]]
    errors += [f"data/artifact_types.yaml: {n!r} is listed twice"
               for n in sorted({n for n in names if names.count(n) > 1})]
    sources = artifact_sources(types_doc)

    valid: dict = {}
    for directory, schema in RECORDS.items():
        valid[directory] = {}
        for stem, record in data[directory].items():
            problems = schema_errors(schema, record)
            if directory != "overrides" and not problems and record["name"] != stem:
                problems.append(f"name {record['name']!r} doesn't match the file name")
            if problems:
                errors += [f"{directory}/{stem}: {p}" for p in problems]
            else:
                valid[directory][stem] = record

    for directory in ("products", "organizations"):
        errors += alias_errors(directory, valid[directory])

    # Artifact key -> the products that list it, with each one's entry.
    listed: dict[tuple[str, str], dict[str, dict]] = {}
    for slug, product in valid["products"].items():
        def fail(message: str, slug: str = slug) -> None:
            errors.append(f"products/{slug}: {message}")

        for problem in organization_errors(product["organizations"]):
            fail(f"organizations: {problem}")
        for link in product["organizations"]:
            if link["name"] not in data["organizations"]:
                fail(f"organization {link['name']!r} has no file")
        if product.get("category") and product["category"] not in data["categories"]:
            fail(f"category {product['category']!r} has no file")
        if product.get("openness_rules") and product["openness_rules"] not in data["rubrics"]:
            fail(f"openness_rules {product['openness_rules']!r} isn't in methods/gap_map_v1/rubrics/")
        if product.get("checklist") and product["checklist"] not in data["checklists"]:
            fail(f"checklist {product['checklist']!r} isn't in data/checklists/")
        if product.get("unscored") and slug in data["scored"]:
            fail("marked unscored, but it has a score file")
        if not product.get("unscored") and slug not in data["scored"]:
            fail("no score file. Add one, or mark the product `unscored: true`")

        models = set()
        for artifact in product.get("artifacts") or []:
            source = source_of(artifact["type"], artifact["url"], sources)
            if isinstance(source, str):
                fail(f"artifact: {source}")
                continue
            if artifact.get("release_date") and parse_date(artifact["release_date"]) is None:
                fail(f"artifact: release_date {artifact['release_date']!r} is not a date")
            if source.identifier(artifact["url"]) is None:
                warnings.append(f"products/{slug}: {artifact['url']} names no {artifact['type']} "
                                f"that can be measured")
            key = source.key(artifact["url"])
            if slug in listed.setdefault(key, {}):
                fail(f"artifact {artifact['url']} is listed twice")
            listed[key][slug] = artifact
            if artifact["type"] == "model":
                models.add(key)
        if not product.get("artifacts"):
            message = "no artifact. Add its homepage if it has no other"
            if slug in NO_ARTIFACT or not artifacts_required:
                warnings.append(f"products/{slug}: {message}")
            else:
                fail(message)
        elif artifacts_required and slug in NO_ARTIFACT:
            fail("has an artifact, so take it out of NO_ARTIFACT in build/data_format.py")

        if main := product.get("main_model"):
            source = source_of("model", main, sources)
            if product["type"] != "model":
                fail("main_model is only for `type: model`")
            elif isinstance(source, str) or source.key(main) not in models:
                fail(f"main_model {main} isn't one of the product's own model artifacts")

    for entries in listed.values():
        errors += shared_artifact_errors(entries)

    for stem, record in valid["overrides"].items():
        problems = override_problems(stem, record, valid["products"])
        errors += [f"overrides/{stem}: {p}" for p in problems]
        review = parse_date(record["review_date"])
        if review and review < date.today():
            warnings.append(f"overrides/{stem}: was due for review on {review}")
    return errors, warnings


def shared_artifact_errors(entries: dict[str, dict]) -> list[str]:
    """What the products that list one artifact have to agree on."""
    errors = []
    url = next(iter(entries.values()))["url"]
    for field in ("type", "release_date", "main_product"):
        values = {e[field] for e in entries.values() if field in e}
        if len(values) > 1:
            errors.append(f"artifact {url}: {' and '.join(sorted(entries))} give different "
                          f"values for {field}: {', '.join(sorted(values))}")
    for slug, entry in entries.items():
        main = entry.get("main_product")
        if main and len(entries) == 1:
            errors.append(f"products/{slug}: artifact {url} names a main_product, but no other "
                          f"product lists it")
        elif main and main not in entries:
            errors.append(f"products/{slug}: artifact {url} names {main!r} as its main_product, "
                          f"which doesn't list it")
    return errors


def override_problems(stem: str, record: dict, products: dict) -> list[str]:
    problems = []
    product, axis, score = record["product"], record["axis"], record["score"]
    if stem != f"{product}-{axis}":
        problems.append(f"the file name should be {product}-{axis}.yaml")
    if product not in products:
        problems.append(f"product {product!r} has no valid file")
    if axis not in axes():
        problems.append(f"axis {axis!r} isn't one of {', '.join(axes())}")
    if axis == "openness":
        allowed = OPENNESS_CLASSES.get((products.get(product) or {}).get("type"), set())
        if score is not None and "class" not in record:
            problems.append("an openness score needs its class")
        if "class" in record and product in products and record["class"] not in allowed:
            problems.append(f"class {record['class']!r} isn't one of {', '.join(sorted(allowed))}")
    else:
        if "class" in record:
            problems.append("only openness has a class")
        if score == 0:
            problems.append(f"{axis} scores start at 1")
    decided, review = parse_date(record["decided_on"]), parse_date(record["review_date"])
    if decided is None or review is None:
        problems.append("decided_on and review_date have to be real dates")
    else:
        if decided > date.today():
            problems.append("decided_on is in the future")
        if review <= decided:
            problems.append("review_date has to be after decided_on")
    return problems


def run(root: Path = ROOT) -> tuple[list[str], list[str]]:
    """Load and check data/ under `root`: (errors, warnings)."""
    data, errors = load(root)
    more, warnings = check(data, artifacts_required=True)
    return errors + more, warnings


# --- where the older layout's fields went ----------------------------------------------------


def product_field_homes(types_doc: dict) -> dict[str, str]:
    """Each field of sources/products/*.yaml -> the field of a data/ product file that holds it."""
    unchanged = ("name", "display_name", "type", "description", "comments", "aliases",
                 "version_in_identity", "languages", "lineage", "end_of_life",
                 "artifact_exceptions")
    kinds = {s.artifact_kind for s in artifact_sources(types_doc) if s.artifact_kind}
    return {f: f for f in unchanged} | {k: "artifacts" for k in kinds - {"homepage"}} | {
        "steward": "organizations"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", type=Path, default=ROOT,
                        help="directory that holds data/ and sources/ (default: this repository)")
    errors, warnings = run(parser.parse_args().root)
    for line in errors:
        print("ERROR:", line)
    for line in warnings:
        print("WARNING:", line)
    print(f"\n{len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
