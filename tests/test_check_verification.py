"""Tests for invariant, digests and producible-pairs.

The one that matters most is `test_invariant_fails_when_one_dimension_is_stale`. The
invariant's aggregation direction is load-bearing — it is over EVERY recorded dimension, so
the binding constraint is the least recently re-read one — and the tempting simplification
to `max(accessed)` would pass exactly that fixture. The failure mode has shipped twice
(#108, #115), so it is pinned.
"""

import pytest
import yaml

from build.check_verification import (
    DIGEST_EXEMPT,
    digests,
    invariant,
    producible_pairs,
    recorded_dimensions,
    rule_outcomes,
)

RECIPE = {
    "openness": {
        "dimensions": {
            "weights": {"values": ["open", "closed"]},
            "data": {"values": ["open", "closed"], "reads": ["data", "post-training-data"]},
            "code": {"values": ["open", "partial", "closed"]},
        },
        "license_tier": {"reads": ["license"], "values": {}},
        "formula": [
            {"when": {"weights": "closed"}, "then": {"score": 1, "class": "closed"}},
            {"when": {"weights": "open"}, "then": {"score": 5, "class": "open_source"}},
        ],
    }
}
CATEGORIES = {"models": {"name": "models", "products": ["m"], "scoring_recipe": RECIPE}}
# `recipes` maps a category to its resolved variants ("*" for a uniform category, or one
# key per product type for a mixed one) - the same shape build.check_verification.load()
# produces via resolve_recipe_variants.
RECIPES = {"models": {"*": RECIPE}}


def _score(**openness):
    block = {
        "score": 5,
        "class": "open_source",
        "components": "weights:open;data:open;code:open;license:Apache-2.0(OSI)",
    }
    block.update(openness)
    return {"m": {"product": "m", "openness": block}}


def _src(url, accessed, establishes=None, fetched=True):
    source = {"url": url, "shows": "x", "accessed": accessed}
    if establishes is not None:
        source["establishes"] = establishes
    if fetched:
        source["http_status"] = 200
        source["content_sha256"] = "a" * 64
    return source


FULL = [
    _src("https://a", "2026-07-30", ["weights", "license"]),
    _src("https://b", "2026-07-30", ["data"]),
    _src("https://c", "2026-07-30", ["code"]),
]


# --- what counts as a recorded dimension ---

def test_recorded_dimensions_are_the_declared_ones_plus_license():
    found = recorded_dimensions(
        {"weights": "open", "data": "open", "code": "open", "license": "Apache-2.0(OSI)"}, RECIPE
    )
    assert found == {"weights": "weights", "data": "data", "code": "code", "license": "license"}


def test_undeclared_components_keys_are_not_dimensions():
    """`paper` and `model_card` are recorded but no ladder scores them, so demanding an
    establishing source for each would make the gate expensive and pointless at once."""
    found = recorded_dimensions(
        {"weights": "open", "paper": "open", "model_card": "open", "license": "MIT"}, RECIPE
    )
    assert set(found) == {"weights", "license"}


def test_a_dimension_answered_under_a_reads_alias_keeps_the_alias():
    """`finetuned_chat` answers the data question under `post-training-data`, and a source
    attributing to that key is being more precise than one attributing to `data`."""
    found = recorded_dimensions({"post-training-data": "open", "license": "MIT"}, RECIPE)
    assert found["data"] == "post-training-data"


# --- the invariant ---

def test_invariant_passes_when_every_dimension_has_a_fresh_establishing_source():
    scores = _score(last_verified="2026-07-30", sources=FULL)
    assert invariant(scores, CATEGORIES, RECIPES, {}) == []


def test_invariant_ignores_an_axis_with_no_date():
    """The ratchet: an axis claiming nothing is not asked to prove anything."""
    assert invariant(_score(sources=[_src("https://a", "2020-01-01")]), CATEGORIES, RECIPES, {}) == []


