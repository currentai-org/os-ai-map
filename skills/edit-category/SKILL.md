---
name: edit-category
description: Use when an editor wants to create a category or change an existing one's definition, strapline, axis weights, or product order in os-ai-map. For giving a category its scoring ladder, use build-rubric; for re-verifying a category's products, use refresh-category.
---

# Edit a category

Thin wrapper. The procedure lives in the workflow doc; this file does not restate it.

## Trigger
Creating a category, or changing its `description`, `strapline`, `weights`, or product order.
Not for authoring a `scoring_recipe` (that is `build-rubric`) and not for re-verifying products
(that is `refresh-category`).

## Required reading
**Read `docs/workflows/edit-category.md` and follow it.** It carries the editable fields, the
rules for placing products, the taxonomy step for a new category, and the note that there is no `litmus` field
(`category.schema.json` sets `additionalProperties: false`).

## Agent orchestration
Edit `data/categories/<slug>.yaml` surgically — never load-modify-dump. Creating a category
also touches `sources/taxonomy.yaml` (assign it to a group, which determines its arc, and a
lifecycle status). Preliminary
category seeds live in `sources/registry/<slug>.yaml`; a product joins or moves
through its own file in `data/products/` (`add-product`, `update-product`).

## Scripts to run
```bash
uv run python -m build.convert_layout generate   # data/ -> its copies in sources/, before any check
uv run python -m build.preflight --skip-tests   # every CI validate gate, ~70s
uv run python -m build.preflight                # the same plus pytest, before you push
```
`build.preflight` runs what `.github/workflows/validate.yml` runs and accounts for every step it
cannot run locally, so it does not drift the way a copied gate list does. Do not hand-assemble a
subset — that is what shipped a `check_components` failure to CI once already.

The individual gates, for re-running one after a failure:
```bash
uv run python -m build.validate            # 0 error(s)
```

## Stop and escalate
- Needs a `scoring_recipe`, or `components` values are prose not tokens → `build-rubric`.
- Changing what an axis *means* corpus-wide → `migrate-axis`.
- Never commit `build/notebook_data.json`, `notebooks/`, or the products, organizations and categories
  in `sources/`.
