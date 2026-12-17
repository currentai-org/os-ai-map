# Deploy the adoption evaluation tables

Maintainer runbook (OSO MCP write access). Publishes the two Phase-3 evaluation tables from the
repo-side release builders to the platform. An editor session does not run this — it builds and
tests the candidates in-repo; only a maintainer materializes them.

The tables:

- `currentai.evaluation.product_adoption_measurements` — the product-level adoption rollup
  (`build/adoption_measurements.py`).
- `currentai.evaluation.adoption_reconciliation` — the report-first reconciliation of measured
  against recorded adoption (`build/adoption_reconciliation.py`).

Both are keyed on `declaration_version_id` + `observation_snapshot_id`, and neither is a UDM: a
platform model cannot compute `declaration_version_id`, which encodes the repository git SHA and
the `sources/` content digest the warehouse has no access to. They are cut by the builder, at a
commit, over one atomic read of `observations.product_adoption_current`.

## 1. Preconditions

- The commit you are publishing from is on `main` and the worktree is clean (the builder refuses a
  dirty tree without `--allow-dirty`, because a dirty tree yields an id no commit reproduces).
- `OSO_API_KEY` and `OSO_ORG_ID` are both set (the builder reads the deployed current table via
  `pyoso`; the publisher uses the same GraphQL API as `build/publish_registry.py`). `OSO_DATASET`
  defaults to `evaluation`.
- The `evaluation` dataset may or may not exist; `build/publish_evaluation.py` creates it on the
  first real publish. Until the tables exist, both assets stay `staged` / `materialized: false` in
  `warehouse/assets.yaml`.

## 2. Dry run, then build the candidates from one live read

Validate first — this writes nothing and fails on a dirty tree or a routing/compiler error:

```bash
uv run python -m build.serialize_evaluation --check          # in-memory build, no files, no upload
```

Then build the upload artifacts:

```bash
uv run python -m build.serialize_evaluation --live      # read the deployed current table
uv run python -m build.serialize_evaluation             # the committed Phase-2 baseline
```

Either reads the observation set **once**, derives `observation_snapshot_id` and
`declaration_version_id` from that read and the working tree, and writes
`build/evaluation/product_adoption_measurements.csv` and `adoption_reconciliation.csv`. The single
read is the point: the snapshot id and both tables describe the same rows, never two reads that
straddle a refresh. The CSVs are git-ignored — they are an upload artifact, not repository state.

`--live` reads the deployed `observations.product_adoption_current` via `pyoso`, which returns
`observed_at` as an ISO-8601 string; `adoption_measurements.load_current_observations` parses it to
a `datetime` at that boundary so the strict digest (which requires a `datetime` and owns UTC
normalization) accepts it. That coercion is pinned synthetically (no network, no skips) by
`tests/test_adoption_evaluation.py::test_str_observed_at_from_pyoso_digests_identically_to_a_datetime`
and `test_load_current_observations_coerces_pyoso_iso_string`. An actual live read is the
operational check immediately below, run here rather than in the required pytest suite.

Optional assurance — confirm the deployed current table still matches the committed Phase-2 baseline
before publishing from either (they were digest-identical when the 2026-08-25 deploy was cut):

```bash
uv run python -c "from build.adoption_measurements import load_current_observations as L; \
from build.observation_snapshot import rows_from_parquet, observation_content_digest as d; \
print(d(rows_from_parquet()) == d(L()))"
```

`True` means the baseline and the deployed current table are the same content. `False` means they
have diverged — that is expected once the live table moves; publish from `--live` for the live
content, or from the baseline for the frozen Phase-2 set, and record which in the deploy note.

Sanity-check the row counts against what the builder reports over the baseline
(`uv run python -m build.adoption_measurements` and `... adoption_reconciliation`), remembering the
live counts move with the live observations.

## 3. Publish

`build/publish_evaluation.py` does the upload — it reuses `publish_registry`'s `graphql`,
`resolve_static_models`, and `upload`, and before any mutation it VALIDATES the candidates (exact
headers against the builders' `COLUMNS`, non-empty tables, constant-and-matching
`declaration_version_id` / `observation_snapshot_id` / `routing_policy_version`, unique grain, and
reconciliation covering exactly the recorded assessments). A candidate that fails is never uploaded.

