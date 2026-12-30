"""Validate the scored corpus, taxonomy, and signal-only tail registry."""
from datetime import date
import json
import re
from pathlib import Path

import jsonschema
import yaml

from build.identity import fold_for_proposal, fold_handle, id_from_url
from build.evidence_status import precision_errors
from build.lineage import lineage_errors, lineage_warnings, load as load_lineage
from build.own_components import own_components_errors
from build.depth_ladder import CATEGORY as DEPTH_CATEGORY, ladder_errors
from build.resolution import LEDGER
from build.vocabulary import (axes, country_codes, is_iso_date, language_codes,
                              SIGNAL_TYPES)

from build.rubrics import dimension_vocabulary, rubrics_dir
from build.taxonomy import category_entry, category_statuses

# The holds file, read for the unresolved-capability check; a seam on validate_sources for tests.
QUEUE = Path(__file__).resolve().parents[1] / "sources" / "verification_queue.yaml"

# Maps each sources/ subdir to its docs/schemas/<name>.schema.json basename.
_SCHEMA_FOR_DIR = {
    "organizations": "organization",
    "categories": "category",
    "products": "product",
    "scores": "score",
}
# taxonomy.yaml, model_families.yaml and org_handles.yaml are single files, not directories,
# so they are schema-checked separately below rather than through _SCHEMA_FOR_DIR. Listed
# here so _load_schemas picks them up.
_EXTRA_SCHEMAS = ("taxonomy", "model_families", "org_handles")

def _schema_msg(e: "jsonschema.ValidationError") -> str:
    """Prefix a schema error with the path of the offending field.

    jsonschema's message quotes the value but not where it sat, so a bad URL
    read as "'https://' does not match ..." with no way to tell which of a
    record's URL fields it was. `json_path` is "$.github[0].url"; drop the "$."
    and skip the prefix for a root-level failure.
    """
    path = e.json_path[2:] if e.json_path.startswith("$.") else ""
    return f"{path}: {e.message}" if path else e.message



def _load_schemas(root: Path) -> dict:
    schema_dir = root / "docs" / "schemas"
    return {
        name: json.loads((schema_dir / f"{name}.schema.json").read_text())
        for name in set(_SCHEMA_FOR_DIR.values()) | set(_EXTRA_SCHEMAS)
    }

OPENNESS_CLASSES = {
    "model": {"open_source", "open_weights", "restricted", "closed"},
    "software": {"open_source", "source_available", "open_core", "closed"},
    # `restricted` joined the dataset vocabulary with the universal license scale. It was the
    # only product type with no word between `open` and `gated`, so a non-commercial corpus
    # had nowhere to land but `open` - which is how `personahub` came to be 5/open under a
    # license that caps a model at 2. The word already exists for models and hardware, and
    # already carries gradient 2 and the closed bucket in openness-class-map.json.
    "dataset": {"open", "gated", "restricted", "closed"},
    "hardware": {"open_hardware", "open_toolchain", "documented", "restricted"},
}
# `SIGNAL_TYPES` is the canonical adoption instrument vocabulary, owned by build/vocabulary.py
# and imported above so this gate and serialize_routing cannot disagree about the set.
LAYERS = {"product_ux", "model_components", "infrastructure"}

# The artifact kinds a tail row can dedup on. `homepage` carries no adoption signal, but it
# is still an identity key -- two tail rows (or a tail row and a head product) declaring the
# same homepage domain are the same duplicate-identity problem this gate exists to catch, and
# `serialize_registry.py` emits a `tail_products` row for a homepage exactly like any other
# kind. Excluding it here would leave that emitted identity key ungated.
_TAIL_ARTIFACT_KINDS = (
    "github",
    "huggingface_model",
    "huggingface_dataset",
    "pypi",
    "npm",
    "crates",
    "arxiv",
    "homepage",
)

# Canonicalization and URL parsing for every artifact kind now live in build/identity.py
# -- the one place these rules live. See `canonical` and `id_from_url`, imported above.


def _load_optional_yaml(path: Path, empty: dict) -> dict:
    """Read a single-file source that may not exist yet at the tree being loaded.

    `build/check_corpus_diff.py` runs this loader against a checkout of a BASE commit (a
    `.ccd-worktree/`) to semantic-diff a PR's output against what main would produce -- and a
    tree from before this file existed has no `sources/model_families.yaml` or
    `sources/org_handles.yaml` at all. Raising there is wrong: an OLDER tree is not malformed,
    it simply predates the file, and the loader's job is to make every tree it is pointed at
    serialize, not to assert the file is present (that is `test_model_families_yaml_exists`
    and its `org_handles` counterpart, over the real checkout HEAD sits on). `validate_sources`
    still validates the file fully -- against its schema, for handle/pattern uniqueness --
    whenever it IS present; only the load step tolerates absence.
    """
    if not path.exists():
        return empty
    return yaml.safe_load(path.read_text()) or empty


# Categories whose every product must carry `languages` (#684). A dataset category that is
# defined by language (`language_specific_datasets`) cannot be read without the field, while
# on any other dataset it is optional. Read at call time by `validate_sources`, so a test can
# name a synthetic category. Adding a category here is the same change that fills the field
# on its roster: a gate that fires on a corpus not yet filled in only teaches people to ignore it.
LANGUAGES_REQUIRED_CATEGORIES: frozenset[str] = frozenset({"language_specific_datasets",
                                                       "language_specific_eval_sets"})


def load_sources(root: Path) -> dict:
    from build.convert_layout import generates  # its reader of data/ imports this module

    def _files(directory):
        return {p.stem: yaml.safe_load(p.read_text()) for p in sorted(directory.glob("*.yaml"))}

    def _dir(name):
        return _files(root / "sources" / name)
    data = {
        "organizations": _dir("organizations"),
        "categories": _dir("categories"),
        "rubrics": _files(rubrics_dir(root)),
        "products": _dir("products"),
        "scores": _dir("scores"),
        "taxonomy": yaml.safe_load((root / "sources" / "taxonomy.yaml").read_text()),
        "registry": _dir("registry"),
        "model_families": _load_optional_yaml(
            root / "sources" / "model_families.yaml", {"version": 1, "families": []}
        ),
        "org_handles": _load_optional_yaml(
            root / "sources" / "org_handles.yaml", {"version": 1, "handles": []}
        ),
        "lineage": load_lineage(root / "sources" / "lineage.yaml"),
        # The one-file-per-product format lets a product be in no category. The older one doesn't.
        "category_optional": generates(root),
    }
    lt = root / "sources" / "snapshots" / "long_tail.json"
    if lt.exists():
        data["long_tail"] = json.loads(lt.read_text())
    return data


def published_products(taxonomy: dict, cats: dict) -> set[str]:
    """Every product slug on the roster of a PUBLISHED category.

    The set the notebook payload actually carries. `serialize.py` derives `n_total` from the
    same walk, and this is the one owner of "which products are publicly visible" so the two
    cannot drift: a preliminary category is registry-visible and payload-invisible, and its
    head products are neither an error nor published. A category absent from the taxonomy
    defaults to published, which keeps hand-built fixtures behaving as they did before
    lifecycle status existed; the missing-arc case is already an error of its own above.
    """
    statuses = category_statuses(taxonomy or {})
    return {
        slug
        for cid, cat in (cats or {}).items()
        if statuses.get(cid, "published") == "published"
        for slug in (cat.get("products") or [])
    }


