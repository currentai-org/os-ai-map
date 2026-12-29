"""Generating sources/ from data/ (`build.convert_layout generate`).

Until data/products/ exists the command does nothing, so these tests build a small repository
whose data/ does hold the products and drive it there.
"""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from build import apply_attributes, candidates, check_corpus_diff, convert_layout, declaration_version, prose_edit
from build.convert_layout import CannotConvert

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "tests" / "fixtures" / "data_format"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "--all")
    git(repo, "commit", "--quiet", "-m", message)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """The example data/, committed with the sources/ generated from it."""
    root = tmp_path / "repo"
    shutil.copytree(EXAMPLES, root)
    git(root, "init", "--quiet", "--initial-branch=main")
    git(root, "config", "user.email", "test@example.invalid")
    git(root, "config", "user.name", "test")
    convert_layout.generate(root)
    commit(root, "start")
    return root


def add_product(root: Path, slug: str, **fields) -> None:
    record = {"name": slug, "display_name": slug.title(), "type": "software", "category": "serving",
              "display_order": 30, "organizations": [{"name": "acme-ai", "role": "owner"}],
              "unscored": True} | fields
    path = root / "data" / "products" / slug[0] / f"{slug}.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({k: v for k, v in record.items() if v is not None},
                                   sort_keys=False))


def roster(root: Path, directory: str, slug: str) -> list[str]:
    return yaml.safe_load((root / "sources" / directory / f"{slug}.yaml").read_text())["products"]


def test_nothing_happens_until_data_holds_the_products(tmp_path, capsys):
    (tmp_path / "data").mkdir()
    shutil.copy(EXAMPLES / "data" / "artifact_types.yaml", tmp_path / "data")
    kept = tmp_path / "sources" / "products" / "by-hand.yaml"
    kept.parent.mkdir(parents=True)
    kept.write_text("name: by-hand\n")
    assert convert_layout.main(["generate", "--root", str(tmp_path)]) == 0
    assert "Nothing to generate" in capsys.readouterr().out
    assert kept.read_text() == "name: by-hand\n"


def test_two_branches_adding_to_the_same_category_and_organization_merge(repo):
    for slug in ("nova", "nimbus"):
        git(repo, "switch", "--quiet", "--create", slug, "main")
        add_product(repo, slug)
        commit(repo, f"add {slug}")
    git(repo, "switch", "--quiet", "main")
    for slug in ("nova", "nimbus"):
        git(repo, "merge", "--quiet", "--no-ff", "--no-edit", slug)  # a conflict would raise
    convert_layout.generate(repo)
    assert roster(repo, "categories", "serving")[-2:] == ["nimbus", "nova"]
    assert {"nimbus", "nova"} <= set(roster(repo, "organizations", "acme-ai"))


def test_a_product_with_no_category_is_on_no_category_roster(repo):
    add_product(repo, "loose", category=None, display_order=None)
    convert_layout.generate(repo)
    assert (repo / "sources" / "products" / "loose.yaml").exists()
    assert "loose" in roster(repo, "organizations", "acme-ai")
    assert not any("loose" in roster(repo, "categories", p.stem)
                   for p in (repo / "sources" / "categories").glob("*.yaml"))


def test_a_removed_record_loses_its_generated_file(repo):
    add_product(repo, "nova")
    convert_layout.generate(repo)
    (repo / "data" / "products" / "n" / "nova.yaml").unlink()
    differing, _, _ = convert_layout.generate(repo)
    assert repo / "sources" / "products" / "nova.yaml" in differing
    assert git(repo, "status", "--porcelain") == ""


def test_a_data_directory_missing_scored_products_removes_nothing(repo):
    """A single new-format file added before the switch would otherwise empty sources/."""
    scored = next((repo / "sources" / "scores").glob("*.yaml")).stem
    (repo / "data" / "products" / scored[0] / f"{scored}.yaml").unlink()
    with pytest.raises(CannotConvert, match=f"{scored}.yaml: no product file"):
        convert_layout.generate(repo)
    assert (repo / "sources" / "products" / f"{scored}.yaml").exists()