def test_invariant_fails_when_a_dimension_has_no_establishing_source():
    scores = _score(last_verified="2026-07-30", sources=FULL[:2])  # code unattributed
    problems = invariant(scores, CATEGORIES, RECIPES, {})
    assert any("records 'code'" in p and "no source claims to establish it" in p for p in problems)


def test_invariant_fails_when_one_dimension_is_stale():
    """The aggregation direction. Three dimensions re-read today, one last seen in June: a
    `max(accessed)` check passes this, and the invariant must not."""
    scores = _score(
        last_verified="2026-07-30",
        sources=[
            _src("https://a", "2026-07-30", ["weights", "license"]),
            _src("https://b", "2026-07-30", ["data"]),
            _src("https://c", "2026-06-01", ["code"]),
        ],
    )
    problems = invariant(scores, CATEGORIES, RECIPES, {})
    assert len(problems) == 1
    assert "records 'code'" in problems[0]
    assert "only established by a source last read 2026-06-01" in problems[0]


def test_invariant_fails_when_no_source_was_read_on_or_after_the_claimed_date():
    scores = _score(
        last_verified="2026-07-30",
        sources=[_src("https://a", "2026-06-01", ["weights", "data", "code", "license"])],
    )
    problems = invariant(scores, CATEGORIES, RECIPES, {})
    assert any("no source was accessed on or after that date" in p for p in problems)


def test_invariant_never_derives_a_date_it_only_validates_one():
    """Guards against the #115 'simplification'. A fully-attributed axis with no
    `last_verified` must stay silent rather than acquiring one."""
    scores = _score(sources=FULL)
    assert invariant(scores, CATEGORIES, RECIPES, {}) == []
    assert "last_verified" not in scores["m"]["openness"]


def test_invariant_floor_applies_to_adoption_where_there_are_no_dimensions():
    """Adoption records one banded value, so there is nothing to attribute among - but a
    confirmation still cannot rest on zero sources read on or after the date it claims."""
    scores = {"m": {"product": "m", "adoption": {"level": 4, "last_verified": "2026-07-30",
                                                "sources": [_src("https://a", "2026-06-01")]}}}
    assert any("no source was accessed on or after" in p for p in invariant(scores, {}, {}, {}))


def test_invariant_accepts_adoption_with_one_fresh_source_and_no_attribution():
    scores = {"m": {"product": "m", "adoption": {"level": 4, "last_verified": "2026-07-30",
                                                "sources": [_src("https://a", "2026-07-30")]}}}
    assert invariant(scores, {}, {}, {}) == []


def test_invariant_rejects_a_last_verified_that_is_not_a_date():
    scores = _score(last_verified="last week", sources=FULL)
    assert any("is not a date" in p for p in invariant(scores, CATEGORIES, RECIPES, {}))


def test_invariant_falls_back_to_the_floor_for_a_category_with_no_recipe():
    """Four categories have no recipe yet, so there is no declared vocabulary to check
    against. The gate degrades to the floor rather than passing vacuously or erroring."""
    scores = _score(last_verified="2026-07-30", sources=[_src("https://a", "2026-06-01")])
    assert any("no source was accessed on or after" in p for p in invariant(scores, {}, {}, {}))


# --- the digest requirement ---

def test_digests_passes_when_every_fresh_source_records_a_fetch():
    assert digests(_score(last_verified="2026-07-30", sources=FULL)) == []


def test_digests_fails_on_a_missing_digest():
    scores = _score(
        last_verified="2026-07-30",
        sources=[_src("https://a", "2026-07-30", ["weights"], fetched=False)],
    )
    problems = digests(scores)
    assert any("no http_status and no content_sha256" in p for p in problems)


def test_digests_ignores_sources_read_before_the_claimed_date():
    """Those were not part of this confirmation, so they are out of scope. Otherwise every
    new date would demand re-fetching evidence it never relied on."""
    scores = _score(
        last_verified="2026-07-30",
        sources=FULL + [_src("https://old", "2026-01-01", fetched=False)],
    )
    assert digests(scores) == []