def suite_membership_errors(prods: dict) -> list[str]:
    """Check `lineage.part_of`, the one lineage edge the build reads rather than displays.

    The category stage counts a suite and its members once (`build/serialize.py`
    `lineage_groups`), so an edge here can lower a stage, and a reference that does not
    resolve would silently fail to. Every entry must therefore name another product, and that
    product, like the member, must be a dataset: the ruling that introduced the relation
    (R-2026-10-30-e) was about evaluation suites and their member sets, and applying it to an
    SDK and its protocol would move stages in categories nobody ruled on. The edges must form
    no cycle, because "A is in B and B is in A" names no suite. Category is not constrained: a
    member may sit in a different category from its suite, and the stage rule only groups rows
    that share one. docs/reference/identity.md is the rule.
    """
    errors: list[str] = []
    graph: dict[str, list[str]] = {}
    for slug, product in sorted(prods.items()):
        lineage = product.get("lineage")
        suites = lineage.get("part_of") if isinstance(lineage, dict) else None
        if not isinstance(suites, list):
            continue
        if product.get("type") != "dataset":
            errors.append(
                f"product {slug!r}: `lineage.part_of` applies to datasets only (this is a "
                f"{product.get('type')!r})"
            )
        resolved: list[str] = []
        for suite in suites:
            if not isinstance(suite, str):
                continue
            if suite == slug:
                errors.append(f"product {slug!r}: `lineage.part_of` names the product itself")
            elif suite not in prods:
                errors.append(
                    f"product {slug!r}: `lineage.part_of` names {suite!r}, which has no "
                    f"sources/products/{suite}.yaml. A suite is a product on the map, so its "
                    f"members can be counted with it."
                )
            elif (prods[suite] or {}).get("type") != "dataset":
                errors.append(
                    f"product {slug!r}: `lineage.part_of` names {suite!r}, which is a "
                    f"{prods[suite].get('type')!r}; a suite must be a dataset"
                )
            else:
                resolved.append(suite)
        graph[slug] = resolved

    # Depth-first walk for a back edge. Each cycle is reported once, from its smallest slug,
    # so the message is stable however the walk happens to enter it.
    WHITE, GRAY, BLACK = 0, 1, 2
    color = {slug: WHITE for slug in graph}
    reported: set[tuple[str, ...]] = set()

    def visit(slug: str, path: list[str]) -> None:
        color[slug] = GRAY
        path.append(slug)
        for nxt in graph.get(slug, []):
            if color.get(nxt, BLACK) == GRAY:
                cycle = path[path.index(nxt):]
                start = cycle.index(min(cycle))
                canonical = tuple(cycle[start:] + cycle[:start])
                if canonical not in reported:
                    reported.add(canonical)
                    errors.append(
                        "`lineage.part_of` forms a cycle: "
                        + " -> ".join(canonical + (canonical[0],))
                    )
            elif color.get(nxt) == WHITE:
                visit(nxt, path)
        path.pop()
        color[slug] = BLACK

    for slug in sorted(graph):
        if color[slug] == WHITE:
            visit(slug, [])
    return errors


def end_of_life_errors(slug: str, eol: object, today: date) -> list[str]:
    """Check an `end_of_life` block's dates against each other, which the schema cannot.

    The schema settles the shape: `date` is required unless `ended` is present. The rest is here,
    with messages that say what to write instead: the bounds `after` and `on_or_before` exist only
    beside `ended`, `date` and the bounds are alternatives, and the dates come in order. An ended record
    keeps two kinds of date apart (docs/reference/identity.md, "A product that has ended"): when
    the service stopped, which is `date` when a source documents the day and otherwise a window
    from `after` to `on_or_before`, and when the map confirmed it, `ended.confirmed`. The
    confirmation is itself an upper bound on the ending, since nobody can read that a service is
    gone before it goes, so the termination dates may not follow it; and both observation dates
    are observations, so neither may be later than today. Nothing here compares `date` with
    today: a passed date on a record without `ended` is a fact on the record and nothing more.
    """
    if not isinstance(eol, dict):
        return []
    errors: list[str] = []
    where = f"product {slug!r}: end_of_life"
    fields = {name: eol.get(name) for name in ("date", "after", "on_or_before", "accessed")}
    ended = eol.get("ended") if isinstance(eol.get("ended"), dict) else None
    if ended is not None:
        fields["ended.confirmed"] = ended.get("confirmed")
        fields["ended.accessed"] = ended.get("accessed")
    parsed: dict[str, date] = {}
    for name, raw in fields.items():
        if raw is None:
            continue
        if not is_iso_date(raw):
            errors.append(f"{where}.{name} {raw!r} is not a real ISO 8601 calendar date")
            continue
        parsed[name] = date.fromisoformat(str(raw))
    for name in ("accessed", "ended.confirmed", "ended.accessed"):
        if name in parsed and parsed[name] > today:
            errors.append(
                f"{where}.{name} is {parsed[name]}, later than today ({today}); an observation "
                f"cannot have happened in the future"
            )
    if ended is None:
        for bound in ("after", "on_or_before"):
            if bound in eol:
                errors.append(
                    f"{where}.{bound} bounds the ending of a product whose service has ended, and "
                    f"this record declares no `ended`. A product that is still running declares "
                    f"the day it stops in `date`; one that has ended needs `ended` with its evidence."
                )
        return errors
    if "date" in eol and ("after" in eol or "on_or_before" in eol):
        errors.append(
            f"{where}: `date` and the bounds `after`/`on_or_before` are alternatives. Write "
            f"`date` when a source documents the day the service stopped, and the bounds when "
            f"only a window is known."
        )

    def order(a: str, b: str, relation: str, strict: bool) -> None:
        if a in parsed and b in parsed and (
                parsed[a] >= parsed[b] if strict else parsed[a] > parsed[b]):
            errors.append(f"{where}.{a} ({parsed[a]}) must be {relation} {b} ({parsed[b]})")

    order("after", "on_or_before", "earlier than", strict=True)
    order("after", "ended.confirmed", "earlier than", strict=True)
    order("on_or_before", "ended.confirmed", "on or before", strict=False)
    order("date", "ended.confirmed", "on or before", strict=False)
    order("ended.confirmed", "ended.accessed", "on or before", strict=False)
    return errors