def test_check_reports_and_writes_nothing(repo, capsys):
    generated = repo / "sources" / "categories" / "serving.yaml"
    generated.write_text(generated.read_text() + "# by hand\n")
    before = generated.read_text()
    assert convert_layout.main(["generate", "--check", "--root", str(repo)]) == 1
    assert "OUT OF DATE: sources/categories/serving.yaml" in capsys.readouterr().out
    assert generated.read_text() == before


# --- the commit still says what was built -----------------------------------------------------


def test_generated_files_leave_the_commit_an_honest_name_for_the_build(repo):
    """registry.yml runs on the merge commit, before the bot commits the generated files, and the
    tables it publishes name that commit."""
    clean = declaration_version.worktree_is_clean_for_identity
    assert clean(repo)
    add_product(repo, "nova")
    assert not clean(repo), "data/ itself has an uncommitted edit"
    commit(repo, "add nova")
    convert_layout.generate(repo)
    assert git(repo, "status", "--porcelain")
    assert clean(repo)
    generated = repo / "sources" / "products" / "nova.yaml"
    generated.write_text(generated.read_text() + "comments: By hand.\n")
    assert not clean(repo), "a generated file says something data/ doesn't"


@pytest.mark.parametrize("stray", ["sources/products/notes.md", "sources/products/n/nova.yaml",
                                   "sources/categories/.gitkeep"])
def test_only_the_files_that_data_generates_may_be_uncommitted(repo, stray):
    (repo / stray).parent.mkdir(exist_ok=True)
    (repo / stray).write_text("name: stray\n")
    assert not declaration_version.worktree_is_clean_for_identity(repo)


def test_the_digest_includes_a_generated_file_that_is_not_committed_yet(repo, monkeypatch):
    monkeypatch.setattr(declaration_version, "DECLARATION_INPUTS", convert_layout.DIRECTORIES)
    add_product(repo, "nova")
    commit(repo, "add nova")
    convert_layout.generate(repo)
    stray = repo / "sources" / "products" / "stray.yaml"
    stray.write_text("name: stray\n")
    before = declaration_version.declaration_content(repo)
    assert "nova.yaml" in before["products"] and "stray.yaml" not in before["products"]
    stray.unlink()
    commit(repo, "what the bot commits")
    assert declaration_version.declaration_content(repo) == before


# --- the review sheet -------------------------------------------------------------------------


def test_the_review_sheet_reads_changes_in_data(repo):
    base = git(repo, "rev-parse", "HEAD")
    add_product(repo, "nova")
    git(repo, "mv", "data/categories/serving.yaml", "data/categories/hosting.yaml")
    commit(repo, "add a product and rename a category")
    assert check_corpus_diff.touched_products(repo, base) == {"nova"}
    assert check_corpus_diff.renamed_categories(repo, base) == {"serving", "hosting"}


def test_the_review_sheet_reads_a_commit_whose_generated_files_are_behind(repo):
    add_product(repo, "nova")
    head = commit(repo, "add nova")
    with check_corpus_diff._worktree_at(repo, head) as tree:
        assert "nova" in roster(tree, "categories", "serving")


# --- the workflows ----------------------------------------------------------------------------

GENERATE = "uv run python -m build.convert_layout generate"
#: Reads the committed files on purpose, before `generate` replaces them.
EDITS = "Stop if a generated file was edited by hand"
#: What a pull request, a merge or a release reads or publishes, and the one scheduled workflow
#: that writes to data/. The other scheduled ones read what the bot committed.
WORKFLOWS = ("validate", "registry", "regenerate", "scoring-trace", "huggingface", "identity-eval",
             "proposals")


