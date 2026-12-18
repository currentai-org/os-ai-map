"""The replay eval, and the rules pinned as tests rather than metrics.

Fixtures only, except the ledger/truth-related tests, which exercise the pure functions
directly (`_equivalence_from_ledger`, `_membership_from_ledger`) rather than going through
`build.resolution.load()`, precisely so a scenario the CURRENT loader could not itself
produce without raising (two rulings against one artifact, two different products) can still
be tested here -- see `test_membership_truth_keeps_two_products_for_one_artifact_distinct`.

All seven `currentai.identity.*` models are deployed, but nothing here touches the warehouse;
the F2 tests stub `build.warehouse.query` directly rather than hitting a real endpoint.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path

import pytest
import yaml

import build.identity_eval as identity_eval_module
import build.warehouse as warehouse_module
from build.identity import fold_for_proposal
from build.identity_eval import (
    pool_resolution,
    COVERAGE_BASELINE_PATH,
    COVERAGE_MARGIN_POINTS,
    LOWERED_BECAUSE_KEY,
    FLOORS,
    KNOWN_NEGATIVES,
    MIN_TRUTH,
    ORG_ROUTES,
    RECALL_INVARIANTS,
    CoverageBaselineInvalid,
    EdgeColumnMissing,
    EdgeValueInvalid,
    KnownNegativeDeclaredError,
    Truth,
    WarehouseQueryFailed,
    WarehouseTableMissing,
    _equivalence_from_ledger,
    _identity_dataset_contracted,
    _identity_dataset_deployed,
    _is_table_not_found,
    _membership_from_ledger,
    _repo_path,
    candidate_key,
    coverage_lines,
    coverage_lowered,
    coverage_ratchet,
    coverage_stale,
    digest_items,
    emits,
    emitted_at_threshold,
    floor_failures,
    floor_status,
    fold_handle,
    invariant_failures,
    load_coverage_baseline,
    load_edges_from_warehouse,
    load_lowered_because,
    merge_base_coverage_baseline,
    load_truth,
    main,
    org_handle_coverage,
    org_pair_recoverable,
    print_table,
    replay,
    load_edges_from_file,
    tail_membership_rows,
    validate_columns,
    write_coverage_baseline,
)

ROOT = Path(__file__).resolve().parent.parent
REAL_TRUTH = load_truth()


# ---------------------------------------------------------------------------
# method: array-typed, fail-closed, name-match-only never emits
# ---------------------------------------------------------------------------


def test_name_match_never_auto_emits_array_method():
    """The deployed shape: `method` is `ARRAY(VARCHAR)`, not a bare string."""
    edges = {
        "membership": [
            {"artifact_kind": "pypi", "artifact_id": "foo", "product_slug": "foo",
             "confidence": 0.99, "method": ["name_match"], "scoring_bearing": False}
        ]
    }
    assert emitted_at_threshold(edges)["membership"] == []
    assert digest_items(edges)[0]["artifact_id"] == "foo"


def test_name_match_never_auto_emits_bare_string_method():
    """Still accepted for fixture convenience, and still suppressed."""
    edge = {"confidence": 1.0, "method": "name_match"}
    assert emits(edge, "equivalence") is False


def test_missing_method_never_emits_fail_closed():
    edge = {"artifact_kind": "github", "artifact_id": "a/b", "confidence": 1.0}
    assert emits(edge, "artifact_identity") is False


def test_empty_method_array_never_emits():
    edge = {"confidence": 1.0, "method": []}
    assert emits(edge, "org") is False


def test_method_with_name_match_plus_another_emits_if_confidence_clears():
    """A compound method array -- `['declared', 'name_match']` -- has an element other than
    `name_match`, so it is not suppressed by the name-match rule; ordinary confidence gating
    still applies."""
    edge = {"artifact_kind": "pypi", "artifact_id": "x", "product_slug": "y",
            "confidence": 0.95, "method": ["declared", "name_match"], "scoring_bearing": False}
    assert emits(edge, "membership") is True


def test_name_match_never_emits_regardless_of_confidence_on_any_relation():
    for relation in ("equivalence", "artifact_identity", "org"):
        edge = {"confidence": 1.0, "method": ["name_match"]}
        assert emits(edge, relation) is False, relation


# ---------------------------------------------------------------------------
# scoring_bearing: unconditional, string-safe, cannot be bypassed by relation name
# ---------------------------------------------------------------------------


def test_scoring_bearing_never_auto_emits_even_at_confidence_one():
    edge = {"artifact_kind": "pypi", "artifact_id": "elasticsearch", "product_slug": "elasticsearch",
            "confidence": 1.0, "method": ["declared"], "scoring_bearing": True}
    assert emits(edge, "membership") is False


def test_scoring_bearing_string_true_counts_as_bearing():
    edge = {"artifact_kind": "pypi", "artifact_id": "x", "product_slug": "y",
            "confidence": 1.0, "method": ["declared"], "scoring_bearing": "true"}
    assert emits(edge, "membership") is False


def test_scoring_bearing_string_false_does_not_count_as_bearing():
    edge = {"artifact_kind": "pypi", "artifact_id": "x", "product_slug": "y",
            "confidence": 1.0, "method": ["declared"], "scoring_bearing": "false"}
    assert emits(edge, "membership") is True


def test_emits_rejects_a_metric_name_instead_of_an_edge_table_name():
    """The M6 fix: `emits` used to accept `membership_non_scoring` (a metric name printed in
    its own output table) and silently skip the scoring_bearing check for it. Now it raises."""
    edge = {"artifact_kind": "pypi", "artifact_id": "x", "product_slug": "y",
            "confidence": 1.0, "method": ["declared"], "scoring_bearing": True}
    with pytest.raises(ValueError):
        emits(edge, "membership_non_scoring")


# ---------------------------------------------------------------------------
# F3: an unrecognized relation name raises, in both validate_columns and replay
# ---------------------------------------------------------------------------


def test_validate_columns_raises_on_unknown_relation_name():
    with pytest.raises(ValueError):
        validate_columns({"orgs": []})  # typo for "org"


def test_replay_raises_on_unknown_relation_name():
    with pytest.raises(ValueError):
        replay({"orgs": []}, REAL_TRUTH)


def test_emitted_at_threshold_raises_on_unknown_relation_name_via_emits():
    with pytest.raises(ValueError):
        emitted_at_threshold({"orgs": [{"confidence": 1.0, "method": ["x"]}]})


# ---------------------------------------------------------------------------
# F1: the declared/pool tier split -- precision/recall over head/tail, n_emitted over pool
# ---------------------------------------------------------------------------


def test_precision_recall_computed_over_declared_tier_only():
    """A `pool`-tier edge, even a perfectly correct-looking one, must not count toward
    precision or recall -- truth is built from declared (head/tail) artifacts only, so a pool
    edge is out of population by construction (F1)."""
    truth = Truth(equivalence={"github:a/b": "p"}, declared_candidates={"github:a/b"})
    edges = {"equivalence": [
        {"candidate_key": "github:a/b", "candidate_tier": "pool", "product_slug": "p",
         "confidence": 1.0, "method": ["resolution_ledger"]},
    ]}
    m = replay(edges, truth)["equivalence"]
    assert m.precision is None
    assert m.recall == 0.0


def test_n_emitted_at_threshold_computed_over_pool_tier_only():
    """A `head`-tier edge, however many of them pass `emits`, must not inflate
    `n_emitted_at_threshold` -- that field answers "how many NEW things would launch",
    and a declared artifact has nothing to discover (F1)."""
    truth = Truth(equivalence={"github:a/b": "p"}, declared_candidates={"github:a/b"})
    edges = {"equivalence": [
        {"candidate_key": "github:a/b", "candidate_tier": "head", "product_slug": "p",
         "confidence": 1.0, "method": ["resolution_ledger"]},
        {"candidate_key": "github:c/d", "candidate_tier": "pool", "product_slug": "q",
         "confidence": 1.0, "method": ["resolution_ledger"]},
    ]}
    m = replay(edges, truth)["equivalence"]
    assert m.precision == 1.0  # the one declared edge, correct
    assert m.n_emitted_at_threshold == 1  # the one pool edge, regardless of correctness


def test_digest_items_excludes_declared_tier_and_includes_pool_tier():
    edges = {"equivalence": [
        {"candidate_key": "github:a/b", "candidate_tier": "head", "product_slug": "p",
         "confidence": 0.1, "method": ["model_family"]},  # below threshold, declared -> not a digest item
        {"candidate_key": "github:c/d", "candidate_tier": "pool", "product_slug": "q",
         "confidence": 0.1, "method": ["model_family"]},  # below threshold, pool -> a digest item
    ]}
    items = digest_items(edges)
    assert len(items) == 1
    assert items[0]["candidate_key"] == "github:c/d"


def test_membership_unaffected_by_tier_split_no_candidate_tier_column():
    """membership's SQL is declared-only already, so it has no candidate_tier and both
    precision/recall AND n_emitted_at_threshold draw from the same emitted set, unlike the
    three tiered relations."""
    truth = Truth(membership={(("pypi", "x"), "p"): True})
    edges = {"membership": [
        {"artifact_kind": "pypi", "artifact_id": "x", "product_slug": "p",
         "confidence": 1.0, "method": ["declared"], "scoring_bearing": False},
    ]}
    m = replay(edges, truth)["membership_non_scoring"]
    assert m.precision == 1.0
    assert m.n_emitted_at_threshold == 1


# ---------------------------------------------------------------------------
# precision/recall math, dedup, recall clamp (declared-tier edges throughout)
# ---------------------------------------------------------------------------


def test_precision_recall_math():
    truth = Truth(equivalence={"github:a2aproject/a2a": "agent2agent-protocol"},
                  declared_candidates={"github:a2aproject/a2a"})
    edges = {
        "equivalence": [
            {"candidate_key": "github:a2aproject/a2a", "candidate_tier": "head",
             "product_slug": "agent2agent-protocol", "confidence": 1.0, "method": ["resolution_ledger"]},
            {"candidate_key": "github:x/y", "candidate_tier": "head", "product_slug": "wrong",
             "confidence": 1.0, "method": ["resolution_ledger"]},
        ]
    }
    m = replay(edges, truth)["equivalence"]
    assert m.precision == 0.5
    assert m.recall == 1.0
    assert m.n_truth == 1


def test_duplicate_head_tail_edges_collapse_in_precision_and_recall():
    """M7: two rows for one logical edge (a head/tail `product_tier` duplicate) must count
    once in both precision's denominator and recall's numerator, not inflate recall past 1.0."""
    truth = Truth(equivalence={"github:a/b": "p"}, declared_candidates={"github:a/b"})
    edges = {
        "equivalence": [
            {"candidate_key": "github:a/b", "candidate_tier": "head", "product_tier": "head",
             "product_slug": "p", "confidence": 1.0, "method": ["resolution_ledger"]},
            {"candidate_key": "github:a/b", "candidate_tier": "head", "product_tier": "tail",
             "product_slug": "p", "confidence": 1.0, "method": ["resolution_ledger"]},
        ]
    }
    m = replay(edges, truth)["equivalence"]
    assert m.precision == 1.0
    assert m.recall == 1.0


def test_recall_cannot_exceed_one():
    truth = Truth(org={"github:a/b": {"acme"}}, org_handles={"acme": {"github": frozenset({"a"})}})
    edges = {
        "org": [
            {"candidate_key": "github:a/b", "candidate_tier": "head", "org_slug": "acme",
             "confidence": 1.0, "method": ["org_handle"]},
        ]
    }
    m = replay(edges, truth)["org"]
    assert m.recall == 1.0


def test_wrong_target_counts_as_both_false_positive_and_miss():
    truth = Truth(equivalence={"github:a/b": "p"}, declared_candidates={"github:a/b"})
    edges = {"equivalence": [{"candidate_key": "github:a/b", "candidate_tier": "head",
                               "product_slug": "wrong", "confidence": 1.0, "method": ["resolution_ledger"]}]}
    m = replay(edges, truth)["equivalence"]
    assert m.precision == 0.0
    assert m.recall == 0.0


def test_equivalence_negative_scored_as_false_positive_not_just_excluded():
    truth = Truth(equivalence_negatives={"github:a/b"})
    edges = {"equivalence": [{"candidate_key": "github:a/b", "candidate_tier": "head",
                               "product_slug": "anything", "confidence": 1.0, "method": ["resolution_ledger"]}]}
    m = replay(edges, truth)["equivalence"]
    assert m.precision == 0.0


# ---------------------------------------------------------------------------
# F5: org truth is a SET of orgs per candidate key
# ---------------------------------------------------------------------------


def test_org_truth_holds_more_than_one_org_per_candidate_key_in_the_real_corpus():
    multi = {ck: orgs for ck, orgs in REAL_TRUTH.org.items() if len(orgs) > 1}
    assert "github:swe-bench/swe-bench" in multi
    assert multi["github:swe-bench/swe-bench"] == {"princeton-nlp", "princeton-nlp-openai"}


def test_second_org_for_a_shared_candidate_key_scores_correct_not_a_false_positive():
    """The F5 bug: `dict.setdefault` kept only the first org read and scored the second,
    equally correct org as a false positive. Both must score correct now."""
    truth = Truth(
        org={"github:a/b": {"org-one", "org-two"}},
        org_handles={
            "org-one": {"github": frozenset({"a"})},
            "org-two": {"github": frozenset({"a"})},
        },
    )
    edges = {"org": [
        {"candidate_key": "github:a/b", "candidate_tier": "head", "org_slug": "org-one",
         "confidence": 1.0, "method": ["org_handle"]},
        {"candidate_key": "github:a/b", "candidate_tier": "head", "org_slug": "org-two",
         "confidence": 1.0, "method": ["org_handle"]},
    ]}
    m = replay(edges, truth)["org"]
    assert m.precision == 1.0
    assert m.n_truth == 2  # two distinct (candidate_key, org_slug) pairs
    assert m.recall == 1.0


def test_org_n_truth_counts_pairs_not_candidate_keys():
    assert sum(len(orgs) for orgs in REAL_TRUTH.org.values()) > len(REAL_TRUTH.org)


# ---------------------------------------------------------------------------
# org recall is measured per handle route, pair by pair
# ---------------------------------------------------------------------------


def test_github_pair_recoverable_only_when_the_owner_matches_a_github_handle():
    truth = Truth(org_handles={"acme": {"github": frozenset({"acme-labs"})}})
    assert org_pair_recoverable("github:acme-labs/widget", "acme", truth) is True
    assert org_pair_recoverable("github:someone-else/widget", "acme", truth) is False


def test_github_pair_not_recoverable_through_a_handle_on_another_route():
    """The pre-#482-followup rule accepted any handle on any platform. A `homepage_domain`
    handle cannot bridge a GitHub artifact -- there is no route from one to the other."""
    truth = Truth(org_handles={"acme": {"homepage_domain": frozenset({"acme.com"})}})
    assert org_pair_recoverable("github:acme/widget", "acme", truth) is False


def test_huggingface_pairs_recoverable_through_the_namespace_on_both_kinds():
    truth = Truth(org_handles={"acme": {"huggingface": frozenset({"acme-ai"})}})
    assert org_pair_recoverable("huggingface_model:acme-ai/tiny", "acme", truth) is True
    assert org_pair_recoverable("huggingface_dataset:acme-ai/corpus", "acme", truth) is True
    assert org_pair_recoverable("huggingface_model:other/tiny", "acme", truth) is False


def test_homepage_pair_recoverable_on_an_exact_host_and_on_a_parent_domain():
    """A `homepage_domain` handle is deliberately broader than the artifact: an org declares
    one domain and hangs product pages off subdomains of it."""
    truth = Truth(org_handles={"acme": {"homepage_domain": frozenset({"acme.com"})}})
    assert org_pair_recoverable("homepage:acme.com/product", "acme", truth) is True
    assert org_pair_recoverable("homepage:docs.acme.com/product", "acme", truth) is True
    assert org_pair_recoverable("homepage:acme.com", "acme", truth) is True


def test_homepage_pair_not_recoverable_on_a_domain_that_merely_ends_in_the_same_letters():
    """`notacme.com` is not a subdomain of `acme.com`; the suffix test has to be on a label
    boundary or every look-alike domain reads as recoverable."""
    truth = Truth(org_handles={"acme": {"homepage_domain": frozenset({"acme.com"})}})
    assert org_pair_recoverable("homepage:notacme.com/product", "acme", truth) is False


def test_handles_are_matched_folded_not_raw():
    truth = Truth(org_handles={"acme": {"github": frozenset({fold_handle("github", "Acme-Labs")})}})
    assert org_pair_recoverable("github:acme-labs/widget", "acme", truth) is True


def test_fold_handle_strips_www_for_a_domain_only():
    assert fold_handle("homepage_domain", "WWW.Acme.com") == "acme.com"
    assert fold_handle("github", "WWW-Acme") == "www-acme"


@pytest.mark.parametrize("candidate", ["pypi:torch", "npm:react", "crates:serde", "arxiv:2401.00001"])
def test_kinds_with_no_owner_concept_are_never_recoverable(candidate):
    """Even for an org that declares a handle on every route -- these identifiers name a
    package or a paper, never who publishes it, so no handle could bridge them."""
    truth = Truth(org_handles={"acme": {
        "github": frozenset({"acme"}),
        "huggingface": frozenset({"acme"}),
        "homepage_domain": frozenset({"acme.com"}),
    }})
    assert org_pair_recoverable(candidate, "acme", truth) is False


def test_pypi_truth_is_excluded_from_recall_and_counted_per_kind():
    """The routed pair counts; the pypi pair is excluded from the denominator and appears in
    the breakdown under its own kind."""
    truth = Truth(
        org={"github:acme/widget": {"acme"}, "pypi:widget": {"acme"}},
        org_handles={"acme": {"github": frozenset({"acme"})}},
    )
    m = replay({"org": []}, truth)["org"]
    assert m.n_truth == 1
    assert m.n_truth_unrecoverable == 1
    assert m.unrecoverable_by_kind == {"pypi": 1}


def test_a_github_pair_whose_org_declares_no_github_handle_is_counted_under_github():
    """A curation gap and a structural exclusion both land in `n_truth_unrecoverable`, and the
    per-kind breakdown is what tells them apart."""
    truth = Truth(
        org={"github:acme/widget": {"acme"}, "arxiv:2401.00001": {"acme"}},
        org_handles={"acme": {"homepage_domain": frozenset({"acme.com"})}},
    )
    m = replay({"org": []}, truth)["org"]
    assert m.n_truth == 0
    assert m.unrecoverable_by_kind == {"arxiv": 1, "github": 1}


def test_emitted_edge_to_an_unrecoverable_pair_still_counts_toward_precision():
    """Precision truth is unrestricted: an edge correctly naming an org is a correct edge,
    even where no handle route could have found it."""
    truth = Truth(org={"pypi:widget": {"acme"}}, org_handles={})
    edges = {"org": [
        {"candidate_key": "pypi:widget", "candidate_tier": "head", "org_slug": "acme",
         "confidence": 1.0, "method": ["org_handle"]},
    ]}
    m = replay(edges, truth)["org"]
    assert m.precision == 1.0  # still counted correct for precision
    assert m.n_truth == 0  # but excluded from the recall denominator
    assert m.recall is None  # no recoverable truth at all -- nothing to have recalled
    assert m.n_truth_unrecoverable == 1


def test_org_routes_cover_exactly_the_declared_handle_platforms():
    """`ORG_ROUTES`' platforms are the `org_handles.yaml` schema's own enum. A new platform
    added there needs a route here, or its handles quietly bridge nothing."""
    schema = json.loads((ROOT / "docs" / "schemas" / "org_handles.schema.json").read_text())
    enum = schema["properties"]["handles"]["items"]["properties"]["platform"]["enum"]
    assert set(ORG_ROUTES.values()) == set(enum)


def test_handle_coverage_is_per_route_on_a_fixture():
    """The denominator is orgs with artifacts ON THAT ROUTE, not every rostered org: `acme`
    has a github artifact and a github handle, `beta` has a github artifact and only a
    homepage handle, and `gamma` is never counted against github at all."""
    truth = Truth(
        org={
            "github:acme/widget": {"acme"},
            "github:beta/widget": {"beta"},
            "homepage:gamma.com": {"gamma"},
            "pypi:widget": {"delta"},
        },
        org_handles={
            "acme": {"github": frozenset({"acme"})},
            "beta": {"homepage_domain": frozenset({"beta.com"})},
            "gamma": {"homepage_domain": frozenset({"gamma.com"})},
        },
    )
    coverage = org_handle_coverage(truth)
    assert coverage["github"] == (1, 2)
    assert coverage["homepage_domain"] == (1, 1)
    assert coverage["huggingface"] == (0, 0)


def test_handle_coverage_against_the_real_corpus_has_a_row_per_route():
    coverage = org_handle_coverage(REAL_TRUTH)
    assert set(coverage) == set(ORG_ROUTES.values())
    for route, (n_with_handle, n_rostered) in coverage.items():
        assert 0 <= n_with_handle <= n_rostered, route
    assert coverage["github"][1] > 0  # the corpus certainly has github artifacts


def test_main_prints_a_coverage_line_per_route(tmp_path, capsys):
    fixture = tmp_path / "edges.json"
    fixture.write_text('{"org": []}')
    assert main(["--edges", str(fixture)]) == 0
    out = capsys.readouterr().out
    assert "github handles" in out
    assert "hf handles" in out
    assert "homepage handles" in out


def test_a_declared_equivalence_candidate_is_recoverable():
    truth = Truth(equivalence={"github:a/b": "p"}, declared_candidates={"github:a/b"})
    edges = {"equivalence": [{"candidate_key": "github:a/b", "candidate_tier": "head",
                              "product_slug": "p", "confidence": 1.0, "method": ["m"]}]}
    m = replay(edges, truth)["equivalence"]
    assert m.n_truth_unrecoverable == 0
    assert m.n_truth == 1


def test_an_undeclared_equivalence_candidate_leaves_the_recall_denominator():
    """A `pool` candidate is scored by no tier, so counting it in recall's denominator would
    make the floor unreachable rather than unmet -- the defect that armed a 0.90 floor against
    a 7/21 ceiling. It leaves `n_truth` and is reported as unrecoverable instead.
    """
    truth = Truth(equivalence={"github:a/b": "p"}, declared_candidates=set())
    edges = {"equivalence": [{"candidate_key": "github:a/b", "candidate_tier": "pool",
                              "product_slug": "p", "confidence": 1.0, "method": ["resolution_ledger"]}]}
    m = replay(edges, truth)["equivalence"]
    assert m.n_truth == 0
    assert m.n_truth_unrecoverable == 1
    assert m.unrecoverable_by_kind == {"github": 1}


def test_membership_and_identity_carry_zero_n_truth_unrecoverable():
    """Only `org` and `equivalence` restrict a recall denominator; the rest must report 0 so a
    non-zero count in the table always names a restriction someone chose.
    """
    truth = Truth(
        membership={(("github", "a/b"), "p"): True},
        declared_candidates={"github:a/b"},
    )
    edges = {"membership": [{"artifact_kind": "github", "artifact_id": "a/b",
                             "candidate_tier": "head", "product_slug": "p",
                             "scoring_bearing": False, "confidence": 1.0, "method": ["m"]}]}
    for relation, m in replay(edges, truth).items():
        if relation in ("org", "equivalence"):
            continue
        assert m.n_truth_unrecoverable == 0, relation


# ---------------------------------------------------------------------------
# candidate_key format
# ---------------------------------------------------------------------------


def test_candidate_key_is_kind_prefixed_and_folded():
    assert candidate_key("github", "Foo/Bar") == "github:foo/bar"
    assert candidate_key("pypi", "Scikit_Learn") == "pypi:scikit-learn"


def test_org_and_equivalence_truth_use_candidate_key_format():
    for ck in list(REAL_TRUTH.org)[:20]:
        _kind, _, rest = ck.partition(":")
        assert rest, ck
    for ck in list(REAL_TRUTH.equivalence)[:20]:
        _kind, _, rest = ck.partition(":")
        assert rest, ck


# ---------------------------------------------------------------------------
# membership: keyed on (kind, folded id, product_slug); two products, one artifact, distinct
# ---------------------------------------------------------------------------


def test_membership_truth_keeps_two_products_for_one_artifact_distinct():
    """`_membership_from_ledger` takes raw ledger ENTRY dicts (e.g.
    `resolution.load().values()`), not the loader's dict-key identity -- #478 widened
    `build.resolution.load()`'s own key to `(artifact, relation, resolves_to)` for
    `product_membership`, so its dict can now legitimately hold both a `member_of` and a
    `not_member_of` ruling for the same artifact against two different products. This
    function groups on `(resolution.artifact_of(entry), resolves_to)` itself, independent of
    whatever the loader's key shape is or becomes next."""
    entries = [
        {"artifact": {"kind": "pypi", "id": "x"}, "relation": "product_membership",
         "verdict": "member_of", "resolves_to": "product-a"},
        {"artifact": {"kind": "pypi", "id": "x"}, "relation": "product_membership",
         "verdict": "not_member_of", "resolves_to": "product-b"},
    ]
    truth = _membership_from_ledger(entries)
    key = ("pypi", "x")
    assert truth[(key, "product-a")] is True
    assert truth[(key, "product-b")] is False


