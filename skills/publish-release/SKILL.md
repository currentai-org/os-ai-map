---
name: publish-release
description: Use when cutting a versioned release of os-ai-map — deciding the version bump, moving the changelog's Unreleased notes into a dated release through a review PR, then tagging the merged commit. Maintainer step. For adding a single changelog line, just edit the Unreleased section in your PR.
---

# Publish a release

Cut a versioned release of the repository: turn the accumulated `## [Unreleased]` changelog
notes into a dated, numbered release. This is a **maintainer step**. The release goes in
through a normal review PR like any other change; the git tag is applied afterward, to the
commit that actually landed on `main`. Editors do not run it — they add one line to the
Unreleased section in their own PR and stop.

This skill versions **the `os-ai-map` repository** — its source YAML, schemas, build
pipeline, and docs. It does **not** publish the live notebook or the warehouse models; those
are separate maintainer runbooks (`docs/operations/publish-map.md`,
`docs/operations/deploy-models.md`). A repo release and a notebook publish are different acts.

## What tracks a release

A release's version is written in **four** places. They must all read the same string, or the
release lies about itself:

1. **`CHANGELOG.md`** — the newest dated heading, `## [X.Y.Z] - YYYY-MM-DD`
   (the undated `## [Unreleased]` section does not count).
2. **`pyproject.toml`** — `[project].version`.
3. **`uv.lock`** — the root package (`source = { virtual = "." }`). Bumping `pyproject.toml`
   without re-locking leaves this stale, so re-lock in the same commit.
4. **The annotated git tag** — `vX.Y.Z`, on the merged `main` commit.

`tests/test_release_metadata.py` enforces this. It checks the three in-tree records (1–3) on
every PR, and the tag (4) as well when run in a tag context. Do not hand-eyeball the numbers;
run the gate.

## Decide the version bump

