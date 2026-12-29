"""Shared scoring ladders, and how a category inherits one.

A category's `scoring_recipe` may either spell out its own `openness` block or point at a
shared ladder in `methods/gap_map_v1/rubrics/<name>.yaml` with `extends: <name>`. `extends` can also be
a mapping of product type to ladder name, for a category whose products do not all climb the
same ladder — `safeguards` holds guardrail models and guardrail software, so it declares
`extends: {model: model, software: software}` rather than a single name. The key `"*"` means
one ladder covers every type; `resolve_recipe_variants` returns that as its only entry when
`extends` is a plain string, so callers do not need to branch on which form a category used.
`recipe_for(variants, product_type)` then picks the recipe that governs one product, reading
its `type:` field from `sources/products/<slug>.yaml` (see `load_product_types`), and reports
why when no ladder in the mapping covers that type.

## Why this exists

The two model categories were ported by copying the ladder. The copies drifted immediately:
identical tiers and identical ordering, differing only in which licenses each happened to
list, and one of them silently missing a `reads` key. Ten software categories ask the same
two questions of the same four license tiers, so ten copies would have been ten chances for
the same drift, in the layer of the map that is hardest to eyeball.

Inheritance also puts the license-to-tier mapping in ONE place, which is where it belongs:
whether AGPL is `osi` is a fact about AGPL, not about telemetry versus deployment.

## Merge rules, deliberately boring

  * The shared file supplies `openness` entirely.
  * A category's own keys — `derived_from`, `deferred`, `note`, `version` — stay its own.
    They are per-category by nature: `derived_from` records what was verified when, and
    `deferred` names products that category has excluded.
  * If a category also declares `openness`, its top-level keys REPLACE the shared ones
    rather than merging into them. Partial merging of a formula is how you get a rule
    order nobody can predict from reading either file.

An `extends` naming a file that does not exist is an error, not a silent fallback: a
category that inherits nothing would otherwise score nothing and report success.
"""

from __future__ import annotations

from pathlib import Path

import yaml


RUBRICS = "methods/gap_map_v1/rubrics"


def rubrics_dir(root: Path) -> Path:
    """Where `root` keeps the shared ladders. A commit from before they moved has them in
    `sources/rubrics/`, and the review sheet builds the base of a pull request with today's code."""
    current = root / RUBRICS
    return current if current.is_dir() else root / "sources" / "rubrics"


def load_shared(root: Path) -> dict[str, dict]:
    """Every shared ladder, keyed by filename stem."""
    directory = rubrics_dir(root)
    if not directory.is_dir():
        return {}
    return {p.stem: yaml.safe_load(p.read_text()) or {} for p in sorted(directory.glob("*.yaml"))}


def resolve_recipe(category: dict, shared: dict[str, dict]) -> tuple[dict | None, list[str]]:
    """(recipe with `extends` expanded, errors). None when the category declares none."""
    recipe = category.get("scoring_recipe")
    if not recipe:
        return None, []

    base_name = recipe.get("extends")
    if isinstance(base_name, dict):
        return None, [
            "scoring_recipe extends per product type; call resolve_recipe_variants "
            "and select with recipe_for"
        ]
    if not base_name:
        return recipe, []

    base = shared.get(base_name)
    if base is None:
        return None, [
            f"scoring_recipe extends {base_name!r}, which is not a file in methods/gap_map_v1/rubrics/ "
            f"(have: {', '.join(sorted(shared)) or 'none'})"
        ]

    merged = dict(base)
    merged.update({key: value for key, value in recipe.items() if key != "extends"})
    merged["extends"] = base_name
    return merged, []