def test_digests_reports_a_stale_exemption(monkeypatch):
    monkeypatch.setitem(DIGEST_EXEMPT, "ghost:openness", "pre-runbook date")
    problems = digests(_score(last_verified="2026-07-30", sources=FULL))
    assert any("Drop the exemption" in p for p in problems)


def test_digests_honors_a_live_exemption(monkeypatch):
    monkeypatch.setitem(DIGEST_EXEMPT, "m:openness", "pre-runbook date")
    scores = _score(
        last_verified="2026-07-30",
        sources=[_src("https://a", "2026-07-30", ["weights"], fetched=False)],
    )
    assert digests(scores) == []


def test_the_shipped_exemption_list_is_empty():
    """Not a style preference. An exemption is a claim that a digest was unobtainable, and
    every axis dated so far was re-fetched instead."""
    assert DIGEST_EXEMPT == {}


# --- the producible-pair check ---

def test_rule_outcomes_reads_then_and_otherwise():
    recipe = {"openness": {"formula": [
        {"when": {"a": "b"}, "then": {"score": 2, "class": "source_available"}},
        {"otherwise": {"score": 1, "class": "closed"}},
    ]}}
    assert rule_outcomes(recipe) == {(2, "source_available"), (1, "closed")}


def test_producible_pairs_passes_on_a_producible_pair():
    assert producible_pairs(_score(), CATEGORIES, RECIPES, {}) == []


def test_producible_pairs_fails_on_a_class_no_rule_pairs_with_that_score():
    """`4/open_source` in software: 4 exists and `open_source` exists, never together."""
    scores = _score(score=1, **{"class": "open_source"})
    problems = producible_pairs(scores, CATEGORIES, RECIPES, {})
    assert any("1/open_source is not an outcome" in p for p in problems)


def test_producible_pairs_fails_on_a_score_no_rule_emits():
    """The software ladder's rungs are 1, 2, 4, 5. A software product scored 3 is impossible
    by construction, however plausible the class looks beside it."""
    scores = _score(score=3, **{"class": "open_source"})
    assert any("3/open_source is not an outcome" in p for p in producible_pairs(scores, CATEGORIES, RECIPES, {}))


def test_producible_pairs_ignores_an_unscored_product():
    assert producible_pairs(_score(score=None), CATEGORIES, RECIPES, {}) == []


def test_producible_pairs_is_not_escapable_by_deferring_the_product():
    """`check_rubric` excludes a deferred product from reproduction. Producible-pairs must
    not, or a category could defer its way out of an impossible pair - which is how
    `4/open_source` survived a checker that reported 33/33."""
    categories = {"models": dict(CATEGORIES["models"])}
    recipes = {"models": {"*": dict(RECIPE, deferred={"m": {"because": "needs a human, at length"}})}}
    scores = _score(score=3, **{"class": "open_source"})
    assert producible_pairs(scores, categories, recipes, {})


def test_producible_pairs_checks_a_mixed_category_product_against_its_own_ladder_not_the_union():
    """The invariant, `check_rubric` and `serialize_rubric` all select per product with
    `recipe_for`. Producible-pairs used to test each recorded pair against the UNION of
    every variant in the category instead, so a software product recording a pair only the
    model ladder can emit would have passed - even though the software ladder, the one that
    actually governs it, cannot produce that pair. That is exactly the class of failure this
    gate exists to catch (see the module docstring's `4/open_source` story), so the union was
    the one place the escape hatch stayed open.
    """
    model_recipe = {"openness": {"formula": [
        {"when": {"weights": "open"}, "then": {"score": 3, "class": "open_weights"}},
        {"otherwise": {"score": 1, "class": "closed"}},
    ]}}
    software_recipe = {"openness": {"formula": [
        {"when": {"source": "public"}, "then": {"score": 5, "class": "open_source"}},
        {"otherwise": {"score": 1, "class": "closed"}},
    ]}}
    categories = {"mixed": {"name": "mixed", "products": ["a-tool"]}}
    recipes = {"mixed": {"model": model_recipe, "software": software_recipe}}
    product_types = {"a-tool": "software"}
    scores = {"a-tool": {"product": "a-tool", "openness": {"score": 3, "class": "open_weights"}}}

    # The union of both ladders WOULD have admitted this pair (the model ladder emits
    # it), which is why the old implementation passed it.
    union_pairs = rule_outcomes(model_recipe) | rule_outcomes(software_recipe)
    assert (3, "open_weights") in union_pairs

    problems = producible_pairs(scores, categories, recipes, product_types)
    assert any("3/open_weights is not an outcome" in p for p in problems)