def validate_sources(data: dict, *, ledger_path: Path = LEDGER,
                     queue_path: Path = QUEUE) -> list[str]:
    """`ledger_path` is a seam for tests: it lets a test point every resolution-ledger check at
    a temp file instead of the real `sources/resolution_ledger.yaml`, which this function
    otherwise reads unconditionally. `queue_path` is the same seam for
    `sources/verification_queue.yaml`, which the unresolved-capability check reads."""
    errors: list[str] = []
    held = _load_optional_yaml(queue_path, {}).get("held") or {}
    orgs, cats, prods, scores = (data["organizations"], data["categories"],
                                 data["products"], data["scores"])
    taxonomy = data["taxonomy"]
    registry = data.get("registry") or {}

    # --- taxonomy <-> category invariants ---
    # Every category file appears in exactly one arc's `categories` list, and
    # every slug in the manifest resolves to a real category file.
    # Arcs are the Columbia ontology layers; each must declare a valid `layer`
    # slug, since serialize derives every category's layer from its arc.
    tax_count: dict[str, int] = {}
    # Group slugs are unique across the WHOLE file, not per arc: the serving layer keys a
    # group on its slug alone, so two arcs each carrying a `platform` would collide there
    # rather than here, which is the wrong place to find out.
    group_slugs: dict[str, str] = {}
    for arc in taxonomy.get("arcs", []):
        arc_name = arc.get("name")
        if arc.get("layer") not in LAYERS:
            errors.append(f"taxonomy arc {arc_name!r}: layer {arc.get('layer')!r} not in {sorted(LAYERS)}")
        # The pre-group shape put categories directly on the arc. `build/taxonomy.py` reads
        # it deliberately, so that tools comparing two refs can walk a commit predating the
        # migration; this rejects it in the repository's OWN sources, which is the other half
        # of that split. The obsolete spelling is not an alternative to declaring groups: a
        # category in it carries no group, and so reaches the payload and the registry export
        # with an empty `group_slug`.
        if "categories" in arc and "groups" not in arc:
            errors.append(
                f"taxonomy arc {arc_name!r}: categories sit directly on the arc. They belong "
                f"in a `groups:` entry — the obsolete spelling still reads, for history, but "
                f"a category declared that way carries no group."
            )
        for group in arc.get("groups", []):
            if not isinstance(group, dict):
                errors.append(f"taxonomy arc {arc_name!r}: a group is not a mapping")
                continue
            gname, gslug = group.get("name"), group.get("slug")
            if not isinstance(gname, str) or not isinstance(gslug, str):
                errors.append(f"taxonomy arc {arc_name!r}: a group is missing `name` or `slug`")
                continue
            if gslug in group_slugs:
                errors.append(
                    f"taxonomy group slug {gslug!r} is used twice: in arc "
                    f"{group_slugs[gslug]!r} and arc {arc_name!r}. Group slugs are unique "
                    f"across the file, not within an arc."
                )
            else:
                group_slugs[gslug] = arc_name if isinstance(arc_name, str) else ""
            entries = group.get("categories") or []
            if not entries:
                errors.append(
                    f"taxonomy arc {arc_name!r}: group {gname!r} has no categories. An empty "
                    f"group renders as a heading with nothing under it."
                )
            for raw in entries:
                cid, status = category_entry(raw)
                if cid is None or status is None:
                    continue
                tax_count[cid] = tax_count.get(cid, 0) + 1
                if cid not in cats:
                    errors.append(
                        f"taxonomy arc {arc_name!r}, group {gname!r}: category {cid!r} has "
                        f"no categories/{cid}.yaml"
                    )
    for cid in cats:
        n = tax_count.get(cid, 0)
        if n != 1:
            errors.append(f"category {cid!r}: must appear in exactly one taxonomy group (found in {n})")

    # --- category contract, by lifecycle status ---
    # Applied on the NORMALIZED status, so both taxonomy spellings are held to the same
    # contract. This used to skip any category not declared as a mapping, on the reasoning
    # that scalar entries predate lifecycle status and should not be disturbed - and that
    # reasoning let the compatibility shim become an exemption. Appending a scalar entry for
    # a category file carrying nothing but `name`, `display_name` and an empty `products`
    # produced zero errors and a publicly visible category with no description, no weights,
    # no ladder and no strapline. Found in review of the compilers/storage promotion.
    #
    # Applying it to all eighteen categories was measured before it was written: every one of
    # the sixteen scalar entries already satisfies the whole contract, so this closes a hole
    # rather than creating work. `category_statuses` is what makes the two spellings one
    # question - a scalar entry normalizes to `published`, which is what it has always meant.
    statuses = category_statuses(taxonomy)
    for cid, cat in cats.items():
        if cid not in statuses:
            continue  # not in any arc; already reported above
        status = statuses[cid]
        if not cat.get("description"):
            errors.append(f"category {cid!r}: every category needs a description")
        if not cat.get("weights"):
            errors.append(f"category {cid!r}: every category needs axis weights")
        if not cat.get("scoring_recipe"):
            errors.append(f"category {cid!r}: every category needs a scoring_recipe")
        if status == "published":
            if not cat.get("strapline"):
                errors.append(f"category {cid!r}: published category needs a strapline")
            if len(cat.get("products") or []) < 10:
                errors.append(f"category {cid!r}: published category needs at least 10 scored products")

    # --- resolution ledger ---
    # An artifact a person already resolved may not come back as a new product. The ledger
    # exists because a decision recorded only in a pull request is invisible to the next bulk
    # run: the first corpus expansion recreated `a2aproject/A2A` as a product called `a2a`
    # though #413 had resolved it to `agent2agent-protocol`, and eleven more besides. Prose is
    # not an input; this file is.
    #
    # `unresolved` is deliberately not enforced. It means a person still has to look, so a
    # later run proposing the artifact again is the intended behaviour rather than a
    # regression, and failing the build on it would just delete the distinction.
    #
    # Widened from `github` only to every declared artifact kind (#437 follow-on): a candidate
    # dismissed on PyPI or Hugging Face alone used to have no way to stay dismissed. Every kind
    # is folded through `build.identity.fold_for_proposal`, the same function
    # `build/resolution.py`'s ledger key now delegates to, so a differently-cased PyPI or npm
    # name matches here too.
    from build.resolution import (
        MEMBERSHIP_VERDICTS,
        NOT_A_NEW_PRODUCT,
        artifact_of,
        relation_of,
        load as load_ledger,
    )

    ledger = load_ledger(ledger_path)
    for slug, product in sorted((data.get("products") or {}).items()):
        for kind in _TAIL_ARTIFACT_KINDS:
            for artifact in (product.get(kind) or []):
                if not (isinstance(artifact, dict) and isinstance(artifact.get("url"), str)):
                    continue
                raw_ident = id_from_url(kind, artifact["url"])
                if raw_ident is None:
                    continue
                ident = fold_for_proposal(kind, raw_ident)
                entry = ledger.get(((kind, ident), "product_equivalence"))
                if not entry or entry.get("verdict") not in NOT_A_NEW_PRODUCT:
                    continue
                resolved_to = entry.get("product") or entry.get("resolves_to")
                if resolved_to == slug:
                    continue
                resolved_to = resolved_to or entry.get("boundary") or "out of scope"
                errors.append(
                    f"products/{slug}.yaml: declares {kind} {ident!r}, which the resolution "
                    f"ledger resolves as {entry['verdict']} -> {resolved_to} "
                    f"(decided in {entry.get('decided_in', 'an earlier sweep')}). Either the "
                    f"ledger entry is wrong and a person should change it, or this product "
                    f"should not exist."
                )

    # A `member_of`/`not_member_of` verdict answers a `product_membership` question; recording
    # one under any other relation would make `verdict_for` read it as an equivalence ruling it
    # never made.
    for entry in ledger.values():
        relation = relation_of(entry)
        if entry.get("verdict") in MEMBERSHIP_VERDICTS and relation != "product_membership":
            kind, ident = artifact_of(entry)
            errors.append(
                f"resolution ledger: {kind} {ident!r} carries verdict {entry['verdict']!r} but "
                f"relation {relation!r}; member_of/not_member_of require relation: "
                "product_membership"
            )

    # `resolves_to` is part of the ledger key for `product_membership` (`build/resolution.py`
    # keys on artifact + relation + resolves_to), so a slug that does not exist -- retired,
    # renamed, or simply mistyped -- silently forks the key rather than raising: a ruling meant
    # to match an existing `member_of`/`not_member_of` entry for the same product would instead
    # be treated as a ruling about a different (nonexistent) product and pass `load` clean. An
    # exact match, because product slugs are kebab-case and a casing slip is exactly the kind of
    # drift that must never fork a key silently.
    product_slugs = set((data.get("products") or {}).keys())
    for entry in ledger.values():
        if relation_of(entry) != "product_membership":
            continue
        resolves_to = (entry.get("resolves_to") or "").strip()
        if resolves_to not in product_slugs:
            kind, ident = artifact_of(entry)
            errors.append(
                f"resolution ledger: {kind} {ident!r} carries a product_membership ruling for "
                f"resolves_to {resolves_to!r}, which is not a product slug in the corpus "
                f"(decided in {entry.get('decided_in', 'an earlier sweep')}). resolves_to is "
                f"part of the ledger key, so an unknown or mistyped slug never matches the "
                f"product it was meant to name."
            )

    # --- tail registry invariants ---
    # Tail rows are deliberately lighter than head product records, but identity is
    # not: a slug and an addressable artifact may appear in only one tier and category.
    # #365 widened "addressable" past GitHub -- a candidate discovered on Hugging Face, a
    # package registry, or in a paper is now storable too -- so dedup has to run per
    # artifact kind rather than assuming `github` is the only one worth checking. A
    # GitHub-only check let an HF-only or package-only candidate be added twice under two
    # kinds with nothing noticing.
    tail_slugs: dict[str, str] = {}
    # Keyed (kind, canonical id) -> owning slug, shared across every registry file so a
    # collision is caught regardless of which category first claimed the artifact.
    tail_artifacts: dict[tuple[str, str], str] = {}
    head_artifacts: dict[tuple[str, str], str] = {}
    # A retired slug is a settled decision, so it disqualifies a candidate exactly as a live
    # slug does: re-adding it re-opens the consolidation that retired it. Checking only
    # `slug in prods` missed that entirely -- amazon-nova-pro, an alias of amazon-nova, passed
    # validation as a new candidate. Resolved here rather than reusing the `claimed` map built
    # in the slug-stability section below, because that map is built by a loop whose purpose is
    # to REPORT duplicate claims as it goes; this one only needs to resolve them.
    alias_of = {
        alias: slug
        for slug, product in sorted(prods.items())
        for alias in product.get("aliases") or []
        if isinstance(alias, str)
    }
    for slug, product in prods.items():
        for kind in _TAIL_ARTIFACT_KINDS:
            for artifact in product.get(kind) or []:
                if not (isinstance(artifact, dict) and isinstance(artifact.get("url"), str)):
                    continue
                raw_ident = id_from_url(kind, artifact["url"])
                if raw_ident is None:
                    continue
                head_artifacts[(kind, fold_for_proposal(kind, raw_ident))] = slug
    for cid, record in registry.items():
        if not isinstance(record, dict):
            errors.append(f"registry/{cid}.yaml: record must be a mapping")
            continue
        if record.get("category") != cid:
            errors.append(
                f"registry/{cid}.yaml: `category: {record.get('category')!r}` does not match "
                f"the filename stem {cid!r}"
            )
        if cid not in cats:
            errors.append(f"registry/{cid}.yaml: no matching categories/{cid}.yaml")
        for row in record.get("products") or []:
            if not isinstance(row, dict):
                continue
            slug = row.get("slug")
            if not isinstance(slug, str):
                continue
            if slug in prods:
                errors.append(f"registry/{cid}.yaml: tail slug {slug!r} already exists as a head product")
            if slug in alias_of:
                errors.append(
                    f"registry/{cid}.yaml: tail slug {slug!r} is a retired alias of head product "
                    f"{alias_of[slug]!r}. A retired slug was deliberately consolidated or "
                    f"dropped; re-adding it as a candidate re-opens a settled decision."
                )
            if slug in tail_slugs:
                errors.append(
                    f"registry/{cid}.yaml: tail slug {slug!r} already belongs to "
                    f"registry/{tail_slugs[slug]}.yaml"
                )
            tail_slugs[slug] = cid

            has_artifact = False
            for kind in _TAIL_ARTIFACT_KINDS:
                value = row.get(kind)
                if not isinstance(value, str) or not value:
                    continue
                has_artifact = True
                key = (kind, fold_for_proposal(kind, value))
                if key in head_artifacts:
                    errors.append(
                        f"registry/{cid}.yaml: {kind} artifact {value!r} already belongs to "
                        f"head product {head_artifacts[key]!r}"
                    )
                if key in tail_artifacts:
                    errors.append(
                        f"registry/{cid}.yaml: {kind} artifact {value!r} already belongs to "
                        f"tail product {tail_artifacts[key]!r}"
                    )
                tail_artifacts[key] = slug
            if not has_artifact:
                errors.append(
                    f"registry/{cid}.yaml: tail slug {slug!r} has no addressable artifact "
                    "(one of github, huggingface_model, huggingface_dataset, pypi, npm, "
                    "crates, arxiv, or homepage)"
                )

    # --- roster <-> product invariants ---
    roster_count: dict[str, int] = {}
    for cid, cat in cats.items():
        for slug in cat.get("products", []):
            roster_count[slug] = roster_count.get(slug, 0) + 1
            if slug not in prods:
                errors.append(f"category {cid}: roster slug {slug!r} has no products/{slug}.yaml")
    for slug in prods:
        n = roster_count.get(slug, 0)
        # Where none is allowed, the product gets no overall score and is not published
        # (`uncategorized_warnings` names it).
        if n > 1 or (n == 0 and not data.get("category_optional")):
            allowed = "at most" if data.get("category_optional") else "exactly"
            errors.append(f"product {slug!r}: must appear in {allowed} one category roster (found in {n})")

    # --- org roster <-> product invariants (org now owns the roster) ---
    # Symmetric to the category roster: every product slug appears in exactly one
    # org roster, and every slug in an org roster resolves to a real product file.
    org_roster_count: dict[str, int] = {}
    for oslug, org in orgs.items():
        for slug in org.get("products", []):
            org_roster_count[slug] = org_roster_count.get(slug, 0) + 1
            if slug not in prods:
                errors.append(f"organization {oslug}: roster slug {slug!r} has no products/{slug}.yaml")
    for slug in prods:
        n = org_roster_count.get(slug, 0)
        if n != 1:
            errors.append(f"product {slug!r}: must appear in exactly one org roster (found in {n})")

    # --- identity attributes: country, steward, languages (#684) ---
    # The schemas check shapes; the code lists live in sources/snapshots/ and are read through
    # build.vocabulary, so a 249-code enum is not copied into a schema where it would drift.
    # `country` and `languages` are free of any cross-file join, but `steward` resolves to an
    # org file and must differ from the org that already owns the product, which is a fact
    # only the rosters know.
    allowed_countries = country_codes()
    for oslug, org in sorted(orgs.items()):
        country = org.get("country")
        if country is not None and not (isinstance(country, str) and country in allowed_countries):
            errors.append(
                f"organization {oslug!r}: country {country!r} is not an ISO 3166-1 alpha-2 "
                f"code in sources/snapshots/iso-3166-1.tsv (use GB for the United Kingdom; "
                f"UK, EU and XK are not in the list)"
            )
        if country is not None and org.get("type") == "individual":
            errors.append(
                f"organization {oslug!r}: an individual carries no country. A person's location "
                f"is personal data, and the question the field answers is about institutions."
            )
    owning_org: dict[str, str] = {}
    for oslug, org in sorted(orgs.items()):
        for slug in org.get("products") or []:
            owning_org.setdefault(slug, oslug)
    allowed_languages = language_codes()
    for slug, product in sorted(prods.items()):
        steward = product.get("steward")
        if steward is not None:
            if not (isinstance(steward, str) and steward in orgs):
                errors.append(
                    f"product {slug!r}: steward {steward!r} has no sources/organizations/{steward}.yaml"
                )
            elif steward == owning_org.get(slug):
                errors.append(
                    f"product {slug!r}: steward {steward!r} is the owning organization. Set "
                    f"`steward` only when governance sits with a different body."
                )
        languages = product.get("languages")
        if languages is not None:
            if product.get("type") != "dataset":
                errors.append(
                    f"product {slug!r}: `languages` applies to datasets only (this is a "
                    f"{product.get('type')!r})"
                )
            if isinstance(languages, list):
                for code in languages:
                    if not (isinstance(code, str) and code in allowed_languages):
                        errors.append(
                            f"product {slug!r}: language {code!r} is not an ISO 639-3 code of "
                            f"scope individual or macrolanguage in sources/snapshots/language-codes.tsv "
                            f"(two-letter codes and the special codes mul, und, zxx are refused; a valid "
                            f"code new to the map is added by `build.language_codes --sync`)"
                        )
                if all(isinstance(code, str) for code in languages) and languages != sorted(languages):
                    errors.append(
                        f"product {slug!r}: `languages` must be sorted "
                        f"(expected {sorted(languages)})"
                    )
    for cid in sorted(LANGUAGES_REQUIRED_CATEGORIES):
        for slug in (cats.get(cid) or {}).get("products") or []:
            if not (prods.get(slug) or {}).get("languages"):
                errors.append(
                    f"product {slug!r}: category {cid!r} requires `languages` on every product"
                )

    errors.extend(suite_membership_errors(prods))

    # --- org handles (sources/org_handles.yaml) ---
    # Handles live outside the org record on purpose (see docs/reference/identity.md): an
    # organization's own file is a declaration and folds into declaration_version_id, but who
    # owns which account is evidence established independently of that declaration. Schema
    # validation for this file happens below, alongside model_families and taxonomy, once
    # `schemas` is loaded; the two cross-file checks here do not need it: `org` must resolve
    # to a real organization, and a handle is ownership evidence, so evidence that names two
    # owners is not evidence of either -- one (platform, handle) pair may belong to one org
    # only. Compared through `build.identity.fold_handle` (casefold; homepage_domain additionally
    # strips a leading "www.") so two spellings of the same account do not slip past as distinct
    # -- the same helper `build/identity_eval.py` folds with when it decides whether a handle
    # bridges an artifact to an org, rather than a fifth hand-mirror of the rule.
    org_handles = data.get("org_handles") or {}
    handle_owner: dict[tuple[str, str], str] = {}
    for entry in org_handles.get("handles") or []:
        if not isinstance(entry, dict):
            continue
        oslug, platform, raw = entry.get("org"), entry.get("platform"), entry.get("handle")
        if not (isinstance(oslug, str) and isinstance(platform, str) and isinstance(raw, str)):
            continue
        if oslug not in orgs:
            errors.append(
                f"sources/org_handles.yaml: handle {platform}:{raw!r} names organization "
                f"{oslug!r}, which has no sources/organizations/{oslug}.yaml"
            )
            continue
        key = (platform, fold_handle(platform, raw))
        if key in handle_owner:
            # Same key twice is still a grain violation even when it is the same org
            # claiming it twice -- registry.org_handles is one row per (platform, handle),
            # so a byte-identical duplicate entry is not a no-op, it is a second row nothing
            # downstream expects.
            if handle_owner[key] == oslug:
                errors.append(
                    f"sources/org_handles.yaml: handle {platform}:{raw!r} is declared twice "
                    f"for organization {oslug!r}"
                )
            else:
                errors.append(
                    f"sources/org_handles.yaml: handle {platform}:{raw!r} claimed by both "
                    f"{handle_owner[key]!r} and {oslug!r}"
                )
            continue
        handle_owner[key] = oslug

    # --- scores ---
    for slug, sc in scores.items():
        if slug not in prods:
            errors.append(f"score {slug!r}: no matching product")
            continue
        typ = prods[slug].get("type")
        op = sc.get("openness", {})
        if op.get("class") and op["class"] not in OPENNESS_CLASSES.get(typ, set()):
            errors.append(f"score {slug!r}: openness class {op['class']!r} invalid for type {typ!r}")
        if op.get("score") is not None and not op.get("sources"):
            errors.append(f"score {slug!r}: non-null openness needs >=1 source")
        ad = sc.get("adoption", {})
        st = ad.get("signal_type")
        if st and st not in SIGNAL_TYPES:
            errors.append(f"score {slug!r}: adoption signal_type {st!r} invalid")
        if st == "stars_fallback" and (ad.get("level") or 0) > 3:
            errors.append(f"score {slug!r}: stars_fallback cannot justify adoption level > 3")
        if ad.get("level") is not None and not ad.get("sources"):
            errors.append(f"score {slug!r}: non-null adoption needs >=1 source")
        cap = sc.get("capability", {})
        if cap.get("score") is not None and not cap.get("sources"):
            errors.append(f"score {slug!r}: non-null capability needs >=1 source")
        errors.extend(unresolved_capability_errors(slug, cap, held.get(slug) or {}))
        errors.extend(language_coverage_errors(slug, prods[slug], cap))
        errors.extend(own_components_errors(slug, cap))

    # --- slug stability ---
    # The slug is a product's identity and the key deep links are built on, so a slug may
    # only leave sources/products/ by being recorded as an alias on the product that
    # replaced it. These checks are what make that a rule rather than an intention, and
    # they are why the aliases live on the records: held in one mapping until 2026-08-08,
    # two renames of the same retired slug silently kept whichever came last, because
    # PyYAML does not error on a duplicate key. See docs/reference/identity.md.
    claimed: dict[str, str] = {}
    for slug, product in sorted(prods.items()):
        for alias in product.get("aliases") or []:
            if alias in prods:
                errors.append(
                    f"product {slug!r}: alias {alias!r} means that slug is retired, but a "
                    f"product still uses it. Either drop the alias or rename the product."
                )
            if alias in claimed:
                errors.append(
                    f"alias {alias!r} is claimed by both {claimed[alias]!r} and {slug!r}. "
                    f"A retired slug resolves to exactly one product."
                )
            claimed[alias] = slug
    org_claimed: dict[str, str] = {}
    for slug, org in sorted(orgs.items()):
        for alias in org.get("aliases") or []:
            if alias in orgs:
                errors.append(f"organization {slug!r}: alias {alias!r} is still a live organization")
            if alias in org_claimed:
                errors.append(
                    f"org alias {alias!r} is claimed by both {org_claimed[alias]!r} and {slug!r}"
                )
            org_claimed[alias] = slug

    # A model slug that bakes in a version goes stale the day the next release ships,
    # and then costs an alias to fix. Vendors do sometimes sell the version as the
    # product - GPT-4o, Mistral 7B - so an exception is allowed, but the product has to
    # carry `version_in_identity` with the reason. Scoped to model categories: for a
    # dataset or a board the version genuinely is the identity (oscar-2301,
    # raspberry-pi-5), which is why those are not checked.
    model_cats = {"base_pretrained", "finetuned_chat"}
    model_products = {
        p for slug, cat in cats.items() if slug in model_cats for p in (cat.get("products") or [])
    }
    version_token = re.compile(r"(?:^|-)(v?\d+(?:[-.]\d+)*[a-z]?|\d+[bx])(?:-|$)")
    for product in sorted(model_products):
        if version_token.search(product) and not (prods.get(product) or {}).get("version_in_identity"):
            errors.append(
                f"product {product!r}: model slug carries a version or size token. Collapse it "
                f"to the tier the vendor sells, or add `version_in_identity` with the reason."
            )
    for slug, product in sorted(prods.items()):
        if product.get("version_in_identity") and slug not in model_products:
            errors.append(
                f"product {slug!r} declares version_in_identity, which only applies to a model "
                f"product. Datasets and hardware keep the version by default."
            )

    # A slug ending in its own vendor's name carries no information and is the pattern
    # that produced gpt-4-1-openai and nemotron-3-nvidia. Cheap to catch, so caught.
    for org_slug, org in sorted(orgs.items()):
        for product in org.get("products") or []:
            if product != org_slug and product.endswith(f"-{org_slug}"):
                errors.append(
                    f"product {product!r}: slug ends with its own organization {org_slug!r}. "
                    f"Disambiguate by product surface, not by vendor."
                )

    # --- frozen long-tail <-> live count invariant ---
    # The long-tail section shows "Of the {scored} products scored above ..."; that
    # count is a hand-synced snapshot and must track what the notebook actually shows
    # above it, or the notebook contradicts itself. Only checked when the fixture is
    # loaded (real runs, not hand-built test fixtures).
    #
    # "What the notebook shows" is the roster of the PUBLISHED categories, not every
    # product file. Those two were the same number until categories gained a lifecycle,
    # and comparing against every file is now wrong in a way that passes: a preliminary
    # category may hold fully scored head products - that is the state a category is in
    # while it is being built, before it is published - and serialize.py omits them from
    # the payload. Counting them here let `scored` exceed `n_total`, so the sentence
    # "of the N products scored above" named products the reader could not see. Caught in
    # review of the compilers/storage promotion, reproduced by marking one of the two
    # preliminary again: `n_total: 496` against `counts.scored: 522`.
    # long_tail counts.scored is derived at serialize time (build.serialize.derived_long_tail_counts),
    # so a product addition never edits sources/snapshots/long_tail.json. The old gate here compared a
    # hand-synced number against the roster; the number no longer exists in the file.

    # --- `establishes` must name a real dimension ---
    # A source's `establishes` list is what makes a re-check claim checkable: it records
    # which source settles which dimension, so check_verification can require a fresh read
    # per dimension rather than one fresh read per axis. That only works if the names mean
    # something. A typo'd `license` or `weight` establishes nothing at all while reading
    # like attribution, and the gate that consumes it would then pass an axis whose
    # dimension has no supporting source. Cross-file because the vocabulary lives in the
    # category recipes, not in the schema.
    vocabulary = dimension_vocabulary(cats, data.get("rubrics") or {})
    if vocabulary:
        for slug, score in sorted(scores.items()):
            for axis in axes():
                for source in (score.get(axis) or {}).get("sources") or []:
                    if not isinstance(source, dict):
                        continue
                    for name in source.get("establishes") or []:
                        if name not in vocabulary:
                            errors.append(
                                f"score {slug!r}: {axis} source {source.get('url')!r} claims to "
                                f"establish {name!r}, which no scoring_recipe declares as a "
                                f"dimension or reads as a recorded key"
                            )

    # --- observation dates cannot be in the future ---
    # `accessed` records when a source was read and `last_verified` when a check happened.
    # Both are observation events, so neither can be later than today. The map is
    # deliberately a forward-dated universe and may describe unreleased products, but that
    # is prose and release dates, never a claim about when somebody looked.
    #
    # Checked because nothing else does, and because apply_scores refuses to move a stored
    # date backwards - so a future date, once written, would be protected indefinitely by
    # the very guard meant to preserve real checks.
    today = date.today()
    for slug, score in sorted(scores.items()):
        for axis in axes():
            block = score.get(axis) or {}
            candidates = [("last_verified", block.get("last_verified"))]
            for source in block.get("sources") or []:
                if isinstance(source, dict):
                    candidates.append(("sources.accessed", source.get("accessed")))
            for field, raw in candidates:
                if not raw:
                    continue
                try:
                    when = date.fromisoformat(str(raw))
                except ValueError:
                    errors.append(f"score {slug!r}: {axis}.{field} {raw!r} is not an ISO date")
                    continue
                if when > today:
                    errors.append(
                        f"score {slug!r}: {axis}.{field} is {when}, later than today ({today}); "
                        f"an observation cannot have happened in the future"
                    )

    # --- an end-of-life record's dates agree with each other ---
    for slug, product in sorted(prods.items()):
        if isinstance(product, dict) and "end_of_life" in product:
            errors.extend(end_of_life_errors(slug, product["end_of_life"], today))

    # --- product -> score existence ---
    # validate only checks score -> product; without this, a rostered product
    # with no scores/<slug>.yaml passes validate then crashes serialize.py.
    for slug in prods:
        if slug not in scores:
            errors.append(f"product {slug!r}: no scores/{slug}.yaml")

    # --- the filename IS the identity ---
    # Every join in the pipeline keys on the file stem, but the record also carries the
    # slug in a field, and nothing checked the two agree. A copied or renamed file with
    # a stale inner name passes schema and roster checks and then corrupts joins
    # silently: the roster resolves by stem, while anything reading the field resolves
    # somewhere else. Cheap to assert, so asserted.
    #
    # `scores` names its slug `product` rather than `name`, because a score is about a
    # product rather than being one.
    for dirname, key in (("organizations", "name"), ("categories", "name"),
                         ("products", "name"), ("scores", "product")):
        for stem, record in (data.get(dirname) or {}).items():
            if not isinstance(record, dict):
                continue
            inner = record.get(key)
            if inner != stem:
                errors.append(
                    f"{dirname}/{stem}.yaml: `{key}: {inner!r}` does not match the filename "
                    f"stem {stem!r}. The stem is the identity every join uses, so these must "
                    f"agree or the record is reachable under two different names."
                )

    # --- per-record JSON Schema validation ---
    schemas = _load_schemas(Path(__file__).resolve().parents[1])
    for dirname, schema_name in _SCHEMA_FOR_DIR.items():
        schema = schemas[schema_name]
        for slug, record in data[dirname].items():
            try:
                jsonschema.validate(record, schema)
            except jsonschema.ValidationError as e:
                errors.append(f"{dirname}/{slug}: schema: {_schema_msg(e)}")

    # `taxonomy.yaml` is a single file rather than a directory, so it fell outside
    # `_SCHEMA_FOR_DIR` and was never schema-checked despite having a schema and being
    # described as schema-governed in AGENTS.md. The cross-file arc checks above catch a
    # dangling category, but a malformed required field reaches serialize before anything
    # complains.
    try:
        jsonschema.validate(data["taxonomy"], schemas["taxonomy"])
    except jsonschema.ValidationError as e:
        errors.append(f"sources/taxonomy.yaml: schema: {_schema_msg(e)}")

    # org_handles.yaml is single-file, schema-checked the same way as taxonomy.yaml above.
    # The cross-file checks (org exists, one owner per handle) already ran above, before
    # `schemas` existed.
    try:
        jsonschema.validate(org_handles, schemas["org_handles"])
    except jsonschema.ValidationError as e:
        errors.append(f"sources/org_handles.yaml: schema: {_schema_msg(e)}")

    # model_families.yaml is single-file, schema-checked the same way as taxonomy.yaml above.
    # Every `product` must resolve to a real sources/products/<slug>.yaml -- a family bridge
    # naming no product is a typo, not a ruling.
    model_families = data.get("model_families") or {}
    try:
        jsonschema.validate(model_families, schemas["model_families"])
    except jsonschema.ValidationError as e:
        errors.append(f"sources/model_families.yaml: schema: {_schema_msg(e)}")
    pattern_owner: dict[str, str] = {}
    family_entries = [e for e in (model_families.get("families") or []) if isinstance(e, dict)]
    for entry in family_entries:
        product = entry.get("product")
        pattern = entry.get("pattern")
        if product and product not in prods:
            errors.append(
                f"sources/model_families.yaml: family {pattern!r} names product "
                f"{product!r}, which has no sources/products/{product}.yaml"
            )
        # The pattern's prefix must equal the product it bridges to -- `<slug>-*`, never
        # `foo-*` -> `bar`. Otherwise the file could declare a bridge whose own glob
        # disagrees with what it claims to name, which is not a ruling, it is a typo.
        if isinstance(pattern, str) and isinstance(product, str) and pattern != f"{product}-*":
            errors.append(
                f"sources/model_families.yaml: pattern {pattern!r} does not match its own "
                f"product {product!r} -- expected {product}-*"
            )
        if isinstance(pattern, str):
            # Two families claiming the same pattern is a real contradiction -- the table
            # would carry two rows for one glob, and a consumer joining on it reads
            # whichever it happens to see first. A hard error, unlike the overlap warning
            # below: this is not a precedence question, it is the same key twice -- even a
            # byte-identical duplicate (same pattern, same product) still violates the
            # table's one-row-per-pattern grain, so it is caught here too, not just a
            # genuinely contradictory pair.
            if pattern in pattern_owner:
                if pattern_owner[pattern] == product:
                    errors.append(
                        f"sources/model_families.yaml: pattern {pattern!r} is declared twice "
                        f"for product {product!r}"
                    )
                else:
                    errors.append(
                        f"sources/model_families.yaml: pattern {pattern!r} is claimed by both "
                        f"{pattern_owner[pattern]!r} and {product!r}"
                    )
            else:
                pattern_owner[pattern] = product

    registry_schema = json.loads(
        (Path(__file__).resolve().parents[1] / "docs" / "schemas" / "registry.schema.json").read_text()
    )
    for cid, record in registry.items():
        try:
            jsonschema.validate(record, registry_schema)
        except jsonschema.ValidationError as e:
            errors.append(f"registry/{cid}: schema: {_schema_msg(e)}")

    # `sources/resolution_ledger.yaml` is one file rather than a directory, loaded straight
    # from disk here rather than through `load_ledger` above, so a malformed entry is reported
    # by slot in the file rather than silently swallowed by `load`'s duplicate-key check.
    ledger_schema = json.loads(
        (Path(__file__).resolve().parents[1] / "docs" / "schemas" / "resolution_ledger.schema.json").read_text()
    )
    ledger_doc = yaml.safe_load(ledger_path.read_text()) or {}
    for i, entry in enumerate(ledger_doc.get("resolutions") or []):
        try:
            jsonschema.validate(entry, ledger_schema)
        except jsonschema.ValidationError as e:
            label = entry.get("repo") or (entry.get("artifact") or {}).get("id") or f"entry {i}"
            errors.append(f"resolution_ledger.yaml: {label}: schema: {_schema_msg(e)}")

    # The depth ladder's category: every roster product records `basis: evaluation_depth` and the
    # band `build.depth_ladder` computes from its evidence, null where the band does not stand
    # (R-2026-11-02-k, R-2026-11-07-a, R-2026-11-08-a, -b). The evidence is read from the records
    # on disk, as the ladder reads it.
    depth_roster = list((cats.get(DEPTH_CATEGORY) or {}).get("products") or [])
    if depth_roster and "lineage" in data:
        errors.extend(ladder_errors(scores, depth_roster, data["lineage"]))

    # `sources/lineage.yaml`, the component lineage registry (R-2026-11-02-j, -u): structure,
    # references, parent cycles and citation presence. Whether a citation supports a lineage
    # claim is evidence review, not this gate. A data dict built by a test without the key skips it.
    if "lineage" in data:
        errors.extend(lineage_errors(data["lineage"], allowed_languages=set(language_codes())))

    return errors


