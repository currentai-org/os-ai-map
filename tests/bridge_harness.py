"""Run the bridge workflows' own `run` steps from pytest, day after day, against a local bare remote.

`tests/test_bridge_days.py` uses this to show that a candidate or a counter reading survives
consecutive daily runs that fail to publish, and is delivered once publication succeeds. The steps
are the workflow files' bash, unchanged, run in order with `bash -e` as Actions runs them:
`GITHUB_ENV` is carried between steps, `if: env.HELD ...` and `always()` are honored, and a failed
step skips the rest. What a test cannot reach is stood in for, and nothing else:

- `uv run python -m <module>` runs this file as a script (`shim`). `build.proposals` runs for real
  with the clone as its root, except that `read` takes the day's window from a file instead of the
  warehouse and `apply` resolves artifacts through a canned registry (`HTTP`). The gates and the
  review sheet, which need the whole corpus, pass. `build.snapshot_counters` runs for real on the
  clone's history, with `--live` reading the day's readings from `FRESH`.
- `gh` keeps the pull requests in a JSON file (`GH_STATE`), and fails the subcommands named in
  `GH_FAIL`, the way a refused API call does. A pull request whose branch is gone reads as closed.
- The weekly adoption reconciliation's read comes from the file `READ` names: `build.adoption_freshness`
  writes it where the workflow asks and reports nothing else (with `DATES`, it also appends a line
  to the score file `DATES` names, as a re-dated axis would change it), and its own gates pass.
  `build.disagreement_queue` runs for real with the clone as its root, its `check` gate included.
  `GATE_FAIL` makes the weekly run's gates fail (`build.check_verification`).
- A pre-receive hook on the bare remote declines a branch while a marker file names it (`block`),
  the way a protected branch does. `RACE_CARRY` makes someone else push to the carry branch just
  before the run writes it, so the run's lease is refused.

Every `${{ ... }}` expression becomes a fixed value: tokens are `tok`, the repository is `o/r`.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
URL = "https://x-access-token:tok@github.com/o/r.git"

HOOK = """#!/bin/sh
while read old new ref; do
  if [ -e "$GIT_DIR/blocked/$(echo "$ref" | tr / _)" ]; then
    echo "protected branch hook declined"
    exit 1
  fi
done
"""


def git(cwd: Path, *args: str, env: dict | None = None) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True,
                          text=True).stdout.strip()


class Remote:
    """A bare remote, the tools a run calls, and the state a test inspects between days."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.bare = tmp / "remote.git"
        self.bin = tmp / "bin"
        self.bin.mkdir()
        self.gitconfig = tmp / "gitconfig"
        self.gitconfig.write_text(
            "[user]\n\tname = person\n\temail = person@example.org\n"
            "[init]\n\tdefaultBranch = main\n"
            f'[url "{self.bare}"]\n\tinsteadOf = {URL}\n')
        self.env = {"PATH": f"{self.bin}:{os.environ['PATH']}", "HOME": str(tmp),
                    "GIT_CONFIG_GLOBAL": str(self.gitconfig), "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_TERMINAL_PROMPT": "0", "GH_STATE": str(tmp / "gh.json"),
                    "REMOTE": str(self.bare), "PYTHONPATH": str(REPO)}
        (tmp / "gh.json").write_text(json.dumps({"next": 1, "prs": []}))
        for tool, mode in (("uv", "uv"), ("gh", "gh")):
            path = self.bin / tool
            path.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{Path(__file__).resolve()}" {mode} "$@"\n')
            path.chmod(0o755)
        git(tmp, "init", "-q", "--bare", str(self.bare), env=self.env)
        (self.bare / "hooks" / "pre-receive").write_text(HOOK)
        (self.bare / "hooks" / "pre-receive").chmod(0o755)
        (self.bare / "blocked").mkdir()
        self.day_no = 0

    def seed(self, write) -> None:
        """Put a first commit on main: `write(root)` lays out its files."""
        seed = self.tmp / "seed"
        git(self.tmp, "clone", "-q", str(self.bare), str(seed), env=self.env)
        write(seed)
        git(seed, "add", "-A", env=self.env)
        git(seed, "commit", "-q", "-m", "base", env=self.env)
        git(seed, "push", "-q", "origin", "HEAD:refs/heads/main", env=self.env)

    def block(self, branch: str, on: bool = True) -> None:
        marker = self.bare / "blocked" / f"refs/heads/{branch}".replace("/", "_")
        if on:
            marker.touch()
        else:
            marker.unlink(missing_ok=True)

    def head(self, branch: str) -> str:
        out = git(self.tmp, "ls-remote", str(self.bare), f"refs/heads/{branch}", env=self.env)
        return out.split("\t")[0] if out else ""

    def show(self, branch: str, path: str) -> str:
        sha = self.head(branch)
        if not sha:
            return ""
        return git(self.bare, "show", f"{sha}:{path}", env=self.env)

    def prs(self) -> list[dict]:
        state = json.loads(Path(self.env["GH_STATE"]).read_text())
        return [pr for pr in state["prs"] if pr["state"] == "open" and self.head(pr["head"])]

    def merge(self, branch: str) -> None:
        """Merge the open pull request of `branch` (a fast-forward) and delete its branch."""
        sha = self.head(branch)
        git(self.bare, "update-ref", "refs/heads/main", sha, env=self.env)
        git(self.bare, "update-ref", "-d", f"refs/heads/{branch}", sha, env=self.env)
        state = json.loads(Path(self.env["GH_STATE"]).read_text())
        for pr in state["prs"]:
            if pr["head"] == branch and pr["state"] == "open":
                pr["state"] = "merged"
        Path(self.env["GH_STATE"]).write_text(json.dumps(state))

    def review(self, branch: str) -> str:
        """A person pushes a commit of their own to `branch`."""
        sha = self.head(branch)
        tree = git(self.bare, "rev-parse", f"{sha}^{{tree}}", env=self.env)
        env = {**self.env, "GIT_AUTHOR_EMAIL": "reviewer@example.org",
               "GIT_COMMITTER_EMAIL": "reviewer@example.org"}
        commit = git(self.bare, "commit-tree", tree, "-p", sha, "-m", "Review", env=env)
        git(self.bare, "update-ref", f"refs/heads/{branch}", commit, sha, env=env)
        return commit

    def day(self, workflow: str, job: str, **env: str) -> tuple[bool, str]:
        """One scheduled run: a fresh clone of main, then the job's steps in order."""
        self.day_no += 1
        work = self.tmp / f"run-{self.day_no}"
        git(self.tmp, "clone", "-q", str(self.bare), str(work), env=self.env)
        return run_job(REPO / ".github" / "workflows" / workflow, job, work,
                       {**self.env, **{k: str(v) for k, v in env.items()}})