# --- a hand-written adoption date where a route measures the band ---

ROUTED = {"m": "pypi.downloads_30d"}


def _fresh_adoption(date="2026-07-30"):
    return {"m": {"product": "m", "adoption": {"level": 4, "last_verified": date,
                                              "sources": [_src("https://a", date)]}}}


def test_a_hand_date_on_a_machine_measured_route_fails_even_with_a_fresh_source():
    """No fallback to the floor: a fresh read of a counts endpoint is not a confirmation."""
    problems = invariant(_fresh_adoption(), {}, {}, {}, machine_routed=ROUTED)
    assert len(problems) == 1
    assert "pypi.downloads_30d" in problems[0] and "derived_from" in problems[0]


def test_a_grandfathered_hand_date_falls_back_to_the_floor():
    assert invariant(_fresh_adoption(), {}, {}, {}, machine_routed=ROUTED,
                     grandfathered={"m|2026-07-30"}) == []


def test_the_grandfathering_covers_one_date_not_the_product():
    """A new hand date on a listed product is a new violation."""
    problems = invariant(_fresh_adoption("2026-08-15"), {}, {}, {}, machine_routed=ROUTED,
                         grandfathered={"m|2026-07-30"})
    assert any("derived_from" in p for p in problems)


def test_an_unrouted_adoption_axis_keeps_the_read_based_path():
    """Dated nulls and hand-authored instruments have no collector; reading still dates them."""
    assert invariant(_fresh_adoption(), {}, {}, {}, machine_routed={"other": "pypi.downloads_30d"}) == []


def test_the_machine_routed_set_is_only_routes_that_can_date_the_axis():
    """No nulls, no hand-authored routes, and no route on another instrument than the recorded
    one: a cross-instrument row never dates an axis, so a hold for it would never release."""
    from build.adoption_measurements import all_routes, load_inputs
    from build.check_verification import load, machine_routed_adoption

    scores, categories, _ = load()
    routed = machine_routed_adoption(scores, categories)
    instrument = {r["route_id"]: r["instrument_type"] for r in all_routes(load_inputs()[0])}
    for slug, route in routed.items():
        block = scores[slug]["adoption"]
        assert block.get("level") is not None, slug
        assert route not in {"reported_traction", "active_users"}, (slug, route)
        assert instrument[route] == block.get("signal_type"), (slug, route)


# --- an axis whose record sums a channel its route never sums ---
#
# The planner declines a band match whose route does not sum every download channel the record
# sums (R-2026-10-16-a), and no route sums two artifact kinds. Below the top band such an axis can
# never be dated by a run, and at the top band only a run that measured the top band can, which
# the gate cannot see. So it is not machine-routed: a person who re-reads every channel dates it,
# as on any read-based axis, and a run that does date it is accepted too.

PYPISTATS = "https://pypistats.org/api/packages/m/recent"
NPM_POINT = "https://api.npmjs.org/downloads/point/last-month/m"