def test_membership_key_includes_product_slug():
    entries = [{"artifact": {"kind": "github", "id": "a/b"}, "relation": "product_membership",
                "verdict": "member_of", "resolves_to": "p"}]
    truth = _membership_from_ledger(entries)
    assert truth == {(("github", "a/b"), "p"): True}


def test_membership_truth_via_the_real_loader_now_that_478_landed(tmp_path):
    """End-to-end through `build.resolution.load()` itself, on a temp ledger file -- proves
    the loader's own widened key (#478) and this module's consumption of it agree, not just
    the pure function in isolation."""
    from build import resolution as _resolution

    ledger_doc = {
        "resolutions": [
            {"artifact": {"kind": "pypi", "id": "y"}, "relation": "product_membership",
             "verdict": "member_of", "resolves_to": "product-a", "decided_in": "#test",
             "decided_on": "2026-09-04", "note": "test fixture, not a real ruling"},
            {"artifact": {"kind": "pypi", "id": "y"}, "relation": "product_membership",
             "verdict": "not_member_of", "resolves_to": "product-b", "decided_in": "#test",
             "decided_on": "2026-09-04", "note": "test fixture, not a real ruling"},
        ]
    }
    ledger_path = tmp_path / "resolution_ledger.yaml"
    ledger_path.write_text(yaml.dump(ledger_doc))
    ledger = _resolution.load(ledger_path)

    truth = _membership_from_ledger(ledger.values())
    key = ("pypi", "y")
    assert truth[(key, "product-a")] is True
    assert truth[(key, "product-b")] is False


