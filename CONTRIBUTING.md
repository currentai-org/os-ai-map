# Contributing to os-ai-map

Thanks for helping map the open source AI stack. All curation happens through pull requests
editing the YAML files in `data/` and `sources/`. CI validates every PR, so you can't break anything a
maintainer won't catch. This project is [MIT licensed](LICENSE); contributions are accepted
under the same terms.

## Quick start

```bash
uv sync
uv run python -m build.validate   # must print "0 error(s)"
```

Run `uv run python -m build.convert_layout generate` first if you edited anything in `data/`: the
checks read copies that it writes to `sources/`. Leave those copies out of your commit.

No API keys are needed to edit sources or run validation.

## The data model in one minute

One YAML file per record, four concerns plus one manifest:

| Path | What it holds |
|------|---------------|
| `data/products/<first character>/<slug>.yaml` | The product: `name` (slug), `display_name`, `type`, `category`, `display_order`, `organizations` (its owner), `artifacts`, `description`, optional `comments` |
| `sources/scores/<slug>.yaml` | Openness / adoption / capability scores. Every non-null value needs a `sources:` citation |
| `data/organizations/<first character>/<slug>.yaml` | The org. Its products name it, so it lists none |
| `data/categories/<slug>.yaml` | The category's definition and scoring rules. Its products name it, so it lists none |
| `sources/taxonomy.yaml` | Arc grouping and cross-category display order |

Machine-readable JSON Schemas live in `docs/schemas/data/` for the first, third and fourth, and in
`docs/schemas/` for the other two. Invariants (validated in CI): a product has one owner and at most
one category; it has a matching score file or says `unscored: true`; product/org slugs are kebab-case, category slugs
underscore form.

## Find your task

The procedures live in [`docs/README.md`](docs/README.md), which routes you to one workflow per
task. This file no longer restates them, so there is only one copy of each to keep true.

| I want to… | Go to |
|---|---|
| Add a new product | [`docs/workflows/add-product.md`](docs/workflows/add-product.md) |
| Change an existing product | [`docs/workflows/update-product.md`](docs/workflows/update-product.md) |
| Create or edit a category | [`docs/workflows/edit-category.md`](docs/workflows/edit-category.md) |
| Re-verify a category | [`docs/workflows/refresh-category.md`](docs/workflows/refresh-category.md) |
| Change an axis's schema or meaning | [`docs/workflows/migrate-axis.md`](docs/workflows/migrate-axis.md) |

The rules each workflow relies on — scoring ladders, adoption bands, the prose spec, how a
score earns its date — live once in [`docs/reference/`](docs/reference/).

## Suggesting without writing YAML

Open an issue instead — there are structured forms for **suggest a product**, **report an
error**, and **propose a category**. A maintainer (or an agent) turns accepted suggestions into
PRs.

A suggested product needs evidence that people beyond its maintainers use it, and it has to fit
one category. You may suggest a project you maintain: say so in the form, and suggest one project
at a time. A batch of self-nominated projects is closed together, without a review of each.

## For agent-assisted editing

If you use a coding agent, the repo ships skills that mirror these workflows: `add-product`,
`update-product`, `edit-category`, `refresh-category`, `migrate-axis`, plus the advanced
`build-rubric`, `add-data-source`, and `pyoso-analyst`. They are registered under
`.claude/skills/`. See `AGENTS.md` for the repo map.

## Touching the warehouse layout

Adding, moving or retiring a data asset means updating
[`warehouse/assets.yaml`](warehouse/assets.yaml) in the same PR — it is the **governed-asset**
inventory (one entry per governed asset, each carrying a `role`; ADR-003), and
`tests/test_assets_inventory.py` fails if a tracked model or data file is not declared there.
Direct OSO dependencies the map reads but does not own — including the read-only platform-model
mirrors — live in [`warehouse/dependencies.yaml`](warehouse/dependencies.yaml) as contracts, not
here; unrelated OSO tables are absent from the repo entirely.

Do not hand-edit `reads`, `read_by` or any count: they are derived from the tree by
`build/assets.py` and compared against the file. Regenerate instead.

`docs/architecture/data-architecture.md` is the normative document for what the namespaces
mean and which gate protects which edge. Read
`adr-002-registry-curated-catalog-discovered.md` before deciding whether something belongs
in `registry` or `catalog`.