def model_family_overlap_warnings(model_families: dict) -> list[str]:
    """Non-fatal: patterns whose prefixes overlap, so a plain prefix match is ambiguous.

    `deepseek-*` and `deepseek-coder-*` are both legitimate -- `deepseek-coder` genuinely is
    its own tier-level slug, not a release of `deepseek` -- but a release name like
    `deepseek-coder-v2-instruct` matches both. `docs/reference/identity.md` states the
    precedence rule (the longest matching pattern wins), and this only surfaces the case
    where a reader needs to know that rule exists. A strict prefix refinement (one pattern is
    literally a longer prefix of the other) is exactly the shape that rule resolves, so it is
    a warning rather than an error; two DIFFERENT products claiming the identical pattern is
    a real contradiction and is gated as a hard error in `validate_sources` instead.
    """
    warnings: list[str] = []
    entries = [e for e in (model_families.get("families") or []) if isinstance(e, dict)]
    for i, a in enumerate(entries):
        pa, prod_a = a.get("pattern"), a.get("product")
        if not isinstance(pa, str) or not pa.endswith("*"):
            continue
        prefix_a = pa[:-1]
        for b in entries[i + 1 :]:
            pb, prod_b = b.get("pattern"), b.get("product")
            if not isinstance(pb, str) or not pb.endswith("*") or prod_a == prod_b:
                continue
            prefix_b = pb[:-1]
            if prefix_a == prefix_b:
                continue  # same pattern, different product -- a hard error above, not a warning
            if prefix_a.startswith(prefix_b) or prefix_b.startswith(prefix_a):
                warnings.append(
                    f"model_families: pattern {pa!r} ({prod_a}) and {pb!r} ({prod_b}) overlap "
                    "-- the longest matching pattern wins (docs/reference/identity.md)"
                )
    return warnings


