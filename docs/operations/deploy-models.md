# Deploy and refresh the warehouse models (maintainer, MCP write)

Requires an OSO MCP session with write access to the `currentai` org. Editors do not run
this; see `AGENTS.md` on the read-only boundary.

There are **two families of model** in this org, and they deploy the same way but live in
different places.

| Family | Models | Where the SQL lives |
|---|---|---|
| Legacy warehouse | `entities`, `events`, `metrics`, and the legacy `scores` stack-map models | **Externalized (ADR-003)** — frozen under platform ownership and no longer in this repo. |
| Scoring chain | `evidence.product_evidence` → `scores.openness_facts` → `scores.openness_computed`, plus the `signal_*` fetchers | On the OSO platform. The models are copied **read-only** into `warehouse/models/<dataset>/` and recorded as **dependency contracts in `warehouse/dependencies.yaml`** (each with a `mirror:` block) so they are legible from the repo; the deploy script and the working copies you push from sit one level up in `currentai-org/{tools,udms}/`, outside version control. **Nothing deploys from the mirror copies.** |
| Identity graph | all seven `identity.*` models (`artifact_nodes`, `candidates`, `artifact_identity_edges`, `membership_edges`, `equivalence_edges`, `org_edges`, `digest`), plus the pool feeds `signal_hfhub.model_universe`, `signal_openrouter.models`, `signal_goodailist.repo_catalog` | On the OSO platform, same mirror-and-contract pattern as the scoring chain. `build/identity_eval.py` and `build/identity_digest.py` are the repo-side readers. |

The read-only mirror copies under `warehouse/models/<dataset>/` make the scoring models readable
without platform access. They are snapshots, not the source of truth — see each contract's `mirror:`
block in `warehouse/dependencies.yaml` for the deployed revision, hash and sync date the file
reflects. The identity dataset is mirrored the same way, under `warehouse/models/identity/`: after
any `identity.*` revision is released, resync the mirror file from the platform's released code and
update that contract's `verified_revision`, `mirror.revision`, `mirror.hash`, `mirror.local_sha256`
and `mirror.synced_at`, or the dependency gate fails on the hash. That gate only proves the file
matches its own contract; "Mirror resync" below covers the weekly check that the contract still
matches the platform, and what to do when it does not.

## The deploy mechanic: revision → stage → commit → run

The organization is versioned, so a model is released as part of a **dataset release**. The
one-model `createDataModelRelease` is refused there (`dataset-release-required`).
`build/release_dataset.py` carries steps 2 and 3. For any model whose code changed:

1. **Revision** — `createDataModelRevision` with the dataset and the new code.
2. **Stage** — open or update the dataset's pending candidate and wait for the platform's check:

   ```bash
   uv run python -m build.release_dataset stage scores --model openness_facts --model openness_computed
   ```

   It prints the candidate: the release it is based on, each model with its revision, resolved
   columns and classifications, the check result, the commit blockers, a digest, and the command
   that commits exactly that. It also writes a **stage record** under `build/release-records/`
   (git-ignored): the payload it sent and the check that ran on it. Staging releases nothing.
   `status <dataset>` prints the candidate without staging.
3. **Commit** — a maintainer reads the candidate and runs the printed command:

   ```bash
   uv run python -m build.release_dataset commit scores --candidate <id> --digest <sha256>
   ```

   The commit is refused unless that candidate is still the dataset's newest one, is open, has the
   same digest, passed its latest check, is not reported as having an out-of-date check
   (`latestCheckOutOfDate`) and has no blocker. A release cannot be withdrawn, so this
   step is run by a person on values they read, never by a schedule, and an agent commits only the
   exact candidate a maintainer authorized (ruling R-2026-11-21-i). **This is the step that gets
   forgotten.** A run without it executes the *previous* release, and the symptom is "my change
   had no effect" and not an error.
   A commit runs the dataset check again and can take minutes on a larger dataset. If the call
   times out, `commit` exits 3 without retrying. Run `status <dataset>` until the candidate reads
   `COMMITTED`; do not commit again while it is unclear. On 2026-11-22 an 18-model commit
   completed on the platform after the client had given up at 60 seconds.