def _expressions(text: str) -> str:
    text = text.replace("${{ github.repository }}", "o/r")
    text = text.replace("${{ inputs.since_days || 7 }}", "7")
    return re.sub(r"\$\{\{[^}]*\}\}", "tok", text)


def run_job(workflow: Path, job: str, cwd: Path, env: dict) -> tuple[bool, str]:
    """Run the job's `run` steps in `cwd`. Returns (every step passed, the combined output)."""
    spec = yaml.safe_load(workflow.read_text())["jobs"][job]
    env = {**env, **{k: _expressions(str(v)) for k, v in (spec.get("env") or {}).items()
                     if "${{" not in str(v)}}
    github_env = cwd.parent / f"{cwd.name}.env"
    env["GITHUB_ENV"] = str(github_env)
    failed, log = False, []
    for step in spec["steps"]:
        run = step.get("run")
        if run is None or run.strip() == "uv sync --locked":
            continue
        condition = step.get("if", "")
        if failed and "always()" not in condition:
            continue
        held = env.get("HELD") == "1"
        if (condition == "env.HELD != '1'" and held) or (condition == "env.HELD == '1'" and not held):
            continue
        github_env.write_text("")
        step_env = {**env, **{k: _expressions(str(v)) for k, v in (step.get("env") or {}).items()}}
        done = subprocess.run(["bash", "-e", "-c", _expressions(run)], cwd=cwd, env=step_env,
                              capture_output=True, text=True, check=False)
        log.append(f"--- {step.get('name')}: exit {done.returncode}\n{done.stdout}{done.stderr}")
        for line in github_env.read_text().splitlines():
            key, _, value = line.partition("=")
            env[key] = value
        if done.returncode != 0:
            failed = True
    return not failed, "\n".join(log)


# --- the stand-ins, run as `python tests/bridge_harness.py uv|gh ...` ---------------------------

def _race_carry(branch: str) -> None:
    """Someone else pushes a commit to the carry branch, keeping its content."""
    bare = Path(os.environ["REMOTE"])
    sha = subprocess.run(["git", "rev-parse", "--verify", "-q", f"refs/heads/{branch}"], cwd=bare,
                         capture_output=True, text=True, check=False).stdout.strip()
    if not sha:
        return
    tree = git(bare, "rev-parse", f"{sha}^{{tree}}")
    commit = git(bare, "commit-tree", tree, "-p", sha, "-m", "A person's edit")
    git(bare, "update-ref", f"refs/heads/{branch}", commit, sha)