Read the Unreleased notes and pick the largest applicable step. This project follows
[Semantic Versioning](https://semver.org/), read for a data-and-schema repo:

| Bump | When | Examples in this repo |
|------|------|-----------------------|
| **MAJOR** (`X`) | A breaking change to a published contract — anything a downstream consumer (e.g. `aipotluck.org`) must adapt to. | Renaming or removing a schema field; changing a slug convention; restructuring an openness/adoption/capability axis (a `migrate-axis` run); removing a category. |
| **MINOR** (`Y`) | A backward-compatible addition. | New products, categories, or data sources; a new optional schema field; a new skill or workflow. |
| **PATCH** (`Z`) | A correction that changes no structure. | Score-value corrections; prose or doc fixes; evidence refreshes; build-helper bug fixes. |

If the Unreleased section is empty, there is nothing to release — stop.

Before `1.0.0` the repository is in rapid iteration and `0.y` may break, so a MAJOR-worthy
change is simply a MINOR bump. Do not annotate it in the changelog and do not raise it as a
decision at release time — pick the number from the table and move on. If a *named* downstream
consumer has to act, tell them directly instead. Revisit at 1.0.0.

## What blocks a release (AD-5)

AD-5 in `docs/architecture/data-architecture.md` names six conditions that block a release. A
disagreement between a measured and a recorded band is not one of them: it is queued for a person.
Each condition is held in one or both of two ways, and they are not interchangeable. Automated
enforcement is the tests and gates below, which run on every pull request or weekly: they check
what a change does. A manual check is a person reading, at release time, what no gate can see.
Authorization is one of those: CI can see that a band or a hold changed, not whether a person
authorized the change, so "Who merged" is a manual authorization check and is never counted as
automated enforcement. `tests/test_release_conditions.py` holds this table to AD-5's wording and to
the files and tests it names.

| AD-5 condition | Automated enforcement (every pull request, or weekly) | Manual check |
|---|---|---|
| invalid or missing provenance | `build/check_verification.py` digests gate and derived-date invariant, in `.github/workflows/validate.yml`: `tests/test_check_verification.py::test_digests_fails_on_a_missing_digest`, `tests/test_adoption_freshness.py::test_a_derivation_with_no_source_run_fails`, `tests/test_adoption_freshness.py::test_a_stored_date_whose_run_was_not_the_scheduled_one_fails_the_gate`. For measurements, `build/check_reconciliation.py` (`source_unavailable`), report-only in `.github/workflows/adoption-reconciliation.yml`: `tests/test_check_reconciliation.py::test_each_integrity_failure_still_blocks` | Reconciliation run |
| a band change no person authorized | `build/check_corpus_diff.py` in `.github/workflows/validate.yml`: `tests/test_check_corpus_diff.py::test_untouched_row_change_fails_the_gate`. The machine writers write dates and never a band: `tests/test_adoption_freshness.py::test_the_writer_writes_the_date_and_its_derivation_and_nothing_else`, `tests/test_adoption_freshness.py::test_the_writer_refuses_a_score_re_banded_since_the_measurement`, `tests/test_reverify.py::test_apply_writes_accessed_status_and_last_verified_only` | Who merged |
| an unearned verification date | `build/check_verification.py` invariant in `.github/workflows/validate.yml`: `tests/test_check_verification.py::test_invariant_fails_when_no_source_was_read_on_or_after_the_claimed_date`, `tests/test_adoption_freshness.py::test_a_derived_date_outside_its_snapshot_window_fails`, `tests/test_adoption_freshness.py::test_a_date_the_ledger_does_not_record_fails`, `tests/test_verification_queue_consistency.py::test_no_axis_is_both_held_and_verified`, `tests/test_hand_dated_adoption_ratchet.py`. `build/check_redate.py` on every machine re-dating PR, and the weekly sampled re-fetch `build/check_refetch.py` in `.github/workflows/refetch.yml` | none |
| a hold released without its condition met | `tests/test_verification_queue_consistency.py::test_every_published_axis_is_dated_or_held`, so a released hold leaves a date that the row above then judges; `tests/test_adoption_freshness.py::test_the_writer_refuses_to_date_a_held_axis_it_was_not_asked_to_release`, `tests/test_adoption_freshness.py::test_a_disagreement_releases_nothing`, `tests/test_adoption_freshness.py::test_an_unbound_read_releases_nothing` | Released holds |
| lost historical evidence | `tests/test_observation_snapshot.py::test_the_ledger_keeps_every_record_a_release_carried`, `tests/test_adoption_freshness.py::test_a_stored_date_is_never_moved_backwards`, `tests/test_disagreement_queue.py::test_a_resolved_disagreement_is_kept_not_deleted`, `tests/test_disagreement_queue.py::test_the_history_gate_refuses_a_queue_that_lost_anything`, `tests/test_disagreement_queue_days.py::test_an_open_entry_resolved_on_main_while_the_carry_is_ahead_is_kept`. For the warehouse observation history, `build/check_history_capture.py` in `.github/workflows/history-capture.yml` | Dropped dates |
| a material disagreement that was not recorded | `tests/test_adoption_freshness.py::test_a_disagreement_is_raised_as_a_tier_change`, `tests/test_adoption_freshness.py::test_a_cross_instrument_difference_is_queued_as_a_route_disagreement`, `tests/test_disagreement_queue.py::test_a_disagreement_is_kept_in_the_persistent_queue_run_after_run`, `tests/test_disagreement_queue_days.py::test_the_queue_runs_on_across_weeks_whose_pull_requests_close_fail_or_never_merge`, `tests/test_check_reconciliation.py::test_a_disagreement_alone_does_not_block_the_release`, and `tests/test_sentinel_coverage.py`, which keeps a failed weekly run from passing unseen | Reconciliation run |

### The hand checks

Run them over everything that landed on `main` since the previous release tag:

```bash
PREV=$(git describe --tags --abbrev=0)
```

Any finding blocks the release until it is fixed in its own PR.

- **Reconciliation run.** Open the newest run of the weekly reconciliation
  (`gh run list --workflow adoption-reconciliation.yml --limit 1`). It must have succeeded, and
  its summary must carry the "Tier-change queue", "Persistent disagreement queue" and "Release
  gate (report-only, #410)" sections; `gh issue list --label sentinel --state open` must show no
  open failure for it. A disagreement is recorded durably in the persistent disagreement queue,
  `sources/snapshots/adoption_disagreements.yaml`, carried on
  `proposals-carry/adoption-disagreements` until `main` has it
  (`docs/operations/deploy-evaluation.md`, "The persistent disagreement queue"). Its section must
  show the week's read in the queue, folded in by this run or already recorded by an earlier one; a
  week whose run did not finish, whose read could not be bound, or whose section starts
  `QUEUE NOT UPDATED`, recorded nothing there, so fix the reason it gives and dispatch the
  workflow again rather than release over it. The release gate's
  `source_unavailable` rows are reported, not blocking, until the baseline is adjudicated and its
  blocking mode is enabled (`data-architecture.md` §8.3). That transition is kept as it is: nothing
  else is made a release blocker for missing provenance before it. An Actions summary is not a
  durable record of a disagreement; the queue is, and no status in it blocks a release.
- **Who merged.** Every change to a recorded value since `$PREV` must have reached `main` through
  a pull request a person merged. CI checks what a diff does; nothing in the repository can see who
  merged it.
  ```bash
  for sha in $(git log --first-parent --format=%h "$PREV"..HEAD -- sources/scores/ sources/verification_queue.yaml); do
    pr=$(gh api "repos/currentai-org/os-ai-map/commits/$sha/pulls" --jq '.[0].number // empty')
    echo "$sha ${pr:-NO-PULL-REQUEST} $([ -n "$pr" ] && gh api "repos/currentai-org/os-ai-map/pulls/$pr" --jq .merged_by.login)"
  done
  ```
  Each line must name a pull request and a person, not a bot. Branch protection on `main` is what
  stops an unreviewed change from merging; the settings it needs, and how to read what is set, are
  in `docs/operations/branch-protection.md`. Protection is a repository setting rather than a file,
  so no test sees it, and this check reads its outcome.
- **Released holds.** `git diff "$PREV" HEAD -- sources/verification_queue.yaml` shows every hold
  removed since the last release. Each hold's `because` says what settles it. Confirm the pull
  request that removed it did that: the re-read the hold names, or, for a hold marked
  `settled_by: scheduled_reconciliation`, the weekly run's re-dating PR. The tests prove a
  released hold left a date its gates accept; whether that date answers the hold's question takes
  a reading.
- **Dropped dates.** List the confirmations the release no longer carries:
  ```bash
  git diff -U0 "$PREV" HEAD -- sources/scores/ | grep -E '^(\+\+\+ |[-+] +last_verified:)'
  ```
  A `-` date with no `+` date for the same axis of the same file is a dropped date. A derived
  adoption date keeps its record in the snapshot ledger, which the tests check. A date the
  evidence guide removes because it was never earned (`docs/reference/evidence-and-freshness.md`,
  "A derived date is removed, not kept") is not lost. Any other dropped date must still be
  recorded in the hold that now covers the axis, with the evidence it rested on and the band it
  confirmed (`docs/reference/evidence-and-freshness.md`, "A date whose evidence lapses moves into its
  hold").

## Steps

The tag must point at reviewed, merged history — never at a branch tip that has not landed.
So the file changes go through a PR first, and only then does the tag get cut.

1. **Start from current `main`.** `git checkout main && git pull --ff-only`; `git status`
   clean. Choose the version `X.Y.Z` with the table above.
2. **Branch:** `git checkout -b release/vX.Y.Z`.
3. **Freeze the changelog.** In `CHANGELOG.md`:
   - Rename `## [Unreleased]` to `## [X.Y.Z] - YYYY-MM-DD` (today's date, ISO 8601).
   - Drop any now-empty subsections (keep only the headings that have entries).
   - Add a fresh, empty `## [Unreleased]` above it.
   - Update the link definitions at the bottom to **comparison links between consecutive
     versions** (a release compares against the one before it):
     ```
     [unreleased]: https://github.com/currentai-org/os-ai-map/compare/vX.Y.Z...HEAD
     [X.Y.Z]:      https://github.com/currentai-org/os-ai-map/compare/vPREV...vX.Y.Z
     ```
     The very first release has no predecessor, so it links to `releases/tag/vX.Y.Z` instead.
4. **Bump and re-lock.** Set `version = "X.Y.Z"` in `pyproject.toml`, then run `uv lock` so
   `uv.lock`'s root package matches. Both files are part of the commit.
5. **Validate locally** before opening the PR:
   ```bash
   uv run python -m build.validate            # sources clean
   uv run pytest -q                           # full suite, incl. test_release_metadata
   ```
   Then run the four hand checks under "What blocks a release (AD-5)" above and record what
   each found in the release PR's description. A finding blocks the release.
6. **Commit and push the release branch:**
   ```bash
   git add CHANGELOG.md pyproject.toml uv.lock
   git commit -m "chore(release): vX.Y.Z"
   git push -u origin release/vX.Y.Z
   ```
7. **Open the release PR** (`release/vX.Y.Z` → `main`) and get it reviewed and merged like any
   other change. Do not tag yet.
8. **Verify the merged commit.** After merge:
   ```bash
   git fetch origin main
   git checkout main && git pull --ff-only
   git rev-parse HEAD                          # the exact SHA the tag will point at
   uv run pytest tests/test_release_metadata.py -q
   ```
   Confirm the three in-tree records all read `X.Y.Z` before going further. If anything besides
   the release PR landed on `main` after step 5, run the hand checks again over it.
9. **Tag the merged commit,** annotated, using that version's changelog section as the message
   body (not a bare `-m "vX.Y.Z"`):
   ```bash
   VERSION=X.Y.Z
   awk -v v="$VERSION" '
     $0 ~ "^## \\[" v "\\]" {f=1; print; next}
     f && /^## \[/ {exit}
     f {print}
   ' CHANGELOG.md | git tag -a "v$VERSION" -F -
   ```
10. **Push the tag,** and confirm the metadata gate passes in a tag context:
   ```bash
   git push origin "v$VERSION"
   RELEASE_TAG="v$VERSION" uv run pytest tests/test_release_metadata.py -q
   ```
11. **Check the Hugging Face publish.** Pushing the tag runs `.github/workflows/huggingface.yml`,
    which exports the tagged commit with `build/export_hf.py` and publishes it to the release
    dataset, tagged `vX.Y.Z`. Confirm the run is green and its summary shows the manifest for this
    version, with `history_verified: true`. A failed run can be re-run from the tag: a dataset tag
    that already holds this release is left alone, and one holding anything else is refused, never
    moved. Before the first release to a dataset, run the workflow by hand with `rehearse_repo` set
    to a private test dataset, so the first real publish is not the first time the upload path
    runs. A repo release and a dataset release name the same data, so do not skip this step.
    If no run started, the tagged commit may be one of the bot's, which say `[skip ci]`: run the
    workflow by hand from the tag, with `rehearse_repo` empty.
12. **(Optional) GitHub Release.** Create a release from tag `vX.Y.Z`, pasting that version's
    changelog section (the same text the tag carries) as the body. Do not invent release notes.

## Rules

- **The four records agree.** The tag, `pyproject.toml`, the `uv.lock` root package, and the
  newest dated `CHANGELOG.md` heading are all the same string. `tests/test_release_metadata.py`
  is the gate; a mismatch is a release bug, not a formatting nit.
- **A tag points only at merged `main` history.** Never tag a release-branch commit before it
  merges — the merged SHA differs, and the tag would mark history that never shipped.
- **Never edit a released section.** Once `## [X.Y.Z]` is dated and tagged, it is history.
  Corrections go in a new release.
- **Tags are immutable.** Never move or delete a pushed tag. A mistake is fixed forward with
  the next PATCH.
- **One line per change, in plain English.** Past tense, user-facing effect first, PR linked.
  Only notable, user-facing changes earn an entry — not bot regenerations, dependency bumps,
  internal refactors, or routine evidence refreshes. No AI tells, American English (per
  `CLAUDE.md`).
- **Do not commit** `build/notebook_data.json` or `notebooks/` — the bot owns them, and CI
  blocks hand edits.

## Validation

```bash
uv run pytest tests/test_release_metadata.py -q   # the four-record gate (three in-tree, +tag)
uv run pytest tests/test_release_conditions.py -q  # the AD-5 table still names real gates
uv run python -m build.validate                   # sources still clean
uv run pytest -q                                   # full suite
```