# ---------------------------------------------------------------------------
# membership_scoring / membership_non_scoring split, and the M8 fix
# ---------------------------------------------------------------------------


def test_membership_split_by_route_kinds_not_by_edge_scoring_bearing():
    truth = Truth(
        membership={(("pypi", "x"), "p"): True, (("homepage", "y"), "q"): True},
        route_kinds=frozenset({"pypi"}),
    )
    edges = {
        "membership": [
            {"artifact_kind": "homepage", "artifact_id": "y", "product_slug": "q",
             "confidence": 0.95, "method": ["declared"], "scoring_bearing": False},
        ]
    }
    m = replay(edges, truth)
    assert m["membership_non_scoring"].n_truth == 1  # only the homepage (non-route) truth item
    assert m["membership_non_scoring"].n_emitted_at_threshold == 1
    assert m["membership_non_scoring"].precision == 1.0
    assert m["membership_scoring"].n_truth == 1  # only the pypi (routed) truth item
    assert m["membership_scoring"].n_emitted_at_threshold == 0  # nothing scoring-bearing can ever emit


def test_membership_non_scoring_truth_is_all_tail_homepage_in_the_real_corpus():
    """`homepage` is the only kind with no adoption route, and no head product declares one --
    so every non-scoring truth item comes from a tail row. Before tail declarations counted,
    this was 0 and the relation could only ever report "insufficient truth" (the review's M8)."""
    non_scoring = [
        (key, slug) for (key, slug), is_member in REAL_TRUTH.membership.items()
        if is_member and key[0] not in REAL_TRUTH.route_kinds
    ]
    assert {key[0] for key, _slug in non_scoring} == {"homepage"}
    assert all(REAL_TRUTH.membership_tier[item] == "tail" for item in non_scoring)


def test_membership_non_scoring_now_clears_min_truth_and_is_really_floored():
    """The intended consequence of counting tail declarations: the relation is over
    `MIN_TRUTH`, so its floor is enforced for the first time rather than waived."""
    metrics = replay({"membership": []}, REAL_TRUTH)
    assert metrics["membership_non_scoring"].n_truth >= MIN_TRUTH
    assert floor_status("membership_non_scoring", metrics).startswith("checked")


# ---------------------------------------------------------------------------
# tail declarations are truth
# ---------------------------------------------------------------------------


def _tail_rows():
    from build.serialize_registry import load_registry, tail_product_rows

    return tail_product_rows(load_registry(ROOT))


def test_every_tail_row_is_membership_truth_typed_by_its_kind():
    """A tail row is a declaration: the artifact belongs to that product. Scoring vs
    non-scoring is decided by the artifact kind's adoption route, exactly as for a head
    declaration -- the tier does not enter into it."""
    rows = _tail_rows()
    assert rows, "the tail registry is empty; this test would be vacuous"
    for row in rows:
        key = (row["artifact_kind"], fold_for_proposal(row["artifact_kind"], row["artifact_id"]))
        item = (key, row["slug"])
        assert REAL_TRUTH.membership.get(item) is True, item
        assert REAL_TRUTH.membership_tier[item] == "tail", item


def test_tail_membership_truth_lands_in_the_bucket_its_kind_routes_to():
    rows = _tail_rows()
    metrics = replay({"membership": []}, REAL_TRUTH)
    tail_homepage = {
        (("homepage", fold_for_proposal("homepage", r["artifact_id"])), r["slug"])
        for r in rows if r["artifact_kind"] == "homepage"
    }
    assert tail_homepage
    assert metrics["membership_non_scoring"].n_truth_tail == len(tail_homepage)
    assert metrics["membership_scoring"].n_truth_tail == len(rows) - len(tail_homepage)


def test_every_tail_row_with_an_org_is_org_truth():
    for row in _tail_rows():
        if not row["org_slug"]:
            continue
        ck = candidate_key(row["artifact_kind"], row["artifact_id"])
        assert row["org_slug"] in REAL_TRUTH.org[ck], ck
        assert REAL_TRUTH.org_tier[(ck, row["org_slug"])] in ("head", "tail")


def test_tail_org_truth_carries_the_tail_tier():
    """A tail org pair is tagged `tail` unless the same (artifact, org) pair is also declared
    in the head, where the head record wins."""
    rows = [r for r in _tail_rows() if r["org_slug"]]
    tiers = {
        REAL_TRUTH.org_tier[(candidate_key(r["artifact_kind"], r["artifact_id"]), r["org_slug"])]
        for r in rows
    }
    assert "tail" in tiers


def test_tail_declarations_produce_identity_fold_truth(monkeypatch):
    """Two tail rows spelling one GitHub repo differently fold to the same comparison key,
    which is `artifact_identity` truth. The real corpus has no such pair (validate gates
    duplicate tail artifacts), so this drives `load_truth` over a synthetic registry."""
    monkeypatch.setattr(identity_eval_module, "load_registry", lambda root=None: {
        "compilers": {
            "category": "compilers",
            "products": [
                {"slug": "tail-one", "display_name": "One", "type": "software",
                 "org": "acme", "github": "Acme/Widget"},
                {"slug": "tail-two", "display_name": "Two", "type": "software",
                 "org": "acme", "github": "acme/widget"},
            ],
        }
    })
    truth = load_truth()
    assert ("github", "acme/widget", "acme/widget") in truth.identity_pairs
    assert truth.identity_tier[("github", "acme/widget", "acme/widget")] == "tail"


def test_a_fold_pair_spanning_head_and_tail_is_recorded_as_head(monkeypatch):
    """The head declaration is the stronger record, so a mixed pair counts once, under head."""
    folded = next(
        ident
        for (kind, ident), _slug in REAL_TRUTH.membership
        if kind == "github" and ident != ident.upper()
    )
    monkeypatch.setattr(identity_eval_module, "load_registry", lambda root=None: {
        "compilers": {
            "category": "compilers",
            "products": [
                {"slug": "tail-one", "display_name": "One", "type": "software",
                 "org": "acme", "github": folded.upper()},
            ],
        }
    })
    truth = load_truth()
    pair = ("github", folded, folded)
    assert pair in truth.identity_pairs
    assert truth.identity_tier[pair] == "head"


PASS_FIXTURE = ROOT / "tests" / "fixtures" / "identity_edges_pass.json"


def test_the_pass_fixture_derives_its_tail_rows_and_stores_none():
    """The pass fixture's tail membership block is a pure function of sources/registry/*.yaml, so
    it is derived at load rather than committed. Committed, it went stale on every pull request
    that added a tail row, and two pull requests that both regenerated it conflicted on it.
    `membership_non_scoring`'s floor is still judged against exactly these rows."""
    stored = json.loads(PASS_FIXTURE.read_text())
    assert stored[identity_eval_module.DERIVE_TAIL_KEY] is True
    assert not [row for row in stored["membership"] if row.get("product_tier") == "tail"], (
        "tests/fixtures/identity_edges_pass.json stores tail membership rows; remove them, the "
        "registry supplies them at load (derive_tail_membership)"
    )
    loaded = load_edges_from_file(PASS_FIXTURE)
    tail = [row for row in loaded["membership"] if row.get("product_tier") == "tail"]
    assert tail == tail_membership_rows(REAL_TRUTH.route_kinds)
    assert identity_eval_module.DERIVE_TAIL_KEY not in loaded  # not mistaken for a relation


def test_deriving_keeps_head_rows_and_other_relations_as_written(tmp_path):
    """Derivation appends the tail block only: a hand-written head row keeps its place and
    wording, and every other relation is read as written."""
    path = tmp_path / "edges.json"
    path.write_text(json.dumps({
        identity_eval_module.DERIVE_TAIL_KEY: True,
        "membership": [
            {"artifact_kind": "arxiv", "artifact_id": "1803.05457", "product_tier": "head",
             "product_slug": "ai2-arc", "confidence": 1.0, "method": ["declared"],
             "penalties": [], "scoring_bearing": True},
        ],
        "org": [{"candidate_key": "github:a/b", "candidate_tier": "head", "org_slug": "acme",
                 "confidence": 0.85, "method": ["org_handle"], "penalties": []}],
    }))
    doc = load_edges_from_file(path)
    assert doc["membership"][0]["product_slug"] == "ai2-arc"
    assert doc["membership"][1:] == tail_membership_rows(REAL_TRUTH.route_kinds)
    assert len(doc["org"]) == 1


def test_a_file_without_the_key_is_read_as_written(tmp_path):
    path = tmp_path / "edges.json"
    rows = [{"artifact_kind": "homepage", "artifact_id": "stale.example.com", "product_tier": "tail",
             "product_slug": "gone", "confidence": 0.95, "method": ["declared"], "penalties": [],
             "scoring_bearing": False}]
    path.write_text(json.dumps({"membership": rows}))
    assert load_edges_from_file(path) == {"membership": rows}