def workflow(name: str) -> dict:
    return yaml.safe_load((ROOT / ".github" / "workflows" / f"{name}.yml").read_text())


@pytest.mark.parametrize("name", WORKFLOWS)
def test_sources_are_generated_before_anything_reads_them(name):
    for job in workflow(name)["jobs"].values():
        commands = [step["run"].strip() for step in job["steps"] if "run" in step
                    and step.get("name") != EDITS]
        first = next(c for c in commands if "python -m build." in c or "pytest" in c)
        assert first == GENERATE, job


def run_step(name: str, step: str, repo: Path, tmp_path: Path,
             **env: str) -> subprocess.CompletedProcess:
    """One step of a workflow, run by bash as GitHub runs it, with the PR's base set to main."""
    steps = [s for job in workflow(name)["jobs"].values() for s in job["steps"]]
    script = next(s["run"] for s in steps if s.get("name") == step)
    script = script.replace("${{ github.base_ref }}", "main").replace("${{ github.repository }}", "o/r")
    return subprocess.run(["bash", "-e", "-c", script], cwd=repo, capture_output=True, text=True,
                          env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path),
                               "GITHUB_OUTPUT": str(tmp_path / "output"), **env})


@pytest.fixture
def published(repo, tmp_path) -> Path:
    """`repo` with an origin, and the other files the bot commits."""
    for path in ("build/notebook_data.json", "notebooks/ai-stack-map.py", "README.md",
                 "tests/goldens/corpus.json"):
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text("\n")
    commit(repo, "the other generated files")
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", "origin.git")
    git(repo, "remote", "add", "origin", str(tmp_path / "origin.git"))
    git(repo, "push", "--quiet", "--set-upstream", "origin", "main")
    return repo


def test_the_bot_commits_new_and_removed_generated_files(published, tmp_path):
    add_product(published, "nova")
    commit(published, "add nova")
    convert_layout.generate(published)
    git(published, "push", "--quiet")
    done = run_step("regenerate", "Commit regenerated artifacts", published, tmp_path)
    assert done.returncode == 0, done.stderr
    assert "sources/products/nova.yaml" in git(published, "ls-tree", "-r", "--name-only", "origin/main")

    (published / "data" / "products" / "n" / "nova.yaml").unlink()
    commit(published, "remove nova")
    convert_layout.generate(published)
    git(published, "push", "--quiet")
    done = run_step("regenerate", "Commit regenerated artifacts", published, tmp_path)
    assert done.returncode == 0, done.stderr
    assert "nova" not in git(published, "ls-tree", "-r", "--name-only", "origin/main")
    assert git(published, "status", "--porcelain") == ""


def test_a_pull_request_cannot_edit_a_generated_file(published, tmp_path):
    guard = "Fail if PR edits files that are generated from data/"
    git(published, "switch", "--quiet", "--create", "change")
    add_product(published, "nova")
    commit(published, "add nova in data/")
    assert run_step("validate", guard, published, tmp_path).returncode == 0
    convert_layout.generate(published)
    commit(published, "and commit the generated files")
    done = run_step("validate", guard, published, tmp_path)
    assert done.returncode == 1 and "sources/categories/serving.yaml" in done.stdout
    shutil.rmtree(published / "data" / "products")
    commit(published, "as before the switch, when sources/ is edited by hand")
    assert run_step("validate", guard, published, tmp_path).returncode == 0


@pytest.fixture
def commands(tmp_path) -> str:
    """A PATH on which `uv` and `gh` succeed and do nothing, for steps that call them."""
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in ("uv", "gh"):
        (folder / name).write_text("#!/bin/sh\ntouch review-sheet.md\necho tail-batch\n")
        (folder / name).chmod(0o755)
    return f"{folder}:/usr/bin:/bin"


UPDATE = "Update the one rolling pull request for this kind"
BRIDGE = {"KIND": "new-candidate", "BRANCH": "proposals/new-candidate", "EXPECTED": "", "OPEN": "",
          "SUPERSEDING": ""}


