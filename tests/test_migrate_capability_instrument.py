"""`build/migrate_capability_instrument.py`: only the basis, its detail and one named `shows` move,
and a rerun is a no-op."""

from __future__ import annotations

import pytest
import yaml

from build.migrate_capability_instrument import EDITS, Edit, migrate_text, plan

# The note is folded across lines on purpose: a line-oriented edit of the neighboring
# `basis` line is what would splice into it. There is no `basis_detail`, so the migration
# has to insert one.
RECORD = """\
product: example
capability:
  score: 5
  basis: benchmark
  value: The paper reports that the corpus this tool builds trains better models than other
    open pretraining datasets.
  confidence: high
  note: The tool is judged through the corpus it builds, since it has no benchmark of its own,
    and that corpus outperforms other open pretraining datasets.
  last_verified: '2026-09-29'
  sources:
  - url: https://example.org/paper
    shows: better-performing LLMs
    accessed: '2026-09-29'
    http_status: 200
    content_sha256: '0000'
"""

TO_TRAINING_VALUE = Edit("benchmark", "training_value", "ablation", "a controlled training comparison")


def test_moves_only_the_basis_and_its_detail():
    out = migrate_text(RECORD, TO_TRAINING_VALUE)
    before, after = yaml.safe_load(RECORD), yaml.safe_load(out)
    assert after["capability"]["basis"] == "training_value"
    assert after["capability"]["basis_detail"] == "ablation"
    after["capability"]["basis"] = "benchmark"
    del after["capability"]["basis_detail"]
    assert after == before
    # basis_detail lands directly under basis, and no other line changed.
    lines = out.splitlines()
    assert lines[lines.index("  basis: training_value") + 1] == "  basis_detail: ablation"
    assert [line for line in lines if "basis" not in line] == [
        line for line in RECORD.splitlines() if "basis" not in line
    ]


def test_rewrites_one_named_shows_and_nothing_else_in_the_source():
    edit = Edit("benchmark", "benchmark", "a measured figure", "the figure",
                ("https://example.org/paper", {"shows": "better-performing LLMs, and 64% MMLU"}))
    out = migrate_text(RECORD, edit)
    source = yaml.safe_load(out)["capability"]["sources"][0]
    assert source == {**yaml.safe_load(RECORD)["capability"]["sources"][0],
                      "shows": "better-performing LLMs, and 64% MMLU"}
    assert migrate_text(out, edit) is None


def test_rerun_is_a_no_op():
    once = migrate_text(RECORD, TO_TRAINING_VALUE)
    assert migrate_text(once, TO_TRAINING_VALUE) is None


def test_refuses_a_record_the_census_no_longer_describes():
    with pytest.raises(ValueError, match="expected 'n/a' or 'training_value'"):
        migrate_text(RECORD, Edit("n/a", "training_value", "ablation", "x"))


def test_every_entry_names_a_known_instrument_and_its_evidence():
    known = {"feature_matrix", "benchmark", "training_value", "evaluation_depth", "n/a"}
    for slug, edit in EDITS.items():
        assert edit.old in known and edit.new in known, slug
        assert edit.detail.strip() and edit.why.strip(), slug
        if edit.new == "training_value":
            # docs/reference/capability.md: basis_detail names the kind of training evidence.
            assert edit.detail in {"ablation", "superseded"}, slug


def test_plan_reads_the_listed_files(tmp_path):
    scores = tmp_path / "sources" / "scores"
    scores.mkdir(parents=True)
    (scores / "example.yaml").write_text(RECORD)
    changes = plan(tmp_path, {"example": TO_TRAINING_VALUE})
    assert list(changes) == [scores / "example.yaml"]
    (scores / "example.yaml").write_text(changes[scores / "example.yaml"])
    assert plan(tmp_path, {"example": TO_TRAINING_VALUE}) == {}
