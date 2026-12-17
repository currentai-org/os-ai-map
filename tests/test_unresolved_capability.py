"""A capability recorded as unresolved outside the depth ladder.

A record carries `capability.status: unresolved` with an `unresolved_reason` when a person assessed
the axis and the evidence supports no band. It publishes like an unresolved depth-ladder set: a null
shown as "unresolved" with its reason, never n/a; an adoption-only overall score labeled so; no
tier; never `mature`; and out of the stage, so it can neither lift nor lower it. It is not an
abstention (null, `basis: n/a`, no status), which keeps counting on adoption alone, and it must be
held in sources/verification_queue.yaml. docs/reference/capability.md, "An unresolved band", is
normative.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from build.depth_ladder import UNRESOLVED_REASONS
from build.serialize import _row, _stage_and_gaps, build_payload
from build.validate import load_sources, validate_sources
from tests.test_render import _helpers_namespace
from tests.test_validate import _fixture

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = json.loads((ROOT / "docs" / "schemas" / "score.schema.json").read_text())
WEIGHTS = {"adopt": 0.3, "cap": 0.7}


def _unresolved(reason="no_comparable_evidence", **extra) -> dict:
    return {"score": None, "status": "unresolved", "unresolved_reason": reason,
            "basis": "feature_matrix", **extra}


def _row_for(capability: dict, adoption: int = 5, cls: str = "open_weights") -> dict:
    prod = {"display_name": "X", "type": "model"}
    score = {"openness": {"score": 3, "class": cls}, "adoption": {"level": adoption},
             "capability": capability}
    return _row("x", prod, "org", "Org", score, WEIGHTS)


def _bare(capability: dict, adoption: int, cls: str = "open") -> dict:
    return {"openness": {"class": cls}, "adoption": {"level": adoption}, "capability": capability}


# --- the vocabulary -----------------------------------------------------------------------------


def test_every_recordable_reason_has_a_plain_reading():
    """The schema enum is the owner of which codes a record may carry; each needs the text the
    payload publishes beside it, from the one table the depth ladder's codes also live in."""
    cap = SCHEMA["properties"]["capability"]["properties"]
    recordable = cap["unresolved_reason"]["enum"]
    assert cap["status"]["enum"] == ["unresolved"]
    assert set(recordable) <= set(UNRESOLVED_REASONS)
    for code in recordable:
        assert UNRESOLVED_REASONS[code].strip(), code


# --- the payload row ----------------------------------------------------------------------------


def test_an_unresolved_row_has_no_tier_is_never_mature_and_reads_adoption_only():
    row = _row_for(_unresolved(), adoption=5, cls="open_source")
    assert row["overall_score"] == 5.0
    assert row["overall_basis"] == "adoption_only"
    assert row["tier"] is None
    assert row["mature"] is False
    cap = row["capability"]
    assert cap["status"] == "unresolved" and cap["score"] is None
    assert cap["unresolved_reason_text"] == UNRESOLVED_REASONS["no_comparable_evidence"]


def test_an_abstention_keeps_its_tier_and_carries_no_unresolved_text():
    """The same null with `basis: n/a` and no status is an abstention, not an unresolved band."""
    row = _row_for({"score": None, "basis": "n/a"}, adoption=5, cls="open_source")
    assert row["tier"] == "leading" and row["mature"] is True
    assert "unresolved_reason_text" not in row["capability"]


def test_an_unresolved_row_neither_lifts_nor_lowers_the_stage():
    weak = _bare({"score": 2}, 2)
    strong = _bare({"score": 4}, 4)
    for base in ([weak], [weak, strong]):
        alone = _stage_and_gaps(base, WEIGHTS)
        for adoption in (1, 5):
            unresolved = _bare(_unresolved(), adoption)
            together = _stage_and_gaps(base + [unresolved], WEIGHTS)
            assert together["num"] == alone["num"], (base, adoption)
            # Its null capability is read by neither gap reading. Its adoption, a verified fact,
            # still counts where the category-level reading asks whether any fully open product
            # has topped that axis (`_unreached_axes`), as gap-analysis.md says.
            assert ("capability" in together["gaps"]) == ("capability" in alone["gaps"])
    # An abstention at adoption 5 still counts on adoption alone, so it does lift the stage.
    abstaining = _bare({"score": None, "basis": "n/a"}, 5)
    assert (_stage_and_gaps([weak, abstaining], WEIGHTS)["num"]
            > _stage_and_gaps([weak], WEIGHTS)["num"])