def _routing(monkeypatch, declared):
    """Stand a two-route table (PyPI first, then npm) with a five-level ladder in for the corpus's,
    with `declared` the `(kind, id)` primary artifacts of product `m`."""
    from build import adoption_measurements

    routes = [
        {"route_id": "pypi.downloads_30d", "route_order": 1, "artifact_kind": "pypi",
         "metric_type": "downloads", "instrument_type": "usage_volume"},
        {"route_id": "npm.downloads_30d", "route_order": 2, "artifact_kind": "npm",
         "metric_type": "downloads", "instrument_type": "usage_volume"},
    ]
    tables = {
        "adoption_routes": routes,
        "adoption_route_scopes": [],
        "adoption_route_band_sets": [
            {"route_id": r["route_id"], "product_type": "software", "band_set_id": "usage"}
            for r in routes
        ],
    }
    bands = [{"band_set_id": "usage", "level": level, "above": 10 ** (level + 2)}
             for level in range(1, 6)]
    inputs = adoption_measurements.Inputs(
        tables, bands, {}, {"m": {kind for kind, _ in declared}}, {}, {}, {"m": set(declared)},
    )
    monkeypatch.setattr(adoption_measurements, "load_inputs", lambda root=None: inputs)


def _hand_dated(level, *urls, date="2026-07-30"):
    return {"m": {"product": "m", "adoption": {
        "level": level, "signal_type": "usage_volume", "last_verified": date,
        "sources": [_src(url, date) for url in urls]}}}


def test_a_multi_channel_axis_is_not_machine_routed_so_a_hand_date_passes(monkeypatch):
    """PyPI and npm summed, the PyPI route reads PyPI alone: no run can date it, a reading can."""
    from build.check_verification import machine_routed_adoption

    _routing(monkeypatch, [("pypi", "m"), ("npm", "m")])
    scores = _hand_dated(3, PYPISTATS, NPM_POINT)
    routed = machine_routed_adoption(scores, {})
    assert routed == {}
    assert invariant(scores, {}, {}, {}, machine_routed=routed) == []


def test_a_single_channel_axis_is_still_machine_routed(monkeypatch):
    """The npm package is declared, but the record sums PyPI alone, so a run can date it."""
    from build.check_verification import machine_routed_adoption

    _routing(monkeypatch, [("pypi", "m"), ("npm", "m")])
    scores = _hand_dated(3, PYPISTATS)
    routed = machine_routed_adoption(scores, {})
    assert routed == {"m": "pypi.downloads_30d"}
    problems = invariant(scores, {}, {}, {}, machine_routed=routed)
    assert len(problems) == 1 and "settled_by: scheduled_reconciliation" in problems[0]


def test_a_multi_channel_axis_at_the_top_band_is_not_machine_routed(monkeypatch):
    """The planner dates a top-band match only when the route actually measured the top band. The
    gate has no observation, so it cannot know that; a hand date passes, as below the top."""
    from build.check_verification import machine_routed_adoption

    _routing(monkeypatch, [("pypi", "m"), ("npm", "m")])
    scores = _hand_dated(5, PYPISTATS, NPM_POINT)
    routed = machine_routed_adoption(scores, {})
    assert routed == {}
    assert invariant(scores, {}, {}, {}, machine_routed=routed) == []


def test_a_top_band_axis_whose_route_channel_alone_sits_lower_can_still_be_dated(monkeypatch):
    """The whisper shape: the record sums PyPI and Hub checkpoints to the top band, while PyPI
    alone sits a band lower. Every run sees PyPI at level 4 against a recorded 5, a tier change,
    so no run dates the axis. Were it machine-routed, its hand date would be refused too and
    nothing could ever date it."""
    from build.adoption_freshness import coverage_problem
    from build.check_verification import machine_routed_adoption

    _routing(monkeypatch, [("pypi", "m"), ("huggingface_model", "org/m")])
    scores = _hand_dated(5, PYPISTATS, "https://huggingface.co/api/models/org/m?expand[]=downloads")
    routed = machine_routed_adoption(scores, {})
    assert routed == {}
    assert invariant(scores, {}, {}, {}, machine_routed=routed) == []
    # The planner keeps its exemption: a run that does measure the top band dates the match.
    route = {"route_id": "pypi.downloads_30d", "artifact_kind": "pypi",
             "metric_type": "downloads", "top_level": 5}
    channels = [("pypi", "m"), ("huggingface_model", "org/m")]
    assert coverage_problem(route, channels, level=5) is None
    assert coverage_problem(route, channels, level=4) is not None