```bash
uv run python -m build.publish_evaluation --plan       # validate + plan; offline, no creds, NO write
uv run python -m build.publish_evaluation --dry-run    # validate + read-only id resolution; NO mutation, NO write
uv run python -m build.publish_evaluation              # validate, upload, run, then archive
```

`--plan` and `--dry-run` write nothing. A real publish resolves (or creates) the `evaluation`
dataset and each static model, `PUT`s the CSV, and requests the load run — which is only *accepted*
synchronously. The run request is **per static model** (`createStaticModelRunRequest` takes
`datasetId` + `staticModelId`, one model per request); runs are requested **one model at a time and
awaited in turn**, because starting both loads at once would race them to create the dataset's Trino
schema on a first publish. Each request returns a **run group**, and the publisher polls that
group's exact id to a terminal state — never a model's "latest run", which could be an earlier,
unrelated success. It reuses `build/publish_registry.py`'s run-group-bound `poll_run_group` so the
two publishers cannot drift. It **waits for each load run group to reach terminal
`SUCCESS`** and **verifies the deployed row counts and column schema match the candidate** (read
back via `pyoso`, retrying while the query catalog catches up, and ignoring the loader's own
`_dlt_*` columns). A candidate column that is null in every row may be absent from the deployed
table: the loader types columns from records and drops one it never sees a value for
(`adoption_reconciliation.override_id` today). Only when every run succeeded and the deployed data
matches does it record the deployment. The artifact is **content-addressed** under
`build/evaluation/deployments/artifacts/<artifact_id>/` (the two CSVs + a receipt + `SHA256SUMS`),
written once; `artifact_id` is the SHA-256 of the file manifest, so a regenerated byte-set (e.g. a
new `evaluated_at`) is a distinct artifact and never mistaken for one already archived. The candidate
bytes are persisted **before** any create-capable platform call, and the append-only occurrence log
(not directory mtimes) decides what is live. **Any partial failure — a run that ends non-`SUCCESS`
or times out, or a deployed count/schema mismatch — returns nonzero and records no occurrence.**
Record the `dataset_id`, `model_id`, and the `artifact_id` with the deploy note.

### Durable persistence — the executable sequence

The local archive is git-ignored and per-session ephemeral, so the deployable order is
**stage → Release → publish → record** (`build/release_persistence.py`, standalone; see
`docs/operations/evaluator-version-cutover.md` §9). The stage step makes "persist before the platform
mutation" executable — it creates the content-addressed artifact with no OSO call:

```bash
AR=build/evaluation/deployments
uv run python -m build.publish_evaluation --stage-artifact --dir build/evaluation --archive-root $AR  # prints <artifact_id>
uv run python -m build.release_persistence persist --publisher evaluation --archive-root $AR --artifact-id <artifact_id>
uv run python -m build.publish_evaluation --deploy-artifact <artifact_id> --archive-root $AR           # the OSO deploy of the released bytes
uv run python -m build.release_persistence record-occurrence --publisher evaluation --archive-root $AR
```

The three modes `--stage-artifact`, `--deploy-artifact`, and `--rollback` are mutually exclusive, and
`--stage-artifact` (which writes) cannot ride `--dry-run`/`--plan`. `--deploy-artifact <artifact_id>`
deploys the EXACT staged/Released bytes — verified against their recorded hashes — so the OSO publish
is **bound to the released artifact**, not to whatever `build/evaluation/` happens to hold when the
deploy runs (a regenerated `evaluated_at` there would otherwise be a different `artifact_id`). `persist`
packages the CSV bundle + `receipt.json` + `SHA256SUMS` (provenance-gated), creates a **draft**,
uploads, verifies each remote asset's **SHA-256** (not merely its name and size) by re-downloading, and
only then publishes the tag `artifact/evaluation/<artifact_id>` — refusing to replace a completed
release, retriable on a partial upload (a retry discards only a draft this tool created for this exact
tag). `record-occurrence` re-gates the artifact for the publisher, confirms the completed Release
exists and its bytes verify, then writes the durable append-only file (stamped with its `release_tag`)
under `warehouse/deployments/occurrences/` for the reconciliation PR to commit. All three of `persist`,
`record-occurrence`, and `restore` need a `contents: write` token (`GITHUB_TOKEN`); `--stage-artifact`
and `persist --dry-run` need none.

