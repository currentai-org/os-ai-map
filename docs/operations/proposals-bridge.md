# The proposals bridge

Maintainer runbook. Platform producers (models, rules and, later, agents) cannot write to this
repository. They write rows to a proposals table, and `.github/workflows/proposals.yml` applies
them daily with `build/proposals.py`, gates the result, and keeps one rolling pull request per
kind of proposal (ruling R-2026-11-21-f). The rules it serves are ADR-004 (machines propose, only
a person merges, one label per bot pull request) and R-2026-11-21-e (agents may open pull
requests, never merge or set methodology).

## What a proposal is

A proposal is a request, never the change. The applier for each kind re-derives what it writes
with the repository's own tooling, so nothing in a row is copied into `sources/`. A wrong or stale
proposal costs a fetch and nothing else, and a producer needs no write authority over the corpus.

| Kind | Handler | What it writes | Label |
|---|---|---|---|
| `redate` | `build.reverify.reverify_product` on the named product and axis | `last_verified`, and each confirmed source's `accessed`, `http_status` and `content_sha256` | `freshness` |

A `redate` proposal is limited to openness by the same refusal the weekly re-verification applies,
and an axis is stamped only where the applier's own fetch confirms every recorded dimension
(`docs/reference/evidence-and-freshness.md`, ruling R-2026-11-21-b). The producer's `evidence`
field is shown to the reviewer, labeled untrusted, and decides nothing.

Each proposal ends in one of four outcomes, counted apart in the pull request: **applied**, **not
confirmed** (the applier read the sources and could not confirm the claim), **already current**
(the axis was verified on or after the proposal's `observed_at`), and **rejected** (the row fails
the schema, names no known product, or asks for an axis the kind may not touch).

State is derived, never stored. A proposal whose axis is already current applies nothing, so the
same row read on consecutive days, or after its pull request merged, is harmless.

## The table

One table holds every kind. The row shape is `docs/schemas/proposal.schema.json`; the table stores
two of its fields flat, because nested columns are awkward to write from a SQL model:

| Column | Type | Notes |
|---|---|---|
| `proposal_id` | varchar | Stable and unique. Derive it from what was observed, e.g. `redate:<slug>:<axis>:<observed_at>`, so a re-run of the producer adds nothing new |
| `kind` | varchar | A kind from the schema's enum |
| `product_slug` | varchar | |
| `axis` | varchar | |
| `observed_at` | date | The day the producer made the observation |
| `producer_model` | varchar | The model or rule that wrote the row |
| `producer_revision` | varchar, nullable | Its revision, so a reviewer can trace a bad row to the code that wrote it |
| `evidence` | varchar | JSON array of `{url, outcome, content_sha256?}`, `outcome` one of `unchanged`, `verified` |
| `created_at` | timestamp | The bridge reads rows created in the last seven days |

The table is `currentai.proposals.proposals`, a SQL model over its producers, one `UNION ALL`
branch per producer, each emitting the columns above. Producers are added as they are built. The
first, since revision 5 (2026-12-10), is `currentai.int_source_checks.openness_source_checks`. It runs
daily at 09:00 UTC and re-fetches the cited openness sources of a rotating batch of products that
are due for re-verification, the way `build/fetch_source.py` does. A product whose every source came
back `unchanged` or `verified` that day becomes one `redate` proposal. The table runs at 10:30 UTC,
after the producer and before the bridge's 11:40 UTC read. The batch size is a one-row
static model, `currentai.ops_source_checks.batch_settings`, that a platform agent rewrites at
08:30 UTC to keep openness inside the 45-day window. Its
read-only mirror is `warehouse/models/proposals/proposals.sql`, and its contract, with the revision
the repository reviewed, is in `warehouse/dependencies.yaml`. Each producer has a contract and a
mirror there too, and `batch_settings`, which has no code, has a column contract
(`platform_kind: static_model`).

Expect few `redate` proposals. A product qualifies only when every cited source is byte-identical
or still shows what it was cited for, and most pages change: on the producer's first day, none of
the 50 products it checked qualified, and 26 of them missed by one source. The weekly
re-verification, with its agent leg for drifted sources, stays the main route for freshness; the
bridge picks up the products whose sources have not moved, sooner. Adding a producer is a platform
revision, so it is a mirror resync in the same pull request (`docs/operations/deploy-models.md`).
`created_at` is stored as `timestamp(6)`; the bridge reads it as text, so the precision does not
matter to it.

Keep it in its own dataset, apart from the history models.

**Schedule it after its producers.** A FULL model is materialized when it runs and does not refresh
when its inputs change, so the table shows its producers only as of its own last run. While it has
no producers it needs no schedule. The pull request that adds the first producer also gives this
model a cron that fires after that producer's, and each later producer moves it after its own if
needed.

**Keep it FULL, never incremental.** History belongs in the producers, which keep their
observations; a proposal is a conclusion recomputed from them. Rebuilt in full, the table drops a
bad producer's rows on the next run after that producer is fixed or disabled, where an incremental
model would keep them until someone deleted them by hand. The bridge needs no memory here: it reads
a seven-day window and derives what was already applied from `sources/`.

## Switching it on

1. Set the repository variable `PROPOSALS_BRIDGE` to `on`. The workflow is skipped otherwise, so
   the daily schedule costs nothing until then, and setting it back to anything else stops it.
2. Dispatch the workflow once by hand and confirm it exits cleanly with nothing to apply.

The workflow needs no new credential. It reads the table with `OSO_API_KEY` and opens the pull
request with `GH_FETCH_TOKEN`, as `reverify` does, so CI runs on it.

## Running it by hand

```bash
uv run python -m build.proposals apply --kind redate --report r.json --dry-run
uv run python -m build.proposals apply --kind redate --from-file proposals.jsonl --report r.json
uv run python -m build.proposals summarize r.json
```

`--from-file` reads JSON Lines in the schema's nested shape, which is how to test a producer's
output before it is wired into the table.

## The pull request

One branch per kind, `proposals/<kind>`, rebuilt from `main` on every run and force-pushed, so the
open pull request always holds that day's reading and an unmerged one is replaced rather than
stacked. A run that applies nothing closes an open pull request, with that day's report as the
closing comment: a re-date that today's reading did not reproduce, or whose proposal left the
window, is not left mergeable.

The run gates the result with `build.preflight --skip-tests` and `build.check_redate`, commits it,
and generates the ADR-004 review sheet with `build.check_corpus_diff --base origin/main` against
that commit. It pushes only if all three pass. The description carries the outcome counts, the
applier's own reading, the review sheet, and, collapsed and labeled untrusted, what each producer
reported. CI then runs in full on the pull request.

A failed scheduled run opens a sentinel issue through `report-failure.yml` and leaves an open pull
request as it was, so read the sentinel before merging one. The bridge is not on its retry list,
because it pushes and opens pull requests.

## Adding a kind

A kind needs four things in one pull request: the value in the schema's `kind` enum, a handler in
`build.proposals.HANDLERS` that re-derives its change with existing repository tooling, an ADR-004
label in `KIND_LABELS`, and the kind in the workflow's matrix. `tests/test_proposals.py` fails when
the enum, the handlers and the labels disagree.