def _uv(argv: list[str]) -> int:
    assert argv[:2] in (["run", "python"],) and argv[2] == "-m", argv
    module, args = argv[3], argv[4:]
    root = Path.cwd()
    if module == "build.proposals":
        from build import candidates, proposals
        if args[0] == "read":
            args = [a for i, a in enumerate(args)
                    if a != "--since-days" and (i == 0 or args[i - 1] != "--since-days")]
            args += ["--from-file", os.environ["WINDOW"]]
        if args[0] == "apply":
            canned = json.loads(os.environ.get("HTTP", "{}"))

            def http(url: str):
                for suffix, (status, body) in canned.items():
                    if url.endswith(suffix):
                        return status, body
                return 404, None
            candidates.http_json = http
        if args[0] == "carry" and os.environ.get("RACE_CARRY"):
            _race_carry(args[args.index("--branch") + 1])
        return proposals.main(args, root=root)
    if module == "build.snapshot_counters":
        from build import snapshot_counters as sc
        history = root / "sources" / "snapshots" / "asset_counters.csv"
        sc.HISTORY = history
        sc.read_history.__defaults__ = (history,)
        sc.write_history.__defaults__ = (history,)
        sc.declarations = lambda root=None: {}
        if "--live" in args:
            if os.environ.get("LIVE_FAIL"):
                print("the warehouse did not answer", file=sys.stderr)
                return 1
            fresh = {"github_release": json.loads(os.environ.get("FRESH", "[]"))}
            rows, added = sc.merge(sc.read_history(), fresh, "2026-12-17")
            sc.write_history(rows)
            print(f"appended {added} new row(s)")
            return 0
        sys.argv = ["snapshot_counters", *args]
        return sc.main()
    if module == "build.adoption_freshness":
        read = Path(os.environ["READ"]).read_text()
        Path(args[args.index("--json-out") + 1]).write_text(read)
        for flag in ("--queue", "--declined"):
            if flag in args:
                Path(args[args.index(flag) + 1]).write_text("none\n")
        if os.environ.get("DATES"):                    # a date moved: a score file changes
            with (root / os.environ["DATES"]).open("a") as score:
                score.write(f"# re-dated {os.environ.get('FAKE_DATE', '')}\n")
        print("reconciliation read from", os.environ["READ"])
        return 0
    if module == "build.convert_layout":
        from build import convert_layout
        return convert_layout.main([*args, "--root", str(root)])
    if module == "build.disagreement_queue":
        from build import disagreement_queue
        return disagreement_queue.main(args, root=root)
    if module == "build.check_verification" and os.environ.get("GATE_FAIL"):
        print("a gate failed", file=sys.stderr)
        return 1
    if module in ("build.preflight", "build.check_redate", "build.validate", "build.snapshot_source_runs",
                  "build.check_reconciliation", "build.check_verification", "build.check_adoption",
                  "build.check_package_channel"):
        return 0
    if module == "build.check_corpus_diff":
        Path(args[args.index("--sheet") + 1]).write_text("review sheet\n")
        return 0
    print(f"bridge_harness: no stand-in for {module}", file=sys.stderr)
    return 2


def _gh(argv: list[str]) -> int:
    path = Path(os.environ["GH_STATE"])
    state = json.loads(path.read_text())
    sub = argv[1] if len(argv) > 1 else ""
    if f"{argv[0]}-{sub}" in os.environ.get("GH_FAIL", "").split(","):
        print(f"HTTP 502: gh {argv[0]} {sub} failed", file=sys.stderr)
        return 1

    def opt(name: str) -> str:
        return argv[argv.index(name) + 1] if name in argv else ""

    def branch_exists(branch: str) -> bool:
        return bool(subprocess.run(["git", "ls-remote", os.environ["REMOTE"], f"refs/heads/{branch}"],
                                   capture_output=True, text=True, check=False).stdout.strip())

    def find(number: str) -> dict:
        return next(pr for pr in state["prs"] if str(pr["number"]) == str(number))

    if sub == "list":
        for pr in state["prs"]:
            if pr["head"] == opt("--head") and pr["state"] == "open" and branch_exists(pr["head"]):
                print(pr["number"])
    elif sub == "view":
        for label in find(argv[2])["labels"]:
            print(label)
    elif sub == "create":
        head = opt("--head") or subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"],
                                               capture_output=True, text=True, check=True).stdout.strip()
        state["prs"].append({"number": state["next"], "head": head, "state": "open",
                             "labels": [opt("--label")] if opt("--label") else []})
        state["next"] += 1
    elif sub == "edit":
        pr = find(argv[2])
        if "--remove-label" in argv:
            pr["labels"] = [label for label in pr["labels"] if label != opt("--remove-label")]
    elif sub == "close":
        find(argv[2])["state"] = "closed"
    path.write_text(json.dumps(state))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(REPO))
    mode, rest = sys.argv[1], sys.argv[2:]
    sys.exit(_uv(rest) if mode == "uv" else _gh(rest))
