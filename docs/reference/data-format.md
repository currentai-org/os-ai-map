# The one-file-per-product format

How a product, an organization, a category and an override are written under `data/`. The aim is
that adding or changing a product touches that product's file and no shared list, so two pull
requests never collide on a roster.

**Edit products, organizations and categories here.** Their files in `sources/` are generated from
these ([Building from `data/`](#building-from-data)), and a pull request that edits one fails.
Scores, rubrics, candidate rows and everything else in `sources/` are still edited there. The
workflows in [`../README.md`](../README.md) say which files each task touches.

| File | Holds |
|---|---|
| `data/products/<first character>/<slug>.yaml` | One product: its owner, category, artifacts and description |
| `data/organizations/<first character>/<slug>.yaml` | One organization, without a list of products |
| `data/categories/<slug>.yaml` | One category's definition and scoring rules, without a list of products |
| `data/overrides/<product>-<axis>.yaml` | One person's exception to a score |
| `data/artifact_types.yaml` | The shared list of artifact types |

The schemas in `docs/schemas/data/` define every field. `build/data_format.py` checks the rules
that span fields and files, and the `validate` workflow runs it on every pull request. Working
examples of every case below are in `tests/fixtures/data_format/data/`.

```bash
uv run python -m build.data_format
uv run python -m build.data_format --root tests/fixtures/data_format
```

## A product

```yaml
name: relay-server
display_name: Relay Server
type: software
category: serving
display_order: 10
organizations:
- name: birch-lab
  role: owner
  end_date: '2026-03-01'
- name: acme-ai
  role: owner
  start_date: '2026-03-01'
artifacts:
- type: repo
  url: https://github.com/example-acme/relay-server
- type: package
  url: https://pypi.org/project/relay-server
tags:
- partner:serving
```

- **Organizations.** A role is `owner` or `steward`. There is one owner on any date, and exactly
  one with no `end_date`. A role holds up to its `end_date` and not on it, so a new owner starts on
  the day the previous one stops. Dates are optional until a product changes hands. Then the earlier
  owner needs an `end_date` and the new one a `start_date`. Neither can be in the future: record a change
  once it has happened.
- **Category.** One, or none. A product with no category gets no overall score and is not
  published, and `build.validate` names it in a warning. It can name a shared openness ladder in
  `openness_rules`, because it has no category to take one from.
- **Display order.** The product's place in its category, lowest first. The numbers go up in tens,
  so a product can go between two others without changing them. Equal numbers are allowed and sort
  by slug, and a product with none goes last. To add one at the end, give it ten more than the
  highest: `grep -rl '^category: <slug>$' data/products | xargs grep -h '^display_order' | sort -t' ' -k2 -n | tail -1`.
- **Scores.** They stay out of this file. A product with no score file says `unscored: true`, so
  that a lost score file is an error.
- **Old slugs** stay in `aliases`. Combining products into one means listing all their artifacts
  in the one that remains and adding the retired slugs there. An
  alias can't also be a live slug, and only one product can claim it.

## Artifacts

An artifact is something published at its own address. Each has a `type` from
`data/artifact_types.yaml` and a `url`. Where it comes from, such as GitHub or PyPI, is read from
the URL and never written.

- **A new type, or a new source for a type,** is one entry in `data/artifact_types.yaml`.
- **Homepages** are the product's own page, not just the company's domain. A product with no other
  artifact uses its homepage. A closed model's official page is a `model`.
- **Shared artifacts** are listed by every product they belong to. Each can name the
  `main_product`, and all that name one have to agree.
- **Model families** list each published model, with a `release_date` where it is known.
  `main_model` is the URL of the main current one, and it has to be in the product's own list.

A product with no artifact is an error, except for the few in `NO_ARTIFACT` in `build/data_format.py`, which
are a warning. A link that names nothing that can be measured, such as a GitHub account instead of a
repository, is a warning too.

## Overrides

An override records that a person decided a score should differ from what the rules give. It needs
a `reason` and a `review_date`. A review date that has passed is a warning. Nothing applies
overrides yet, so writing one changes no score.

## Where the older fields go

| Field in `sources/` | Place in `data/` |
|---|---|
| `github`, `pypi`, `npm`, `huggingface_model` and the other artifact fields | `artifacts`, by the `artifact_kind` in `data/artifact_types.yaml` |
| `steward` | `organizations`, with the role `steward` |
| An organization's `products` | `organizations` on each product, with the role `owner` |
| A category's `products` | `category` and `display_order` on each product |
| Every other field | The same field |

The order of an organization's `products` list has no place. It carries no meaning:
the payload sorts the list, and in the registry tables it only sets the order of the rows.
`sources/taxonomy.yaml` still decides where a category sits.

## Converting between the two

```bash
uv run python -m build.convert_layout to-data --out /tmp/new
uv run python -m build.convert_layout to-sources --root /tmp/new --out /tmp/old
```

A field that is the same in both layouts is copied as it stands, with its line breaks and YAML
comments. A field or a comment with no place in `data/` stops the run, and nothing is written.

A record already in the output that would change also stops the run. It may hold an edit that the
other layout doesn't have yet, or can't hold. `--overwrite` replaces it, so give that only when
nothing in the output is worth keeping. To bring over a product written in `sources/`, convert to an
empty directory and copy its file from there, then set its `display_order`.

Going back to `sources/`, what the older layout never had is left out and listed: past owners and
role dates, release dates, main products, tags, homepages, a closed model's page, and the other fields
that exist only in `data/`. Two current stewards stop the run, because the older layout holds one.
A category's list follows `display_order`, and an organization's is sorted by slug.

## Building from `data/`

The files in `sources/products/`, `sources/organizations/` and `sources/categories/` are generated
from `data/`, and everything that reads them works unchanged. They are generated for as long as
`data/products/` exists.

```bash
uv run python -m build.convert_layout generate          # rewrite them from data/
uv run python -m build.convert_layout generate --check  # fail if they are out of date
```

- **On your machine,** run `generate` after an edit in `data/` and before any other `build` command.
  Leave the generated files out of the commit. A pull request that contains one fails, because a
  committed roster would bring back the conflicts this format avoids.
- **In CI,** the workflows that check a pull request, publish a merge or export a release generate
  the files before they read them. After a merge, `regenerate.yml` commits them, so the copies on
  `main` can be a few minutes behind.
- **Removing a record** from `data/` removes its generated file. Nothing is removed while
  any product with a score file is missing from `data/products/`.
- **A change merged into a generated file**, from a pull request that was checked before the switch,
  stops `regenerate.yml`, which names the file. Make the change in `data/`. If `data/` is already
  right, run the workflow by hand with `discard_edits` on.
- **Commands that write a record** (`build.prose_edit`, `build.apply_attributes` and the proposals
  bridge) write to `data/`. Run `generate` after them.

### Going back to editing `sources/`

`data/` can stop being the source at any time, without losing an edit made there:

1. Run `generate` on the latest `main`, and read what it lists as `LEFT OUT`. That is what the older
   layout can't hold, and it stays only in git history.
2. Delete `data/products/`, `data/organizations/` and `data/categories/`, and commit that together
   with the generated files. CI accepts them in that pull request, because nothing generates them
   any more.
3. Revert the guides to what they said before the switch.

The build, the workflows and the commands above then use `sources/` again, with no change to code.