4. **Run** — `createUserModelRunRequest` with the dataset ID.
5. **Prove it** — read the output table back and, for the scoring chain, run
   `build/check_parity.py`.

### What the digest covers

The digest is a SHA-256 over every release decision the platform reports for the candidate: the
release it is based on; each model's revision, who staged it (`AUTHOR` or the check's own `AUTO`
entries), its resolved output and storage schema, its model classification and every column
classification with its source; and the id of its latest check. A classification matters as much
as a revision: the `scores` migration release only passed once its removed columns were declared
`BREAKING`. Staging again always queues a new check (observed on a scratch dataset: the same
stage sent twice produced two check ids), so a candidate changed after it was reviewed has another
digest, including when the change is one the platform does not report.

The digest does **not** cover `forwardsOnly` or its defaults. The platform accepts them on a stage
and reports them nowhere, so nobody can read them off a candidate. The stage record below is the
evidence for those.

### History is released forwards-only

Ruling R-2026-11-08-s. A model whose released kind is not `FULL` or `VIEW` keeps rows that no
later run can rebuild, because the sources behind a history table report only their current
state. What enforces it, and where:

| Rule | Enforced by | When |
|---|---|---|
| Every revision of a history model is sent with `forwardsOnly`; no flag turns it off | this tool | before staging |
| A change of kind, unique key, time column or partition grain is refused | this tool | before staging |
| `--refresh` of a history model is refused, since a re-lock cannot carry `forwardsOnly` | this tool | before staging |
| A stored column the candidate removes or retypes is refused | this tool, comparing the released storage schema with the candidate's | after the check resolves the candidate: `stage` exits 1, `status` prints it, `commit` refuses |
| In the `osaimap_history` dataset, every model is incremental and keys on `observed_date`, a first release included (R-2026-11-28-g) | this tool | at `stage`, and again at `commit` |
| A history model in the candidate was sent `forwardsOnly` by the stage that was checked | this tool, from the stage record | at commit: `--stage-record` is required and must name the dataset, the candidate, its latest check and the reviewed digest, and stage exactly the revisions the candidate releases |
| An added column needs a declared default (`--added-column MODEL.COLUMN[=VALUE]`) | the platform's check | observed 2026-11-21 on a scratch dataset: the check failed without one and passed with one |

Nothing in that table waits for the platform to refuse a rebuild. Its schema says `forwardsOnly`
is rejected for a removed or retyped column, and on 2026-11-21, on a scratch dataset, it accepted
`forwardsOnly` for a unique-key model's revision that removed a column, and the check passed with
the column classified `BREAKING`. Whether the commit would have been rejected was not tested.
The tool's tests run against a fake platform, so they establish what the tool refuses and nothing
about the platform.

A history release staged any other way (the MCP tool, the web interface) has no stage record, and
this tool will not commit it. The record is written by the maintainer's own `stage` run on their machine. It
binds the commit to that run; it is not independent proof of what the platform received, which
the platform does not report.

### A dataset the platform cannot stage

On 2026-11-21, `stageDatasetRelease` returned `timeout exceeded when trying to connect` on every
attempt, about 24 seconds in, for datasets of 28 and 35 models, while datasets of ten models or
fewer staged. The likely cause, from reading the platform's code and not from its logs, is that
staging runs the whole dataset check on the API's ten-connection pool with no bound on the
per-model queries it runs at once. `scores`, the largest dataset released from here, has ten
models. If one grows past that limit, retrying from here does not get past it, and staging part of the dataset is not a way
round it (ruling R-2026-11-21-k): the first partial commit marks the whole dataset migrated while
most of its models are still on unversioned releases. The dataset is staged whole once the
platform bounds that concurrency.

`tools/deploy_udm.py` in `currentai-org/` wraps the revision, the one-model release and the run
for the scoring chain. Its release step is the call a versioned organization refuses, so release
with the tool above.

