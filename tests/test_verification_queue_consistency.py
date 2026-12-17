"""An axis cannot be both held in the verification queue and carrying a confirmation date.

`sources/verification_queue.yaml` holds axes a re-read opened, worked, and could not settle.
`last_verified` means the axis WAS confirmed. The two are mutually exclusive: a held axis is
by definition not confirmed, so it must not carry a date (it falls back to its commit date).

This existed as drift once — eight axes were re-fetched on 2026-08-13, dated, and left in the
hold queue with unresolved reasons, so the corpus claimed both at once. This gate rejects that
state, per the "never both" rule in docs/workflows/refresh-category.md.
"""

from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent


def test_no_axis_is_both_held_and_verified():
    queue = yaml.safe_load((REPO / "sources" / "verification_queue.yaml").read_text())
    held = (queue or {}).get("held") or {}
    problems = []
    for slug, axes in held.items():
        score_file = REPO / "sources" / "scores" / f"{slug}.yaml"
        if not score_file.exists():
            problems.append(f"{slug}: held in queue but no score file")
            continue
        score = yaml.safe_load(score_file.read_text()) or {}
        for axis in axes:
            axis_data = score.get(axis) or {}
            if axis_data.get("last_verified") is not None:
                problems.append(
                    f"{slug}.{axis}: held in verification_queue.yaml AND carries "
                    f"last_verified {axis_data['last_verified']!r} — a held axis is not confirmed"
                )
    assert not problems, "held-and-verified contradictions:\n" + "\n".join(problems)


def test_every_published_axis_is_dated_or_held():
    """The other half of "never both": a published axis is confirmed or held, never neither.

    Releasing a hold deletes its entry, so this is what makes a released hold leave a date behind,
    and the dating gates then decide whether that date was earned: the invariant in
    `build/check_verification.py`, which on a machine-routed adoption axis accepts only a date a
    scheduled agreement derived. A hold released with no date fails here, and one released with a
    date its condition did not earn fails there. `build/axis_assessments.py` owns the status
    contract and fails closed on an axis that is neither; this runs it over the published corpus so
    the failure names the axis.
    """
    from build import axis_assessments

    try:
        axis_assessments.axis_assessments(
            *axis_assessments.load_inputs(REPO),
            declaration_version_id="test-declaration-version", source_git_sha="test-git-sha",
        )
    except ValueError as breach:
        pytest.fail(str(breach))


def test_holds_on_ended_products_are_closed_as_ended_and_only_there():
    """An ended product's undated axes are not waiting on anything (R-2026-12-14-a), so each of
    its holds says so with `settled_by: product_ended`, which `build.review_queue` reads to keep
    them out of the open questions. The marker on a live product would hide a real question, so
    it is refused there. A passed `end_of_life.date` alone is not an ending."""
    from build.vocabulary import HOLD_ENDED, ended_products

    queue = yaml.safe_load((REPO / "sources" / "verification_queue.yaml").read_text())
    held = (queue or {}).get("held") or {}
    ended = ended_products(REPO)
    problems = []
    for slug, axes in held.items():
        for axis, entry in (axes or {}).items():
            closed = (entry or {}).get("settled_by") == HOLD_ENDED
            if slug in ended and not closed:
                problems.append(f"{slug}.{axis}: the product has ended, but the hold is not "
                                f"settled_by: {HOLD_ENDED}")
            if closed and slug not in ended:
                problems.append(f"{slug}.{axis}: settled_by: {HOLD_ENDED} on a product whose "
                                f"record declares no end_of_life.ended")
    assert not problems, "ended-hold mismatches:\n" + "\n".join(problems)
