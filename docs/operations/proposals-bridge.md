# The proposals bridge

Maintainer runbook. Platform producers (models, rules and, later, agents) cannot write to this
repository. They write rows to a proposals table, and `.github/workflows/proposals.yml` applies
them daily with `build/proposals.py`, gates the result, and keeps one rolling pull request per
kind of proposal (ruling R-2026-11-21-f). The rules it serves are ADR-004 (machines propose, only
a person merges, one label per bot pull request) and R-2026-11-21-e (agents may open pull
requests, never merge or set methodology).

## What a proposal is

A proposal is a request, never the change. The applier for each kind re-derives what it writes
with the repository's own tooling, so nothing in a row is copied into `data/` or `sources/`. A wrong or
stale proposal costs a fetch and nothing else, and a producer needs no write authority over the corpus.

| Kind | Handler | What it writes | Label |
|---|---|---|---|
| `redate` | `build.reverify.reverify_product` on the named product and axis | `last_verified`, and each confirmed source's `accessed`, `http_status` and `content_sha256` | `freshness` |
| `new-candidate` | `build.candidates.apply_new_candidate`, which resolves each named artifact against GitHub or Hugging Face itself | one row in `sources/registry/<category>.yaml`, and an organization file in `data/organizations/` and handle when the publishing account is new | `tail-batch` |

A `redate` proposal is limited by the same refusal the weekly re-verification applies: openness,
and capability only inside its machine lane, where a proposal dates a dependent only against a peer
already confirmed that day ("Three lanes for a capability date"). The applier takes capability peers
before the products placed against them, as the weekly run does, and the outcome table gives the
lane's reason for each axis it skipped, which the agent lane reads. An axis is stamped only where the
applier's own fetch confirms every recorded dimension (`docs/reference/evidence-and-freshness.md`,
ruling R-2026-11-21-b). The producer's `evidence` field is shown to the reviewer, labeled
untrusted, and decides nothing.

A `new-candidate` proposal names a category and the candidate's artifacts. The applier fetches
each artifact from its registry, refuses a fork, an archived repository and anything without a
stated license (R-2026-11-18-s), checks the map, the registry and the resolution ledger for it
again, derives the slug, display name, type and organization from what the registry returned, and
appends the row as text. The organization is the publishing account's declared owner in
`sources/org_handles.yaml`. An account with no declared owner gets a new `type: unknown`
organization, unless it already publishes a product or a registry row: then the candidate is not
confirmed and a person decides, so a known publisher (`docling-project`, which publishes `docling`
under `ibm`) never gets a second organization. A paper is not an identity: when the only artifact
a candidate shares with the map is an arXiv paper another product cites, it is not confirmed and a
person decides whether it is that product or a separate one (MERT-v2, an encoder described in the
YuE2 paper, is not YuE). The category is the producer's suggestion
(R-2026-11-21-c); the person who merges approves it, and the applier checks only that the
category exists.