def resolve_recipe_variants(
    category: dict, shared: dict[str, dict]
) -> tuple[dict[str, dict], list[str]]:
    """({product type: resolved recipe}, errors). The key "*" covers every type.

    `extends` is a string for a uniform category and a mapping of product type ->
    ladder name for a mixed one (`safeguards` holds guardrail models and software
    libraries, which climb different ladders). The category's own keys merge into
    every variant under the same whole-key-replace rule as `resolve_recipe`.
    """
    recipe = category.get("scoring_recipe")
    if not recipe:
        return {}, []
    base_name = recipe.get("extends")
    if not isinstance(base_name, dict):
        resolved, errors = resolve_recipe(category, shared)
        return ({"*": resolved} if resolved else {}), errors

    variants: dict[str, dict] = {}
    errors: list[str] = []
    for product_type, ladder_name in sorted(base_name.items()):
        base = shared.get(ladder_name)
        if base is None:
            errors.append(
                f"scoring_recipe extends {ladder_name!r} for type {product_type!r}, "
                f"which is not a file in methods/gap_map_v1/rubrics/ "
                f"(have: {', '.join(sorted(shared)) or 'none'})"
            )
            continue
        merged = dict(base)
        merged.update({key: value for key, value in recipe.items() if key != "extends"})
        merged["extends"] = ladder_name
        variants[product_type] = merged
    return variants, errors


def recipe_for(variants: dict[str, dict], product_type: str) -> tuple[dict | None, str | None]:
    """The recipe governing one product, or (None, why not)."""
    if "*" in variants:
        return variants["*"], None
    if product_type in variants:
        return variants[product_type], None
    return None, (
        f"no ladder for product type {product_type!r} "
        f"(recipe covers: {', '.join(sorted(variants)) or 'nothing'})"
    )


def recipe_vocabulary(recipe: dict) -> set[str]:
    """Every dimension name a source may claim to establish, for one resolved recipe.

    Three things belong in it, and the third is the one that is easy to leave out:

      * the declared dimension names — `weights`, `source`, `core_gated`;
      * the recorded keys those dimensions `read`, since `post-training-data` and
        `core-gated` are how the evidence is actually written down and attributing to
        the recorded key is more precise than attributing to the dimension;
      * the license keys. `license_tier` is derived rather than recorded, so a source
        establishes the LICENSE, which is what `docs/reference/evidence-and-freshness.md` writes in
        its worked example. Omitting it would reject the guide's own illustration.
    """
    openness = (recipe.get("openness") or {}) if recipe else {}
    names: set[str] = set()
    for name, spec in (openness.get("dimensions") or {}).items():
        names.add(name)
        names.update((spec or {}).get("reads") or [])
    names.update(((openness.get("license_tier") or {}).get("reads")) or ["license"])
    return names


def dimension_vocabulary(categories: dict[str, dict], shared: dict[str, dict]) -> set[str]:
    """The union of every recipe's vocabulary, across every category.

    Deliberately a union rather than per-category. A source is cited by an axis, and an
    axis belongs to a product, which belongs to one category — so a per-category check
    would be tighter. It would also reject a correct `establishes: [license]` written on
    a product in one of the four categories that has no recipe yet, and those are exactly
    the products Phase 4 will re-read. The union still catches the failure this exists to
    catch, which is a typo: `licence`, `weight`, `core_gate` name nothing anywhere.
    """
    names: set[str] = set()
    for category in (categories or {}).values():
        variants, _ = resolve_recipe_variants(category or {}, shared or {})
        for recipe in variants.values():
            names |= recipe_vocabulary(recipe)
    return names


def load_product_types(root: Path) -> dict[str, str]:
    """slug -> `type` for every product file. The slug is the filename stem —
    that identity rule is enforced by validate, so it is safe to rely on here."""
    directory = root / "sources" / "products"
    if not directory.is_dir():
        return {}
    types: dict[str, str] = {}
    for path in sorted(directory.glob("*.yaml")):
        record = yaml.safe_load(path.read_text()) or {}
        types[path.stem] = str(record.get("type") or "")
    return types


def load_product_recipes(root: Path) -> dict[str, dict | None]:
    """product slug -> the resolved recipe governing it, or None when no ladder covers it.

    A product sits in exactly one category, so this is a function rather than a relation.
    `build/check_components.py` and `build/route_context.py` both need it, and deriving it
    twice is how the gate and the tool that satisfies it would come to disagree.
    """
    shared = load_shared(root)
    product_types = load_product_types(root)
    out: dict[str, dict | None] = {}
    for path in sorted((root / "sources" / "categories").glob("*.yaml")):
        category = yaml.safe_load(path.read_text()) or {}
        variants, _ = resolve_recipe_variants(category, shared)
        for product in category.get("products") or []:
            out[product], _ = recipe_for(variants, product_types.get(product, ""))
    return out
