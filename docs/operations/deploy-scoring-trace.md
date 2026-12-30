# Deploy the scoring-trace tables

Maintainer runbook (OSO write access). Publishes the three repository-owned scoring-trace tables
— `currentai.evaluation.axis_facts`, `evaluation.axis_rule_matches`, and `evaluation.axis_results`
(`build/axis_scoring_trace.py`). An editor session does not run this: it builds and tests the
candidates in-repo; only a maintainer materializes them.

The three tables are the ADR-001 repository-owned evaluator's published trace of the openness
ladder. They key on `declaration_version_id` and carry **no** `release_id` and **no**
`observation_snapshot_id` (§4.4): a deterministic evaluation of the declarations does not depend on
any measurement. Like `registry.axis_assessments` and the Phase-3 evaluation tables, they are **not**
UDMs — a platform SQL model cannot compute `declaration_version_id`, which encodes the repository
git SHA and the `sources/` content digest the warehouse has no access to. They are cut by the
builder, at a commit, from the working tree.

## 0. When this runs

`.github/workflows/scoring-trace.yml` runs the build and the offline plan weekly (Monday 07:00
UTC nominal, after the Monday gates) and on `workflow_dispatch`, and publishes on everything but
a pull request. The steps below are the same sequence by hand, for a publish outside that
cadence or when a run needs to be reproduced locally.

The cadence keeps the trace current. Without it the tables drifted 289 commits and 241 products
behind the corpus, so an agreement figure read off them described a corpus that no longer
existed.

Each publish also **appends one generation** to the three tables: the rows carrying that
publish's `declaration_version_id`. The tables therefore hold the trace of every commit they were
published from, which is what makes "agreement across releases" observable. Read it with:

```bash
uv run python -m build.trace_generations
```

The report lists each generation in the order of its source commit, oldest first, with the time
it was loaded, its row count, how many rows reproduce the recorded score, and every row that is
not scored. It keeps two verdicts apart:

- **Complete**: every row is scored, every scored row reproduces, and the commit is in this
  repository's history.
- **Complete except adjudicated deferrals**: the same, except for rows the category recipe
  declines to score, where a ruling has resolved each of those products by name.

Ruling R-2026-11-08-t (`docs/rulings/log.yaml`) accepts four complete generations as the agreement
Phase 7 needs, and asks for each remaining difference to be reconciled or adjudicated, not waved
through.

A **declared deferral** is such a difference. The product's category recipe declines to score it
and says why in `sources/`, so the evaluator has nothing to reproduce. Declaring a deferral does
not adjudicate it. A deferral is adjudicated when an in-force ruling in `docs/rulings/log.yaml`
lists `phase-7-deferral:<product-slug>` among its `refs`, one entry per product. The report prints
each deferral with its reason and whether a ruling covers it, and a generation with a deferral no
ruling covers earns neither verdict.

The report is informational and reads `axis_results` only. Before a generation is offered as
Phase 7 evidence, check its population and the other two tables too:

```bash
uv run python -m build.trace_generations --verify            # every generation
uv run python -m build.trace_generations --verify --last 2   # the two with the latest source commits
```

`--verify` checks out each generation's commit, rebuilds the trace with that commit's own builder,
and requires each of the three tables to store exactly the rebuilt rows, each once. A generation
stored under an id its commit does not derive, a table that lacks the generation, a missing or
extra product, a changed value and a repeated load all fail it, and the command exits 1. The
workflow runs the `--last 2` form after every publish.