Each proposal ends in one of four outcomes, counted apart in the pull request: **applied**, **not
confirmed** (the applier read the sources and could not confirm the claim), **already current**
(the axis was verified on or after the proposal's `observed_at`, or the artifact is already on the
map or the registry), and **rejected** (the row fails the schema, names no known product or
category, or asks for something the kind may not touch). A `redate` for an ended product, or for an
axis held in `sources/verification_queue.yaml`, is rejected without a fetch: a hold is released by
a re-read that settles its condition, which a re-date cannot do. Read as not confirmed, it was
carried and retried every day (101-billion-arabic-words, naab and wura on #1327).

State is derived, never stored. A proposal whose axis is already current applies nothing, so the
same row read on consecutive days, or after its pull request merged, is harmless.

## The table

One table holds every kind. The row shape is `docs/schemas/proposal.schema.json`; the table stores
two of its fields flat, because nested columns are awkward to write from a SQL model:

| Column | Type | Notes |
|---|---|---|
| `proposal_id` | varchar | Stable and unique. Derive it from what was observed, e.g. `redate:<slug>:<axis>:<observed_at>`, so a re-run of the producer adds nothing new |
| `kind` | varchar | A kind from the schema's enum |
| `product_slug` | varchar | `redate` only; NULL for `new-candidate` |
| `axis` | varchar | `redate` only; NULL for `new-candidate` |
| `category_slug` | varchar | `new-candidate` only; NULL for `redate` |
| `artifacts` | varchar | `new-candidate` only: a JSON object keyed by artifact kind (`github`, `huggingface_model`, `arxiv`, ...); NULL for `redate` |
| `observed_at` | date | The day the producer made the observation |
| `producer_model` | varchar | The model or rule that wrote the row |
| `producer_revision` | varchar, nullable | Its revision, so a reviewer can trace a bad row to the code that wrote it |
| `evidence` | varchar | JSON array. `redate`: `{url, outcome, content_sha256?}`, `outcome` one of `unchanged`, `verified`. `new-candidate`: `{url, source, summary, metrics?}`, what the producer saw |
| `created_at` | timestamp | The bridge reads rows created in the last seven days |

The table is `currentai.proposals.proposals`, a SQL model over its producers, one `UNION ALL`
branch per producer, each emitting the columns above. Producers are added as they are built. The
first, since revision 5 (2026-12-10), is `currentai.int_source_checks.openness_source_checks`. It runs
daily at 09:00 UTC and re-fetches the cited openness sources of a rotating batch of products that
are due for re-verification, the way `build/fetch_source.py` does. Since revision 8 it reads only
the sources a run reads, and checks each for the claims the repo checks it for, from the
`source_claims` column the registry exports (below). A source is `unchanged` when it returns its
recorded digest and no Hub record on it disagrees with its claim, and `verified` when its body
changed but every claim still confirms the way `build/reverify.py` confirms one: a Hub record's
gate, visibility and file list for a `weights` or `availability` claim (`_hub_access_verdict`), a
license API that serves one of the ids the export lists (`_spdx_verdict`), else a recorded `shows`
that still checks out (`_shows_confirms`). A product whose every source came
back `unchanged` or `verified` that day becomes one `redate` proposal. The table runs at 10:30 UTC,
after the producer and before the bridge's 11:40 UTC read. The batch size is a one-row
static model, `currentai.ops_source_checks.batch_settings`, that a platform agent rewrites at
08:30 UTC to keep openness inside the 45-day window. It started at 50 a day. On 2026-12-11 it went
to the model's cap of 150 to pay down the overdue backlog (942 products due, a seven-day cycle
instead of nineteen), and the agent holds the cap while any product is past 45 days. The agent
scales down on `not_reached` rows, transient fetches on more than a fifth of a run's sources, or a
failed run, not on the run's length: a 150-product run read every source in 77 seconds. Its
read-only mirror is `warehouse/models/proposals/proposals.sql`, and its contract, with the revision
the repository reviewed, is in `warehouse/dependencies.yaml`. Each producer has a contract and a
mirror there too, and `batch_settings`, which has no code, has a column contract
(`platform_kind: static_model`).