def test_a_file_that_stores_and_derives_tail_rows_is_refused(tmp_path, capsys):
    """Storing the block and deriving it are two answers to one question; the loader refuses
    rather than silently picking one, and the CLI reports it as a failure, not a traceback."""
    path = tmp_path / "edges.json"
    path.write_text(json.dumps({
        identity_eval_module.DERIVE_TAIL_KEY: True,
        "membership": [{"artifact_kind": "homepage", "artifact_id": "x.example.com",
                        "product_tier": "tail", "product_slug": "x", "confidence": 0.95,
                        "method": ["declared"], "penalties": [], "scoring_bearing": False}],
    }))
    with pytest.raises(ValueError, match="also stores 1 tail membership row"):
        load_edges_from_file(path)
    assert main(["--edges", str(path)]) == 2
    assert "[FAIL]" in capsys.readouterr().out


def test_the_derive_key_takes_a_boolean_only(tmp_path):
    path = tmp_path / "edges.json"
    path.write_text(json.dumps({identity_eval_module.DERIVE_TAIL_KEY: "yes", "membership": []}))
    with pytest.raises(ValueError, match="must be true or false"):
        load_edges_from_file(path)


def test_a_stale_fixture_tail_row_fails_the_floor_with_the_publish_lag_note(tmp_path, capsys):
    """The failure mode the note exists for: enough wrong rows to breach the 0.98 precision
    floor, with a message saying a red run can mean "republish" or "regenerate the fixture"
    rather than "the graph regressed".

    The number of corrupted rows is DERIVED, not fixed at one. The floor's sensitivity scales
    with the truth set: one bad row breached 0.98 while the tail held 27 homepage declarations,
    and stopped breaching it past 50. Hard-coding one row made this test start passing for the
    wrong reason the moment the corpus grew — it reported "the floor catches a stale row" when
    the floor had quietly stopped doing so.
    """
    rows = tail_membership_rows(REAL_TRUTH.route_kinds)
    stale = [dict(row) for row in rows]
    homepage = [row for row in stale if row["artifact_kind"] == "homepage"]
    floor = FLOORS["membership_non_scoring"][0]
    # Fewest corruptions that put precision strictly below the floor, at whatever size the
    # truth set is today.
    n = len(homepage)
    needed = next(k for k in range(1, n + 1) if (n - k) / n < floor)
    for row in homepage[:needed]:
        row["artifact_id"] = "gone.example.com"
    path = tmp_path / "edges.json"
    path.write_text(json.dumps({"membership": stale}))
    assert main(["--edges", str(path), "--floors"]) == 1
    out = capsys.readouterr().out
    assert "membership_non_scoring: precision" in out
    assert "publish" in out
    assert "derive_tail_membership" in out


def test_head_and_tail_counts_appear_in_the_table(capsys):
    metrics = replay({"membership": []}, REAL_TRUTH)
    print_table(metrics)
    out = capsys.readouterr().out
    assert "n_head" in out
    assert "n_tail" in out
    assert str(metrics["membership_non_scoring"].n_truth_tail) in out


def test_the_unrecoverable_breakdown_prints_under_the_table(capsys):
    truth = Truth(org={"pypi:widget": {"acme"}}, org_handles={})
    print_table(replay({"org": []}, truth))
    out = capsys.readouterr().out
    assert "org truth with no handle route (1): pypi 1" in out


# ---------------------------------------------------------------------------
# artifact_identity: unordered folded pair, empty in the corpus today
# ---------------------------------------------------------------------------


def test_artifact_identity_truth_is_empty_today():
    assert REAL_TRUTH.identity_pairs == set()


def test_artifact_identity_pair_scoring_folds_both_sides():
    truth = Truth(identity_pairs={("github", "a/b", "a/b")})
    edges = {"artifact_identity": [
        {"artifact_kind": "github", "artifact_id_a": "A/B", "artifact_id_b": "a/b",
         "candidate_tier": "head", "confidence": 1.0, "method": ["fold_collapse"]},
    ]}
    m = replay(edges, truth)["artifact_identity"]
    assert m.precision == 1.0
    assert m.recall == 1.0


# ---------------------------------------------------------------------------
# KNOWN_NEGATIVES: no longer wrong, and the guard test now actually catches a wrong one
# ---------------------------------------------------------------------------


def test_known_negatives_no_longer_includes_declared_artifacts():
    """load_truth() over the real corpus must not raise -- this is the load-bearing assertion;
    a failure here means a KNOWN_NEGATIVES entry is factually wrong again."""
    load_truth()  # would raise KnownNegativeDeclaredError if any entry were declared


def test_known_negative_declared_as_real_artifact_raises():
    """The exact historical bug: pymilvus really is declared under milvus
    (`sources/products/milvus.yaml`, with an explicit `artifact_exceptions.pypi_repo_mismatch`),
    so a KNOWN_NEGATIVES entry claiming otherwise must raise, not silently overwrite the truth."""
    bad = ({"kind": "pypi", "artifact_id": "pymilvus", "product_slug": "milvus"},)
    with pytest.raises(KnownNegativeDeclaredError):
        load_truth(known_negatives=bad)


# `test_known_negatives_are_all_undeclared_in_truth` (round-1 M9 partial fix) is dropped: it
# asserted `truth.membership[(key, slug)] is False`, a value `load_truth` writes
# unconditionally for every KNOWN_NEGATIVES entry regardless of whether the entry is actually
# correct -- a tautology, not a check. `test_known_negatives_no_longer_includes_declared_artifacts`
# and `test_known_negative_declared_as_real_artifact_raises` are the real guard (F4).


# ---------------------------------------------------------------------------
# floors: insufficient truth, no floor, checked
# ---------------------------------------------------------------------------


def _thirty_recoverable_github_pairs() -> Truth:
    """30 org truth pairs that clear `MIN_TRUTH` and are all recoverable: one org, one github
    handle, thirty repos under it. Every candidate key has to share the owner segment the
    handle names, or the pairs drop out of the recall denominator and the floor is never
    checked at all."""
    return Truth(
        org={f"github:acme/x{i}": {"acme"} for i in range(30)},
        org_handles={"acme": {"github": frozenset({"acme"})}},
    )


def test_floor_status_insufficient_truth_below_min():
    """`declared_candidates` is populated so this abstains on five ELIGIBLE truth items, which
    is the case the name claims. Left empty, the restriction would zero the denominator and the
    assertion would pass for a reason that has nothing to do with `MIN_TRUTH`.
    """
    truth = Truth(
        equivalence={f"github:{i}/x": "p" for i in range(5)},
        declared_candidates={f"github:{i}/x" for i in range(5)},
    )
    edges = {"equivalence": [
        {"candidate_key": f"github:{i}/x", "candidate_tier": "head", "product_slug": "p",
         "confidence": 1.0, "method": ["resolution_ledger"]}
        for i in range(5)
    ]}
    metrics = replay(edges, truth)
    assert metrics["equivalence"].n_truth == 5
    assert floor_status("equivalence", metrics).startswith("insufficient truth")
    assert floor_failures(metrics) == []


def test_mixed_declared_and_pool_equivalence_truth_scores_each_correctly():
    """One declared truth item and one pool item, both emitted correctly. Recall is measured
    over the declared one alone; precision is unrestricted but sees only the declared edge,
    because `_score_tiered` never scores a pool edge.
    """
    truth = Truth(
        equivalence={"github:a/b": "p", "github:c/d": "q"},
        declared_candidates={"github:a/b"},
    )
    edges = {"equivalence": [
        {"candidate_key": "github:a/b", "candidate_tier": "head", "product_slug": "p",
         "confidence": 1.0, "method": ["resolution_ledger"]},
        {"candidate_key": "github:c/d", "candidate_tier": "pool", "product_slug": "q",
         "confidence": 1.0, "method": ["resolution_ledger"]},
    ]}
    m = replay(edges, truth)["equivalence"]
    assert m.n_truth == 1
    assert m.recall == 1.0
    assert m.precision == 1.0
    assert m.n_truth_unrecoverable == 1
    assert m.unrecoverable_by_kind == {"github": 1}


def test_floor_status_no_floor_for_membership_scoring():
    metrics = replay({"membership": []}, REAL_TRUTH)
    assert floor_status("membership_scoring", metrics) == "no floor (never automated)"


def test_floor_status_not_evaluated_when_relation_absent():
    metrics = replay({}, REAL_TRUTH)
    assert floor_status("org", metrics) == "not evaluated (edge table absent from input)"


def test_floor_status_checked_and_failing():
    truth = _thirty_recoverable_github_pairs()
    edges = {"org": [
        {"candidate_key": f"github:acme/x{i}", "candidate_tier": "head", "org_slug": "wrong",
         "confidence": 1.0, "method": ["org_handle"]}
        for i in range(30)
    ]}
    metrics = replay(edges, truth)
    assert floor_status("org", metrics) == "checked (FAIL): precision floor, recall invariant"
    assert any("org" in f for f in floor_failures(metrics))


def test_floor_status_checked_and_passing():
    truth = _thirty_recoverable_github_pairs()
    edges = {"org": [
        {"candidate_key": f"github:acme/x{i}", "candidate_tier": "head", "org_slug": "acme",
         "confidence": 1.0, "method": ["org_handle"]}
        for i in range(30)
    ]}
    metrics = replay(edges, truth)
    assert floor_status("org", metrics) == "checked (pass): precision floor, recall invariant"
    assert floor_failures(metrics) == []
    assert invariant_failures(metrics) == []


def test_floor_status_abstains_on_precision_when_nothing_emitted():
    """SF2: `precision is None` (the declared slice emitted nothing at all) must not read as
    0.0 and fail a precision floor for a reason that is not a precision problem -- only
    recall's real 0.0 should fail here."""
    truth = _thirty_recoverable_github_pairs()
    edges = {"org": []}  # nothing emitted at all
    metrics = replay(edges, truth)
    assert metrics["org"].precision is None
    assert metrics["org"].recall == 0.0
    # recall 0.0 still fails -- as an invariant now, not a floor
    assert floor_status("org", metrics) == "checked (FAIL): precision floor, recall invariant"
    assert not any("precision" in f for f in floor_failures(metrics))
    assert any("recall" in f for f in invariant_failures(metrics))


def test_floor_status_passes_when_precision_abstains_and_recall_clears():
    """Constructed `Metrics` directly: `precision is None` with `recall` clearing its floor
    must read as a pass -- the abstention logic must not force a FAIL just because precision
    has nothing to say."""
    metrics = {"org": identity_eval_module.Metrics(precision=None, recall=1.0, n_truth=30, n_emitted_at_threshold=0)}
    assert floor_status("org", metrics) == "checked (pass): precision floor, recall invariant"
    assert floor_failures(metrics) == []
    assert invariant_failures(metrics) == []


# ---------------------------------------------------------------------------
# org recall is an INVARIANT, not a coverage floor
# ---------------------------------------------------------------------------


def test_org_carries_a_precision_floor_and_no_recall_floor():
    """The ruling: precision keeps its 0.97 hard floor; recoverable-pair recall moves out of
    the floors table and into `RECALL_INVARIANTS` at 0.99."""
    assert FLOORS["org"] == (0.97, None)
    assert RECALL_INVARIANTS["org"] == 0.99


def test_only_org_recall_is_an_invariant_today():
    """The other relations' recall floors ARE coverage measures -- their truth is not defined
    by the route the graph emits on -- so they stay floors."""
    assert set(RECALL_INVARIANTS) == {"org"}
    for relation in ("artifact_identity", "membership_non_scoring", "equivalence"):
        assert FLOORS[relation][1] is not None, relation


def test_recall_under_the_invariant_is_reported_as_an_invariant_not_a_floor():
    """0.985 would have cleared the old 0.85 recall floor comfortably. Under the invariant it
    fails, and the message says why: the resolver missed a pair it already had a handle for."""
    metrics = {
        "org": identity_eval_module.Metrics(
            precision=1.0, recall=0.985, n_truth=282, n_emitted_at_threshold=0
        )
    }
    assert floor_failures(metrics) == []
    failures = invariant_failures(metrics)
    assert len(failures) == 1
    assert failures[0].startswith("org: recall 0.985 < invariant 0.99")
    assert "declared handle already bridges" in failures[0]
    assert floor_status("org", metrics) == "checked (FAIL): precision floor, recall invariant"