def test_a_second_channel_of_the_routes_own_kind_stays_machine_routed(monkeypatch):
    """Two PyPI packages: the PyPI route sums both once a run observes them."""
    from build.check_verification import machine_routed_adoption

    _routing(monkeypatch, [("pypi", "m"), ("pypi", "m-gpu")])
    scores = _hand_dated(3, PYPISTATS, "https://pypistats.org/api/packages/m-gpu/recent")
    assert machine_routed_adoption(scores, {}) == {"m": "pypi.downloads_30d"}


def test_no_held_multi_channel_axis_waits_for_a_scheduled_run(monkeypatch):
    """A hold marked `settled_by: scheduled_reconciliation` on an axis whose record sums a channel
    its route never sums would wait for good: the planner declines every such match. Its hold
    takes the read-based path, with no marker."""
    import build.check_verification as cv
    from build.adoption_freshness import RELEASE_KEY, RELEASE_ON, adoption_holds

    scores, categories, _ = cv.load()
    routed = cv.machine_routed_adoption(scores, categories)
    monkeypatch.setattr(cv, "coverage_problem", lambda *args, **kwargs: None)
    on_instrument = cv.machine_routed_adoption(scores, categories)
    waiting = sorted(
        slug for slug, hold in adoption_holds().items()
        if hold.get(RELEASE_KEY) == RELEASE_ON and slug in on_instrument and slug not in routed
    )
    assert not waiting, (
        "these holds wait for a scheduled run that can never date their axis, because the record "
        "sums a channel the route does not. Drop settled_by and say the axis takes the read-based "
        "path:\n  " + "\n  ".join(waiting)
    )


# --- the repo itself ---

def test_the_repo_passes_all_three_gates():
    from build.check_verification import ROOT, load
    from build.rubrics import load_product_types

    scores, categories, recipes = load()
    product_types = load_product_types(ROOT)
    from build.adoption_freshness import hand_dated_allowlist
    from build.check_verification import machine_routed_adoption

    assert invariant(
        scores, categories, recipes, product_types,
        machine_routed=machine_routed_adoption(scores, categories),
        grandfathered=hand_dated_allowlist(),
    ) == []
    assert digests(scores) == []
    assert producible_pairs(scores, categories, recipes, product_types) == []


@pytest.mark.parametrize("axis", ["openness", "adoption", "capability"])
def test_every_dated_axis_in_the_repo_carries_establishing_evidence(axis):
    """Restates the invariant's scope as data rather than logic: whatever carries a date must
    be covered, so a new date cannot land without the gate having an opinion about it.

    Two supports, because there are two ways to earn a date, and neither is optional. A reading
    is evidenced by a source accessed on or after the date, carrying the digest only a fetch
    produces. A measurement is evidenced by the observation the band was re-measured from,
    recorded as `derived_from` and resolved against the snapshot ledger. An axis carrying a date
    and neither support is what this exists to catch.
    """
    from build.adoption_freshness import DERIVATION_FIELD, DERIVED_AXIS, derivation_problems
    from build.check_verification import ROOT
    from build.observation_snapshot import load_ledger

    ledger = load_ledger()
    for path in sorted((ROOT / "sources" / "scores").glob("*.yaml")):
        block = (yaml.safe_load(path.read_text()) or {}).get(axis) or {}
        if not block.get("last_verified"):
            continue
        if block.get(DERIVATION_FIELD):
            assert axis == DERIVED_AXIS, f"{path.name}:{axis} may not derive its date"
            assert derivation_problems(path.stem, block, ledger) == [], f"{path.name}:{axis}"
            continue
        fresh = [
            s for s in block.get("sources") or []
            if str(s.get("accessed")) >= str(block["last_verified"])
        ]
        assert fresh, f"{path.name}:{axis}"
        assert all(s.get("content_sha256") for s in fresh), f"{path.name}:{axis}"
