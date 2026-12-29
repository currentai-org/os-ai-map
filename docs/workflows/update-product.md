# Update a product

The single door for changing a product that already exists. You should **not** need to know
the internal difference between "verify" and "refresh" before you start — describe what
changed, and this routes you.

## Use this when
Anything about an existing product needs to change. If the product does not exist yet, use
[`add-product.md`](add-product.md).

## Classify the change first

```mermaid
flowchart TD
    A["Update a product"] --> B{"What changed?"}
    B -->|Identity: name, aliases, artifacts, version bucket| C["Update the product record"]
    B -->|Description or comments only| D["Refresh product prose"]
    B -->|Score evidence or a score value| E["Re-verify the affected axes"]
    B -->|Which category or org it belongs to| F["Change its category or owner"]
    B -->|Announced an end date, still works| S["Declare an end-of-life date"]
    B -->|Service ended, no successor| X["Record that the product ended"]
    B -->|Retired / superseded by another product| R["Record a retirement alias"]
    E --> G{"One product or systemic?"}
    G -->|This one product| H["Product-scoped verification"]
    G -->|The whole category| I["Refresh the category"]
    G -->|The schema or vocabulary of an axis| J["Migrate the axis"]
```

## The routes

### Update the product record — identity, artifacts, version bucket
Edit `data/products/<first character>/<slug>.yaml` surgically (never load-modify-dump), then run
`uv run python -m build.convert_layout generate` so the checks see it. The editable fields:
`display_name`, `aliases`, `version_in_identity`, and `artifacts`, a list of `{type, url}` with the
types in `data/artifact_types.yaml` (`docs/schemas/data/product.schema.json` is authoritative). **The slug never changes** — it names the tier, and a
new release of the same tier extends this record rather than creating a new one (this is how a
version bump like "add v1.5" is handled). See [`../reference/identity.md`](../reference/identity.md).
A change to `type` is not a record edit — it can select a different openness ladder, so **escalate
it** (see the axis route below / `build-rubric`). If new artifacts change what adoption should
read, follow the axis route. Validate: `uv run python -m build.validate` and `uv run python -m
build.check_artifacts`.

### Refresh product prose — description or comments only
This is a **prose** change: it never touches scores and never writes `last_verified`. Rewrite
`description`/`comments` to [`../reference/product-copy.md`](../reference/product-copy.md) against
primary sources, strip any hardcoded star/download count, and keep the load-bearing facts.
`comments` is a footnote about the reading, or nothing; it does not end in a `Verified … via`
line (the date is `last_verified` on each axis, and the page prints it). Edit through
`build/components.py` (`set_document_field`, `drop_document_field`). Validate:
`uv run python -m build.validate` and `uv run pytest -q tests/test_product_prose.py`. A whole
category's score notes in rubric vocabulary is the `clean-corpus-prose` skill, not this route.

### Re-verify the affected axes — a score's evidence or value moved
A score change is evidence work, and it earns a date. Do **not** just edit the number.
- **Before re-reading, read the history:** `git log -p --follow sources/scores/<slug>.yaml` is
  the scoring history — what each previous pass concluded, and the digests it saw. Notes carry
  durable reasoning only; they are published verbatim in the payload, so a verification narrative
  written into one ships to the public product page. See `docs/reference/evidence-and-freshness.md`.
- **One product:** re-read its cited sources, re-derive the axis, record the evidence and a real
  `last_verified` per [`../reference/evidence-and-freshness.md`](../reference/evidence-and-freshness.md).
  If it places a capability band against a peer, the peer must be confirmed at least as recently.
- **The whole category is stale:** use [`refresh-category.md`](refresh-category.md) instead of
  doing products one at a time.
- **The schema or meaning of the axis is changing** (not this product's value, but what the axis
  records): stop and use [`migrate-axis.md`](migrate-axis.md).