def test_recall_at_the_invariant_passes():
    metrics = {
        "org": identity_eval_module.Metrics(
            precision=1.0, recall=0.99, n_truth=282, n_emitted_at_threshold=0
        )
    }
    assert invariant_failures(metrics) == []
    assert floor_status("org", metrics) == "checked (pass): precision floor, recall invariant"


def test_the_invariant_is_waived_below_min_truth():
    """Same gate a floor gets: an invariant over 3 truth items measures nothing either."""
    metrics = {
        "org": identity_eval_module.Metrics(
            precision=1.0, recall=0.0, n_truth=3, n_emitted_at_threshold=0
        )
    }
    assert invariant_failures(metrics) == []
    assert floor_status("org", metrics).startswith("insufficient truth")


def test_the_table_labels_org_recall_an_invariant(capsys):
    truth = _thirty_recoverable_github_pairs()
    edges = {"org": [
        {"candidate_key": f"github:acme/x{i}", "candidate_tier": "head", "org_slug": "acme",
         "confidence": 1.0, "method": ["org_handle"]}
        for i in range(30)
    ]}
    print_table(replay(edges, truth))
    org_row = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("org "))
    assert "recall invariant" in org_row
    assert "recall floor" not in org_row


def test_a_relation_with_a_recall_floor_still_says_floor(capsys):
    metrics = {
        "equivalence": identity_eval_module.Metrics(
            precision=1.0, recall=1.0, n_truth=30, n_emitted_at_threshold=0
        )
    }
    assert floor_status("equivalence", metrics) == "checked (pass): precision floor, recall floor"


def test_a_recall_invariant_failure_exits_one_under_floors(monkeypatch, capsys):
    """Nothing emitted, so org recall is 0.0 against 282 recoverable pairs in the real corpus:
    an invariant failure, and on a LIVE run it must exit 1 the way a floor failure does."""
    monkeypatch.setattr(warehouse_module, "query", lambda sql: [])
    assert main(["--from-warehouse", "--floors"]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] under floor or invariant:" in out
    assert "< invariant 0.99" in out


def test_fixture_mode_does_not_grade_the_invariant(tmp_path, capsys):
    """A fixture is a snapshot of edges taken against an earlier corpus, so its recall drops
    when a product is declared, not when the resolver regresses. Grading it there would accuse
    the resolver of a miss the snapshot's own age caused."""
    fixture = tmp_path / "edges.json"
    fixture.write_text('{"org": []}')
    assert main(["--edges", str(fixture), "--floors"]) == 0
    out = capsys.readouterr().out
    assert "recall invariant not evaluated (fixture)" in out
    assert "invariant 0.99" not in out


def test_the_invariant_is_skipped_in_fixture_mode_and_graded_live():
    metrics = {
        "org": identity_eval_module.Metrics(
            precision=1.0, recall=0.5, n_truth=282, n_emitted_at_threshold=0
        )
    }
    assert invariant_failures(metrics, live=False) == []
    assert invariant_failures(metrics, live=True) != []
    assert invariant_failures(metrics) != []  # defaults to grading, never to skipping


def test_floor_status_labels_the_invariant_as_unevaluated_in_fixture_mode():
    metrics = {
        "org": identity_eval_module.Metrics(
            precision=1.0, recall=0.5, n_truth=282, n_emitted_at_threshold=0
        )
    }
    # The precision floor still applies -- a wrong edge stays wrong however old the snapshot is.
    assert floor_status("org", metrics, live=False) == (
        "checked (pass): precision floor, recall invariant not evaluated (fixture)"
    )
    assert floor_status("org", metrics, live=True) == "checked (FAIL): precision floor, recall invariant"


def test_a_precision_floor_still_fails_in_fixture_mode():
    metrics = {
        "org": identity_eval_module.Metrics(
            precision=0.5, recall=1.0, n_truth=282, n_emitted_at_threshold=0
        )
    }
    assert floor_status("org", metrics, live=False).startswith("checked (FAIL)")
    assert any("precision" in f for f in floor_failures(metrics))


# ---------------------------------------------------------------------------
# handle coverage: the coverage metric, and its baseline ratchet
# ---------------------------------------------------------------------------


def test_the_committed_baseline_is_a_valid_ratio_per_route():
    baseline = load_coverage_baseline(COVERAGE_BASELINE_PATH)
    assert set(baseline) == set(ORG_ROUTES.values())
    for route, (with_handle, rostered) in baseline.items():
        assert 0 <= with_handle <= rostered, route


def test_the_live_corpus_is_at_or_above_the_committed_baseline():
    """The ratchet itself, run against the tree. Coverage may rise -- this is not an equality
    check -- but a commit that drops a route's ratio fails here and in the eval."""
    coverage = org_handle_coverage(REAL_TRUTH)
    assert coverage_ratchet(coverage, load_coverage_baseline(COVERAGE_BASELINE_PATH)) == []


def test_the_live_corpus_is_within_the_margin_above_the_committed_baseline():
    """The other direction (#506): the PR that raises coverage by more than the margin is the
    PR that re-pins it, so the gate never sits far below reality until a person notices."""
    coverage = org_handle_coverage(REAL_TRUTH)
    stale = coverage_stale(coverage, load_coverage_baseline(COVERAGE_BASELINE_PATH))
    assert stale == [], (
        "the pin is stale:\n  " + "\n  ".join(stale)
        + "\nre-pin with `uv run python -m build.identity_eval --write-coverage-baseline` in "
        "this PR, in its own commit"
    )


def _lowering_check_or_explain(
    before: tuple[dict | None, str | None, str], in_ci: bool
) -> list[str]:
    """The merge-base half of the lowering gate (#493). Returns `coverage_lowered`'s
    findings; when the merge-base copy cannot be read it does not pass: it fails in CI (the
    checkout should always see origin/main, and a merge-base it cannot see is a CI bug) and
    skips with the reason elsewhere. Either way the output names both sides."""
    before_routes, before_note, where = before
    committed = _repo_path(COVERAGE_BASELINE_PATH)
    if before_routes is None:
        message = (
            f"cannot compare the committed {committed} to its merge-base copy: {where}. "
            f"Nothing was checked for a lowered pin."
        )
        if in_ci:
            pytest.fail(message)
        pytest.skip(message)
    return coverage_lowered(
        load_coverage_baseline(COVERAGE_BASELINE_PATH),
        before_routes,
        load_lowered_because(COVERAGE_BASELINE_PATH),
        before_note,
    )


def test_the_committed_baseline_was_not_lowered_against_the_merge_base():
    """The real gate: HEAD's pin against `git show <merge-base HEAD origin/main>:<file>`."""
    findings = _lowering_check_or_explain(
        merge_base_coverage_baseline(), in_ci=bool(os.environ.get("GITHUB_ACTIONS"))
    )
    assert findings == [], (
        f"{_repo_path(COVERAGE_BASELINE_PATH)} against its merge-base copy:\n  "
        + "\n  ".join(findings)
    )


def test_an_unreadable_merge_base_copy_is_said_out_loud_not_passed():
    """Synthetic: the None branch must not read as 'nothing lowered'."""
    unreadable = (None, None, "`git merge-base HEAD origin/main` failed: fatal: Not a valid object name origin/main")
    with pytest.raises(pytest.fail.Exception) as ci:
        _lowering_check_or_explain(unreadable, in_ci=True)
    assert "cannot compare the committed tests/fixtures/identity_coverage_baseline.json" in str(ci.value)
    assert "Not a valid object name origin/main" in str(ci.value)
    with pytest.raises(pytest.skip.Exception) as local:
        _lowering_check_or_explain(unreadable, in_ci=False)
    assert "Nothing was checked for a lowered pin" in str(local.value)


def test_merge_base_coverage_baseline_names_git_when_the_base_is_unresolvable():
    routes, note, where = merge_base_coverage_baseline(base="no-such-ref-anywhere")
    assert routes is None and note is None
    assert "git merge-base HEAD no-such-ref-anywhere" in where


def test_merge_base_coverage_baseline_reads_head_when_head_is_the_base():
    """Against HEAD itself the merge base is HEAD, so the copy read out of git is the
    committed file byte for byte -- the one case exercisable in any clone."""
    routes, note, where = merge_base_coverage_baseline(base="HEAD")
    committed = json.loads(subprocess.run(
        ["git", "-C", str(COVERAGE_BASELINE_PATH.parents[2]), "show",
         "HEAD:tests/fixtures/identity_coverage_baseline.json"],
        capture_output=True, text=True, check=True,
    ).stdout)
    assert routes == {r: tuple(v) for r, v in committed.items() if r != LOWERED_BECAUSE_KEY}
    assert note == committed.get(LOWERED_BECAUSE_KEY)
    assert where.endswith(":tests/fixtures/identity_coverage_baseline.json")


def test_merge_base_coverage_baseline_says_when_the_file_is_absent_at_the_base():
    routes, _note, where = merge_base_coverage_baseline(base="HEAD", rel="tests/fixtures/no_such_file.json")
    assert routes is None
    assert "git show" in where and "no_such_file.json" in where


def test_coverage_lowered_fails_a_lowered_pin_without_an_explanation():
    before = {"github": (2, 4), "huggingface": (1, 10)}
    now = {"github": (1, 4), "huggingface": (1, 10)}
    findings = coverage_lowered(now, before, None)
    assert findings[0] == "github: pin lowered from 2/4 to 1/4"
    assert LOWERED_BECAUSE_KEY in findings[1]


def test_coverage_lowered_is_excused_by_a_fresh_explanation():
    before = {"github": (2, 4)}
    assert coverage_lowered({"github": (1, 4)}, before, "an org file was removed", None) == []
    # changed from the merge-base note counts as fresh too
    assert coverage_lowered({"github": (1, 4)}, before, "second lowering", "first lowering") == []


def test_an_inherited_explanation_excuses_nothing():
    """The note that excused the last lowering must not become a standing permission."""
    before = {"github": (2, 4)}
    findings = coverage_lowered({"github": (1, 4)}, before, "old reason", "old reason")
    assert findings[0] == "github: pin lowered from 2/4 to 1/4"
    assert "inherited from the merge base" in findings[1]


def test_a_fresh_explanation_with_nothing_lowered_is_stale():
    before = {"github": (2, 4)}
    findings = coverage_lowered({"github": (3, 4)}, before, "nothing happened", None)
    assert len(findings) == 1 and "excuses nothing" in findings[0]
    # inherited and inert: not this PR's problem
    assert coverage_lowered({"github": (3, 4)}, before, "old reason", "old reason") == []


def test_coverage_lowered_never_excuses_a_vanished_pin():
    """Deleting a route's pin would switch both live gates off for that route, and every later
    PR would inherit the silence because the merge-base pin is then already absent. So a
    vanished pin fails with or without a fresh explanation; the remedy is to pin it, to 0/0
    if need be, and explain the lowering."""
    without = coverage_lowered({}, {"github": (2, 4)}, None)
    assert without[0].startswith("github: pinned 2/4 at the merge base, unpinned now")
    assert "never unpinned" in without[0]
    with_fresh_note = coverage_lowered({}, {"github": (2, 4)}, "route retired", None)
    assert with_fresh_note == without
    # Pinning it to 0/0 with a fresh explanation is the sanctioned path.
    assert coverage_lowered({"github": (0, 0)}, {"github": (2, 4)}, "route retired", None) == []


def test_coverage_lowered_reads_a_zero_denominator_pin_as_zero():
    # Regression: 211/328 -> 0/0 used to pass vacuously because the live-coverage comparator
    # treats an empty denominator as "no orgs to cover". A pin is not live coverage.
    before = {"github": (211, 328)}
    findings = coverage_lowered({"github": (0, 0)}, before, None)
    assert findings[0] == "github: pin lowered from 211/328 to 0/0"
    assert len(findings) == 2
    assert coverage_lowered({"github": (0, 0)}, before, "every eligible org was removed") == []
    # a zero pin at the merge base is ratio 0: nothing goes below it, and 0/0 -> 0/0 is unchanged
    assert coverage_lowered({"github": (0, 0)}, {"github": (0, 0)}, None) == []
    assert coverage_lowered({"github": (0, 5)}, {"github": (0, 0)}, None) == []
    assert coverage_lowered({"github": (3, 5)}, {"github": (0, 0)}, None) == []
    # 0/0 -> positive with a fresh note is a stale note, same as any other non-lowering
    assert coverage_lowered({"github": (3, 5)}, {"github": (0, 0)}, "why", None)