## Rollback — re-upload the previous deployment's archived bytes

A static-model publication **replaces the table in place**; the platform exposes no prior-revision
list to re-point to, and `observations.product_adoption_current` may have changed since, so
regenerating from an old commit does **not** reproduce the previous table. Rollback therefore means
**re-uploading the exact bytes of a previous successful deployment** — which the publisher
content-addresses for you:

1. Find the `artifact_id` to roll back to (from the deploy note, the occurrence log, or the
   currently-live artifact the publisher prints before a deploy). If the container is fresh, recover
   the artifact from its GitHub Release (`artifact/evaluation/<artifact_id>`) into the archive root
   first.
2. Re-run the publisher as an **explicit rollback** — it verifies the archived bytes against their
   recorded hashes and reconstructs provenance from them before re-uploading:

   ```bash
   uv run python -m build.publish_evaluation --rollback <artifact_id> \
       --archive-root build/evaluation/deployments
   ```

3. Confirm the deployed row counts / schema match, and that the occurrence log now shows a
   `rollback` to that `artifact_id`.

The candidate CSVs under `build/evaluation/` are never the rollback record — only the
content-addressed artifact (and its durable Release) is. Nothing downstream consumes these tables yet
(Phase 4's gate is not enabled), so a rollback has no consumer to break — but do not leave a
half-loaded table marked `active` in the inventory: roll back to the prior artifact, or revert the
inventory entry to `staged`.

## 4. Reconcile the inventory with reality

Once the tables exist on the platform:

- In `warehouse/assets.yaml`, move each entry from `status: staged` / `materialized: false` to
  `active` / `materialized: true`, and record the `dataset_id`. Update `verified_at`.
- Regenerate the derived counts and DAG with `build/assets.py`, and update the staged/deployed
  counts in `docs/architecture/data-architecture.md`.

## 5. The weekly run, and how to know it fired

Publishing the tables is the maintainer's half. The repository half runs on its own:
`.github/workflows/adoption-reconciliation.yml`, Monday 05:00 UTC, builds the reconciliation from
a live read, dates every adoption axis whose route re-measured the recorded band, and writes the
disagreements to the run summary as the tier-change queue and to the persistent disagreement
queue (below). It opens one PR per run when a date moved or the persistent queue differs from
`main`'s, and exits quietly with the queue in the summary when neither did. The summary and the PR both
list every match the run did not date with its reason, such as a hold, a stored date newer than
the observation, or a route that does not sum every download channel the record sums.

It runs behind the observations it reads. `observations` sweeps Sunday 03:30 UTC, so the Monday
slot reads a table the chain recomputed the day before.

**Only a live, bound read can date anything.** The job passes `--live`, and the read is bracketed
between two control-plane lookups of `observations.product_adoption_current`'s newest
materialization: same materialization at both ends, and the rows are attributable to that
materialization's run. A read with no run behind it — the frozen baseline, or a bracket a refresh
landed inside — earns no date at all and prints `source run  NONE` with the reason. That line is
not a failure, and a week of it in a row is: it means every bracket is straddling a refresh, and
the job's slot wants moving rather than its rule relaxing.

**The run that earns the date has to be the scheduled one.** This is enforced, not trusted. The
binding carries the platform run's `triggerType` and `status`, and only `SCHEDULED` / `SUCCESS`
may date an axis; anything else declines every match, prints why, and leaves the queue as the
week's whole output. So the cadence claim cannot be made by a cron field: if the `observations`
sweep stops firing on its schedule, no date is earned, whoever runs this job and however often.

That also means a `workflow_dispatch` is safe to press. It reads the same scheduled
materialization and earns the same dates. What it cannot do is manufacture one by refreshing the
table first.

**A configured cron is still not an observed run** for this workflow's own slot, which decides
only when the queue appears, not whether a date is sound. Check the run list and read the trigger:
an entry whose event is `schedule` is the evidence that it fires, and a page showing only
`workflow_dispatch` means it has run because somebody pressed the button. The same settling trick
works — point the cron a few minutes out, watch for a scheduled entry, set the real one back.
Expect a scheduled entry to start hours after its cron; GitHub delays them under load, and the
Monday gates on this repo have been observed starting five to six hours late. The job's ordering
constraint is the Sunday platform sweep, which that delay cannot reach.

Four things to read on a green run, in this order:

1. **The queue in the run summary.** A week that re-dates nothing and queues sixty products is
   the week the queue matters most, which is why it is written whether or not a PR opens.
2. **The PR diff.** Every re-dated axis carries `derived_from`, and the same measurement appears
   under the product's slug in `sources/snapshots/observation_snapshots.yaml`, beside a
   `source_runs` entry recording that run's trigger. A date that moved without one, one that does
   not equal its `measurement_as_of`, one the ledger does not record, and one whose run the ledger
   does not show as a successful `SCHEDULED` run all fail `build/check_verification.py` before the
   PR exists, so a green PR is one where every moved date names the observation and the scheduled
   run behind it.
3. **The release gate section of the run summary** (#410, report-only). After the read, the job
   snapshots the fetcher runs (`build.snapshot_source_runs --rows-only`, which leaves the committed
   receipt alone) and `build.check_reconciliation` judges the same read against them under the
   `data-architecture.md` §4.3 conditions. It lists each dataset's authoritative scheduled fetch,
   the census by status, every row a release would be blocked on (`source_unavailable`, grouped
   by reason), and every row queued for review, one per line. An `override_required` row is
   reported for review and is never blocking: the gate checks integrity, not agreement
   ([AD-5](../architecture/data-architecture.md#ad-5-agreement-means-route-aware-reconciliation-not-equality)).
   The step is advisory and blocks nothing. A step that shows `failure` crashed or could not read
   its input; that is worth fixing, but it did not gate anything.
4. **The persistent disagreement queue section** of the summary, and the same lines in the PR
   body: how many disagreements are open by status, and each one due for a person (below).

### The persistent disagreement queue

The run summary expires and starts empty every week, so it cannot say whether a disagreement is a
week old or two months old. `build/disagreement_queue.py` keeps every disagreement the run sees in
`sources/snapshots/adoption_disagreements.yaml` instead, and the next run starts from it.

**The file.** YAML with three keys, schema `docs/schemas/adoption_disagreements.schema.json`.
`runs` lists each run that updated the queue (its platform run, when that run started, the
observation snapshot it read, the date of the read). `disagreements` holds one line per
disagreement: the product, `kind` (`tier_change` on the recorded instrument, `route_disagreement` on
another), `direction` (`up` or `down`), the recorded level and instrument, the latest measured level,
instrument, route and figure, `first_seen` and `last_seen`, `runs_seen`, `consecutive_runs`,
`due_since`, the first and last run that saw it, and `status`. A disagreement is the same one while
the product, its recorded band and instrument, the route, the route's instrument and the direction
stay the same; its measured level may move within that direction.

**Which runs count.** Only a read that could date an axis updates the queue: bound to one
materialization whose run was `SCHEDULED`, succeeded, and is recent. Any other read leaves the file
as it was, and the summary says why. A second read of the run or snapshot the queue already
records changes nothing, so dispatching the workflow again counts no week twice.
`consecutive_runs` counts weeks in a row: a counted run that measured nothing for the product sets
it to 0 and leaves the entry open, and two counted runs whose materializations started more than
ten days apart are not consecutive.

**Status.** What each disagreement waits for, under the weekly thresholds in
`docs/reference/adoption.md`:

| Status | Meaning |
|---|---|
| `watching` | a tier change below its threshold: recorded, no work item |
| `proposal_due` | a higher band on two consecutive weeks: an upgrade for a person to propose and merge |
| `investigation_due` | a lower band on eight consecutive weeks: a sustained decline for a person to investigate and decide |
| `coverage_question` | a different instrument from the recorded one: a question about measurement coverage, never evidence of decline |
| `resolved` | no longer observed; `resolution` says why and `resolved_on` when |

A due status stays until the entry resolves. A disagreement resolves as `measured_band_matched`,
`recorded_band_changed` (a person re-banded it; a new entry opens if the route still disagrees),
`superseded` (the route, its instrument or the direction changed; likewise), `product_ended` or
`no_recorded_band`. A resolved entry stays in the file with its history; nothing is ever deleted
from it.

**What it never does.** The queue is the only file the step writes. No status opens a pull
request, re-bands an axis, removes a date or releases a hold: a person acting on a `proposal_due`
or `investigation_due` entry re-reads the evidence and changes the score in a pull request of
their own (`docs/workflows/update-product.md`), and the next run resolves the entry as
`recorded_band_changed`.

**How it is carried.** Every PR that delivers the queue to `main` is a weekly re-dating PR, and
those are sometimes closed unmerged or merged late, so `main`'s copy can lag. The newest queue is
therefore kept on the branch `proposals-carry/adoption-disagreements` (one file,
`adoption_disagreements.yaml`), the same convention as the proposals bridge's carry branches
(`docs/operations/proposals-bridge.md`):

- The run reads the carry's head with `build.proposals inspect`, then decides where to start
  (`build.disagreement_queue start`). With no carry, it starts from `main`'s copy, or from nothing.
  With a carry, it starts from the carry's queue, after checking it: a carry file that is not YAML
  or fails `check` stops the queue part of the run (below) with that reason. If `main`'s copy is
  the carry's, or one the carry held earlier (a re-dating PR that merged late), `main` only lags
  and the carry is used as it is.
- If `main`'s copy is one the carry never held, someone changed it by another route: a commit on a
  re-dating PR before it merged, or a pull request of its own. The run then finds the carry version
  that records the same runs as `main`'s copy, takes what `main` changed against it field by field,
  and applies those changes to the carry's newer queue, so neither side loses anything. An entry
  that is resolved on `main` is the exception: `main`'s record of it is taken whole, because a
  resolved entry never changes once `main` has it. The carry's later sightings of it are not lost:
  their runs stay in `runs`, and a run that still sees the disagreement opens a new entry for it,
  as after any resolution. The step log lists each change it applied, and for a resolved entry
  what the carry's own record had said. It refuses, rather than drop either side, when an edit and
  the carry changed the same field of an open entry differently, when `main`'s copy removed an
  entry or changed the `runs` list, or when no carry version records the runs `main`'s copy does.
- The run then checks the queue it built, `check --base-ref origin/main` included, before it writes
  anything: a queue that would fail the gates goes nowhere.
- After the summary and before the gates and the PR, it writes the queue to the carry
  (`build.proposals carry`), leased on the head it read, so a week whose gates or PR fail loses
  nothing. A carry created from nothing first records `main`'s copy, so the carry's history always
  holds the version `main` last received. When `main` already holds exactly this queue it deletes
  the carry instead, under the same lease, and the next run starts from `main`.
- A refused lease, or a carry push the remote declines, fails the run at that step, before the
  gates and the re-dating PR, so that week's dates wait for the next run too. That is deliberate.
  Only this workflow writes the carry, one run at a time, so a refused lease means someone
  changed the carry while the run was working, and a declined push means the branch's protection
  changed. Either way the run cannot know which queue is current, and opening a PR with its own
  would put a second, competing copy in front of a reviewer. The next run starts from whatever the
  carry then holds.
- The re-dating PR commits the queue as the run left it. Closing a stale re-dating PR loses
  nothing, because the next PR carries the newer queue.
- These steps run only on `main`; a dispatch on another branch neither reads nor writes the carry.

**When the queue cannot be updated.** A carry that does not check, an edit on `main` that cannot be
merged, a queue that fails its own gate, or any other failure of the fold never holds up the dates. The run puts `main`'s copy of
the file back, leaves the carry as it was, and goes on: the summary is written, its queue section
starts `QUEUE NOT UPDATED this run` with the reason, and the re-dating PR opens with the dates
and without the queue file. The last step then fails the run, so the sentinel opens with the
reason. Fix the cause (correct the carry, or carry `main`'s edit over by hand as below) and
dispatch the workflow; the read is counted then. Dispatch it before the next scheduled
materialization: a dispatch after that reads the new week, so the failed week is never recorded,
and a streak whose next counted run starts more than ten days after its last one is not
consecutive.

**To repair a carry that every run refuses.** If the same reason comes back week after week, the
carry holds a queue the run cannot build on: for example, it was rolled back by hand and has lost a
week `main` already holds, so `check --base-ref origin/main` fails every queue built on it. Compare
the two copies first:

```bash
git fetch origin "+refs/heads/main:refs/remotes/origin/main" \
  "+refs/heads/proposals-carry/adoption-disagreements:refs/remotes/origin/proposals-carry/adoption-disagreements"
git show origin/proposals-carry/adoption-disagreements:adoption_disagreements.yaml > q.yaml
uv run python -m build.disagreement_queue check --queue q.yaml --base-ref origin/main
```

- If `main`'s copy holds everything worth keeping (every run, and every entry the carry has),
  delete the carry: `git push origin --delete proposals-carry/adoption-disagreements`. The next run
  starts from `main`'s copy and writes a new carry.
- Otherwise fix `q.yaml` until that check passes: start from `main`'s copy and add what only the
  carry recorded, keeping `runs` in order and every resolved entry as `main` has it. Then commit it
  as `adoption_disagreements.yaml` on the carry branch and push without force, as for a bridge carry.
  Either way, dispatch the workflow afterwards.

**To correct an entry by hand,** edit the carry branch and push it, as for a bridge carry. The run
reads the carry's head before it writes and leases its write on it, so a run in progress when you
push fails without overwriting you, and the next run starts from your edit. With no carry branch,
edit the file on `main` in a pull request. An edit that reaches `main` while a carry exists is
merged onto the carry by the next run, as above, but editing the carry is the direct route: it
cannot conflict with a week the carry already holds. Make the same edit on both when a re-dating PR
is open, or merge that PR first. Each run re-reads an open entry's measurement (measured level and
instrument, route, route authority, figure and its date) from the week's read, so a hand edit to
those fields lasts only until the next run that measures the product; a correction meant to stay
belongs in the route or the score, not the queue.

`build.disagreement_queue check` checks the schema, one open entry per product, a status that
follows from the entry, and dates and counts in order. It is a step of the `validate` workflow, so
of `build.preflight`, and of the weekly run's gates. With `--base-ref REF` it also checks that the
file only grew against `REF`'s copy: `REF`'s runs are the first runs here, no entry was removed,
and no resolved entry changed; deleting a file `REF` has fails too, and so does a `REF` that is
not a commit in the clone. The `validate` workflow runs that against the pull request's base, and
the weekly run against `origin/main` before it writes the carry, so a pull request that resolves a
conflict by taking an older copy of the file fails there. Locally:
`uv run python -m build.disagreement_queue check --base-ref origin/main`.

```bash
git fetch origin "+refs/heads/proposals-carry/adoption-disagreements:refs/remotes/origin/proposals-carry/adoption-disagreements"
git show origin/proposals-carry/adoption-disagreements:adoption_disagreements.yaml > q.yaml
uv run python -m build.disagreement_queue show --queue q.yaml    # what is open and what is due
uv run python -m build.disagreement_queue check --queue q.yaml
```

**The first run.** With neither a carry nor a file on `main`, the first counted run opens one entry
for every tier change and route disagreement it measures, each seen once, `watching` or
`coverage_question`, and nothing due: no earlier week was recorded, so none is counted. The
second counted run is the first that can make a higher band `proposal_due`.

**Known behavior.**

- Each re-dating PR changes the file, so two weekly PRs open at once conflict on it. Merge the
  newer one; the older one's queue is already inside it. Close the older PR, or resolve its
  conflict by taking the newer copy (`check --base-ref` fails a resolution that takes the older one).
- A same-day re-dispatch whose read is new (a newer materialization, so the week counts) updates the
  carry, then fails when it pushes the day's `adoption-freshness/<date>` branch, which the earlier
  run already created. Nothing is lost: the carry holds the newer queue, and the next day's run, or
  the next week's, delivers it in its PR. The morning's PR still carries the earlier queue.
- Renaming a route (a new `route_id` for the same measurement) supersedes every open entry on the
  old route: each resolves as `superseded`, and a new entry opens on the new route with
  `runs_seen` and `consecutive_runs` back at 1, so a streak toward `proposal_due` or
  `investigation_due` starts again. Rename routes rarely, and check the queue's due entries before
  one ships.

## Note on the current state

Every measured row of the published `evaluation.adoption_reconciliation` is `source_unavailable`,
and for that table this is the settled state: `product_adoption_current` carries no
`source_run_id`, the warehouse will not gain one (#355 closed as not planned), so §4.3 forbids
reading a current measurement there as agreement. Publishing the report is still useful, since it
wires the pipeline end to end and exposes the measured-vs-recorded deltas. The fuller status set
comes from the repo-side gate in §5 (#410), which is report-only until a few weekly runs have been
read; enabling its blocking mode is a separate change.
