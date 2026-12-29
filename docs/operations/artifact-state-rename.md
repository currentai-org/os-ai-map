# Runbook: Rename the source artifact-state tables (Phase 2, maintainer)

`data-architecture.md` §11.6 resolved `repo_state` / `hub_state` -> `artifact_state` as
"Do it, with the observations adapters that repoint the same SQL," landing in **Phase 2**.
The same section's closing rule governs the shape of the work: **no rename is performed as a
standalone change — each rides a phase that already repoints the same SQL, so no PR exists
purely to rename a deployed table.** This runbook is that ride. It describes a coordinated
platform-and-repository change; it does not perform one, and nothing here is applied yet.

**This is a maintainer step and needs OSO platform write credentials.** An editor session
cannot run it: creating, repointing and dropping deployed tables are warehouse writes, which
`AGENTS.md` and §17 reserve for a maintainer. The repository half rides in lockstep and is a
normal PR, but it must not merge ahead of the platform half — see the next section for why.

The two assets are `signal_github.repo_state` and `signal_huggingface.hub_state`, renamed to
`signal_github.artifact_state` and `signal_huggingface.artifact_state`.

## Decision on record

- **Two source-specific tables, not one merged table.** The rename gives both assets a common
  basename under their own datasets. It does **not** collapse them into a single
  `observations.artifact_state`. Naming rule 11.1a.4 blesses exactly this: a reused basename is
  correct "when the tables implement a common interface and a compatible grain — the namespace
  is what distinguishes them," and it names `signal_github.artifact_state` and
  `signal_huggingface.artifact_state` as the sanctioned case. Merging the two would be a schema
  normalization with a grain reconciliation — GitHub's grain is
  `one row per (product_slug, repo) at one fetched_at`, Hugging Face's is
  `one row per (product_slug, artifact_kind, artifact_id) at one fetched_at` — and belongs to
  the `observations.*` layer this rename feeds, not to the rename. It is out of scope here.
- **The rename rides the Phase 2 repoint, and only that.** The observation adapters and every
  downstream consumer move to the new tables in the same coordinated change. There is no
  rename-only PR.

## Why this cannot stage ahead of the platform

Renaming the repository assets before the platform tables are renamed would fail a gate and
break provenance. Both are hard stops, not warnings.

- **The deployed-model census gate.** `warehouse/audits/platform_models.json` is the
  credential-free receipt of the Phase 0b audit, and
  `tests/test_assets_inventory.py::test_platform_models_checked_is_backed_by_the_census`
  asserts that every mirrored asset's `table` appears in the census. The receipt records these
  two under their current names, `currentai.signal_github.repo_state` and
  `currentai.signal_huggingface.hub_state`. Rename the `table` fields in `assets.yaml` while the
  platform still serves the old names and the receipt still lists them, and the repository
  declares a table the platform does not have — the gate fails.
- **Mirror provenance.** Each asset carries a provenance-locked `mirror:` block bound to the
  live deployed UDM (`model_id`, `revision`, `hash`, `local_sha256`, `synced_at`).
  `test_mirror_local_sha256_matches_the_bytes` ties `local_sha256` to the exact bytes of the
  model file, and the merge-base gate (`mirror_provenance_violations`) treats any byte change as
  a refetch that must advance `revision`, `hash` and `synced_at` together. Renaming the model
  file's `def` from `repo_state` to `artifact_state` changes the bytes, so the provenance can
  only move once the platform has actually redeployed the model under the new name and produced
  a new revision to record. The repository cannot mint that provenance on its own.

So the flip is a single coordinated event: the platform gains the new tables and redeploys the
models, then the repository records the new names and the new provenance in one PR against that
proven state. The old tables stay alive across the window as compatibility assets until the
consumer inventory is clean.

## Procedure

Ordered. Steps 1-3 and 6 are platform writes; step 4 is the repository PR that must merge only
after step 3 is proven; step 5 spans both.

### 1. Create both new tables alongside the old ones

On the platform, deploy `currentai.signal_github.artifact_state` and
`currentai.signal_huggingface.artifact_state` as source-specific tables with the same
definitions, grains and secrets as the current `repo_state` / `hub_state` models. **Do not drop
the old tables.** Both pairs run in parallel for the whole window. This is a two-model deploy,
not a `RENAME`, precisely so the old names keep serving their consumers until step 3 repoints
them and step 6 retires them.