Reaching the count does not retire anything: dropping `scores.openness_facts` and
`scores.openness_computed` keeps its own authorization (#384).

A reader that wants one evaluation selects a `declaration_version_id`; a query with no such filter
reads every generation at once and counts each product once per generation. The trace is a
deterministic function of the declarations and its rows carry no timestamp of their own, so the
tools order generations by source commit: the **latest source revision** is the generation whose
`source_git_sha` has the latest commit time, resolved from git. That is not always the generation
published last, since a publish of an older commit loads after a newer one. The loader's
`_dlt_load_id` records when each generation was loaded, and the report shows it beside the commit.
Two generations whose commits share a commit time cannot be ordered, and the tools stop instead of
picking one.

"Only a maintainer materializes them" still holds and is about editor sessions: the workflow
carries the maintainer's `OSO_API_KEY` and `OSO_ORG_ID` as repository secrets, the same way
`registry.yml` publishes the `currentai.registry.*` static models, and a pull-request run is
restricted to the offline `--plan` leg because these tables are org-wide.

## 1. Preconditions

- The commit you are publishing from is on `main` and the worktree is clean. The builder derives
  `declaration_version_id` from `HEAD` + the working tree and refuses a dirty tree (a dirty tree
  yields an id no commit reproduces); pass `--allow-dirty` only for a throwaway diagnostic.
- `OSO_API_KEY` and `OSO_ORG_ID` are set. `OSO_DATASET` defaults to `evaluation` — these tables
  live in the same dataset as the Phase-3 adoption evaluation tables, which already created it.

## 2. Build the candidate CSVs

Validate first (builds in memory, writes nothing, fails on a dirty tree or a recipe error):

```bash
uv run python -m build.axis_scoring_trace --check
```

Then write the upload artifacts:

```bash
uv run python -m build.axis_scoring_trace --out build/evaluation
```

This reads the recorded `sources/scores/`, the resolved rubrics, and the published roster
(`build_payload`), replays the openness ladder once per product, and writes
`build/evaluation/axis_facts.csv`, `axis_rule_matches.csv`, and `axis_results.csv`. That directory
is git-ignored — the CSVs are upload artifacts, not repository state. Sanity-check the reported
summary against the goldens in `tests/test_axis_scoring_trace.py` (over the current corpus: 522
results — 517 scored and all reproducing the recorded score, 5 deferred — 2284 facts, 2734 rule
matches). Every scored `axis_results` row must have `reproduces_recorded = true`; a `false` there
means the evaluator disagrees with a recorded score, which is a `check_rubric` failure to resolve
before publishing, never something to deploy around.

## 3. Publish

The three tables are static models in the `evaluation` dataset, published by the dedicated
`build/publish_scoring_trace.py` — a mirror of `build/publish_evaluation.py` (same
validate-before-mutation, the shared run-group-bound `poll_run_group`, deployed-schema read-back,
and SUCCESS-gated immutable archive), so the two publishers cannot drift. They are **not** part of
the registry publish that runs on every merge, because they are cut at a commit on their own
cadence (§0).

```bash
uv run python -m build.publish_scoring_trace --plan       # validate + plan; offline, no creds, NO write
uv run python -m build.publish_scoring_trace --dry-run    # validate + read-only id resolution; NO mutation, NO write
uv run python -m build.publish_scoring_trace              # validate, append the generation, then archive
```

Before uploading, the publisher reads which generations each table already holds. A table is
skipped only when its identity and its contents are both established: it holds this
`declaration_version_id` under the candidate's `source_git_sha`, at the candidate's row count, and
its stored rows equal the candidate's rows, each once. So running the publish twice, or resuming
one that failed part way, appends nothing twice. A table that holds the id under another commit,
at another row count, or with other rows stops the publish before any upload: that is a partial or
foreign load to investigate by hand. When all three tables already hold the generation there is
nothing to do, and the publish exits 0.

After the append, the read-back makes the same comparison on the generation just written, so a
load that landed twice or lost a row fails the run that wrote it and records no deployment.

`--replace` overwrites the three tables with the candidate and **discards every generation they
hold**, which restarts the count toward Phase 7. It is for repairing a table whose contents can no
longer be trusted, and nothing schedules it.

### One writer at a time

The check for what a table holds and the append that follows are two steps, and the publisher has
no way to rewrite one generation and keep the rest. Two publishers running at once could therefore
both find a table empty of a generation and both append it. The rule that prevents this:

- **The `scoring-trace` workflow is the writer.** Its concurrency group queues its own runs, so two
  of them never append together. For a publish outside the Monday cadence, dispatch the workflow.
- **An append from a terminal is for a coordinated recovery only**: the workflow cannot run, and
  the tables need a publish before it can. The publisher refuses the append unless
  `--outside-workflow` is passed, and with the flag it asks GitHub whether a run of the workflow is
  queued or in progress and refuses while one is, or when GitHub cannot say.
- **The flag is not a lock.** It checks the workflow and cannot see another terminal, so two
  manual publishes started together both pass and can both append. Before using it, agree who
  publishes, tell the other maintainers, and leave the workflow undispatched until the publish
  finishes; nothing stops a run dispatched after the check. Afterwards run
  `trace_generations --verify`, which fails on a generation that landed twice.
- `--plan` and `--dry-run` write nothing and need no flag.

A table that does end up holding a generation twice or in part stops every later publish of that
commit, fails `--verify`, and `--replace` is then the only repair this tool offers.

### The first append after the publisher changes

Run the first publish after any change to `build/publish_scoring_trace.py` or
`build/publish_evaluation.py` as a controlled one, by dispatching the workflow and reading its
summary before the next scheduled run:

1. `--verify` passes for the generations the tables held before the publish, so the earlier ones
   are intact.
2. `--verify` passes for the new generation, so it appears exactly once in each table.
3. Dispatch the workflow again on the same commit. The publish step reports nothing to append and
   every row count is unchanged.
4. The report lists the earlier and the new generation as separate lines, each with its own commit
   and load time.

`--plan` and `--dry-run` write nothing. A real publish resolves the `evaluation` dataset and each
static model, `PUT`s the CSV, and requests the load run **per static model** (`datasetId` +
`staticModelId`, one model at a time and awaited in turn) so two runs never race to create the
dataset's Trino schema. Each request returns a **run group**, whose exact id the publisher polls to
terminal `SUCCESS` — never a model's "latest run". Before any upload it VALIDATES the candidates:
exact headers against the builder's `COLUMNS`, non-empty tables, `declaration_version_id` /
`source_git_sha` constant within each file and equal across all three, each table unique on its
grain, and — the ADR-001 dual-run gate — **every scored `axis_results` row reproduces the recorded
score** (a scored row that does not is a `check_rubric` disagreement, refused here, never deployed).
It then reads the row count and schema of the generation it appended back via `pyoso` and, only
when every run group reached `SUCCESS` and the deployed data matches, records the deployment. The artifact is **content-addressed**
under `build/evaluation/scoring-trace-deployments/artifacts/<artifact_id>/` (the three CSVs + a
receipt + `SHA256SUMS`), written once; the append-only occurrence log there records each publish.
`artifact_id` is the SHA-256 of the file manifest (so a regenerated byte-set is a distinct artifact);
`deployment_id` is the declaration identity. The candidate bytes are persisted **before** any
create-capable platform call, and the occurrence is recorded only **after** the deployed state
verifies. Any partial failure returns nonzero and records no occurrence.

Record the `dataset_id`, each static-model id, and the `declaration_version_id` / `artifact_id` you
published from in the deploy note.

### Durable persistence — the executable sequence

The local archive is git-ignored and per-session ephemeral, so the deployable order is
**stage → Release → publish → record** (`build/release_persistence.py`, standalone; see
`docs/operations/evaluator-version-cutover.md` §9). The stage step is what makes "persist before the
platform mutation" executable — it creates the content-addressed artifact with no OSO call:

```bash
AR=build/evaluation/scoring-trace-deployments
uv run python -m build.publish_scoring_trace --stage-artifact --dir build/evaluation --archive-root $AR  # prints <artifact_id>
uv run python -m build.release_persistence persist --publisher scoring-trace --archive-root $AR --artifact-id <artifact_id>
uv run python -m build.publish_scoring_trace --deploy-artifact <artifact_id> --archive-root $AR          # the OSO deploy of the released bytes
uv run python -m build.release_persistence record-occurrence --publisher scoring-trace --archive-root $AR
```

The three modes `--stage-artifact`, `--deploy-artifact`, and `--rollback` are mutually exclusive, and
`--stage-artifact` (which writes) cannot ride `--dry-run`/`--plan`. `--deploy-artifact` appends, like
a normal publish. `--rollback` overwrites the tables with one archived generation, so it runs only
with `--replace` beside it. `--deploy-artifact <artifact_id>`
deploys the EXACT staged/Released bytes — verified against their recorded hashes — so the OSO publish is
**bound to the released artifact**, not to whatever `build/evaluation/` holds when the deploy runs.
`persist` packages the CSV bundle + `receipt.json` + `SHA256SUMS` (running the provenance gate first),
creates a **draft**, uploads, verifies each remote asset's **SHA-256** (not merely its name and size)
by re-downloading, and only then publishes the tag `artifact/scoring-trace/<artifact_id>` — refusing to
replace a completed release, retriable on a partial upload (a retry discards only a draft this tool
created for this exact tag). `record-occurrence` re-gates the artifact for the publisher, confirms the
completed Release exists and its bytes verify, then writes the durable append-only file (stamped with
its `release_tag`) under `warehouse/deployments/occurrences/` for the reconciliation PR to commit. To
roll back in a fresh container, `release_persistence restore …` recovers the artifact from its Release
first — validating the downloaded bytes fully **before** it creates any local archive directory. All
three of `persist`, `record-occurrence`, and `restore` need a `contents: write` token
(`GITHUB_TOKEN`); `--stage-artifact` and `persist --dry-run` need none.

## 4. Reconcile the inventory with reality

Once the tables exist on the platform:

- In `warehouse/assets.yaml`, move each of `evaluation.axis_facts`, `evaluation.axis_results`, and
  `evaluation.axis_rule_matches` from `status: staged` / `materialized: false` to `active` /
  `materialized: true`, record the `dataset_id`, and update `verified_at`.
- Regenerate the derived DAG and counts with `build/assets.py` (the `staged_assets` count marker
  moves), and update `docs/architecture/current-state-dag.md` and the counts in
  `docs/architecture/data-architecture.md`.

## The `evaluator_version` cutover is a SEPARATE, gated step — do not fold it into this deploy

Landing this evaluator is what eventually replaces the declared sentinel
`v0-no-repo-evaluator` in `build/declaration_version.EVALUATOR_VERSION` with a real evaluator
version. **This deploy does not do that**, and neither did the work that built these tables.

The reason is impact, not caution. `evaluator_version` is folded into every
`declaration_version_id`, so replacing the sentinel re-keys **every** `declaration_version_id`
corpus-wide — including tables that were deployed against the sentinel and key on it:

- `evaluation.product_adoption_measurements` and `evaluation.adoption_reconciliation` (Phase 3,
  deployed 2026-08-25), and
- `registry.axis_assessments` (staged), and
- these three scoring-trace tables themselves.

Every row of all of them carries a `declaration_version_id` computed with the sentinel today. The
day the sentinel is replaced, all of those ids change together, and any published trace or
reconciliation cut before the flip no longer shares an id with one cut after it. So the flip is its
own reviewed change: bump `EVALUATOR_VERSION`, regenerate and republish every declaration-keyed
table in one coordinated pass, and record the id transition. Do it deliberately, not as a
side effect of shipping the trace.

## Note on the current state

Nothing consumes these tables yet. They are the queryable evidence that the repository's openness
evaluator and the platform's chain (`scores.openness_facts`, `scores.openness_computed`) agree over
multiple releases. Under ADR-006 that agreement supports switching openness to the platform, and
neither computation is retired before the switch. Publishing them changes no existing consumer, so
there is no gate to enable and no rollback consumer to break.