# The key that names one unit of per-language evidence (R-2026-11-01-c), in sort order.
COVERAGE_KEY = ("language", "task", "component", "split")


def unresolved_capability_errors(slug: str, capability: dict, holds: dict) -> list[str]:
    """A recorded unresolved capability must be held, and must not read as an abstention.

    `capability.status: unresolved` says a person assessed the axis and the evidence supports no
    band; the payload then shows "unresolved" and leaves the row out of its category's stage. That
    is only honest while the axis is held in `sources/verification_queue.yaml` with what is
    missing, so an unresolved capability with no capability hold is refused: it would be a null
    nobody is working to settle. The schema requires the null score, the reason code and a basis
    other than `n/a`; this check adds the hold and refuses a `relative_to`, since an unresolved
    band is placed against no peer. A null with no `status` is an abstention and is not read here.
    docs/reference/capability.md, "An unresolved band", is normative.
    """
    if not isinstance(capability, dict) or "status" not in capability:
        return []
    prefix = f"score {slug!r}: capability"
    errors = []
    if "capability" not in (holds or {}):
        errors.append(
            f"{prefix} is recorded as unresolved, but sources/verification_queue.yaml holds no "
            f"capability axis for it. Add the hold that says what is missing, or record the band "
            f"the evidence supports"
        )
    if capability.get("relative_to"):
        errors.append(
            f"{prefix} is recorded as unresolved, but places itself against "
            f"{capability['relative_to']!r}. An unresolved band has no peer spacing; move the "
            f"comparison into the hold"
        )
    return errors