## The refresh order, which is not optional

The scoring chain does **not** cascade. Refresh the three user models in dependency order,
waiting for each:

```
evidence.product_evidence  ->  scores.openness_facts  ->  scores.openness_computed
```

Getting this wrong looks exactly like a code bug. The first run of the generalized SQL
reported three categories missing entirely; the cause was `product_evidence` sitting three
recipes stale, still holding 47 orchestration products against the repo's 36.

Two traps in the run step, both of which have cost hours:

- **Per-model refresh needs UUIDs, not names.** `createUserModelRunRequest.selectedModels`
  takes model UUIDs; passing `"openness_facts"` fails with `invalid input syntax for type
  uuid`. Without the IDs, the only path is a whole-dataset run — it works and preserves
  topological order, but pulls in unrelated `scores` models and takes minutes against seconds
  targeted.
- **Verify from the data, not the run status.** A `scores` run reports RUNNING for minutes
  after its early models have committed. Query `MAX(last_checked)` through `build/warehouse.py`,
  which forces a cache-busting nonce — without it you read the pre-materialization answer back
  out of the query-text cache.

## The schedule

This is what is **configured**, verified on the platform 2026-08-19. The workflow files are
authoritative for the gates; this table is a copy and a copy can drift, so `tests/test_schedule_doc.py`
holds it against the `cron:` lines it quotes.