def test_an_unresolved_row_is_not_read_as_a_low_band():
    """The same row at band 1 enters the arithmetic and moves the stage; unresolved, it does not."""
    floor = _bare({"score": 1}, 1)
    as_one = _bare({"score": 1}, 5)
    unresolved = _bare(_unresolved(), 5)
    alone = _stage_and_gaps([floor], WEIGHTS)
    assert _stage_and_gaps([floor, as_one], WEIGHTS)["num"] != alone["num"]
    assert _stage_and_gaps([floor, unresolved], WEIGHTS) == alone


def test_the_notebook_shows_a_recorded_unresolved_capability_with_its_reason():
    ns = _helpers_namespace({})
    cap = {**_unresolved(), "unresolved_reason_text": "no designated board ranks the task it does"}
    cell = ns["capability_cell"](cap)
    assert ">unresolved</span>" in cell
    assert 'title="no designated board ranks the task it does"' in cell
    assert "n/a" not in cell


# --- the record gate ----------------------------------------------------------------------------


def _with_capability(capability: dict) -> dict:
    data = _fixture()
    data["scores"]["llama"]["capability"] = capability
    return data


def _queue(tmp_path: Path, held: dict) -> Path:
    path = tmp_path / "verification_queue.yaml"
    path.write_text(yaml.safe_dump({"version": 1, "held": held}))
    return path


HOLD = {"llama": {"capability": {"because": "Unresolved: no comparable evidence.",
                                 "since": "2026-12-17"}}}


def test_a_held_unresolved_capability_passes(tmp_path):
    data = _with_capability(_unresolved())
    assert validate_sources(data, queue_path=_queue(tmp_path, HOLD)) == []


def test_an_unresolved_capability_with_no_hold_is_refused(tmp_path):
    data = _with_capability(_unresolved())
    errs = validate_sources(data, queue_path=_queue(tmp_path, {}))
    assert any("holds no capability axis" in e and "llama" in e for e in errs)
    # A hold on another axis is not a capability hold.
    other = {"llama": {"adoption": HOLD["llama"]["capability"]}}
    errs = validate_sources(data, queue_path=_queue(tmp_path, other))
    assert any("holds no capability axis" in e for e in errs)


def test_an_unresolved_capability_placed_against_a_peer_is_refused(tmp_path):
    data = _with_capability(_unresolved(relative_to="filler-a", relation="at"))
    errs = validate_sources(data, queue_path=_queue(tmp_path, HOLD))
    assert any("places itself against 'filler-a'" in e for e in errs)


@pytest.mark.parametrize("capability, why", [
    (_unresolved() | {"score": 1}, "a band beside the unresolved status"),
    (_unresolved() | {"basis": "n/a"}, "an abstention's basis"),
    (_unresolved() | {"basis": "evaluation_depth"}, "the ladder's basis, which it resolves itself"),
    ({"score": None, "status": "unresolved", "basis": "feature_matrix"}, "no reason"),
    ({"score": None, "unresolved_reason": "no_comparable_evidence", "basis": "feature_matrix"},
     "a reason with no status"),
    (_unresolved(reason="evidence_incomplete"), "a reason only the depth ladder derives"),
])
def test_the_schema_refuses_a_malformed_unresolved_state(tmp_path, capability, why):
    errs = validate_sources(_with_capability(capability), queue_path=_queue(tmp_path, HOLD))
    assert any("llama" in e and "capability" in e for e in errs), why


def test_an_abstention_needs_no_hold(tmp_path):
    data = _with_capability({"score": None, "basis": "n/a"})
    assert validate_sources(data, queue_path=_queue(tmp_path, {})) == []


# --- the corpus ---------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def corpus():
    sources = load_sources(ROOT)
    long_tail = json.loads((ROOT / "sources/snapshots/long_tail.json").read_text())
    payload = build_payload(sources, long_tail, generated="test", version="0", released="test")
    return sources, payload


def test_every_recorded_unresolved_row_publishes_as_unresolved(corpus):
    """Derived from the records, never a census: whatever carries the status publishes it."""
    sources, payload = corpus
    held = (yaml.safe_load((ROOT / "sources/verification_queue.yaml").read_text())
            or {}).get("held") or {}
    recorded = {slug for slug, sc in sources["scores"].items()
                if (sc.get("capability") or {}).get("status") == "unresolved"}
    rows = {r["slug"]: r for c in payload["categories"].values() for r in c["products"]}
    for slug in recorded:
        assert "capability" in (held.get(slug) or {}), slug
        row = rows[slug]
        assert row["capability"]["score"] is None, slug
        assert row["capability"]["unresolved_reason_text"], slug
        assert row["tier"] is None and row["mature"] is False, slug
        if row["overall_score"] is not None:
            assert row["overall_basis"] == "adoption_only", slug
