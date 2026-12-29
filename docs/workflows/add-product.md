# Add a product

## Use this when
A product belongs on the map and does not exist yet. If the product is already present and
you want to change it, use [`update-product.md`](update-product.md) instead.

If the product is **closed**, or is one surface of a vendor platform, read
[`../architecture/adr-005-closed-product-inclusion.md`](../architecture/adr-005-closed-product-inclusion.md)
first. It is guidance rather than a gate: no check below will stop you, and the reasoning it
asks for belongs in the score file.

## Inputs you need
- The **category** it belongs to (exactly one) and the **organization** that makes it.
- Its **product type** (`software`, `model`, `dataset`, `hardware`). A dataset also takes `languages` where its card or paper names them (a code the map has not used before fails validation until `uv run python -m build.language_codes --sync` confirms it on Artio, which needs an OSO API key), and a product whose governance has moved to a body other than its owner takes `steward`; both are in [`../reference/identity.md`](../reference/identity.md#country-steward-and-languages). A dataset that a suite on the map bundles names that suite in `lineage.part_of` ([`../reference/identity.md`](../reference/identity.md#suites-and-their-members)).
- Its **artifacts**: GitHub / PyPI / npm / crates / HuggingFace model or dataset / arXiv URLs. Every product needs at
  least one, so a closed product lists its official page: a `model` artifact for a closed model, a `homepage` for anything else.
- Enough **primary-source evidence** to score openness, and to say what it is.

## Files this changes
Two, or three with a new org, and all in the same PR:
1. `data/products/<first character>/<slug>.yaml` — the product record, which names its category, its
   place in it (`display_order`) and its owner. See [`../reference/data-format.md`](../reference/data-format.md).
2. `sources/scores/<slug>.yaml` — its three-axis score.
3. `data/organizations/<first character>/<org>.yaml` — only for a new org (one that is an institution sets `country` to its ISO 3166-1 alpha-2 code, and an individual leaves it unset; where no primary page states an institution's seat, add a `country: null` row with the reason to a `docs/sweeps/<sweep>/countries/` ledger, which `tests/test_org_country.py` checks — see [`../reference/identity.md`](../reference/identity.md#country-steward-and-languages)).

**And `sources/org_handles.yaml`, whenever the org is new.** The handle-coverage ratchet in
`build/identity_eval.py` counts orgs-with-a-handle over orgs-with-artifacts per platform, so a
new org whose product declares a `github` or `huggingface_*` artifact raises the denominator and
drops coverage below its pinned baseline. None of the four gates below sees it — it fails in CI,
under `validate`, as `test_the_live_corpus_is_at_or_above_the_committed_baseline`. Add one row per
`{org, platform, handle}`; `uv run python -m build.propose_org_handles --out <path>` will confirm
the `huggingface` namespace is unambiguous. The handle is the ACCOUNT name and need not match the
org slug (`fair-forward` publishes code under `datenlabor-bmz`); where it does not, say why in a
`note`. See [`../reference/identity.md`](../reference/identity.md#handles-are-ownership-evidence-not-adoption-evidence).

**One more, when the product starts life as a discovered candidate.** If a row for this slug
exists in `sources/registry/<cat>.yaml` — put there by
[`discover-candidates.md`](discover-candidates.md) — that row **comes out** in the same PR. A
slug may live in exactly one tier, so adding the head product without removing the tail row
fails `validate` with `tail slug '<slug>' already exists as a head product`. Check before you
start:

```bash
grep -rn "slug: <slug>" sources/registry/
```

`promote-category` does the same removal for a whole roster, but it applies only to
*preliminary* categories. A candidate discovered in an already-published category has no other
workflow that clears its row, so this is the only place it happens.

## Procedure
1. **Pick the slug.** Kebab-case, and it names the **tier the vendor sells**, not a version or
   size — see [`../reference/identity.md`](../reference/identity.md). Slugs are immutable.
2. **Write the product file.** For a brand-new file, `yaml.safe_dump(..., sort_keys=False,
   allow_unicode=True)` is fine. Declare `artifacts` as a list of `{type, url}`;
   `data/artifact_types.yaml` lists the types and `docs/schemas/data/product.schema.json` is the
   authoritative key list. Set `category`, `display_order` and `organizations` here: no other file
   lists the product.
3. **Verify against PRIMARY sources.** Never assert a 2025+ release from memory; confirm it
   against the vendor HF org / blog / registry. If it cannot be confirmed, mark it SKIP rather
   than guess. Read the LICENSE **body** for the OSI call (a custom copyright line makes a
   genuine MIT/Apache repo report `NOASSERTION`). Two shapes worth knowing before you hunt: a
   repository following the **REUSE convention** carries no root LICENSE at all - the texts sit in
   `LICENSES/*.txt` with a `REUSE.toml` declaring which covers what, and the API reports no license
   rather than `NOASSERTION` (`arm-compute-library`). And a **split license** states its own split
   in the body: `elasticsearch` names a default triple license and carves out `x-pack`,
   `meilisearch` reads `MIT AND BUSL-1.1` and names an Enterprise Edition. Those are `core-gated`
   evidence, not just a license question.
   **A cloud agent session reaches GitHub only for the repositories attached to it.** The API
   and github.com answer 403 for every other repository, while raw.githubusercontent.com and
   Hugging Face stay open. Do not skip a GitHub-hosted product for that, and do not stand a raw
   file in for the API record, which is the only place archived, fork and license status come
   from. `build.fetch_source` handles it: run from the command line, it sends each URL the
   session's proxy blocks to `.github/workflows/fetch-sources.yml`, waits for the run, and
   prints the runner's record with the body saved in `--body-dir`, marked `fetched_via`. Pass
   all of a product's GitHub URLs in one call, so they share one run.
4. **Write the score.** Record the openness evidence in `openness.components` and let the
   category's `scoring_recipe` decide the `(score, class)` — do not hand-assign unless the
   category defers the product. Every non-null openness/capability value needs a `sources`
   entry. Adoption may be left for the warehouse to band from artifacts. A Hugging Face model or
   dataset record cited for `weights` or `availability` is the record itself
   (`https://huggingface.co/api/models/<id>` or `https://huggingface.co/api/datasets/<id>`), or an
   `expand[]=` query on it that lists `gated`,
   `private`, `disabled` and `siblings`: a query that leaves any of them out hides what the
   freshness check reads, and the source can then only be re-dated by its `shows`. See
   [`../reference/openness.md`](../reference/openness.md), [`../reference/adoption.md`](../reference/adoption.md),
   [`../reference/capability.md`](../reference/capability.md).
5. **Attest the spine, if the batch places bands by comparison.** A capability band placed
   against a peer records `relative_to` + `relation`, and the peer will almost always have been
   confirmed before this product existed. Do not drop the comparison into prose, and do not
   re-date the peer's whole axis to get around it. Pick the two or three peers the batch compares
   against, `uv run python -m build.fetch_source <the discriminating URL>` on each, read the body,
   confirm the feature or scale claim separating the peer from the new products still reads as
   its `value` says, and write a `comparison` block per edge. One fetch serves every edge against
   that peer. The peer's own `last_verified` stays where it is — unless the read covered every
   source its capability axis cites, in which case it has been re-derived and may be dated.
   `uv run python -m build.check_refetch --product <peer>` first is cheap triage: where everything
   reproduces, the peer's recorded values are known unchanged and the read is a formality.
   That promotion carries one further condition, because a peer can be a dependent itself (#443).
   A peer may take the promoted `last_verified` only if it records no `relative_to`/`relation` at
   all, or its own edge carries a `comparison` block whose `last_attested` is on or after the date
   being claimed, or its own root's capability `last_verified` is already on or after that date.
   The test is on the edge fields, not on whether a `comparison` key is present: `verl` at
   `megatron-lm` and `pytorch` at `tensorflow` both carry bare edges, and re-dating either made it
   outrun its own root, which `check_capability` rejected. The middle clause severs the chain rather
   than pushing the obligation upstream, so the rule does not recurse.
6. **Write the org file if the org is new** — and with it `sources/org_handles.yaml`, per the note
   above. Then run `uv run python -m build.convert_layout generate`, because every check reads the
   copies it writes to `sources/`. **If the product came from a registry row, delete that row
   now** — see the note above. If it was the last row in the file, leave `products: []`
   rather than deleting the file: the file pairs with a category, not with its contents.
7. **For a batch,** generate the files with a small script, all of them new. Never load-modify-dump an existing corpus file. Re-check the one hand-authored
   thing a batch disturbs: category straplines.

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
uv run python -m build.check_recipe        # the ladder accepts the new score
uv run python -m build.check_verification  # producible pair; invariant if you dated it
uv run python -m build.check_capability    # the comparisons and their attestations hold
```

WHY THE `-n auto` FORM. The suite is CPU-bound and parallelizes: measured on 2026-09-17 over
2,120 tests, `uv run pytest -q` took 16m23s and the split form above took 6m35s on the same tree,
with the same result. The `serial` marker exists for the one test that mutates the working tree and
cannot run concurrently, which is why it gets its own pass. This is exactly what CI runs - see the
"Run tests" step in `.github/workflows/validate.yml` - and `build/preflight.py` runs CI's commands
verbatim, so `uv run python -m build.preflight` (without `--skip-tests`) already gets the fast path.
The bare `uv run pytest` these documents used to recommend was the only slow way left to do it.

Those four are necessary and not sufficient. **Run `uv run pytest -q -n auto -m "not serial" && uv run pytest -q -m serial` before opening the PR** — the
identity-eval ratchets live in the test suite, not in the gates, and a new org that skipped
`org_handles.yaml` passes all four and fails CI.

The review sheet generated by `build/check_corpus_diff` on your PR compares the committed
sources to the changes your work makes. Commit your changes before opening the PR to ensure the
sheet accurately reports which products you touched and detects any silent rewrites in untouched
products.

Preview only, never commit: `build/notebook_data.json`, `notebooks/ai-stack-map.py`, and the products,
organizations and categories in `sources/` (bot-owned).

## Expected PR contents
The files above, with the registry row removed when the product was a discovered candidate, and
nothing generated. A one-line note per product on the evidence that settled its openness score.

## Stop and escalate when
- The product needs a **new category** → do [`edit-category.md`](edit-category.md) first (and a
  new category also needs a slug added to `sources/taxonomy.yaml`).
- Its category has **no `scoring_recipe`**, or its openness evidence is prose the ladder cannot
  read → escalate to the `build-rubric` skill; do not normalize a vocabulary inline.
- A release **cannot be confirmed** against any primary source → SKIP it, do not guess.

## Relevant reference material
[`../reference/identity.md`](../reference/identity.md) ·
[`../reference/openness.md`](../reference/openness.md) ·
[`../reference/adoption.md`](../reference/adoption.md) ·
[`../reference/capability.md`](../reference/capability.md) ·
[`../reference/product-copy.md`](../reference/product-copy.md) ·
[`../reference/evidence-and-freshness.md`](../reference/evidence-and-freshness.md)