def test_coverage_lowered_compares_ratios_and_passes_a_raise():
    before = {"github": (2, 4)}
    assert coverage_lowered({"github": (1, 2)}, before, None) == []  # same ratio
    assert coverage_lowered({"github": (3, 4)}, before, None) == []
    assert coverage_lowered({"github": (3, 4), "huggingface": (1, 1)}, before, None) == []  # new route


def test_coverage_stale_passes_within_the_margin_and_fails_beyond_it():
    baseline = {"github": (200, 400)}  # 50.0%
    assert coverage_stale({"github": (220, 400)}, baseline, 5) == []  # exactly +5.0 points passes
    assert coverage_stale({"github": (221, 400)}, baseline, 5) == [
        "github: coverage 221/400 is 5.2 points above the pinned 200/400 (margin 5)"
    ]
    assert coverage_stale({"github": (190, 400)}, baseline, 5) == []  # below is the other gate's job


def test_coverage_stale_uses_the_module_margin_by_default():
    baseline = {"github": (0, 100)}
    assert coverage_stale({"github": (COVERAGE_MARGIN_POINTS, 100)}, baseline) == []
    assert coverage_stale({"github": (COVERAGE_MARGIN_POINTS + 1, 100)}, baseline) != []


def test_coverage_stale_is_a_ratio_not_a_count():
    """Ten more handles on a route that also gained ten orgs is no change in coverage."""
    assert coverage_stale({"github": (210, 420)}, {"github": (200, 400)}, 0) == []


def test_coverage_stale_passes_an_empty_live_denominator_and_fails_an_outgrown_zero_pin():
    assert coverage_stale({"github": (0, 0)}, {"github": (2, 4)}, 5) == []
    # pinned 0/0 reads as ratio 0 (as `_below_baseline` reads it); 50/50 has outgrown it
    assert coverage_stale({"github": (50, 50)}, {"github": (0, 0)}, 5) != []
    assert coverage_stale({"github": (2, 50)}, {"github": (0, 0)}, 5) == []


def test_coverage_stale_skips_unpinned_routes():
    assert coverage_stale({"github": (300, 300)}, {}) == []


def test_coverage_lines_flag_a_stale_pin():
    lines = coverage_lines({"github": (300, 300)}, {"github": (1, 300)})
    assert "STALE BASELINE 1/300" in lines[1]


def _pinned_at_live(**overrides):
    """A complete baseline (every route pinned at its live corpus value, so the scoring path's
    completeness check passes) with the routes under test overridden."""
    live = org_handle_coverage(REAL_TRUTH)
    doc = {route: list(live[route]) for route in ORG_ROUTES.values()}
    doc.update({k: list(v) for k, v in overrides.items()})
    return doc


def test_main_exits_one_when_the_corpus_has_outrun_the_pin(tmp_path, monkeypatch, capsys):
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(_pinned_at_live(github=(0, 400))))
    monkeypatch.setattr(identity_eval_module, "COVERAGE_BASELINE_PATH", baseline)
    fixture = tmp_path / "edges.json"
    fixture.write_text('{"equivalence": []}')
    assert main(["--edges", str(fixture)]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] handle coverage has outrun its pinned baseline" in out
    assert "above the pinned 0/400" in out
    assert "--write-coverage-baseline" in out and "same PR" in out
    assert json.loads(baseline.read_text()) == _pinned_at_live(github=(0, 400))  # never rewritten by a run


def test_load_coverage_baseline_accepts_lowered_because_and_only_that():
    good = {"github": [1, 2], LOWERED_BECAUSE_KEY: "an org file was removed"}
    assert load_coverage_baseline(_write(good)) == {"github": (1, 2)}
    assert load_lowered_because(_write(good)) == "an org file was removed"
    assert load_lowered_because(_write({"github": [1, 2]})) is None
    for bad in ({"github": [1, 2], LOWERED_BECAUSE_KEY: ""}, {"github": [1, 2], LOWERED_BECAUSE_KEY: 3},
                {"github": [1, 2], LOWERED_BECAUSE_KEY: "   "}, {"github": [1, 2], "raised_because": "x"}):
        with pytest.raises(CoverageBaselineInvalid):
            load_coverage_baseline(_write(bad))


def _write(doc: dict) -> Path:
    path = Path(tempfile.mkdtemp()) / "baseline.json"
    path.write_text(json.dumps(doc))
    return path


def test_write_coverage_baseline_drops_a_previous_explanation_and_writes_a_given_one(tmp_path):
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"github": [1, 1], LOWERED_BECAUSE_KEY: "an earlier lowering"}))
    write_coverage_baseline({"github": (1, 2)}, baseline)
    assert LOWERED_BECAUSE_KEY not in json.loads(baseline.read_text())  # never carried forward
    written = write_coverage_baseline({"github": (1, 2)}, baseline, lowered_because="removed acme")
    assert written == {route: (1, 2) if route == "github" else (0, 0) for route in ORG_ROUTES.values()}
    assert json.loads(baseline.read_text())[LOWERED_BECAUSE_KEY] == "removed acme"
    assert load_lowered_because(baseline) == "removed acme"
    with pytest.raises(ValueError):
        write_coverage_baseline({"github": (1, 2)}, baseline, lowered_because="  ")


def test_the_write_flag_reports_a_dropped_explanation_and_writes_a_given_one(tmp_path, monkeypatch, capsys):
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"github": [0, 1], LOWERED_BECAUSE_KEY: "stale reason"}))
    monkeypatch.setattr(identity_eval_module, "COVERAGE_BASELINE_PATH", baseline)
    assert main(["--write-coverage-baseline"]) == 0
    out = capsys.readouterr().out
    assert "dropped the previous 'lowered_because' ('stale reason')" in out
    assert load_lowered_because(baseline) is None
    assert main(["--write-coverage-baseline", "--lowered-because", "acme left the roster"]) == 0
    assert load_lowered_because(baseline) == "acme left the roster"


def test_lowered_because_without_the_write_flag_is_refused(tmp_path):
    fixture = tmp_path / "edges.json"
    fixture.write_text('{"equivalence": []}')
    with pytest.raises(SystemExit):
        main(["--edges", str(fixture), "--lowered-because", "x"])


def test_coverage_ratchet_passes_at_the_baseline_and_above_it():
    baseline = {"github": (2, 4), "huggingface": (1, 10), "homepage_domain": (0, 0)}
    assert coverage_ratchet(baseline, baseline) == []
    improved = {"github": (3, 4), "huggingface": (2, 10), "homepage_domain": (1, 1)}
    assert coverage_ratchet(improved, baseline) == []


def test_coverage_ratchet_fails_below_the_pinned_ratio():
    baseline = {"github": (2, 4), "huggingface": (1, 10), "homepage_domain": (0, 0)}
    dropped = {"github": (1, 4), "huggingface": (1, 10), "homepage_domain": (0, 0)}
    failures = coverage_ratchet(dropped, baseline)
    assert failures == ["github: coverage 1/4 fell below the pinned 2/4"]


def test_coverage_ratchet_is_a_ratio_not_a_count():
    """A route whose numerator AND denominator both shrink by the same proportion has not
    regressed: 1/2 is 2/4. A count comparison would fail this."""
    assert coverage_ratchet({"github": (1, 2)}, {"github": (2, 4)}) == []
    assert coverage_ratchet({"github": (1, 3)}, {"github": (2, 4)}) != []


def test_an_empty_live_denominator_passes_vacuously():
    """No orgs on the route means nothing to cover -- not a coverage regression."""
    assert coverage_ratchet({"github": (0, 0)}, {"github": (2, 4)}) == []


def test_a_route_losing_every_handle_fails():
    """The case that matters most: the population is still there, the handles are gone."""
    assert coverage_ratchet({"github": (0, 299)}, {"github": (2, 4)}) == [
        "github: coverage 0/299 fell below the pinned 2/4"
    ]


def test_a_route_with_no_pinned_baseline_is_never_failed():
    assert coverage_ratchet({"github": (0, 300)}, {}) == []


def test_coverage_lines_carry_a_line_per_route_and_its_ratchet_status():
    coverage = {"github": (1, 4), "huggingface": (2, 10), "homepage_domain": (1, 1)}
    baseline = {"github": (2, 4), "huggingface": (2, 10)}
    lines = coverage_lines(coverage, baseline)
    assert len(lines) == 4  # a heading, then one line per route
    assert "coverage = have we given the resolver enough evidence" in lines[0]
    assert "github handles" in lines[1] and "BELOW BASELINE 2/4" in lines[1]
    assert "hf handles" in lines[2] and "at or above baseline 2/10" in lines[2]
    assert "homepage handles" in lines[3] and "no baseline" in lines[3]


def test_main_exits_one_when_a_route_falls_below_its_baseline(tmp_path, monkeypatch, capsys):
    """The ratchet holds without `--floors`: it is a fact about the corpus, not a judgment
    about the graph."""
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(_pinned_at_live(github=(299, 299))))
    monkeypatch.setattr(identity_eval_module, "COVERAGE_BASELINE_PATH", baseline)
    fixture = tmp_path / "edges.json"
    fixture.write_text('{"equivalence": []}')
    assert main(["--edges", str(fixture)]) == 1
    out = capsys.readouterr().out
    assert "[FAIL] handle coverage fell below its pinned baseline:" in out
    assert "fell below the pinned 299/299" in out
    assert "--write-coverage-baseline" in out  # how the ratchet is raised deliberately


def test_main_exits_zero_at_the_baseline(tmp_path, monkeypatch, capsys):
    """Pinned at exactly the live ratio: neither below the pin nor far enough above it."""
    live_n, live_d = org_handle_coverage(REAL_TRUTH)["github"]
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(_pinned_at_live()))
    monkeypatch.setattr(identity_eval_module, "COVERAGE_BASELINE_PATH", baseline)
    fixture = tmp_path / "edges.json"
    fixture.write_text('{"equivalence": []}')
    assert main(["--edges", str(fixture)]) == 0
    assert f"at or above baseline {live_n}/{live_d}" in capsys.readouterr().out


def test_write_coverage_baseline_rewrites_the_file_from_the_corpus(tmp_path):
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"github": [1, 1]}))
    written = write_coverage_baseline(org_handle_coverage(REAL_TRUTH), baseline)
    assert written == org_handle_coverage(REAL_TRUTH)
    assert load_coverage_baseline(baseline) == written
    assert set(json.loads(baseline.read_text())) == set(ORG_ROUTES.values())


def test_the_write_coverage_baseline_flag_pins_and_scores_nothing(tmp_path, monkeypatch, capsys):
    baseline = tmp_path / "baseline.json"
    monkeypatch.setattr(identity_eval_module, "COVERAGE_BASELINE_PATH", baseline)
    assert main(["--write-coverage-baseline"]) == 0
    out = capsys.readouterr().out
    assert "pinned handle coverage" in out
    assert "relation" not in out  # no table -- this mode scores nothing
    assert load_coverage_baseline(baseline) == org_handle_coverage(REAL_TRUTH)


def test_the_baseline_is_never_rewritten_by_a_scoring_run(tmp_path, monkeypatch):
    """A ratchet that raises its own reference value on failure ratchets nothing."""
    baseline = tmp_path / "baseline.json"
    pinned = _pinned_at_live(github=(299, 299))
    baseline.write_text(json.dumps(pinned))
    monkeypatch.setattr(identity_eval_module, "COVERAGE_BASELINE_PATH", baseline)
    fixture = tmp_path / "edges.json"
    fixture.write_text('{"equivalence": []}')
    assert main(["--edges", str(fixture)]) == 1
    assert json.loads(baseline.read_text()) == pinned