### Change its category or owner
Both are fields of the product's own file. For a category, change `category` and set `display_order`
to its place in the new one. For an owner, end the old one and add the new one with their dates,
as [`../reference/data-format.md`](../reference/data-format.md#a-product) shows. See
[`edit-category.md`](edit-category.md) for the category side.

### Declare an end-of-life date — the product is ending but still works
A product with an announced end date is neither a normal record nor a retirement: it still works
and still has users, and retirement here means aliasing the slug onto a successor a withdrawal
does not have. Add `end_of_life` to `data/products/<first character>/<slug>.yaml` with the day service stops,
the page that announces it, and a quote from that page:
```yaml
end_of_life:
  date: '2026-12-31'
  source: https://perspectiveapi.com/
  shows: "'The service will remain active until December 31, 2026'"
  accessed: '2026-08-13'
```
Nothing else changes. The product keeps its category, its owner and its scores, and
the date moves no score and no category stage — if the sunset has actually moved usage, that is
the axis route below, written as an adoption level with a source. Nothing fires when the date
passes either — no gate compares the date to today. When you meet a record whose date has gone
by, check whether the service has actually stopped: if it has, take the next route (no
successor) or the retirement alias (a genuine successor); if the vendor moved the date, record
the new one.
The rule is [`../reference/identity.md`](../reference/identity.md). Validate:
```bash
uv run python -m build.validate
uv run python -m build.serialize --date ci-dry-run && uv run python -m build.check_payload
```

### Record that the product ended — the service stopped and nothing replaced it
A product whose service has stopped, with no genuine successor on the map, keeps its record, its
rosters, its scores and its evidence, and declares the ending with its own evidence (R-2026-12-14-a).
It then drops out of its category's stage and gaps, the active product counts and routine
verification, and stays in the payload flagged as ended. A vendor recommending a different kind of
product is not a successor; a genuine one is the retirement alias below instead.

1. **Read the notice.** Fetch the page that says the service is gone with
   `uv run python -m build.fetch_source`. A 401, an unreachable site, an archived repository or a
   quiet changelog is not an ending: hold the axis and stop.
2. **Find the day, or bound it.** Look for a page that dates the shutdown: the vendor's
   announcement, a status page, a changelog, a package registry's last release. If one gives the
   day, write `date`. If not, write `after` (the latest day the service is known to have still
   been offered) and/or `on_or_before` (the earliest day it is known to have stopped), and leave
   `date` out. The day you read the notice is the confirmation, not the ending: never write it
   into `date`, and do not repeat it as `on_or_before`, since `ended.confirmed` already bounds the
   ending there.
3. **Write the record** in `data/products/<first character>/<slug>.yaml`, through `build.components`
   (`add_document_field`, or `set_document_field` when the product already declares an end date):
   ```yaml
   end_of_life:
     after: '2026-09-17'          # or `date`, when a source documents the day
     source: https://pypi.org/pypi/patronus/json   # what fixes the day or the bounds
     shows: what that page says, quoted, and what each bound rests on
     accessed: '2026-12-14'
     ended:
       confirmed: '2026-12-13'   # the earliest dated read on record of the notice
       source: https://docs.patronus.ai/docs
       shows: the words on the page that say the service is gone, quoted
       accessed: '2026-12-14'    # the latest read that still says so
   ```
4. **Close its holds.** Every hold the product has in `sources/verification_queue.yaml` gets
   `settled_by: product_ended` and a reason saying the service ended and the axis stands as it
   was. Leave dated axes alone.
5. **Put the prose in the past tense** through `build.prose_edit description`: the product is
   still shown, and its description should not read as a live offering.
6. **Report the stage.** Leaving the stage can move a category. Run
   `uv run python -m build.check_corpus_diff --base origin/main` after committing; a stage or gap
   move needs the maintainer's `stage-move` label on the PR.

The rule is [`../reference/identity.md`](../reference/identity.md), "A product that has ended".
Validate:
```bash
uv run python -m build.validate
uv run python -m build.serialize --date ci-dry-run && uv run python -m build.check_payload
uv run pytest -q tests/test_verification_queue_consistency.py
```

### Record a retirement alias — the product was superseded
A slug is retired by being recorded as an **alias** on the product that replaced it, never just
deleted — `check_retirement` fails a slug that leaves the payload without a redirect. The one
exception is a record the maintainer has ruled should not be on the map (identity.md, "A record
taken off the map"). Add the
retired slug to the successor's `aliases`, and remove its product and score files. See
[`../reference/identity.md`](../reference/identity.md). Validate:
```bash
uv run python -m build.validate
uv run python -m build.serialize --date ci-dry-run   # regenerate the payload first…
uv run python -m build.check_retirement              # …or this compares two payloads that both still contain the slug and passes vacuously
```
`check_retirement` diffs the freshly serialized payload against the one committed at HEAD, so
it only sees the removal once you have re-serialized. CI does this for you (the retirement gate
in `validate.yml` runs after its serialize step), but run it locally to catch a missing alias
before you push.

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

Run the checks named by the route you took (above), plus the baseline that applies to every
change:
```bash
uv run python -m build.convert_layout generate   # first, after any edit in data/
uv run python -m build.validate            # always — 0 error(s)
# then, per route:
uv run python -m build.check_artifacts     # identity / artifacts changed
uv run python -m build.check_retirement    # a retirement alias was recorded
uv run python -m build.check_payload       # an end-of-life date or an ending was declared
uv run python -m build.check_verification  # an axis was re-dated
uv run pytest -q -n auto -m "not serial" && uv run pytest -q -m serial                           # org membership or artifacts changed
```
Never commit `build/notebook_data.json`, `notebooks/`, or the products, organizations and categories
in `sources/` (bot-owned).

The pytest line is not optional on the identity and membership routes. Handle coverage is a
ratchet over orgs-with-a-handle / orgs-with-artifacts, per platform, so **adding an artifact of a
kind its org has no handle for** — a first `huggingface_model` on a product whose org is
GitHub-only, say — raises the denominator alone and fails
`tests/test_identity_eval.py`. **Moving a product to a different org** changes which org must be
covered on every route its artifacts use: the destination needs matching handles, and removing
the source org's last artifact on a route can also lower the ratio when that org was covered.
Neither shows up in `validate` or `check_artifacts`; add any missing destination handles in
`sources/org_handles.yaml`, per
[`add-product.md`](add-product.md#files-this-changes).

## Files this changes
Whichever the route above names — never the generated `build/notebook_data.json` or `notebooks/`.

## Expected PR contents
The minimal set for the route you took, plus the evidence note if a score moved.

## Stop and escalate when
- The change is really an **axis-wide** schema or vocabulary shift → [`migrate-axis.md`](migrate-axis.md).
- The category can't ladder the new evidence → `build-rubric` skill.

## Relevant reference material
[`../reference/identity.md`](../reference/identity.md) ·
[`../reference/product-copy.md`](../reference/product-copy.md) ·
[`../reference/evidence-and-freshness.md`](../reference/evidence-and-freshness.md) ·
[`../reference/openness.md`](../reference/openness.md) ·
[`../reference/adoption.md`](../reference/adoption.md) ·
[`../reference/capability.md`](../reference/capability.md)