| What | When (UTC) | Where the cron lives |
|---|---|---|
| `registry` static models | every push to `main` touching `data/**`, `sources/**`, `methods/**` or the code that builds them | `.github/workflows/registry.yml`, no cron |
| `os-ai-map` schema in Neon (the site's serving layer) | a `workflow_dispatch` from `main`, which `regenerate.yml` sends after each completed regeneration | `.github/workflows/registry.yml`, no cron |
| the same Neon load, merge or no merge | daily 03:17 | `.github/workflows/neon-daily.yml` |
| `neon-freshness` (fails when Neon has no publish for the day) | daily 20:17 | `.github/workflows/neon-freshness.yml` |
| the public API's snapshot (`build.publish_api`), into `osai_v0_s<day>_<id>` | daily 16:20 and 19:20 | `.github/workflows/api-daily.yml` |
| `observations` dataset (the adoption rollup the reconciliation reads) | daily 08:00 | dataset cron, timezone UTC |
| `identity` dataset | Sunday 05:30 | dataset cron, timezone UTC |
| `osaimap_history` dataset (the six history models; each adds its upstream's latest sweep under that sweep's date, R-2026-12-31-a) | daily 08:00 | dataset cron, timezone UTC |
| `history-capture` (fails when a history model is behind its upstream's latest sweep, R-2026-11-28-d) | Sunday and Wednesday 10:00 | `.github/workflows/history-capture.yml`, run when the repository variable `HISTORY_CAPTURE_CHECK` is `on` |
| `evidence` dataset | Monday 03:00 | dataset cron, timezone UTC |
| `scores` dataset | Monday 04:00 | dataset cron, timezone UTC |
| `adoption-reconciliation` (re-measures every recorded adoption band against the week's observations: dates the agreements, queues the disagreements) | Monday 05:00 | `.github/workflows/adoption-reconciliation.yml` |
| `parity` gate | Monday 06:00 | `.github/workflows/parity.yml` |
| `asset-counters` (records lifetime release-asset and Docker Hub counters, one row per platform refresh; an interim until the history models are in production) | daily 06:30 | `.github/workflows/asset-counters.yml` |
| `artifacts` | Monday 07:00 | `.github/workflows/artifacts.yml` |
| `identity-eval` (replay eval against prior human decisions; fails on a floored relation) | Monday 07:30 | `.github/workflows/identity-eval.yml` |
| `freshness` report | Monday 08:00 | `.github/workflows/freshness.yml` |
| `mirror-drift` (every `mirror:` contract against the platform's latest revision) | Monday 08:30 | `.github/workflows/mirror-drift.yml` |
| `channel-authority` report | Monday 09:00 | `.github/workflows/channel-authority.yml` |
| `reverify` (re-dates openness, and capability inside its machine lane, on the oldest 150 products where evidence is unchanged; opens one PR) | Tuesday 10:00 | `.github/workflows/reverify.yml` |
| `identity-digest` (weekly review issue of low-confidence identity items) | Monday 09:00 | `.github/workflows/identity-digest.yml` |

The chain lands two hours before parity grades it, and the warehouse is at most a week behind
the repo.

**The chain is two datasets, not three model times.** An earlier version of this section gave
`openness_facts` 04:00 and `openness_computed` 05:00, which cannot be configured: both models
live in the `scores` dataset and the platform sweeps per dataset. Within a sweep they run in
dependency order anyway, so one dataset time covers both. Splitting them would mean splitting
the dataset.

**Set the cron on the dataset, and keep the models' own cron empty.** The dataset cron is when
the sweep happens (`updateDataset`); a model's cron is a THROTTLE on top of it, where `""` means
eligible on every sweep and `@manual` means never scheduled. `updateDataModelSchedule` sets that
throttle, not the sweep — reaching for it to change *when* the chain runs mints a revision and
changes nothing about the timing.

**Pin the timezone to UTC.** These ran on `America/New_York` until 2026-08-19, which moves the
real hour by one across DST while every gate that grades them is UTC-pinned. The margin is
hours, so nothing inverted, but the two clocks had no reason to differ.

**A configured cron is not an observed run, and the repo cannot tell you which you have.** Check
`triggerType` in the dataset's run history: `MANUAL` everywhere means nothing has fired on its
own, however healthy the cron field looks. Two ways that reads as a bug when it is not — a cron
set after this week's slot has passed shows `lastRunAt: null` until the next one comes round, and
`nextRunAt` is computed from the cron whether or not the scheduler ever acts on it. To settle it
in minutes rather than waiting a week, point the cron a few minutes out, watch for a run whose
`triggerType` is `SCHEDULED`, then set the real one back. Confirmed working that way on
2026-08-19: `SCHEDULED/RUNNING started=2026-08-19T18:45:18Z` against a cron set for 18:45.

## A publish is only half a refresh

Pushing the declarations is step 1, not the whole job:

```bash
# push the repo's declarations and wait for the static models to materialize
uv run python -m build.serialize_rubric && uv run python -m build.publish_registry
# load the site's tables into Neon, which is what the front end reads
uv run python -m build.publish_neon           # --check to plan without connecting
# then walk the chain above, in order, and prove it with check_parity
```

## Mirror resync, when the drift sentinel fires

`build/check_mirror_drift.py` compares every `mirror:` contract in `warehouse/dependencies.yaml`
against the platform once a week (`.github/workflows/mirror-drift.yml`, Monday 08:30 UTC). A red
run is picked up by `report-failure.yml`, which opens or comments on the `sentinel` issue —
`mirror-drift` is in that workflow's `workflow_run` list. The check exists because nothing else
could see this failure: the
dependency gate proves a mirror file matches its own contract, which stays true no matter how far
the platform has moved on, so the repo can review revision N while N+1 builds the table.

It reports five findings, and they are not the same job:

- **`revision`** — the platform's latest revision number is ahead of the contract, over
  different code. Resync.
- **`hash`** — same revision number, different hash. The number the repo pins now denotes
  different content; resync, and look at why a revision was rewritten in place. Identical code
  does not soften this: there is no new revision to record, so it is a mis-pinned `mirror.hash`
  or an in-place rewrite either way.
- **`code`** — number and hash agree and the deployed source does not match the mirror file
  below its banner. Either the mirror was hand-edited, or the hash is not a hash of the code.
- **`metadata-only`** — the platform's revision number is ahead and the deployed source is
  byte-identical to the mirror. Nothing to resync; see below.
- **`missing`** — the platform serves no model at that `model_id`. Do not resync; find out
  whether the model was deleted or recreated, because the contract's anchor is gone.

Everything but `metadata-only` exits 1. The check compares the deployed source on every
contract, not just the ones whose numbers already agree, so that a revision minted over
unchanged code is not reported as a stale mirror.

To resync one contract:

1. Read the deployed code. `GetDataModel` with the contract's `mirror.model_id` returns
   `latestRevision` — `revisionNumber`, `hash`, `code` and `createdAt`.
2. Replace the mirror file's body with that `code`, **keeping the five-line
   `PLATFORM MIRROR (read-only)` banner**. The banner is why `mirror.local_sha256` and
   `mirror.hash` are different hashes of nearly the same text, and the drift check strips it
   before comparing.
3. Update the contract: `verified_revision` and `mirror.revision` to the new revision number,
   `mirror.hash` to the platform's hash, `mirror.local_sha256` to `sha256` of the file's bytes
   **including** the banner, and `mirror.synced_at` to today. `model_id` does not change — a
   changed `model_id` is a different model, and the cross-commit gate rejects it. **If the
   contract carries `mirror.code_unchanged_from`, delete that line.** It claims the mirrored
   bytes have not moved, and a resync moves them; leaving it in fails the coherence gate. See
   "Metadata-only revisions" below.
4. If the schema file changed too, update `mirror.schema_sha256` the same way. A schema-only
   edit is still a byte change and must advance the revision.
5. Run the gates: `uv run pytest tests/test_scope_gates.py -q` for the contract's integrity,
   then `uv run python -m build.check_mirror_drift` to confirm the sentinel is green.

Resync in one commit per contract where you can. The cross-commit coherence gate reads bytes,
revision, hash and `synced_at` as one movement, and a batch that half-lands is harder to read
than several small ones.

### A recreated model, and what it was rebuilt from

`missing` means the anchor is gone, and the runbook above says to find out whether the model was
deleted or recreated before resyncing. There is a second question to ask when it was recreated,
and #586 is what it cost to skip: **which source was it rebuilt from?**

A recreation is a fresh `createDataModel` plus a revision, and whoever does it pushes from a
working copy. The working copies for the scoring chain sit in `currentai-org/{tools,udms}/`,
outside version control, so one can be arbitrarily old while the repo's mirror is current. That
is what happened to `evidence.product_evidence`: the 2026-09-13 recreation was pushed from a copy
predating the Phase 2 Unit 2 rename, and its whole diff against the mirror was five lines of the
rename running backwards. It ran, because `signal_github.repo_state` and
`signal_huggingface.hub_state` still existed then as the compatibility tables the rename left
behind, and it stamped the retired names into `source_table` on every row it emitted. Nothing
failed. Both were deleted on 2026-09-28, so a copy that old now fails at release instead of
running quietly. The only
visible symptom was the sentinel reporting the contract `missing`, which is accurate about the
anchor and says nothing about the code.

So resyncing a `missing` contract onto whatever the platform now serves can write a regression
into the repository's record. Diff the deployed code against the mirror first:

- **The mirror is behind** — resync as usual, per the five steps above.
- **The mirror is ahead, or they have diverged** — redeploy from the mirror before touching the
  contract. Refresh the working copy from `warehouse/models/<dataset>/<table>.sql` (dropping its
  five-line banner), then revision -> release -> run with
  `tools/deploy_udm.py --from-current`, which inherits schema, kind and cron and changes only the
  SQL. `--from-current` matters on a recreated model: the recreation may carry an empty declared
  schema deliberately, because that is how it escaped the determinism release lock, and passing
  the sidecar schema would re-lock it.

Then resync the contract onto the new revision, and record the whole sequence in
`mirror_migration` rather than only the new `model_id` — the next reader needs to know the
rename went backwards and came back, not just that the id moved.

### Metadata-only revisions

The platform mints a revision for edits that touch no code — a cron cleared, a description
filled in — and the mirror bytes are then identical by construction. Because the coherence gate
requires revision, hash and `synced_at` to move only when the bytes move, such a contract cannot
record the revision that is actually deployed, and the sentinel would report it forever.
`mirror.code_unchanged_from` is the escape valve, the same shape as `mirror_migration` for
`model_id`: an explicit claim, in the contract, naming the revision the code is unchanged from.

Confirm the sentinel reports the contract `metadata-only` first, then set
`mirror.code_unchanged_from` to the revision the contract currently records and advance
`verified_revision`, `mirror.revision`, `mirror.hash` (live, from `GetDataModel`) and
`mirror.synced_at`. Leave `local_sha256` and `schema_sha256` untouched. The gate accepts the
move only if the marker equals the revision committed at the merge base, the revision strictly
advances, the mirrored bytes are unchanged and `synced_at` does not regress — an offline gate
cannot verify the platform's side of the claim, so it pins the claim to a shape a reviewer can
check in one look. Setting the marker alongside changed bytes is itself a violation, which is
why the next genuine resync of the contract deletes the line (step 3 above).

A `hash` finding at an unchanged revision number is **not** this case, however well the code
matches. The marker authorizes advancing to a revision, and there is no new revision to advance
to; a contract in that state has a mis-pinned `mirror.hash` or sits on a revision the platform
rewrote in place, and both want a look rather than a marker.

**The sentinel cannot see an unreleased revision, and does not pretend to.** The platform
exposes no release marker — `GetDataModel` has no release field and `GetAssetChangelog`'s
`publishStatus` is null on every revision in this org — so the check compares against
`latestRevision`. A contract behind the latest revision is worth a look either way: either the
newer revision is released and the mirror describes code that no longer runs, or it is not
released yet and the resync is cheap now. What the check cannot do is confirm that the revision
it found is the one a run would materialize; that is the same gap as the missing
revision-versus-release assertion noted above.
The Neon step needs `NEON_DATABASE_URL` (in CI, the repository secret of that name; locally,
the value in `.env`). It loads into `os-ai-map_staging` and swaps that into `os-ai-map` in one
transaction, so it is safe to re-run and a reader never sees a half-loaded schema. The instance
is shared with the rest of the site, and the publisher refuses to run against `drizzle`,
`payload` or `public`.

**Neon is published only from `main`: by a dispatch after each regeneration, and once a day.** aipotluck.org reads the `os-ai-map`
schema live (aipotluck.org#1350), so whatever lands there reaches visitors within a minute. The
Neon tables are rendered from the committed `build/notebook_data.json`, and the payload a merge
commits is the one from before the bot regenerates it, so a push never loads Neon. The reload is
a `workflow_dispatch` from `main`:

```bash
gh workflow run registry.yml --ref main
```

`regenerate.yml` sends that dispatch itself after each run that finishes its job: when its commit
lands, and when there was nothing to commit, since a change to the Neon schema or loader can need
a reload with the payload unchanged. It sends none when it stands down for a queued run with newer
inputs, which sends its own. The bot's push cannot start `registry.yml` (a push made with
`GITHUB_TOKEN` starts no run), but a dispatch made with it does. Run the command above by hand
after a change that `regenerate.yml` does not watch.

`neon-daily.yml` runs the same load every day at 03:17 UTC, in the same queue. It waits for a
regeneration in flight, then loads whatever payload `main` holds. A failed run opens a
`sentinel: neon-daily failed` issue after one retry. A run that never starts fails nothing, so
`neon-freshness.yml` reads `publish_runs` at 20:17 UTC and opens its own issue when the day has no
publish. Until the next good load the site keeps serving the last one. To publish by hand:
`gh workflow run neon-daily.yml --ref main`.

A dispatch from any other ref serializes and checks but publishes nothing, to OSO or to Neon. To
try a change to the load from a branch, run it from a terminal into a schema of its own, which
the site never reads:

```bash
uv run python -m build.publish_neon --schema os-ai-map-<branch>
```

The name must be letters, digits, `_` and `-` only (no `/` or `.`, so sanitize the branch
name), must not end in `_staging` or `_previous`, and should stay under 54 characters so its
`_previous` form fits Postgres's 63-character identifier limit. Drop that schema and its
`_staging` / `_previous` forms when you are done.

**OSO publishing happens only on a push to `main`.** To republish the static models without a
new commit, re-run the push run that last published them (`gh run rerun <id>`). An empty commit
does not work: it changes no path in the trigger filter, so it starts no run. A dispatch, even
from `main`, leaves OSO untouched, and a push leaves Neon untouched, so re-running a push run
republishes OSO and nothing else.

**The two targets queue apart.** GitHub keeps one pending run per concurrency group and cancels
the older pending one when another queues. On 2026-10-03, with both targets in one group, a Neon
dispatch replaced #820's waiting push run and its OSO publish never happened. OSO publishes now
queue in `registry-oso-publish` and Neon loads in `registry-neon-publish`, so one can never
displace the other. Back-to-back merges still coalesce within a target, and that is harmless:
the run that survives checks out the newer commit.

**The public API has tables of its own on the same instance.** `api-daily.yml` copies the newest
complete `osai_v0` snapshot from Artio into a new schema, `osai_v0_s<day>_<id>`, and then moves one
row in `osai_v0.snapshots`, which every endpoint reads first. A failed load moves nothing, so the
last good snapshot stays live. A replaced one is dropped after 24 hours, the life of a page cursor.
The load stops short of 80% of the database's size limit, because the website shares it. The fields
each endpoint returns are built in `build/api_shape.py`. To see the newest snapshot and the room
left, without loading anything:

```bash
gh workflow run api-daily.yml --ref main -f check=true
```

To go back to an earlier snapshot, while its schema still exists, set `replaced_at` on the current
row of `osai_v0.snapshots` and clear it on the earlier one, in one transaction. The next scheduled
run loads the newest snapshot again, so disable the workflow first.

See `docs/reference/where-scores-live.md` for what the schema holds, the three dates it
carries, and what it deliberately does not have.

## The parity gate

`build/check_parity.py` compares `check_rubric`'s local verdict against
`currentai.scores.openness_computed` per product. It runs weekly in
`.github/workflows/parity.yml`, Monday 06:00 UTC, behind the models it grades — deliberately
**not** chained onto a publish, because that would compare fresh rules against a warehouse that
has not recomputed and fail for a reason that is not a drift. Because the repo does not verify
that the weekly recompute fired (see "The schedule" above), read a red parity as "check the
datasets' run history first" — it can mean the warehouse is stale rather than that a rule drifted.

**Drift fails; taxonomy lag is reported and dated.** A divergence attributable to a whole
category that exists on one side only — every product of a category the warehouse has no rows
for, or every row under a category with no file in `sources/categories/` — is the chain not
having been re-materialized since a taxonomy change, which is a maintainer action nothing in the
repo can trigger. The gate names those categories and how long they have been waiting instead of
failing on them. Past `LAG_WINDOW_DAYS` (14, two Mondays) it fails like drift: the window exists
to give a maintainer time to run the recompute, not to let the published map serve a taxonomy the
repo no longer has.

The tests are narrow on purpose. A single product missing from a category the warehouse **does**
publish is drift, not lag — that is how a roster built on the wrong table shows up, and it once
hid 36 deferrals.

So the action on a red parity is: re-materialize the scoring chain for a lag, and find out which
side is wrong for a drift.

## Related

- `docs/reference/evidence-and-freshness.md` — what the chain computes and the gates over it
- `docs/operations/publish-map.md` — serializing and publishing the notebook
- `docs/operations/deploy-signal-packages.md` — the #314 bridge, its two ordering constraints and
  the one irreversible step
- `docs/operations/refresh-data.md` — loading a fetched CSV into the warehouse as a static model
- `warehouse/assets.yaml` and `docs/architecture/data-architecture.md` — the asset inventory and the model families it covers