def test_a_proposed_organization_is_committed_in_data_without_the_generated_files(
        published, tmp_path, commands):
    candidates.write_org(published, {"name": "nova-lab", "display_name": "Nova Lab",
                                     "type": "unknown", "products": []})
    convert_layout.generate(published)
    done = run_step("proposals", UPDATE, published, tmp_path, PATH=commands, **BRIDGE)
    assert done.returncode == 0, done.stderr
    changed = git(published, "diff", "--name-only", "main", "proposals/new-candidate")
    assert changed == "data/organizations/n/nova-lab.yaml"


def test_generated_files_that_are_behind_are_not_taken_for_a_proposal(published, tmp_path, commands):
    add_product(published, "nova")
    commit(published, "merged, and the bot has not run yet")
    convert_layout.generate(published)
    done = run_step("proposals", UPDATE, published, tmp_path, PATH=commands, **BRIDGE)
    assert done.returncode == 0 and "Nothing applied" in done.stdout, done.stderr


def test_a_proposed_organization_goes_to_sources_while_that_is_edited_by_hand(
        published, tmp_path, commands):
    """As after undoing the switch."""
    shutil.rmtree(published / "data" / "products")
    commit(published, "undo the switch")
    git(published, "push", "--quiet")
    candidates.write_org(published, {"name": "nova-lab", "display_name": "Nova Lab",
                                     "type": "unknown", "products": []})
    done = run_step("proposals", UPDATE, published, tmp_path, PATH=commands, **BRIDGE)
    assert done.returncode == 0, done.stderr
    changed = git(published, "diff", "--name-only", "main", "proposals/new-candidate")
    assert changed == "sources/organizations/nova-lab.yaml"


# --- the commands that write a record ---------------------------------------------------------


def test_a_prose_edit_survives_generating(repo, monkeypatch):
    monkeypatch.setattr(prose_edit, "ROOT", repo)
    add_product(repo, "nova", description="An old description.")
    assert prose_edit.edit_description("nova", "A server for language models.") is None
    convert_layout.generate(repo)
    generated = yaml.safe_load((repo / "sources" / "products" / "nova.yaml").read_text())
    assert generated["description"] == "A server for language models."


def test_a_steward_is_added_and_replaced_among_the_organizations(repo, tmp_path):
    add_product(repo, "nova")
    ledger = tmp_path / "steward.jsonl"

    def steward(name: str) -> apply_attributes.Report:
        ledger.write_text(f'{{"slug": "nova", "steward": "{name}", "confidence": "high", '
                          '"evidence": "https://example.org/governance"}\n')
        report = apply_attributes.apply("steward", [ledger], root=repo, write=True, overwrite=True)
        convert_layout.generate(repo)
        return report

    generated = repo / "sources" / "products" / "nova.yaml"
    assert not steward("birch-lab").failed
    assert yaml.safe_load(generated.read_text())["steward"] == "birch-lab"
    assert steward("birch-lab").count(apply_attributes.UNCHANGED) == 1
    assert steward("acme-ai").failed, "acme-ai owns it"
    assert not steward("commons-foundation").failed
    assert yaml.safe_load(generated.read_text())["steward"] == "commons-foundation"


def test_a_steward_with_a_start_date_is_not_replaced(repo, tmp_path):
    organizations = [{"name": "acme-ai", "role": "owner"},
                     {"name": "birch-lab", "role": "steward", "start_date": "2024-01-01"}]
    add_product(repo, "nova", organizations=organizations)
    path = convert_layout.record_path(repo, "products", "nova")
    before = path.read_text()
    ledger = tmp_path / "steward.jsonl"
    ledger.write_text('{"slug": "nova", "steward": "commons-foundation", "confidence": "high", '
                      '"evidence": "https://example.org/governance"}\n')
    report = apply_attributes.apply("steward", [ledger], root=repo, write=True, overwrite=True)
    assert report.count(apply_attributes.REJECTED) == 1
    assert "start date" in report.rows[0].reason
    assert path.read_text() == before