def test_a_missing_baseline_file_reads_as_no_ratchet(tmp_path):
    assert load_coverage_baseline(tmp_path / "absent.json") == {}


@pytest.mark.parametrize("body", [
    '["github"]',
    '{"gitlab": [1, 2]}',
    '{"github": [1]}',
    '{"github": ["1", "2"]}',
    '{"github": [3, 2]}',
    '{"github": [-1, 2]}',
    "not json at all",
])
def test_a_malformed_baseline_raises_rather_than_defaulting_to_empty(tmp_path, body):
    """An empty read would be a ratchet holding nothing, which is the one failure mode a
    ratchet must not have."""
    path = tmp_path / "baseline.json"
    path.write_text(body)
    with pytest.raises(CoverageBaselineInvalid):
        load_coverage_baseline(path)


def test_a_baseline_missing_a_route_exits_two_from_main(tmp_path, monkeypatch, capsys):
    """The scoring path refuses a baseline that pins some routes and not others: both live
    gates skip an unpinned route, so a deleted pin would otherwise pass the weekly run forever.
    A missing FILE stays lenient (no ratchet at all); a file with a hole does not."""
    baseline = tmp_path / "baseline.json"
    baseline.write_text('{"github": [1, 2]}')
    monkeypatch.setattr(identity_eval_module, "COVERAGE_BASELINE_PATH", baseline)
    fixture = tmp_path / "edges.json"
    fixture.write_text('{"equivalence": []}')
    assert main(["--edges", str(fixture)]) == 2
    out = capsys.readouterr().out
    assert "pins no value for huggingface, homepage_domain" in out
    # A file with every pin deleted is the same hole, not the lenient missing-file case.
    baseline.write_text("{}")
    assert main(["--edges", str(fixture)]) == 2
    assert "pins no value for github, huggingface, homepage_domain" in capsys.readouterr().out
    baseline.write_text('{"lowered_because": "all gone"}')
    assert main(["--edges", str(fixture)]) == 2


def test_a_malformed_baseline_exits_two_from_main(tmp_path, monkeypatch, capsys):
    baseline = tmp_path / "baseline.json"
    baseline.write_text('{"gitlab": [1, 2]}')
    monkeypatch.setattr(identity_eval_module, "COVERAGE_BASELINE_PATH", baseline)
    fixture = tmp_path / "edges.json"
    fixture.write_text('{"equivalence": []}')
    assert main(["--edges", str(fixture)]) == 2
    assert "not one of" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# column validation: exit-2-worthy, not a KeyError
# ---------------------------------------------------------------------------


def test_validate_columns_raises_on_missing_required_column():
    edges = {"equivalence": [{"product_slug": "p", "confidence": 1.0}]}  # no candidate_key
    with pytest.raises(EdgeColumnMissing) as exc_info:
        validate_columns(edges)
    assert exc_info.value.relation == "equivalence"
    assert exc_info.value.column == "candidate_key"


def test_validate_columns_raises_on_null_value_not_just_absent_key():
    edges = {"org": [{"candidate_key": "github:a/b", "org_slug": None, "confidence": 1.0}]}
    with pytest.raises(EdgeColumnMissing) as exc_info:
        validate_columns(edges)
    assert exc_info.value.column == "org_slug"


def test_validate_columns_raises_on_missing_candidate_tier():
    edges = {"org": [{"candidate_key": "github:a/b", "org_slug": "acme", "confidence": 1.0}]}
    with pytest.raises(EdgeColumnMissing) as exc_info:
        validate_columns(edges)
    assert exc_info.value.column == "candidate_tier"


def test_validate_columns_raises_on_unrecognized_candidate_tier_value():
    """SF1: a redeployed SQL that changes the tier vocabulary or its casing (`'Head'`, or a
    fourth tier) must not pass validation and then silently zero out a metric."""
    edges = {"org": [{"candidate_key": "github:a/b", "org_slug": "acme", "confidence": 1.0,
                      "candidate_tier": "Head"}]}
    with pytest.raises(EdgeValueInvalid) as exc_info:
        validate_columns(edges)
    assert exc_info.value.relation == "org"
    assert exc_info.value.column == "candidate_tier"
    assert exc_info.value.value == "Head"


def test_validate_columns_raises_on_unrecognized_product_tier_value():
    edges = {"equivalence": [{"candidate_key": "github:a/b", "product_slug": "p",
                               "candidate_tier": "head", "product_tier": "bogus"}]}
    with pytest.raises(EdgeValueInvalid) as exc_info:
        validate_columns(edges)
    assert exc_info.value.column == "product_tier"


def test_main_exits_2_on_unrecognized_tier_value(tmp_path):
    fixture = tmp_path / "edges.json"
    fixture.write_text(
        '{"org": [{"candidate_key": "github:a/b", "org_slug": "acme", "confidence": 1.0, '
        '"candidate_tier": "pooled"}]}'
    )
    rc = main(["--edges", str(fixture)])
    assert rc == 2


def test_validate_columns_passes_on_rows_shaped_exactly_like_each_sql():
    """F3: at least one head/tail (declared) row and one pool row per tiered relation, in the
    exact `WAREHOUSE_COLUMNS` shape -- this is the same fixture committed at
    `tests/fixtures/identity_edges_pass.json`, exercised here via `validate_columns` +
    `replay` end to end without a crash."""
    edges = {
        "artifact_identity": [
            {"artifact_kind": "github", "artifact_id_a": "a/b", "artifact_id_b": "a/c",
             "candidate_tier": "head", "confidence": 0.9, "method": ["github_redirect"], "penalties": []},
            {"artifact_kind": "github", "artifact_id_a": "x/y", "artifact_id_b": "x/z",
             "candidate_tier": "pool", "confidence": 0.9, "method": ["github_redirect"], "penalties": []},
        ],
        "membership": [
            {"artifact_kind": "pypi", "artifact_id": "foo", "product_tier": "head",
             "product_slug": "foo", "confidence": 1.0, "method": ["declared"], "penalties": [],
             "scoring_bearing": True},
            {"artifact_kind": "homepage", "artifact_id": "example.com", "product_tier": "tail",
             "product_slug": "bar", "confidence": 0.95, "method": ["declared"], "penalties": [],
             "scoring_bearing": False},
        ],
        "equivalence": [
            {"artifact_kind": "github", "candidate_key": "github:a/b", "candidate_tier": "head",
             "product_tier": "head", "product_slug": "p", "confidence": 1.0,
             "method": ["resolution_ledger"], "penalties": []},
            {"artifact_kind": "pypi", "candidate_key": "pypi:x", "candidate_tier": "pool",
             "product_tier": "tail", "product_slug": "q", "confidence": 0.8,
             "method": ["model_family"], "penalties": []},
        ],
        "org": [
            {"artifact_kind": "github", "candidate_key": "github:a/b", "candidate_tier": "head",
             "org_slug": "acme", "confidence": 0.85, "method": ["org_handle"], "penalties": []},
            {"artifact_kind": "github", "candidate_key": "github:x/y", "candidate_tier": "pool",
             "org_slug": "acme", "confidence": 0.85, "method": ["org_handle"], "penalties": []},
        ],
    }
    validate_columns(edges)  # must not raise
    metrics = replay(edges, REAL_TRUTH)  # must not raise
    # sanity: the pool rows must not have leaked into any declared-only scoring, and every
    # relation is present in the output.
    assert set(metrics) == {"artifact_identity", "membership_scoring", "membership_non_scoring", "equivalence", "org"}


# ---------------------------------------------------------------------------
# F2: --allow-unprovisioned swallows table-not-found only, never another exception class
# ---------------------------------------------------------------------------


# The REAL error text, verified live (2026-09-03) against currentai.identity.equivalence_edges
# and org_edges while both were undeployed: a 400/404 OsoHTTPError wrapping this Trino message.
# A round-1 marker list ("does not exist" singular, "table_not_found" underscored) missed this
# entirely -- it is plural and camel-case -- which is MF1. Pinned verbatim, not paraphrased, so
# a future edit to the marker list is checked against the actual production string.
REAL_TRINO_TABLE_NOT_FOUND = (
    "USER_ERROR: TablesNotFound - Tables do not exist or are inaccessible: "
    "currentai.identity.equivalence_edges"
)


def test_is_table_not_found_matches_the_real_trino_error_verbatim():
    assert _is_table_not_found(Exception(REAL_TRINO_TABLE_NOT_FOUND))


def test_is_table_not_found_matches_other_trino_wordings_too():
    assert _is_table_not_found(Exception("line 1:15: Table 'currentai.identity.org_edges' does not exist"))
    assert _is_table_not_found(Exception("TABLE_NOT_FOUND: no such table"))
    assert _is_table_not_found(Exception("Table not found: foo"))


def test_is_table_not_found_does_not_match_other_failures():
    assert not _is_table_not_found(Exception("401 Unauthorized"))
    assert not _is_table_not_found(Exception("Column 'artifact_kind' cannot be resolved"))
    assert not _is_table_not_found(Exception("Read timed out"))


def test_load_edges_from_warehouse_table_not_found_raises_typed(monkeypatch):
    def fake_query(sql):
        raise Exception(REAL_TRINO_TABLE_NOT_FOUND)

    monkeypatch.setattr(warehouse_module, "query", fake_query)
    with pytest.raises(WarehouseTableMissing) as exc_info:
        load_edges_from_warehouse()
    assert "artifact_identity_edges" in exc_info.value.table


def test_load_edges_from_warehouse_other_failure_raises_query_failed_not_missing(monkeypatch):
    def fake_query(sql):
        raise Exception("401 Unauthorized: invalid API key")

    monkeypatch.setattr(warehouse_module, "query", fake_query)
    with pytest.raises(WarehouseQueryFailed):
        load_edges_from_warehouse()


@pytest.fixture
def unrecorded_deploy(monkeypatch, tmp_path):
    """Point both provisioning records at empty files.

    The F2 tests below are about which EXCEPTION CLASS `--allow-unprovisioned` may swallow, not
    about the refusal. The committed tree now records the identity dataset as deployed (seven
    mirror-bound contracts), so the flag is refused before any query runs unless the fixture
    withdraws that record first.
    """
    assets = tmp_path / "assets.yaml"
    assets.write_text(yaml.dump({"assets": []}))
    deps = tmp_path / "dependencies.yaml"
    deps.write_text(yaml.dump({"dependencies": []}))
    monkeypatch.setattr(identity_eval_module, "ASSETS_PATH", assets)
    monkeypatch.setattr(identity_eval_module, "DEPENDENCIES_PATH", deps)


def test_main_allow_unprovisioned_exits_0_on_genuine_table_not_found(monkeypatch, unrecorded_deploy):
    def fake_query(sql):
        raise Exception(REAL_TRINO_TABLE_NOT_FOUND)

    monkeypatch.setattr(warehouse_module, "query", fake_query)
    rc = main(["--from-warehouse", "--allow-unprovisioned"])
    assert rc == 0


def test_main_allow_unprovisioned_still_exits_2_on_a_non_missing_table_failure(monkeypatch, unrecorded_deploy):
    """F2: the flag exists to cover exactly one signal. An auth failure, a timeout, or a
    missing column on a table that DOES exist must exit 2 even with the flag set -- otherwise
    a rotated API key or a broken deployed schema reports "skipped" and stays green forever."""
    def fake_query(sql):
        raise Exception("401 Unauthorized: invalid API key")

    monkeypatch.setattr(warehouse_module, "query", fake_query)
    rc = main(["--from-warehouse", "--allow-unprovisioned"])
    assert rc == 2


def test_main_without_allow_unprovisioned_exits_2_on_table_not_found_too(monkeypatch):
    def fake_query(sql):
        raise Exception("does not exist")

    monkeypatch.setattr(warehouse_module, "query", fake_query)
    rc = main(["--from-warehouse"])
    assert rc == 2


