"""`build/migrate_capability_basis.py`: only `capability.basis` moves, and a rerun is a no-op."""

from __future__ import annotations

import pytest
import yaml

from build.migrate_capability_basis import RELABEL, migrate_text, plan

# The note is folded across lines on purpose: a line-oriented edit of the neighboring
# `basis` line is what would splice into it.
RECORD = """\
product: example
capability:
  score: 4
  basis: feature_matrix
  value: 'Engine: 1703 tok/s on Llama 3.1 405B'
  confidence: medium
  note: The vendor reports 1,703 tokens per second on a 405B model, which is strong but
    measured on its own hardware rather than by an independent harness.
  basis_detail: vendor-reported throughput
  last_verified: '2026-09-29'
  sources:
  - url: https://example.org/post
    shows: 1703 token/s
"""


def test_relabels_only_the_basis():
    out = migrate_text(RECORD, "feature_matrix", "benchmark")
    before, after = yaml.safe_load(RECORD), yaml.safe_load(out)
    assert after["capability"]["basis"] == "benchmark"
    after["capability"]["basis"] = "feature_matrix"
    assert after == before
    assert [line for line in out.splitlines() if "basis:" not in line] == [
        line for line in RECORD.splitlines() if "basis:" not in line
    ]


def test_rerun_is_a_no_op():
    once = migrate_text(RECORD, "feature_matrix", "benchmark")
    assert migrate_text(once, "feature_matrix", "benchmark") is None


def test_refuses_a_record_the_census_no_longer_describes():
    with pytest.raises(ValueError, match="expected 'n/a' or 'benchmark'"):
        migrate_text(RECORD, "n/a", "benchmark")


def test_every_entry_moves_between_two_known_instruments():
    known = {"feature_matrix", "benchmark", "training_value", "evaluation_depth", "n/a"}
    for slug, (old, new, why) in RELABEL.items():
        assert old in known and new in known and old != new, slug
        assert why.strip(), slug


def test_plan_reads_the_listed_files(tmp_path):
    scores = tmp_path / "sources" / "scores"
    scores.mkdir(parents=True)
    (scores / "example.yaml").write_text(RECORD)
    changes = plan(tmp_path, {"example": ("feature_matrix", "benchmark", "a measured figure")})
    assert list(changes) == [scores / "example.yaml"]
    (scores / "example.yaml").write_text(changes[scores / "example.yaml"])
    assert plan(tmp_path, {"example": ("feature_matrix", "benchmark", "a measured figure")}) == {}
