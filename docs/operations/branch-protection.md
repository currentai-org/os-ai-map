# Branch protection

Maintainer runbook. The settings below are GitHub repository settings. A repository admin applies
them under Settings, Rules, Rulesets (or through the rulesets API); no pull request changes them,
and no test in this repository can see them. The release's "Who merged" check
(`skills/publish-release/SKILL.md`) reads their outcome, one merge at a time, rather than trusting
them.

What they protect is ADR-004's rule that machines propose and a person accepts: a change to a
recorded value reaches `main` only through a pull request that passed CI and that someone other
than its author reviewed.

## Reading what is set

```bash
gh api repos/currentai-org/os-ai-map/rulesets                 # every repository ruleset
gh api repos/currentai-org/os-ai-map/rulesets/<id>            # one ruleset's rules and bypass list
gh api repos/currentai-org/os-ai-map/rules/branches/main      # the rules that apply to main
gh api repos/currentai-org/os-ai-map/branches/main/protection # classic protection, if any
gh api repos/currentai-org/os-ai-map/rules/branches/proposals%2Fredate
```

### Where the settings start from

Read on 2026-12-17, before any of the settings below were applied:

- One active repository ruleset, `protect-main` (id 17551470), targets `refs/heads/main` with two
  rules, `deletion` and `non_fast_forward`, and an empty bypass list. `main` cannot be deleted or
  force-pushed, by anyone.
- Classic branch protection is not set on `main` (`branches/main/protection` answers
  `Branch not protected`).
- No rule applies to `proposals/*`, `proposals-carry/*` or `asset-counters/*`
  (`rules/branches/<branch>` answers `[]`).

So nothing yet requires a passing check or a review before a merge into `main`. Once the settings
are applied, replace this section with what was set, read back with the commands above.

## `main`

For the order to apply these in, and why the required approval starts at 0, follow
[`automatic-publishing.md`](automatic-publishing.md), "Set it up".

Keep `protect-main` exactly as it is, with no bypass actors, and add a second ruleset for `main`
that carries the review and the checks. Rules from several rulesets on one branch combine, and a
bypass is granted per ruleset, so keeping them apart lets the two bot pushes described below
bypass the review without ever being able to force-push or delete `main`.

| Rule | Setting |
|---|---|
| Restrict deletions | on, in `protect-main` (already set) |
| Block force pushes | on, in `protect-main` (already set) |
| Require status checks to pass | `validate`, `tests` and `generated-files-guard`, each from the GitHub Actions app |
| Require a pull request before merging | 1 required approval |
| Dismiss stale pull request approvals when new commits are pushed | on |
| Require approval of the most recent reviewable push | on |
| Require review from Code Owners | off (below) |

**The checks.** The three required checks are the jobs of `.github/workflows/validate.yml`, which
runs on every pull request with no path filter; `validate` is the job the gates run in.
`generated-files-guard` is skipped when `github-actions[bot]` is the actor, and a job skipped by its
condition reports success, so it does not hold a bot's pull request. Do not require a path-filtered
check: `check` (`registry.yml`), `identity-eval` (`identity-eval.yml`) and `trace`
(`scoring-trace.yml`) never report on a pull request outside their paths, and a required check that
never reports blocks the merge for good. The `publish` jobs run only on a push to `main`.

**The review, and who can give it.** GitHub counts an approval only from an account with write
access, and never from the pull request's author. A delegated reviewer therefore needs the Write
role on the repository, and nothing more. The author rule matters here: the bridge opens its pull
requests with `GH_FETCH_TOKEN`, the maintainer's token (`proposals-bridge.md`, "Switching it on"),
and agent sessions open theirs from the maintainer's account too, so on those the approving review
has to come from a delegated reviewer. That is the intended effect, since no score change reaches
`main` on its author's say-so.

Leave "Require review from Code Owners" off. `.github/CODEOWNERS` names only the maintainer for
`sources/scores/`, `data/products/` and the governance paths, and the maintainer is the author
of most pull requests that touch them, so with it on those pull requests could not be approved by
anyone. Turning it on needs the delegated reviewers added to CODEOWNERS for those paths first.