**The twins must declare the fetch capability, and that one line is a sanctioned delta.** The
platform now refuses to *release* any model that calls `context.fetch()` without
`capabilities=oso.Capabilities(fetch=True)` on `@oso.model` (`createDataModelRelease` returns
`undeclared-fetch-capability`). The deployed `repo_state` (rev 5) and `hub_state` (rev 4) predate
that gate and are grandfathered — they keep running, but their exact bytes are no longer
releasable, so a twin built from byte-identical code cannot be released. Add the one line to each
twin. This is the **one exception to the identity-only rule of step 2**, and it is safe because
the declaration is behavior-neutral: it declares fetch behavior the model already performs and
changes no output, schema, or resolved identity coverage (the grandfathered originals fetch
successfully today without it, so nothing about the run changes — only the release gate is
satisfied). Verified on a throwaway revision: adding the line releases cleanly. Record the delta
explicitly in the step-4 PR. No other change to the model code is permitted. Bringing the
grandfathered originals and the other `context.fetch` fetchers into compliance is a separate,
org-wide concern (issue #358), not a prerequisite for the rename.

### 2. Verify equivalence old-vs-new

Before anything repoints, prove the new tables are equivalent to the old ones on everything that
is deterministic. Do **not** claim byte-for-byte data (row) parity: two independently running
external fetchers cannot guarantee identical rows, because live counts and timestamps move
between requests, so a per-row comparison of two separately-fetched tables would trip on drift
that is expected rather than on a defect. Require instead:

- **Identical model code** — the new model's code is identical to the old model's except for the
  model identity itself (the file path, the `def` name, and the table it writes) and the mandatory
  `capabilities=oso.Capabilities(fetch=True)` declaration sanctioned in step 1. Those are the only
  permitted deltas; the declaration is behavior-neutral, so equivalence of output still holds. Any
  other divergence in the code is the failure this check exists to catch.
- **Identical schema and identity coverage** — column names, types and nullability identical
  between each old table and its new twin, and the same set of resolved identity keys
  (`product_slug` for GitHub; `(product_slug, artifact_kind, artifact_id)` for Hugging Face)
  present in both, with no dropped or invented keys.
- **A documented comparison of the dynamic fields** — counts, `fetched_at`, and the other fields
  that move between fetches, captured at paired run times, with the expected drift explained. A
  divergence in these fields is not by itself a failure; an unexplained one is.

Only assert exact data equality if **both** models are run against the same captured input
snapshot; otherwise do not advertise it. If code, schema or identity coverage diverges, stop. A
repoint onto a table that differs in those is exactly the failure this step exists to catch, and
here nothing downstream would fail loudly.

### 3. Repoint the observation adapters and every downstream consumer

Change each consumer below from the old table to its new twin, in the same coordinated change.
Read the repository and confirm the list is complete before starting — grep
`warehouse/models/`, `build/` and `sources/` for `repo_state` and `hub_state`; the SQL/config
reads are the ones that must change, and the prose mentions (see the note after the tables) are
the ones that must not be mistaken for them.

`signal_github.repo_state` -> `signal_github.artifact_state`:

| Consumer | File | Reference |
|---|---|---|
| Evidence adapter | `warehouse/models/evidence/product_evidence.sql` | `FROM currentai.signal_github.repo_state`, and the `source_table` string literal it emits into the evidence rows |
| GitHub adoption banding | `warehouse/models/signal_github/product_adoption.sql` | `FROM currentai.signal_github.repo_state` |
| Redirect probe gate | `build/check_artifacts.py` | `SELECT ... FROM currentai.signal_github.repo_state WHERE resolved_via_redirect = true` |
| Signal routing | `sources/signal_routing.yaml` | `sources.github.table` |

`signal_huggingface.hub_state` -> `signal_huggingface.artifact_state`:

| Consumer | File | Reference |
|---|---|---|
| Evidence adapter | `warehouse/models/evidence/product_evidence.sql` | `FROM currentai.signal_huggingface.hub_state`, and the two `source_table` string literals it emits (license row and privacy/storage row) |
| Hugging Face adoption banding | `warehouse/models/signal_huggingface/product_adoption.sql` | `FROM currentai.signal_huggingface.hub_state` |
| Signal routing (model) | `sources/signal_routing.yaml` | `sources.huggingface_model.table` |
| Signal routing (dataset) | `sources/signal_routing.yaml` | `sources.huggingface_dataset.table` |

Note: the `signal_huggingface.hub_state` route is filtered by `artifact_kind` into the model and
dataset routes, so both `sources.huggingface_model.table` and `sources.huggingface_dataset.table`
name the same table and both must be repointed.

**Prose mentions are not reads and must not be repointed as if they were.** Comments in
`warehouse/models/signal_packages/product_adoption.sql`,
`warehouse/models/signal_packages/downloads.sql` and
`warehouse/models/signal_packages/downloads_daily.py`, and the design comments in the two
`product_adoption.sql` models, name `repo_state` / `hub_state` in explanatory text, not in a
`FROM`. The reads-extraction rule in §11.3 — strip comments and docstrings before counting a
reference, keep string literals — is the discriminator: only the `FROM` clauses, the
`check_artifacts.py` SELECT, the `product_evidence.sql` `source_table` literals, and the
`signal_routing.yaml` `table:` values are consumers. Update the prose mentions for accuracy in
the same PR if you like, but keep them out of the consumer count.

### 4. Update the repository in lockstep

This is the repository PR, merged only after step 3 is proven against real platform state.
Regenerate every derived field rather than hand-editing it (`build/assets.py` owns
`reads`/`read_by` and the DAG; `build.audit_platform_models` owns the census receipt).

- **`warehouse/assets.yaml`** — **add** a new asset for each new table, leaving the two existing
  assets in place (step 5 transitions those to `status: compatibility`; they are removed only at
  step 6). For each new asset:
  - the asset `id` (`signal_github.artifact_state`; `signal_huggingface.artifact_state`);
  - `table` (`currentai.<dataset>.artifact_state`);
  - `files.model` — the new model file added below;
  - `reads` / `read_by` — regenerated by `build/assets.py`, never hand-edited, so the derived
    graph reflects the new files and the repointed SQL;
  - the `mirror:` block — `model_id`, `revision`, `hash`, `local_sha256` and `synced_at` set to
    the values the step-1 redeploy of the new model actually produced. If the platform deploys
    under a new `model_id`, add a `mirror_migration` note so the provenance gate allows the
    `model_id` change (`test_model_id_change_is_allowed_with_a_migration_note`).
- **Model files — add the new ones alongside; do not `git mv` the old ones.** The old mirror
  files stay in place with their `mirror:` blocks untouched for the whole compatibility window,
  because the old tables are still deployed and still in the census. A `git mv` would delete a
  file whose table the platform is still serving, so moving the old file and retaining the old
  table conflict. Add a separately-refetched new file for each new asset instead, with its own
  freshly-fetched bytes and provenance:
  - keep `warehouse/models/signal_github/repo_state.py` (with `def repo_state`) as is, and add
    `warehouse/models/signal_github/artifact_state.py` (with `def artifact_state`);
  - keep `warehouse/models/signal_huggingface/hub_state.py` (with `def hub_state`) as is, and add
    `warehouse/models/signal_huggingface/artifact_state.py` (with `def artifact_state`).
  The path must derive the table (`test_path_derives_the_table`), so each new file's path and
  `def` name match its new table. Each new file carries its own `mirror:` block, refetched from
  the step-1 redeploy of the new model, per the provenance rule above. The refetched bytes carry
  the `capabilities=oso.Capabilities(fetch=True)` declaration sanctioned in step 1 — the twins'
  one non-identity delta from the grandfathered originals; call it out in this PR's description so
  the delta is on record rather than buried in the mirror bytes. The old files and their `mirror:`
  blocks are deleted only at step 6, when the old tables actually retire.
- **`warehouse/audits/platform_models.json`** — regenerate with
  `uv run python -m build.audit_platform_models` (needs `OSO_API_KEY`; the `platform-model-audit`
  workflow runs it by hand and hands back the file) against the real platform
  state, so the census lists the new table names alongside the retained old ones. Do not
  hand-edit it; the receipt validator and `test_platform_model_consumers_match_the_receipt` bind
  it to what the audit derives.
- **`docs/architecture/current-state-dag.md`** — regenerate against the current state; the DAG
  gains `signal_github__artifact_state` / `signal_huggingface__artifact_state` nodes and their
  repointed edges alongside the retained old nodes. `test_committed_dag_matches_the_renderer`
  fails if it is left stale.

- **The three repointed consumer models are themselves platform-authored mirrors — advance their
  provenance too.** The consumers repointed in step 3 above are not plain repository SQL; each is
  a platform-authored, mirrored model with its own `mirror:` block. Repointing their `FROM`
  clauses (and, for the evidence adapter, its `source_table` literals) from `repo_state` /
  `hub_state` to the new `artifact_state` tables changes their bytes, so each one's redeployed
  platform revision must be refetched and its `mirror:` block (`revision`, `hash`,
  `local_sha256`, `synced_at`) advanced in this same PR, exactly like the new models above. The
  three:
  - `warehouse/models/evidence/product_evidence.sql`
  - `warehouse/models/signal_github/product_adoption.sql`
  - `warehouse/models/signal_huggingface/product_adoption.sql`

**`signal_github.repo_state` carries an external consumer, `sta-grantmaker-view`, in its
`external_consumers`.** It must be carried onto `signal_github.artifact_state`, not silently
dropped. An external consumer is outside `read_by` and invisible to the derived graph, so the
rename cannot see it — record it by hand on the renamed asset and coordinate the cutover with
that consumer's owner. (`signal_huggingface.hub_state` is `external_consumers: none_confirmed`;
carry that value forward unchanged.)

