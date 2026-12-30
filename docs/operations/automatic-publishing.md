# Automatic publishing: stop it, undo it, set it up

Maintainer runbook for [ADR-007](../architecture/adr-007-tested-decisions-publish-automatically.md).
Nothing publishes automatically until a kind is switched on in
[`methods/automation.yaml`](../../methods/automation.yaml).

## Stop everything

Works from a phone. It needs the **Triage** role or higher on the repository.

1. [Open a new issue](https://github.com/currentai-org/os-ai-map/issues/new). Say what is wrong.
2. Add the label `stop-automatic-publishing`.

While an issue with that label is open, nothing starts publishing. A batch already being written
finishes, so check what was published last and undo it if you need to. Someone without the Triage
role can open the issue but can't add the label, so they can ask for a stop and not cause one.

**To start again**, a person closes the issue. ADR-007 says what comes first: the cause is found,
other results with the same cause are fixed, the test is passed again, and a person approves. An issue
that a bot closed still stops everything. To clear one, a person reopens it and closes it.

Anything that publishes runs `uv run python -m build.auto_publish check <kind>` immediately before it
writes, and writes only if that succeeds. If GitHub can't be read, the answer is no. A job on the
platform that publishes without this repository's code has to make the same three checks before its
kind is switched on.

## Undo a batch, or one item of it

An automatic batch is one commit on `main` with a line in its message that names it, such as
`Automatic-batch: recheck/2027-01-15`. In a full clone:

```bash
uv run python -m build.undo_batch list
uv run python -m build.undo_batch undo recheck/2027-01-15 --reason "read a cached page"
uv run python -m build.undo_batch undo product/2027-01-20 --item some-product --reason "duplicate"
```

Commit the result on a branch and open a pull request. The command commits nothing itself.

- A product the batch added loses its category, which takes it off the public map. Its record stays,
  and `sources/automatic_undos.yaml` lists it.
- A changed file goes back to what it was, and edits made since then are kept. If an edit overlaps
  the batch's change, nothing is written and the file is named.
- If taking a product off moves a category's stage, the pull request needs the `stage-move` label.

Scores that the platform publishes are undone there, and each kind's own test has to show that before
it is switched on.

## Set it up

Do these in order. Requiring the checks before step 3 would block the two workflows that commit to
`main`.

| Step | Role it needs | On a phone |
|---|---|---|
| 1. Register the bot | **Organization owner**, or a manager of the organization's GitHub Apps | Yes, in a browser |
| 2. Install it and store its key | **Repository admin**. An organization owner if the organization blocks admins from installing apps | The key is easier on a computer |
| 3. Move the two workflows to the bot | Write, through a pull request | Yes, to merge |
| 4. Require the checks on `main` | **Repository admin** | Yes, in a browser |
| 5. Try the stop switch | Triage | Yes |

The bot is a GitHub App, which belongs to the organization rather than to a person and needs no
password or seat.

### 1. Register the bot

1. Open
   [this filled-in form](https://github.com/organizations/currentai-org/settings/apps/new?name=os-ai-map-bot&description=Commits%20generated%20files%20and%20tested%20automatic%20updates%20to%20os-ai-map&url=https%3A%2F%2Fgithub.com%2Fcurrentai-org%2Fos-ai-map&public=false&webhook_active=false&contents=write&pull_requests=write&issues=write&checks=read).
   If GitHub says the page doesn't exist, your account isn't allowed to do this step.
2. Check the form: the webhook is off, the app can be installed only on this account, and the repository
   permissions are Contents, Pull requests and Issues as "Read and write" and Checks as "Read-only".
   Leave the rest at "No access", above all Administration and Workflows.
3. Press **Create GitHub App**. Note the **Client ID** on the page that opens.
4. Under **Private keys**, press **Generate a private key**. A `.pem` file downloads. Treat it like a
   password: never put it in an issue, a chat or a commit.

### 2. Install it and store its key

1. On the app's page, open **Install App**, choose the organization, then **Only select repositories**
   and `os-ai-map`.
2. In the repository, open
   [Settings, Environments](https://github.com/currentai-org/os-ai-map/settings/environments), press
   **New environment** and name it `map-bot`.
3. Under **Deployment branches and tags**, choose **Selected branches and tags** and add `main`. A
   workflow on any other branch then can't read the key.
4. Add an environment secret named `MAP_BOT_PRIVATE_KEY` with everything in the `.pem` file, including
   its first and last lines.
5. Add an environment variable named `MAP_BOT_CLIENT_ID` with the Client ID.
6. Delete the downloaded file.

### 3. Move the two workflows to the bot

`regenerate.yml` and `long-tail-sync.yml` push to `main` with the bot's token, which they read from the
`map-bot` environment. Steps 1 and 2 come first: without the key, both workflows fail. Then run
`regenerate` once by hand and confirm that it finishes. If it can't get the token, revert the pull
request that moved them.

A push with the bot's token starts other workflows, so both commits say `[skip ci]`. A batch that the bot
commits must not say it, because `regenerate` has to run after one. The commits still name
`github-actions[bot]` as their author, which `build.convert_layout` uses to find the last generated
commit. The bot is the account that pushes them.

### 4. Require the checks on `main`

1. Open [New branch ruleset](https://github.com/currentai-org/os-ai-map/settings/rules/new?target=branch).
   Leave the existing `protect-main` ruleset as it is.
2. Name it `require-checks` and set enforcement to **Active**.
3. In the bypass list, add `os-ai-map-bot` with **Always allow**. Add nobody else.
4. As the target branch, choose **Include default branch**.
5. Turn on **Require a pull request before merging**, with **0** required approvals.
6. Turn on **Require status checks to pass** and add `validate`, `tests` and `generated-files-guard`.
   Leave "Require branches to be up to date" off.
7. Press **Create**, then run `regenerate` once more and confirm that its commit lands.

Zero approvals is deliberate at first. GitHub doesn't let an author approve their own pull request, and
nearly all of them are opened from the maintainer's account, so requiring one would block those merges.
Raise it to 1 when the bot opens its own pull requests and a second reviewer has the Write role
([branch protection](branch-protection.md)).

A pull request opened by `github-actions[bot]` waits for a person to press **Approve workflows to run**.
Once the checks are required, it can't merge before that.

### 5. Try the stop switch

Create the label `stop-automatic-publishing`, then open an issue with it from a phone. Confirm that this
names the issue, and that it names nothing after a person closes it:

```bash
uv run python -c "from build.auto_publish import *; print(stops(load_config()['stop_label'], github))"
```