Put no person, team or role on this ruleset's bypass list. A bypass of the review rule is exactly
an unreviewed path to `main` for a score change.

**The two workflows that commit to `main`.** Two scheduled or merge-triggered workflows commit to
`main` directly rather than through a pull request, both as `github-actions[bot]` with the
workflow token:

- `.github/workflows/regenerate.yml`, after every merge that touches its inputs, commits
  `build/notebook_data.json`, `notebooks/ai-stack-map.py`, `README.md` and
  `tests/goldens/corpus.json`.
- `.github/workflows/long-tail-sync.yml` commits `sources/snapshots/long_tail.json`.

The pull-request and status-check rules refuse both pushes unless the actor they push as bypasses
the review ruleset. Two ways to allow them, a maintainer's choice:

1. Add the GitHub Actions app to the review ruleset's bypass list, if the bypass list offers it.
   No workflow change is needed, but every workflow in the repository with `contents: write`
   then bypasses the review, so before applying it confirm that these two are the only workflows
   that push to `main` (`grep -n "git push" .github/workflows/*.yml`).
2. Push those two commits with a dedicated GitHub App's installation token, and make that app the
   only bypass actor. This narrows the bypass to the two workflows and needs a change to each.

Either way `protect-main` still applies to the bot, so it cannot force-push or delete `main`.
After applying, dispatch `regenerate.yml` once and confirm its push lands.

## `proposals/*`, `proposals-carry/*` and `asset-counters/*`

These branches belong to the two rolling bot workflows, `.github/workflows/proposals.yml` and
`.github/workflows/asset-counters.yml`. Their protection is automated in the workflows and is the
same for both: a branch a person reviewed is held, everything read is carried until `main` holds
it, and every push and delete is leased on the head the run inspected
(`proposals-bridge.md`, "A reviewed pull request is held", "Every push is leased" and "The
asset-counters branch"). The GitHub settings must not undo that, and must treat both families
alike:

- **One ruleset or none.** If a ruleset is ever placed on these branches, give it all three
  patterns, `refs/heads/proposals/**`, `refs/heads/proposals-carry/**` and
  `refs/heads/asset-counters/**`, so neither family can carry a rule the other lacks.
- **No force-push or deletion rule.** A run replaces an unreviewed branch with
  `git push --force-with-lease` and deletes a branch it has nothing for, each leased on the
  inspected SHA; a carry branch is deleted, under its lease, once `main` holds everything on it. A
  `non_fast_forward` or `deletion` rule refuses those pushes, and a run whose push a protected-branch
  rule declines fails rather than retrying. The lease is what keeps a reviewer's commits, and a
  GitHub rule cannot tell a leased push from an unleased one.
- **No pull-request or status-check rule.** These branches are the heads of pull requests, not
  their bases. Their pull requests merge into `main`, where the review and the checks above apply.
- **No push restriction.** Three kinds of actor write to them: the proposals run as the owner of
  `GH_FETCH_TOKEN`, falling back to `github-actions[bot]`; the asset-counters run as
  `github-actions[bot]` only; and a reviewer pushing review commits, which is what makes the run
  hold the branch. A restriction that admits all three adds nothing over write access, and one
  that admits fewer breaks the hold. The weekly adoption reconciliation also writes one carry under
  the same pattern, `proposals-carry/adoption-disagreements`, as `github-actions[bot]`, leased the
  same way (`deploy-evaluation.md`, "The persistent disagreement queue").

So the settings these branches need are none beyond what exists, kept identical across the two
families. A protection added to one workflow's branches is made to both, in the workflows and here.

One interaction with the `main` ruleset: a push by `github-actions[bot]` to an open pull request
starts no CI run (`proposals-bridge.md`, "Switching it on"), so a head commit the asset-counters
run pushed to an already open pull request has no `validate`, `tests` or `generated-files-guard`
result, and the required checks hold its merge until they run. Closing and reopening the pull
request starts its CI on that head.