Expect few `redate` proposals. A product qualifies only when every cited source is byte-identical
or still shows what it was cited for, and most pages change: on the producer's first day, none of
the 50 products it checked qualified, and 26 of them missed by one source. That first batch was the
oldest 50, the products the weekly re-verification had already failed to confirm: 91 of their 106
sources carry a `shows` with no double-quoted extract, which no deterministic check can confirm on a
changed page. Across the map, 349 products cite only sources with a quoted extract, and 416 once
the license APIs count. On the second day, 29 of the 200 products checked qualified, and the first
freshness pull request (#1154) re-dated two of them. The commonest single miss was a Hugging Face
dataset API response: its body changes every day, and the `shows` recorded for it quotes too little
to confirm. The weekly
re-verification, with its agent leg for drifted sources, stays the main route for freshness; the
bridge picks up the products whose sources have not moved, sooner. Adding a producer is a platform
revision, so it is a mirror resync in the same pull request (`docs/operations/deploy-models.md`).

The producer and `build/reverify.py` confirm the same way since revision 8. Revisions 6 and 7 were
uploaded on 2026-12-11 and failed the platform's checks, so they were never released. Revision 8 was
released on 2026-12-11 and failed on its first run: it was staged before the export's
`source_claims` column was published, and a release reads its upstreams' columns as they stood
when it was staged, so the column could not be resolved. Revision 9 is the same code with one
docstring paragraph added (the platform refuses a revision whose code is unchanged), staged and
released after the column was live. **Stage a producer revision only after every upstream column
it reads is published.** Three pieces keep the two in step:

1. **The export.** `build/serialize_rubric.py` writes `source_claims` on
   `registry.product_score_sources`: per openness source, a JSON list with one entry per required
   dimension it establishes, from `source_claims.openness_source_claims`. An entry's `check` is `hub`
   (with the recorded key, value and detail), `license` (with `license_match`, the license ids the
   repo reads as the recorded one), `github` (a `source` claim on a GitHub repository record
   whose `shows` paraphrases only record fields, beside another source for `source`, with its
   `repo`; the producer does not port that check yet and reports the source `changed`) or
   `shows`. Any other GitHub repository record that carries a claim also carries a `github_facts`
   entry: a run confirms nothing from a record that contradicts its `shows`, the producer does not
   port that comparison yet, and it reports the source `changed`. An empty list means a run never
   reads the source, and the producer does not fetch it.
   A source also carries an `unestablished` entry for a required dimension that no digested source
   establishes. A run refuses such a product, the
   producer cannot read that check, and it reports the source `changed`. A source naming a recorded
   key that two dimensions read (`form_factor` for `form_factor` and `board_design` on the hardware
   ladders) establishes both, as the invariant gate counts it, and each is checked on its own. Until
   2026-12-12 it established only one, which held back 19 hardware and robotics products that the
   gate passed. The table is published by
   `registry.yml` on merge to `main`, so a change to the export goes live with its pull request.
   Exporting the resolved claims keeps the recipes and the license alias tables out of the producer.
2. **The producer.** It ports `_hub_access_verdict` and its constants, and the dataset branch of
   `_spdx_verdict`, and runs the Hub check on an unchanged body too, so an identical digest cannot
   pass a record whose fields contradict its claim. A check it does not know fails closed. Its
   top-level constants are literals, as the platform requires, so the patterns are compiled where
   they are used.
3. **The parity test.** `tests/test_producer_parity.py` loads the mirror and runs it and the repo's
   functions over shared Hub records, license responses, `shows` cases and whole products, and
   asserts the same verdicts. A change to either side fails CI until the other follows. A change to
   the producer is a new platform revision, committed only with explicit authorization naming the
   release candidate (R-2026-11-21-i), and a mirror resync in the same pull request.

Measured on 2026-12-11 over the 229 products revision 5 checked that day, with each source fetched
once: a run re-dates 39 of them. Revision 8 passes the same 39, after the `unestablished` entry
closed the one product it passed and a run refused (`berkeley-humanoid-lite`). Revision 5 passed 32:
it missed 15 that revision 8 confirms, and it passed 7 that a run refuses.
Revision 9's first production run, on 2026-12-11, checked 646 sources across 150 products: 296
unchanged, 62 verified, 286 changed and 2 transient. It passed 7 products. A run over the same 150
products, and revision 9's code run on the same bodies, pass the same 7; 583 of the 643 bodies both
sides fetched were byte-identical.
The applier re-fetches and decides with the repo's code either way, so a disagreement costs a
proposal, never a wrong date.
`created_at` is stored as `timestamp(6)`; the bridge reads it as text, so the precision does not
matter to it.

### The new-candidate producer

The second producer, since revision 6, is `currentai.int_candidates.new_candidates`. It runs daily
at 07:30 UTC, after the discovery feed (`currentai.discovery.discovery_feed`, 05:00 UTC), and
reads that feed's newest day. It keeps the repositories and Hugging Face models the feed saw for
the first time that day, that state a license, and that the map does not hold: no product
artifact, registry row or resolution-ledger ruling names them or the repository or model the feed
links them to. That is the dedup `docs/workflows/discover-candidates.md` runs before a sweep.

**Retrieval cutoff, predeclared.** Each kind is walked in descending order of its own traction
signal: up to 30 repositories with at least 100 stars, and up to 10 models with at least 10 likes.
A model whose repository name marks a weight-format conversion (GGUF, GPTQ, AWQ, EXL2, MLX, ONNX,
FP8, NVFP4, INT4, INT8 and the like) is parked as `format_conversion` and does not take a slot.
That is a retrieval scope, not an identity ruling: R-2026-11-21-d does not let a tag or a name
alone resolve a quantization to a model, so the producer does not say what a conversion copies.
The numbers are constants at the top of the model, and changing one is a platform revision and a
mirror resync.

**An LLM suggests the category.** Each judged candidate is shown to the platform LLM with the
map's categories, read live from `currentai.registry.categories`, and the products its publishing
account already has on the map. It suggests one category or none, and names the account's product
the candidate is a version of, if it is one. That is a suggestion (R-2026-11-21-c). The run spends
at most 80,000 tokens; candidates past the cap are recorded as `not_reached`.

Every row the walk reaches is written with its outcome, so the table is the batch record, and a
parked candidate keeps its reason as `discover-candidates.md` requires:

| Outcome | Meaning |
|---|---|
| `proposed` | a category was suggested and the candidate is not a variant: one proposal |
| `no_category` | no category fits, including tutorials, lists, demos and software whose purpose is not AI |
| `variant` | a version, size or edition of a product the same account already has on the map |
| `format_conversion` | a weight-format conversion, parked without a judgment |
| `unreadable` | the LLM's answer for it could not be read, even after a retry; the row's `reason` keeps the reply's finish reason and opening |
| `not_reached` | the token cap was reached first |

The feed is noisy. On 2026-12-09, after the dedup, its top repositories by stars were mostly
self-hosted software from Reddit with no AI purpose, which the LLM step is there to park as
`no_category`. The first run (2026-12-11, over the 2026-12-09 pool) reached 47 candidates: 11
`proposed`, 12 `no_category`, 1 `variant`, 7 `format_conversion` and 16 `unreadable`. The 16 were two
whole LLM batches whose replies could not be read. Since revision 5 the producer reads the answers
under whichever key the reply uses, matches identifiers loosely (`https://github.com/a/b` is `a/b`),
and retries a batch whose reply cannot be read once, as two smaller calls. Rerun with revision 5
over the same pool, every reply was read: 21 `proposed` (14 repositories, 7 models), 18
`no_category`, 1 `variant`, 7 `format_conversion` and none `unreadable`. A run in which more than
half of the judged candidates still cannot be read fails rather than writing a partial batch.

The first reviewed batch, #1151, dropped 9 of its 20 proposals. Eight were not products of their
own: four plugins of one agent harness, two agent skills, a ComfyUI node pack, and a
speculative-decoding draft model. These are the boundaries the resolution ledger records as
`agent-skill-and-plugin-content` and `adapters-and-derivative-checkpoints`, and #1151 recorded each
of the nine in the ledger, so the dedup now skips them. Since revision 6 (2026-12-11) the LLM is
told to answer "none" for an add-on that runs only inside a host application (a plugin, extension,
skill, node pack, prompt pack or configuration bundle) and for a model that only accompanies
another (a draft model, an adapter), and to name the host or the model in the reason. Such a
candidate is parked as `no_category` with that reason, not proposed.

The discovery feed and its eight inputs are contracts with read-only mirrors under
`warehouse/models/discovery/`, because the gate follows every mirror's reads up to its sources
(ADR-003). They are platform-owned: the repository records the revision it reviewed and
`check_mirror_drift` says when the platform moves on.

**From the tail to the map.** A merged `tail-batch` row is a registry row: it goes to OSO and
stays off the public scored map until it is promoted to a full record (AGENTS.md, ADR-004). A
scheduled agent task, "Gap map: add products from the tail", runs on weekdays at 18:31 UTC. It
takes up to ten tail rows in published categories, the bridge's own first, and researches each into
a head product through `docs/workflows/add-product.md`. It opens one `add-products/<date>` pull
request labeled `promotion`. While that pull request is open, each later run adds its products to
the same branch instead of opening another, and a run adds nothing once the pull request holds 100.
A person reviews and merges it.

### Deploying a producer change

The platform release order is fixed by the check, which refuses a release that reads an unreleased
model: commit the producer's dataset release, run the producer once, then stage and commit the
proposals release. Each commit is a maintainer's, or an agent's on a maintainer's authorization of
that exact candidate (R-2026-11-21-i, `docs/operations/deploy-models.md`). Merge the repository
pull request that resyncs the mirrors once both releases are committed.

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
a seven-day window and derives what was already applied from `sources/`. Its one store of its own is
the carry branch ("Proposals are carried until they are settled", below), which holds proposals,
never conclusions, and is replayed through the same appliers.

## Switching it on

1. Set the repository variable `PROPOSALS_BRIDGE` to `on`. The workflow is skipped otherwise, so
   the daily schedule costs nothing until then, and setting it back to anything else stops it.
2. Dispatch the workflow once by hand and confirm it exits cleanly with nothing to apply.

The workflow needs no new credential. It reads the table with `OSO_API_KEY`, and pushes the branch
and opens or updates the pull request with `GH_FETCH_TOKEN`, so CI runs on it. Both matter because
the branch is replaced inside a pull request that is often already open: a push by
`github-actions[bot]` to an open pull request leaves its CI waiting for approval, with no checks
shown. The checkout keeps no credential, so the token is present only in the steps that use it.
`GH_FETCH_TOKEN` must be set: the inspection reads the open pull request and its labels with it
through `gh`, so a run without it stops there, through the sentinel, before it reads, carries or
pushes anything. If the remote refuses `GH_FETCH_TOKEN` on a push (an authentication or permission
failure), the push is tried again with the workflow token, under the same lease, and the run logs a
warning; CI on that run's push then waits for a person to approve it. Any other failure, a refused
lease above all, is never retried with another token ("Every push is leased", below).

The job always checks out `main`, whatever ref a dispatch names, so what is applied, what counts as
already current and what the pull request is rebuilt from are all `main`. The asset-counters
workflow does the same.

## Running it by hand

```bash
uv run python -m build.proposals apply --kind redate --report r.json --dry-run
```

```bash
uv run python -m build.proposals apply --kind new-candidate --report r.json --dry-run
```

```bash
uv run python -m build.proposals apply --kind redate --from-file proposals.jsonl --report r.json
```

```bash
uv run python -m build.proposals summarize r.json
```

`--from-file` reads JSON Lines in the schema's nested shape, which is how to test a producer's
output before it is wired into the table. The workflow itself applies from such a file: `read`
writes the window's proposals, with any a held run carried, to `read.jsonl` first.

```bash
uv run python -m build.proposals inspect --branch proposals-carry/new-candidate
git show <sha>:carry.jsonl > carry-in.jsonl
uv run python -m build.proposals read --kind new-candidate --carry carry-in.jsonl --out read.jsonl
```

prints the carry branch's head (nothing if there is none), and writes what the next run would
apply.

```bash
git fetch origin "+refs/heads/proposals/new-candidate:refs/remotes/origin/proposals/new-candidate"
uv run python -m build.proposals review-commits --kind new-candidate \
  --base origin/main --branch origin/proposals/new-candidate
```

prints the commits that would make the next run hold the branch, and nothing if it would rebuild
it.

## The pull request

One branch per kind, `proposals/<kind>`, rebuilt from `main` on every run and pushed over the
branch the run inspected, so the open pull request always holds that day's reading and an unmerged
one is replaced rather than stacked. A run that applies nothing closes an open pull request, with that day's report as the
closing comment: a re-date that today's reading did not reproduce, or whose proposal left the
window, is not left mergeable. Both hold only while the branch carries nothing but the bridge's
own commit; a reviewed pull request is left alone (below).

The run gates the result with `build.preflight --skip-tests` and, for `redate`, `build.check_redate`,
commits it, and generates the ADR-004 review sheet with `build.check_corpus_diff --base origin/main`
against that commit. It pushes only if they all pass. The description carries the outcome counts,
the applier's own reading, the review sheet, and, collapsed and labeled untrusted, what each
producer reported. CI then runs in full on the pull request.

A `new-candidate` pull request is expected to pass CI in full. It used to fail two tests by design,
because `tests/fixtures/identity_edges_pass.json` stored the registry's tail rows and a proposal
pull request may not touch it (ADR-004 item 3); since 2026-12-18 the fixture derives those rows
from the registry when it loads, so a failure is now a real one. The review sheet of a registry-only batch lists no products, because it
tracks head products and stage moves; the rows are in the description's table.

A failed scheduled run opens a sentinel issue through `report-failure.yml` and leaves an open pull
request as it was, so read the sentinel before merging one. The bridge is not on its retry list,
because it pushes and opens pull requests.

### A reviewed pull request is held

A review is done on the pull request's branch: rows dropped, ledger entries added, rows renamed or
moved, `main` merged in. On 2026-12-16 the daily run rebuilt `proposals/new-candidate` from `main`
over such a review on #1224, and the review had to be done again. So before it applies anything,
the run reads the branch's head with `build.proposals inspect` and asks
`build.proposals review-commits` for every commit on it that is not on `main` and is not the
bridge's own. The bridge's own commit is the one the workflow makes: a single parent,
`github-actions[bot]` as author and committer, and the subject
`chore(proposals): apply <kind> proposals <date>`. Anything else counts as review, including a
merge of `main`, a commit made in the web editor, and the bridge's commit rebased by a person. A
branch the run cannot fetch or read stops the run, through the sentinel, rather than being taken
for an unreviewed one.

When there is review, the run applies nothing, pushes nothing to the pull request's branch, does
not edit the description, and does not close the pull request. It logs a `::notice::` naming the
pull request, lists the review commits, and keeps the proposals it read on the carry branch
(below). Once the reviewed pull request merges, the next run starts from `main` again and replays
them: what the review kept is on `main` and comes back **already current**, what it dropped into
the resolution ledger comes back **rejected**, and the proposals made during the hold are applied
and open a new pull request. A proposal the review dropped without settling it (no ledger entry for
a `new-candidate`, an axis left undated for a `redate`) is still on the carry, so it is applied again
if the applier's reading still confirms it, in every later batch until it is settled: record a
dropped candidate in the resolution ledger to keep it out. The common case, a branch holding only
the bridge's commit, runs exactly as before.

**To replace a reviewed pull request anyway,** add the `proposals-supersede` label to it. The next
run then treats it as unreviewed: it rebuilds the branch from `main` with the window and the carried
proposals, pushes it, rewrites the description and removes the label, or, if it applied nothing,
closes the pull request as before. The label is a one-time say-so: a review pushed after that run is
held again. Like `stage-move`, it is added by a person and is not the pull request's ADR-004 label.
The same label lets the asset-counters workflow rebuild its reviewed branch (below).

### Every push is leased

The check for review and the push are minutes apart: the run applies, gates and writes the review
sheet in between, and a review can land in that gap. So every change the run makes to a branch is
a compare-and-swap against the SHA `inspect` read before it started: `build.proposals push` runs
`git push --force-with-lease=refs/heads/<branch>:<sha>`, with an empty SHA for a branch that did
not exist, so a branch created meanwhile is not overwritten either. The server applies the lease
atomically. This covers the rebuilt branch, the close path and the carry branch:

- **A refused lease** (git reports the ref as `stale info` or `fetch first`, or the server says it
  moved during the push) means someone pushed since the inspection. The run stops with a
  `::notice::` and changes nothing: no push, no description, no comment, no close, and the carry
  branch keeps everything it read. The next run inspects again, sees the review, and holds. `push` exits 3.
- **A refused credential** (authentication failed, permission denied, a 401 or 403 before any ref
  was considered, or an empty token) moves on to the next token, under the same lease. Only this
  falls back. `push` exits 4 when every token was refused.
- **Anything else** (a protected-branch hook, a network failure) fails the run without trying
  another token. `push` exits 1.

When a run applies nothing, it deletes the branch, leased on the inspected SHA, and only then
comments on the pull request and closes it (GitHub closes a pull request whose branch is deleted,
so the close is a formality). A branch that advanced since the inspection is not deleted, and its
pull request stays open.

`tests/test_proposals.py` pushes a review into a local bare remote between the inspection and the
push, and asserts that the push, the push through the fallback token and the delete each leave the
review in place, and that a refused credential still falls back.

### Proposals are carried until they are settled

Waiting is not enough to keep a proposal: the bridge reads proposals created in the last seven
days, the table keeps fourteen, and the `new-candidate` producer proposes an artifact only on the
day the discovery feed first sees it. Delivering it once is not enough either: the pull request is
rebuilt from `main` every day, so a proposal that has left the window and is not carried drops out
of it before it merges. So every proposal the bridge reads stays on a carry branch until it is
settled.

The carry is `carry.jsonl` on the branch `proposals-carry/<kind>`: JSON Lines in the schema's
nested shape, one line per `proposal_id`, one bot commit per change, each on the last, leased like
every other push. The branch has no pull request and triggers no workflow. Every run reads the
carry with the window (`build.proposals read --carry`), and:

- **Before it changes anything,** held or not, it writes what it read, the window and the carry
  together, to the carry branch (`build.proposals carry`), leased on the SHA `inspect` read. A held
  run stops there. A run that then stops on a refused lease, or fails at a gate, has lost nothing.
  A carry lease the remote refuses fails the run: only the bridge writes the carry, one run per kind
  at a time, so it means something is wrong.
- **After it has updated or closed the pull request,** a run that was not held keeps on the carry
  only what that day's outcomes did not settle (`build.proposals retain`), leased on the SHA of its
  own first write. **Already current** (on `main`, merged with a reviewed batch or otherwise) and
  **rejected** (the schema, the handler's refusals including a held axis, a resolution-ledger ruling) are settled and
  dropped. **Applied** stays, because it is only in the open pull request until that merges, and
  **not confirmed** stays, because a registry that did not answer or a source that did not load is
  tried again. For `redate`, one proposal per product and axis is kept, the latest observed: they
  share one reading, and a confirmed later one makes every earlier one current. With nothing left,
  the carry branch is deleted, under the lease. A trim that fails keeps more than it needs, which
  the next run drops.

So a candidate first seen on day 1 and held for two weeks is applied by the first run after the
hold, again by every run while that pull request is open, and leaves the carry on the first run
after it merges, when it comes back already current. Replaying is safe because state is derived.

What the carry keeps it keeps until it is settled. A proposal that only a person can settle (a
`new-candidate` with no GitHub or Hugging Face artifact, one whose license GitHub could not
identify, one the ledger holds as unresolved, one with no free slug) stays and is reported as not
confirmed in every batch until the person does: a ledger ruling, a row added by hand, or, for a
`redate`, the axis dated or re-scored.

**To evict a carried proposal by hand,** edit the carry branch and push it. A carried proposal
that makes a gate fail (`preflight` or `check_redate` on the applied batch) fails every run of that
kind that is not held, because every run replays it, so the kind is blocked until the proposal is
evicted or settled. Settling it is better where it can be (a resolution-ledger ruling for a
candidate), because a proposal still in the read window is read and carried again:

```bash
git fetch origin "+refs/heads/proposals-carry/new-candidate:refs/remotes/origin/proposals-carry/new-candidate"
git switch -c evict-carry origin/proposals-carry/new-candidate
# delete the proposal's line from carry.jsonl (one JSON object per proposal_id)
git commit -am "Evict <proposal_id> from the new-candidate carry"
git push origin HEAD:proposals-carry/new-candidate
```

This is safe at any time. Every run reads the carry's head before it writes and leases each write
on what it read, so a run already in progress when you push has its carry write refused, fails
through the sentinel and overwrites nothing, and the next run starts from your edit. The carry
branch has no pull request and is not checked for review commits; your commit is simply the parent
of the next carry write. The same works for a reading on `proposals-carry/asset-counters` (delete
its row from `asset_counters.csv`), though one the platform still serves is captured again.

The limit is the first read. A proposal is carried only if some run read it while it was inside the
seven-day window, which a daily run does unless the bridge fails before its carry write or is
switched off for a week. A run that fails opens a sentinel; dispatch the workflow by hand with
`since_days` up to 14, the table's retention, to read back what it missed. Past fourteen days a
proposal is gone from the table: a `redate` is made again when the product's sources are next
checked and still confirm, a `new-candidate` is not. Lengthening that is a platform change, not a
bridge one: the `INTERVAL '14' DAY` in the proposals model
(`warehouse/models/proposals/proposals.sql`), a platform revision and a mirror resync
(`docs/operations/deploy-models.md`).

## The asset-counters branch

`.github/workflows/asset-counters.yml` keeps one rolling branch too, `asset-counters/pending`, with
the day's lifetime counter readings (`build/snapshot_counters.py`). It has the same protection as a
proposals branch, and neither has less than the other: a reviewed branch is held, every reading is
carried until `main` has it, and every push is leased on the exact head the run read. A change to
one workflow's protection is made to both, and the GitHub settings on both families' branches
are kept identical too (`branch-protection.md`). The protection is automated; deciding that a held
branch may be replaced is a person's call, made with the `proposals-supersede` label:

- The run reads the heads of `asset-counters/pending` and of its carry branch,
  `proposals-carry/asset-counters`, with `build.proposals inspect`. While the pending branch has an
  open pull request, it asks `build.proposals review-commits --kind asset-counters` for any commit
  other than the workflow's own (`github-actions[bot]`, subject `chore(counters): record new
  lifetime counter readings`).
- **Unreviewed**, the branch is rebuilt from `main` with the pending branch's rows, the carry's and
  the day's readings folded in by key, and pushed over the head the run read.
- **Reviewed** (a corrected or re-attributed row, a merge of `main`, any other commit), the branch
  is held: the run does not rebuild it, add to it, edit its pull request or fold it in. A held run
  captures from `main` and the carry alone.
- **Every run, held or not,** writes every reading it holds that `main` does not to
  `asset_counters.csv` on the carry branch (`snapshot_counters --delta`, then `build.proposals
  carry`), leased on the carry's inspected head, before it touches the pending branch. The platform
  keeps only its latest reading and overwrites it on the Sunday sweep, so a reading captured during
  a hold, or by a run whose push was refused, survives on the carry for as long as the hold lasts.
  The carry is one bot commit per change and is deleted, under the lease, only when `main` holds
  every reading on it. A carry lease the remote refuses fails the run.
- **The first unheld run after the merge** folds the carry in (`snapshot_counters --carry`) and
  delivers it in a new pending pull request. Folding the carry in moves each reading to the product
  that now declares its artifact, as a fresh reading is moved, and yields to `main` wherever `main`
  already holds the reading's key, so a row the review re-attributed or corrected is kept as merged
  and is no conflict. A reading the review deleted outright comes back from the carry; correct or
  re-attribute a reading rather than delete it.
- **Reviewed and labeled `proposals-supersede`**, the run rebuilds the branch from `main`, as if
  unreviewed, with the reviewed branch's rows and the carry folded in, and removes the label. It is
  the bridge's label, reused so one say-so covers every rolling bot branch.
- Every push and delete is leased on the SHA the run read, with the same exit codes. The workflow
  pushes with the checkout's workflow token, so there is no second token to fall back to.

`tests/test_proposals.py` drives these steps against a local bare remote: a reviewed branch is left
as it was while held runs carry their readings once each, the first run after the merge delivers
them, a review that lands mid-run is not overwritten and the readings stay carried, and the label
rebuilds the branch with every reading.

`tests/test_bridge_days.py` runs both workflows' own steps (`tests/bridge_harness.py`) once per
simulated day against a bare remote, with publication failing several days in a row: a pull request
that cannot be opened or edited, a branch push a protected-branch hook declines, a carry write that
is declined or whose lease is refused, a capture that fails, and a registry that answers 503, 429 or
502. After every day it checks that nothing is dropped from the carry while it is not on `main`,
that everything is delivered on the first day publication succeeds and is still in the rebuilt pull
request the day after, and that the carry empties only once the pull request merges or a proposal
is definitively rejected.

## The adoption disagreement queue's carry

The weekly adoption reconciliation keeps a third kind of carry, `proposals-carry/adoption-disagreements`,
holding the persistent disagreement queue (`adoption_disagreements.yaml`) until `main` holds the
same queue. It is written with the same `build.proposals inspect` and `build.proposals carry`, so
every write and delete is leased on the head the run read, one bot commit per change, and a refused
lease fails the run. It has no rolling branch and no review hold of its own: the queue reaches
`main` in the weekly re-dating pull request, which is a new branch each week and is never rebuilt
over a review. Edit it by hand the way a bridge carry is edited. Unlike a bridge kind, the run also
reads `main`'s copy of the file, and merges an edit that reached `main` by another route onto the
carry instead of overwriting it, or fails the queue part of the run when it cannot. What the queue
holds, how that merge works, and when the carry is deleted are in `docs/operations/deploy-evaluation.md`, "The persistent disagreement queue".
`tests/test_disagreement_queue_days.py` runs the workflow's own steps week after week against a bare
remote, with a carry write declined, a carry edited mid-run, a carry that does not parse, an entry
resolved on `main` while the carry is ahead, an edit on `main` refused, a queue that would fail its
gate, and runs that fail after the carry write.

## Adding a kind

A kind needs four things in one pull request: the value in the schema's `kind` enum, a handler in
`build.proposals.HANDLERS` that re-derives its change with existing repository tooling, an ADR-004
label in `KIND_LABELS`, and the kind in the workflow's matrix. `tests/test_proposals.py` fails when
the enum, the handlers and the labels disagree.