def language_coverage_errors(slug: str, product: dict, capability: dict) -> list[str]:
    """Cross-file checks on `capability.language_coverage` and `capability.pivot_languages`.

    The score schema checks each entry's shape: the closed `task`, `split`, `unit` and
    `provenance` vocabularies, non-negative counts, the required fields, and that a record
    with coverage also declares its pivots. What it cannot see is the product record, the code
    list, or one entry against another, so those checks are here:

    - Every code, in an entry or in `pivot_languages`, is held to the rule `languages` is held
      to, through the same `language_codes()`, and must be a code the product's `languages`
      lists. The pivots are sorted and leave at least one target language (R-2026-11-01-b).
    - `source_language`, the code as the cited source states it, is held to the code list too,
      but not to the product's `languages`, which by definition does not list it; and it differs
      from `language`, since an equal code records no mapping.
    - A documented zero (`count` 0) carries no `provenance` and no `qualifying_count`: the
      source states there are no items, so there are none to describe. The schema requires
      `provenance` on every other entry.
    - Each (language, task, component, split) appears once, and entries are sorted by that key,
      so one record has one spelling (R-2026-11-01-c).
    - `official_eval` agrees with `split`, and a language, task and component has at most one
      official evaluation split, so dev and devtest are never added together (R-2026-11-01-d).
    - `qualifying_count` sits only on a `mixed` entry and does not exceed `count`
      (R-2026-11-03-b).
    - `subset_of` names an existing entry for the same language, task and split, which is not
      itself a subset, and which holds at least as many items in the same unit (R-2026-11-01-d).
    - Every `cites` URL is the `url` of a `capability.sources` entry, which is where the
      citation's `shows`, `accessed` and digest live and where the evidence gates read them.

    docs/reference/capability.md, "Per-language coverage", is normative.
    """
    if not isinstance(capability, dict):
        return []
    coverage = capability.get("language_coverage")
    pivots = capability.get("pivot_languages")
    coverage = coverage if isinstance(coverage, list) else None
    pivots = pivots if isinstance(pivots, list) else None
    if coverage is None and pivots is None:
        return []
    errors: list[str] = []
    prefix = f"score {slug!r}: capability"
    listed = product.get("languages")
    listed = set(listed) if isinstance(listed, list) else set()
    allowed = language_codes()

    def code_error(where: str, code: str, field: str = "language",
                   must_be_listed: bool = True) -> str | None:
        if code not in allowed:
            return (
                f"{where}: {field} {code!r} is not an ISO 639-3 code of scope individual or "
                f"macrolanguage in sources/snapshots/language-codes.tsv (two-letter codes and the "
                f"special codes mul, und, zxx are refused; a valid code new to the map is added "
                f"by `build.language_codes --sync`)"
            )
        if must_be_listed and code not in listed:
            return (
                f"{where}: language {code!r} is not in the product's `languages`. Coverage and "
                f"pivots describe a listed language; add the code to `languages` first."
            )
        return None

    for field, value in (("pivot_languages", pivots), ("language_coverage", coverage)):
        if value is not None and product.get("type") != "dataset":
            errors.append(
                f"{prefix}.{field} applies to datasets only (this is a {product.get('type')!r})"
            )

    if pivots is not None:
        where = f"{prefix}.pivot_languages"
        codes = [c for c in pivots if isinstance(c, str)]
        errors.extend(e for c in codes if (e := code_error(where, c)))
        if codes != sorted(codes):
            errors.append(f"{where}: codes must be sorted (expected {sorted(codes)})")
        if listed and listed <= set(codes):
            errors.append(
                f"{where}: every language the product lists is declared a pivot, which leaves "
                f"the set no target language. A pivot is a language the set was not built for."
            )

    if coverage is None:
        return errors
    where = f"{prefix}.language_coverage"
    cited = {s.get("url") for s in capability.get("sources") or [] if isinstance(s, dict)}
    entries = [e for e in coverage if isinstance(e, dict)]

    def key(entry: dict) -> tuple:
        return tuple(entry.get(k) for k in COVERAGE_KEY)

    def label(entry: dict) -> str:
        return "(" + ", ".join(str(v) for v in key(entry)) + ")"

    for entry in entries:
        code = entry.get("language")
        if isinstance(code, str) and (e := code_error(where, code)):
            errors.append(e)
        source_code = entry.get("source_language")
        if isinstance(source_code, str):
            if source_code == code:
                errors.append(
                    f"{where}: {label(entry)} carries source_language {source_code!r}, the same "
                    f"code as `language`. Record `source_language` only where the cited source "
                    f"states a different code."
                )
            elif e := code_error(f"{where}: {label(entry)}", source_code, "source_language",
                                 must_be_listed=False):
                errors.append(e)
        if entry.get("count") == 0:
            for field in ("provenance", "qualifying_count"):
                if field in entry:
                    errors.append(
                        f"{where}: {label(entry)} is a documented zero (count 0) and carries "
                        f"`{field}`. The source states there are no items, so there are none to "
                        f"describe; cite the source that states the absence and leave `{field}` out."
                    )
        for url in entry.get("cites") or []:
            if isinstance(url, str) and url not in cited:
                errors.append(
                    f"{where}: {label(entry)} cites {url!r}, which is not the url of any "
                    f"capability.sources entry. Cite the card or paper there, with its "
                    f"`shows` and `accessed`, and point at it from `cites`."
                )
        # A `precision` block: an approved method, two model families, real intervals and dates,
        # and citations on capability.sources (R-2026-11-02-f, -t).
        errors.extend(precision_errors(entry, f"{where}: {label(entry)}", cited=cited))
        split, official = entry.get("split"), entry.get("official_eval")
        if split == "train" and official is True:
            errors.append(
                f"{where}: {label(entry)} marks a train split as the official evaluation split. "
                f"Training examples never count toward depth."
            )
        if split == "official_eval" and official is False:
            errors.append(
                f"{where}: {label(entry)} is on the `official_eval` split, so `official_eval` "
                f"is true. Use the source's own split name if it is not the evaluation split."
            )
        # A documented zero's qualifying_count is reported above, as the zero's own error.
        if "qualifying_count" in entry and entry.get("count") != 0:
            if entry.get("provenance") != "mixed":
                errors.append(
                    f"{where}: {label(entry)} carries `qualifying_count`, which belongs only on "
                    f"a `mixed` entry. Every item of a single-provenance entry counts or none does."
                )
            count, qualifying = entry.get("count"), entry.get("qualifying_count")
            if (isinstance(count, (int, float)) and isinstance(qualifying, (int, float))
                    and qualifying > count):
                errors.append(
                    f"{where}: {label(entry)} has qualifying_count {qualifying} above its count "
                    f"{count}. The qualifying portion is part of the entry's items."
                )

    # A key with a value of the wrong type is the schema's error to report; the checks that
    # compare entries skip it rather than fail on an unhashable or unorderable value.
    entries = [e for e in entries if all(isinstance(e.get(k), str) for k in COVERAGE_KEY)]
    keys = [key(e) for e in entries]
    duplicates = sorted({k for k in keys if keys.count(k) > 1})
    if duplicates:
        errors.append(
            f"{where}: each (language, task, component, split) appears once "
            f"(repeated: {[list(k) for k in duplicates]})"
        )
    else:
        for previous, current in zip(entries, entries[1:]):
            if key(current) < key(previous):
                errors.append(
                    f"{where}: entries must be sorted by (language, task, component, split); "
                    f"{label(current)} comes before {label(previous)}"
                )
                break

    # A repeated key is reported above; it is one split, not two official ones.
    official: dict[tuple, list[str]] = {}
    for entry in entries:
        splits = official.setdefault(key(entry)[:3], [])
        if entry.get("official_eval") is True and entry["split"] not in splits:
            splits.append(entry["split"])
    for group, splits in official.items():
        if len(splits) > 1:
            errors.append(
                f"{where}: ({', '.join(group)}) marks {len(splits)} splits as the "
                f"official evaluation split ({', '.join(splits)}). Only the split the benchmark "
                f"evaluates on counts, so splits are never added together."
            )

    by_key = {key(e): e for e in entries}
    for entry in entries:
        parent_component = entry.get("subset_of")
        if not isinstance(parent_component, str):
            continue
        if parent_component == entry.get("component"):
            errors.append(f"{where}: {label(entry)} names its own component in `subset_of`")
            continue
        language, task, _, split = key(entry)
        parent = by_key.get((language, task, parent_component, split))
        if parent is None:
            errors.append(
                f"{where}: {label(entry)} is a subset of {parent_component!r}, but the record has "
                f"no entry ({language}, {task}, {parent_component}, {split}). A subset names an "
                f"entry for the same language, task and split."
            )
            continue
        if "subset_of" in parent:
            errors.append(
                f"{where}: {label(entry)} is a subset of {label(parent)}, which is itself a "
                f"subset. Name the largest set the items are drawn from."
            )
        if parent.get("unit") != entry.get("unit"):
            errors.append(
                f"{where}: {label(entry)} counts {entry.get('unit')!r} but {label(parent)}, the "
                f"set it is drawn from, counts {parent.get('unit')!r}. A subset is counted in "
                f"the unit of the set that contains it."
            )
        elif (isinstance(entry.get("count"), (int, float))
              and isinstance(parent.get("count"), (int, float))
              and entry["count"] > parent["count"]):
            errors.append(
                f"{where}: {label(entry)} holds {entry['count']} {entry.get('unit')}, more than "
                f"the {parent['count']} of {label(parent)}, the set it is drawn from."
            )
    return errors


def uncategorized_warnings(prods: dict, cats: dict) -> list[str]:
    """Products on no category's roster. Once `data/` holds the products that is allowed, but it
    keeps a product off the map, so each one is named in case its category was forgotten."""
    placed = {slug for cat in cats.values() for slug in cat.get("products") or []}
    return [f"product {slug!r}: in no category, so it gets no overall score and is not published"
            for slug in sorted(prods.keys() - placed)]


if __name__ == "__main__":
    import sys
    src = load_sources(Path(__file__).resolve().parents[1])
    errs = validate_sources(src)
    for e in errs:
        print("ERROR:", e)
    warns = model_family_overlap_warnings(src.get("model_families") or {})
    warns += lineage_warnings(src.get("lineage") or {}, src.get("scores") or {})
    if src["category_optional"]:
        warns += uncategorized_warnings(src["products"], src["categories"])
    for w in warns:
        print("WARNING:", w)
    print(f"\n{len(errs)} error(s), {len(warns)} warning(s)")
    sys.exit(1 if errs else 0)