### 5. Keep the old tables as compatibility assets

While both pairs run in parallel, keep `signal_github.repo_state` and
`signal_huggingface.hub_state` in `assets.yaml` as `status: compatibility`, each naming its new
twin as `replacement`
(`test_deprecated_assets_name_a_replacement_or_removal_condition`). They stay deployed and stay
in the census until step 6. This is what lets the external consumer and any unaudited reader move
on their own schedule instead of breaking on the flip.

### 6. Retire the old tables — DONE 2026-09-20, without the platform drop

**What this step said.** Drop `currentai.signal_github.repo_state` and
`currentai.signal_huggingface.hub_state` from the platform, and remove their compatibility assets
from `assets.yaml`, **only after** the consumer inventory confirms nothing reads them — the
in-repo `read_by` is empty for both, `sta-grantmaker-view` has confirmed its move off
`repo_state`, and `consumer_checks` is clean. An empty in-repo reader list is not by itself
evidence a table is unused (§11 opens with exactly that trap); the external consumer is the reason
retirement is a separate, later step and not part of the flip.

**What was done, and why it is less.** The repository half ran on 2026-09-20 under #517: both
assets were removed from `assets.yaml`, their mirror files deleted, and both tables recorded in
the `retirements` block of `warehouse/audits/externalization.json` with `platform_state:
archived`. **The platform drop was deliberately NOT performed and is not pending.** It was the
half this step could not have, because the external consumer never confirmed a move:
`sta-grantmaker-view` still reads `repo_state`, so the deployed table is kept queryable on
purpose. Both models were set `isEnabled: false` on 2026-09-03, so neither refreshes, which is
exactly what `archived` means in `RETIREMENT_PLATFORM_STATES` — "the deployed table is retained
and readable but nothing refreshes it". Retirement does not require deletion, and nothing here
should propose one.

Read read-only from the platform on 2026-09-20 to justify that: both models `isEnabled: false`,
`GetLineage DOWNSTREAM` returning each table and nothing else, and both tables answering a query
(307 and 197 rows, `max(fetched_at)` 2026-08-30 for both).

## Rollback

- **Before step 6 (old tables still live).** The flip is reversible with no data loss. Repoint
  the step-3 consumers back to `repo_state` / `hub_state`, revert the step-4 repository PR
  (dropping the new asset ids, the new model files and their mirror blocks, and the repointed
  consumer SQL and its advanced mirrors, and restoring the regenerated census/DAG), and leave the
  new `artifact_state` tables in place or drop them — nothing depends on them once the consumers
  point back. The old files, ids and mirror blocks were preserved untouched throughout, and the
  old tables never stopped serving, so this is a clean revert.
- **After step 6 (old tables dropped).** Rollback means recreating
  `currentai.signal_github.repo_state` and `currentai.signal_huggingface.hub_state` from their
  model definitions and re-running them, then reverting the repository. This is why step 6 waits
  on a clean consumer inventory: once the old names are gone, undoing the rename is a redeploy,
  not a revert.