# --- an edit merged into a generated file -----------------------------------------------------

ORG = "sources/organizations/acme-ai.yaml"


def edit(repo: Path, old: str, new: str, path: str = ORG) -> None:
    text = (repo / path).read_text()
    assert old in text
    (repo / path).write_text(text.replace(old, new, 1))


def names(paths: list[Path], repo: Path) -> list[str]:
    return [str(path.relative_to(repo)) for path in paths]


@pytest.fixture
def after_the_bot(published, tmp_path) -> Path:
    """`published` after the bot has committed the generated files once."""
    add_product(published, "nova")
    commit(published, "add nova")
    convert_layout.generate(published)
    git(published, "push", "--quiet")
    done = run_step("regenerate", "Commit regenerated artifacts", published, tmp_path)
    assert done.returncode == 0, done.stderr
    # GitHub's runner commits as the bot. The step sets that in the checkout it is about to lose.
    git(published, "config", "user.email", "test@example.invalid")
    return published


def test_an_edit_merged_into_a_generated_file_is_named_and_not_undone(after_the_bot, capsys):
    repo = after_the_bot
    assert convert_layout.hand_edits(repo) == []
    edit(repo, "display_name: ", "display_name: New ")
    commit(repo, "an edit checked before the switch")
    add_product(repo, "nimbus")
    commit(repo, "a later change in data/")
    assert convert_layout.main(["hand-edits", "--root", str(repo)]) == 1
    printed = capsys.readouterr().out
    assert f"EDITED BY HAND: {ORG}" in printed and "categories/serving" not in printed


def test_an_edit_made_in_data_too_is_not_reported(after_the_bot):
    repo = after_the_bot
    [record] = (repo / "data" / "organizations").rglob("acme-ai.yaml")
    edit(repo, "display_name: ", "display_name: New ")
    edit(repo, "display_name: ", "display_name: New ", str(record.relative_to(repo)))
    commit(repo, "the same edit in both")
    assert convert_layout.hand_edits(repo) == []


def test_a_product_file_added_or_removed_by_hand_is_reported(after_the_bot):
    repo = after_the_bot
    (repo / "sources" / "products" / "by-hand.yaml").write_text("name: by-hand\n")
    (repo / "sources" / "products" / "nova.yaml").unlink()
    commit(repo, "add one and remove one")
    assert names(convert_layout.hand_edits(repo), repo) == [
        "sources/products/by-hand.yaml", "sources/products/nova.yaml"]


def test_another_bots_commit_counts_as_an_edit(after_the_bot):
    """The proposals workflow's pull requests are squashed under the same address."""
    repo = after_the_bot
    edit(repo, "display_name: ", "display_name: New ")
    git(repo, "config", "user.email", convert_layout.BOT_EMAIL)
    commit(repo, "chore(proposals): apply new-candidate proposals")
    assert names(convert_layout.hand_edits(repo), repo) == [ORG]


def test_before_the_bots_first_commit_only_a_difference_in_layout_is_accepted(repo):
    edit(repo, "display_name: ", "display_name:   ")
    commit(repo, "as the switch leaves files it will reformat")
    assert convert_layout.hand_edits(repo) == []
    edit(repo, "display_name: ", "display_name: New ")
    commit(repo, "an edit")
    assert names(convert_layout.hand_edits(repo), repo) == [ORG]


def test_the_edit_check_runs_first_and_can_be_overridden():
    steps = workflow("regenerate")["jobs"]["regenerate"]["steps"]
    commands = [step.get("run", "").strip() for step in steps]
    check = next(step for step in steps if step.get("name") == EDITS)
    assert commands.index(check["run"]) < commands.index(GENERATE)
    assert "discard_edits" in check["if"]
