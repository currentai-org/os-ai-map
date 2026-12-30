"""An automatic batch, or one item of it, can be taken back without losing a record or a later edit."""
from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path

import pytest
import yaml

import build.check_retirement as check_retirement
from build.undo_batch import ROOT, UNDOS, Refused, batches, undo

TODAY = date(2027, 1, 21)
RECORD = "name: {0}\ncategory: serving\ndisplay_order: 10\ndescription: The {0} server.\n"
SCORE = "product: old\nopenness:\n  score: 5\n  note: open\n  class: open_source\n  last_verified: '{}'\n"


def commit(root: Path, message: str, files: dict[str, str]) -> None:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", message],
                   cwd=root, check=True)


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    commit(tmp_path, "start", {str(UNDOS): (ROOT / UNDOS).read_text(),
                               "sources/scores/old.yaml": SCORE.format("2026-12-01"),
                               "sources/allowlists/hand.txt": "old\n",
                               "sources/registry/serving.yaml": "- alpha\n"})
    commit(tmp_path, "add\n\nAutomatic-batch: product/2027-01-20\n", {
        "data/products/a/alpha.yaml": RECORD.format("alpha"), "data/products/b/beta.yaml": RECORD.format("beta"),
        "sources/scores/alpha.yaml": "product: alpha\n", "sources/registry/serving.yaml": "[]\n"})
    commit(tmp_path, "date\n\nAutomatic-batch: recheck/2027-01-20\n",
           {"sources/scores/old.yaml": SCORE.format("2027-01-20"), "sources/allowlists/hand.txt": ""})
    return tmp_path


def read(root: Path, name: str) -> str:
    return (root / name).read_text()


def test_undoing_one_product_takes_only_it_off_the_map_and_keeps_its_record(repo):
    undo(repo, "product/2027-01-20", ["alpha"], "a duplicate", TODAY)
    assert read(repo, "data/products/a/alpha.yaml") == "name: alpha\ndescription: The alpha server.\n"
    assert read(repo, "data/products/b/beta.yaml") == RECORD.format("beta")
    assert (repo / "sources/scores/alpha.yaml").exists()
    assert yaml.safe_load(read(repo, str(UNDOS)))["undone"] == [
        {"product": "alpha", "batch": "product/2027-01-20", "date": "2027-01-21", "reason": "a duplicate"}]
    assert read(repo, str(UNDOS)).startswith("# Products")


def test_undoing_a_whole_batch_reaches_every_product_and_names_what_it_leaves(repo):
    written, left = undo(repo, "product/2027-01-20", [], "wrong prompt", TODAY)
    assert {"data/products/a/alpha.yaml", "data/products/b/beta.yaml"} <= set(written)
    assert "sources/registry/serving.yaml" in left
    assert read(repo, "sources/registry/serving.yaml") == "[]\n"


def test_undoing_a_recheck_restores_the_earlier_date_and_the_allowlist_it_left(repo):
    undo(repo, "recheck/2027-01-20", [], "a cached page", TODAY)
    assert read(repo, "sources/allowlists/hand.txt") == "old\n"
    assert read(repo, "sources/scores/old.yaml") == SCORE.format("2026-12-01")


def test_an_edit_made_after_the_batch_survives_the_undo(repo):
    edited = SCORE.format("2027-01-20").replace("product: old", "product: old\nreviewed: true")
    commit(repo, "a person's edit", {"sources/scores/old.yaml": edited})
    undo(repo, "recheck/2027-01-20", [], "a cached page", TODAY)
    assert read(repo, "sources/scores/old.yaml") == edited.replace("2027-01-20", "2026-12-01")


def test_an_overlapping_edit_refuses_and_writes_nothing(repo):
    commit(repo, "a person's date", {"sources/scores/old.yaml": SCORE.format("2027-01-21")})
    with pytest.raises(Refused, match="old.yaml"):
        undo(repo, "recheck/2027-01-20", [], "r", TODAY)
    assert read(repo, "sources/scores/old.yaml") == SCORE.format("2027-01-21")


def test_an_unknown_item_or_batch_or_a_dirty_checkout_is_refused(repo):
    with pytest.raises(Refused, match="gamma"):
        undo(repo, "product/2027-01-20", ["gamma"], "r", TODAY)
    with pytest.raises(Refused, match="0 commits"):
        undo(repo, "product/1999-01-01", [], "r", TODAY)
    (repo / "stray").write_text("x")
    with pytest.raises(Refused, match="uncommitted"):
        undo(repo, "product/2027-01-20", [], "r", TODAY)


def test_a_batch_name_used_twice_is_refused(repo):
    commit(repo, "again\n\nAutomatic-batch: recheck/2027-01-20\n", {"x": "1"})
    assert len(batches(repo)) == 2
    with pytest.raises(Refused, match="2 commits"):
        undo(repo, "recheck/2027-01-20", [], "r", TODAY)


@pytest.mark.parametrize(("break_it", "status"), [
    (lambda root: None, 0),
    (lambda root: (root / "data/products/a/alpha.yaml").unlink(), 1),
    (lambda root: (root / UNDOS).write_text("undone: []\n"), 1),
])
def test_retirement_gate_passes_an_undone_product_only_while_its_record_and_entry_exist(
        repo, monkeypatch, break_it, status):
    def payload(*slugs):
        return json.dumps({"categories": {"serving": {"products": [{"slug": slug} for slug in slugs]}},
                           "aliases": {"products": {}}})
    commit(repo, "payload", {check_retirement.PAYLOAD: payload("alpha", "beta")})
    undo(repo, "product/2027-01-20", ["alpha"], "a duplicate", TODAY)
    (repo / check_retirement.PAYLOAD).write_text(payload("beta"))
    break_it(repo)
    monkeypatch.setattr(check_retirement, "ROOT", repo)
    assert check_retirement.main() == status
