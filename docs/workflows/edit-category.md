# Edit a category

## Use this when
You are creating a category, or changing an existing one's definition, strapline, axis
weights, or products. For giving a category its openness ladder (`scoring_recipe`),
escalate to the `build-rubric` skill — that is its own craft. For turning a preliminary category's
seed roster into published head products, use [`promote-category.md`](promote-category.md). For
re-verifying every product in a category, use [`refresh-category.md`](refresh-category.md).

## Inputs you need
- The category **slug** (`underscore_form`), and for a new one, its `display_name` and where it
  sits in the taxonomy.
- What you are changing: `description`, `strapline`, `weights.{adopt,cap}`, or which products are in it and in what order.

## Files this changes
- `data/categories/<slug>.yaml` — the category record.
- `data/products/<first character>/<slug>.yaml` — for each product that joins, leaves or moves.
- `sources/taxonomy.yaml` — only when **creating** a category (assign it to a group, which
  determines its arc) or regrouping.
- `sources/registry/<slug>.yaml` — optional signal-only seed roster for a preliminary category.

There is **no `litmus` field**. `docs/schemas/data/category.schema.json` sets `additionalProperties: false`, so
inventing one fails `validate`. The membership boundary test — why a borderline product sits
here and not next door — is prose: put it in the category's `comments`, and in the product's own
`comments` for the specific call. Category `comments` and `scoring_recipe.note` are unpublished
and read by the next editor; `strapline` is published. The rules for both, and for the `#`
comments in a shared rubric, are in [`../reference/product-copy.md`](../reference/product-copy.md),
"Unpublished prose".

## Procedure
1. **Open** `data/categories/<slug>.yaml` (or create it). Edit surgically — never
   load-modify-dump the file. Run `uv run python -m build.convert_layout generate` afterwards.
2. **Editable fields:** `display_name`, `description`, `strapline`, `weights.{adopt,cap}`,
   and `comments`. `name` is the slug; do not rename it after creation.
3. **Products:** the category file lists none. Each product names its `category` and its place in
   it, `display_order`, lowest first. To move one, change its own file. A new product comes in
   through [`add-product.md`](add-product.md).
4. **Creating a category:** also add it to an arc in `sources/taxonomy.yaml`, or `validate`
   fails with "must appear in exactly one taxonomy arc". New categories normally start as
   `{name: <slug>, status: preliminary}`. They need a definition, weights, and scoring recipe,
   but no strapline or head products yet, and are excluded from the public scored payload.
   Historical scalar entries are published categories. The arc is the Columbia openness layer;
   see [`../reference/identity.md`](../reference/identity.md) and the taxonomy schema.
5. **Seed roster:** discovery candidates belong in `sources/registry/<slug>.yaml`, not in
   `data/products/`. Registry rows carry stable identity and artifact IDs but no editorial
   scores. A slug or artifact may not duplicate a head product or another tail row.
6. **Publication:** change the taxonomy entry to `status: published` only after the category has
   a strapline and at least ten promoted, fully scored head products. Validation enforces both, and
   holds every category to the same contract whichever taxonomy spelling it uses — a scalar entry
   means published and owes a description, weights, a ladder, a strapline and ten products.
   Researching a seed roster into those products is its own job: see
   [`promote-category.md`](promote-category.md).
7. **Regrouping / reordering** happens in `sources/taxonomy.yaml` only — a category file
   carries neither `arc`, nor `group`, nor cross-category `order`. Moving a category between
   groups is moving its line; moving it between arcs is moving its line into a group in the
   other arc, since a group belongs to one arc.

## Validation

**Run `uv run python -m build.preflight` and read what it says.** It executes what CI's
`validate` workflow executes — all fifteen locally-runnable steps — and *accounts for the three
it cannot*, so there is no hand-copied gate list here to drift out of step with
`.github/workflows/validate.yml`. `--skip-tests` drops the pytest step and finishes in about
seventy seconds; run it without the flag once before you push.

It exists because a hand-assembled loop of `validate` + `check_recipe` + `check_rubric` +
`check_verification` + `pytest` looks complete and is not: it misses `check_components`,
`check_adoption --strict`, `check_instrument`, `check_routing`, `check_payload`,
`check_retirement`, the goldens check and the serializer dry-runs. Read `build/preflight.py`'s
own docstring for the promotion that discovered this the expensive way.

The individual gates below are what preflight runs, listed so a failure can be re-run alone:

```bash
uv run python -m build.convert_layout generate   # first, after any edit in data/
uv run python -m build.validate            # must print 0 error(s)
uv run pytest -q -n auto -m "not serial" && uv run pytest -q -m serial                           # the identity ratchets live here, not in the gate
```
Then serialize and render locally to preview; do not commit the generated notebook or payload.

`validate` alone is not enough the moment a **seed roster** is involved. A registry row names
its org directly, so it feeds org truth exactly as a head product's artifacts do. Seeding a
candidate from a new org, or adding the first artifact on a route its existing org has no handle
for, raises a handle-coverage denominator with nothing to match it. That drops the ratio below
its pinned baseline and fails
`tests/test_identity_eval.py`, which `validate` does not run. Register the org's accounts in
`sources/org_handles.yaml` in the same PR — see the note in
[`add-product.md`](add-product.md#files-this-changes) for the shape and for
`build.propose_org_handles`.

## Expected PR contents
The category file, plus `taxonomy.yaml` if you created or regrouped a category, and an optional
per-category registry seed. A product that joins, leaves or moves brings its own file.

## Stop and escalate when
- The category needs a **`scoring_recipe`** or its `components` values are prose rather than
  controlled tokens → escalate to the `build-rubric` skill.
- You are changing what an **axis means** rather than one category's weights → that is
  [`migrate-axis.md`](migrate-axis.md).

## Relevant reference material
[`../reference/identity.md`](../reference/identity.md) ·
[`../reference/openness.md`](../reference/openness.md) ·
`docs/schemas/data/category.schema.json` · `docs/schemas/taxonomy.schema.json`