# ---------------------------------------------------------------------------
# --allow-unprovisioned: refused once the identity dataset is marked deployed
# ---------------------------------------------------------------------------


def test_identity_dataset_deployed_true_when_materialized(tmp_path):
    p = tmp_path / "assets.yaml"
    p.write_text(yaml.dump({"assets": [{"id": "identity.membership_edges", "materialized": True}]}))
    assert _identity_dataset_deployed(p) == ["identity.membership_edges"]


def test_identity_dataset_deployed_false_when_not_materialized(tmp_path):
    p = tmp_path / "assets.yaml"
    p.write_text(yaml.dump({"assets": [{"id": "identity.membership_edges", "materialized": False}]}))
    assert _identity_dataset_deployed(p) == []


def test_identity_dataset_deployed_ignores_non_identity_assets(tmp_path):
    p = tmp_path / "assets.yaml"
    p.write_text(yaml.dump({"assets": [{"id": "evaluation.adoption_reconciliation", "materialized": True}]}))
    assert _identity_dataset_deployed(p) == []


def test_main_rejects_allow_unprovisioned_when_dataset_deployed(tmp_path, monkeypatch):
    p = tmp_path / "assets.yaml"
    p.write_text(yaml.dump({"assets": [{"id": "identity.equivalence_edges", "materialized": True}]}))
    monkeypatch.setattr(identity_eval_module, "ASSETS_PATH", p)
    rc = main(["--from-warehouse", "--allow-unprovisioned"])
    assert rc == 2


def test_identity_dataset_contracted_reads_mirror_bound_contracts(tmp_path):
    p = tmp_path / "dependencies.yaml"
    p.write_text(yaml.dump({"dependencies": [
        {"table": "currentai.identity.digest", "mirror": {"revision": 4, "model_id": "x"}},
    ]}))
    assert _identity_dataset_contracted(p) == ["currentai.identity.digest"]


def test_identity_dataset_contracted_ignores_a_contract_with_no_mirror(tmp_path):
    p = tmp_path / "dependencies.yaml"
    p.write_text(yaml.dump({"dependencies": [{"table": "currentai.identity.digest"}]}))
    assert _identity_dataset_contracted(p) == []


def test_identity_dataset_contracted_ignores_non_identity_tables(tmp_path):
    p = tmp_path / "dependencies.yaml"
    p.write_text(yaml.dump({"dependencies": [
        {"table": "currentai.signal_hfhub.model_universe", "mirror": {"revision": 3}},
    ]}))
    assert _identity_dataset_contracted(p) == []


def test_main_rejects_allow_unprovisioned_when_the_dataset_is_contracted(tmp_path, monkeypatch):
    """A contract with a mirror block is the platform-owned equivalent of a materialized asset.

    identity.* tables are never governed assets under ADR-003, so `_identity_dataset_deployed`
    stays empty however deployed the dataset is -- the contract is the only record, and the
    refusal has to read it or the flag would outlive the deploy forever.
    """
    assets = tmp_path / "assets.yaml"
    assets.write_text(yaml.dump({"assets": []}))
    deps = tmp_path / "dependencies.yaml"
    deps.write_text(yaml.dump({"dependencies": [
        {"table": "currentai.identity.membership_edges", "mirror": {"revision": 2, "model_id": "x"}},
    ]}))
    monkeypatch.setattr(identity_eval_module, "ASSETS_PATH", assets)
    monkeypatch.setattr(identity_eval_module, "DEPENDENCIES_PATH", deps)
    rc = main(["--from-warehouse", "--allow-unprovisioned"])
    assert rc == 2


def test_the_committed_tree_refuses_allow_unprovisioned():
    """The real repo state, not a fixture: the dataset is contracted, so the flag is dead."""
    assert _identity_dataset_contracted() != []
    assert main(["--from-warehouse", "--allow-unprovisioned"]) == 2


def test_the_eval_workflow_does_not_pass_allow_unprovisioned():
    """The flag cannot come back while the contracts stand.

    `main` refuses it, so a workflow that still passed it would fail every scheduled run -- this
    catches that at review time instead, and pins the two facts together.
    """
    wf = (ROOT / ".github" / "workflows" / "identity-eval.yml").read_text()
    for line in wf.splitlines():
        if line.lstrip().startswith("#"):
            continue
        assert "--allow-unprovisioned" not in line, (
            "identity-eval.yml passes --allow-unprovisioned, but the identity dataset is "
            "contracted in warehouse/dependencies.yaml and build.identity_eval refuses the flag"
        )


def test_main_rejects_allow_unprovisioned_without_from_warehouse(tmp_path):
    fixture = tmp_path / "edges.json"
    fixture.write_text("{}")
    rc = main(["--edges", str(fixture), "--allow-unprovisioned"])
    assert rc == 2


# ---------------------------------------------------------------------------
# auto-adopted entries are the graph's own output, never truth about the graph
# ---------------------------------------------------------------------------


def _auto_note(text: str) -> str:
    from build.resolution import AUTO_ADOPT_NOTE_PREFIX
    return f"{AUTO_ADOPT_NOTE_PREFIX} {text}"


def test_equivalence_truth_excludes_auto_adopted_ledger_entries():
    entries = [
        {"repo": "acme/acme", "verdict": "existing_product", "product": "acme",
         "decided_in": "#1", "decided_on": "2026-09-01", "note": "a person ruled this one"},
        {"artifact": {"kind": "github", "id": "beta/beta"}, "verdict": "existing_product",
         "relation": "product_equivalence", "resolves_to": "beta", "decided_in": "#512",
         "decided_on": "2026-09-11", "note": _auto_note("github:beta/beta -> product:beta")},
    ]
    positive, _negative = _equivalence_from_ledger(entries)
    assert positive == {candidate_key("github", "acme/acme"): "acme"}


def test_membership_truth_excludes_auto_adopted_ledger_entries():
    entries = [
        {"artifact": {"kind": "pypi", "id": "acme"}, "verdict": "member_of",
         "relation": "product_membership", "resolves_to": "acme", "decided_in": "#1",
         "decided_on": "2026-09-01", "note": "a person ruled this package counts"},
        {"artifact": {"kind": "pypi", "id": "beta"}, "verdict": "member_of",
         "relation": "product_membership", "resolves_to": "beta", "decided_in": "#512",
         "decided_on": "2026-09-11", "note": _auto_note("pypi:beta -> product:beta")},
    ]
    truth = _membership_from_ledger(entries)
    assert list(truth) == [(("pypi", "acme"), "acme")]


def test_org_handles_truth_excludes_auto_adopted_handles(tmp_path):
    from build.identity_eval import _org_handles

    path = tmp_path / "org_handles.yaml"
    path.write_text(
        "version: 1\nhandles:\n"
        "- org: acme\n  platform: github\n  handle: acme\n"
        "- org: acme\n  platform: huggingface\n  handle: acme-hf\n"
        f"  note: '{_auto_note('github:acme-hf/x -> org:acme')}'\n"
        "- org: beta\n  platform: github\n  handle: beta\n  note: 'a person recovered this from a repo URL'\n"
    )
    handles = _org_handles(path)
    assert handles == {"acme": {"github": frozenset({"acme"})}, "beta": {"github": frozenset({"beta"})}}


def test_load_truth_excludes_auto_adopted_entries_from_both_files(tmp_path):
    ledger = tmp_path / "ledger.yaml"
    ledger.write_text(
        "version: 1\nresolutions:\n"
        "- repo: acme/acme\n  verdict: existing_product\n  product: acme\n"
        "  decided_in: '#1'\n  decided_on: '2026-09-01'\n  note: 'a person ruled this one'\n"
        "- artifact:\n    kind: github\n    id: beta/beta\n  verdict: existing_product\n"
        "  relation: product_equivalence\n  resolves_to: beta\n  decided_in: '#512'\n"
        f"  decided_on: '2026-09-11'\n  note: '{_auto_note('github:beta/beta -> product:beta')}'\n"
    )
    handles = tmp_path / "org_handles.yaml"
    handles.write_text(
        "version: 1\nhandles:\n"
        "- org: acme\n  platform: github\n  handle: acme\n"
        f"- org: acme\n  platform: github\n  handle: acme-auto\n  note: '{_auto_note('x')}'\n"
    )
    truth = load_truth(ledger_path=ledger, org_handles_path=handles)
    assert truth.equivalence.get(candidate_key("github", "acme/acme")) == "acme"
    assert candidate_key("github", "beta/beta") not in truth.equivalence
    assert truth.org_handles["acme"] == {"github": frozenset({"acme"})}


# ---------------------------------------------------------------------------
# pool resolution: reported, never graded
# ---------------------------------------------------------------------------


def _pool_edge(key, slug, methods, confidence=0.9):
    return {"candidate_key": key, "product_slug": slug, "candidate_tier": "pool",
            "method": list(methods), "confidence": confidence}


def _pool_truth(*keys):
    return Truth(equivalence={k: "p" for k in keys}, declared_candidates=set())


def test_a_pool_pair_the_graph_reaches_on_its_own_evidence_is_counted():
    truth = _pool_truth("hf:a/b")
    report = pool_resolution([_pool_edge("hf:a/b", "p", ["product_alias"])], truth)
    assert report["pool_truth"] == 1
    assert report["reached_independently"] == 1
    assert report["confidences"] == [0.9]


def test_an_edge_proposed_only_from_the_ledger_is_not_the_graph_reaching_anything():
    """It is emitted BECAUSE a human ruled, so counting it would report that the ledger agrees
    with itself -- the same one-sided guard `load_truth` drops auto-adopted entries to avoid.
    """
    truth = _pool_truth("hf:a/b")
    report = pool_resolution([_pool_edge("hf:a/b", "p", ["resolution_ledger"], 1.0)], truth)
    assert report["reached_independently"] == 0
    assert report["ledger_only"] == 1
    assert report["confidences"] == []


def test_name_match_alone_is_counted_separately_because_it_may_never_emit():
    """`name_match` is independent of the ruling, and the graph is pinned against ever acting on
    it. Counting it as "reached" would report a capability governance forbids using.
    """
    truth = _pool_truth("hf:a/b")
    report = pool_resolution([_pool_edge("hf:a/b", "p", ["name_match", "resolution_ledger"], 1.0)], truth)
    assert report["reached_independently"] == 0
    assert report["name_match_only"] == 1
    assert report["ledger_only"] == 0


def test_a_usable_method_alongside_name_match_still_counts_as_reached():
    truth = _pool_truth("hf:a/b")
    report = pool_resolution([_pool_edge("hf:a/b", "p", ["name_match", "model_family"])], truth)
    assert report["reached_independently"] == 1
    assert report["name_match_only"] == 0


def test_pool_truth_the_graph_never_proposed_is_visible_as_unreached():
    """The three buckets have to account for every pool truth item, or the report reads as
    coverage while quietly dropping what nobody proposed at all.
    """
    truth = _pool_truth("hf:a/b", "hf:c/d")
    report = pool_resolution([_pool_edge("hf:a/b", "p", ["product_alias"])], truth)
    assert report["unreached"] == 1
    total = (report["reached_independently"] + report["name_match_only"]
             + report["ledger_only"] + report["unreached"])
    assert total == report["pool_truth"]


def test_a_declared_candidate_is_not_pool_truth():
    """Declared candidates are what equivalence recall already grades; counting them here would
    report the same pairs twice under two different questions.
    """
    truth = Truth(equivalence={"hf:a/b": "p"}, declared_candidates={"hf:a/b"})
    report = pool_resolution([_pool_edge("hf:a/b", "p", ["product_alias"])], truth)
    assert report["pool_truth"] == 0
    assert report["reached_independently"] == 0


def test_a_wrong_pool_edge_is_not_counted_as_reached():
    """The edge has to agree with the ruling. An edge resolving the same candidate to a different
    product is the graph being wrong, not the graph getting there.
    """
    truth = _pool_truth("hf:a/b")
    report = pool_resolution([_pool_edge("hf:a/b", "wrong", ["product_alias"])], truth)
    assert report["reached_independently"] == 0
    assert report["unreached"] == 1
