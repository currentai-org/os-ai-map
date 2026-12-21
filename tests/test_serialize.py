import copy
import pytest

from build.serialize import (PAYLOAD_CONTRACT, _GAP_DESC, build_payload, lineage_groups,
                             release_date, repo_version, _stage_and_gaps)


def _p(cls, adoption, capability):
    return {"openness": {"class": cls}, "adoption": {"level": adoption},
            "capability": {"score": capability}}


def test_stage5_mature_open_ecosystem():
    rows = [_p("open_source", 5, 5) for _ in range(4)]  # 4 mature fully-open
    sg = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert sg["num"] == 5 and sg["gaps"] == []


def test_openness_gap_when_mature_options_are_open_ish():
    rows = [_p("open_weights", 5, 5) for _ in range(3)]  # mature but open-ish, none fully open
    sg = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert sg["num"] < 5 and "openness" in sg["gaps"]


def test_maturity_is_not_a_gap_type():
    # The composite was dropped from the vocabulary: it reported the blend next to its own
    # parts, and it fired in 12 of 16 categories, so it discriminated between none of them.
    for rows, w in (([_p("open_source", 5, 5)], {"adopt": 0.5, "cap": 0.5}),      # stage 4
                    ([_p("open_weights", 5, 5)], {"adopt": 0.5, "cap": 0.5}),     # stage 1-3
                    ([_p("open_source", 2, 2)], {"adopt": 0.5, "cap": 0.5})):     # stage 1-3
        assert "maturity" not in _stage_and_gaps(rows, w)["gaps"]


def test_resiliency_gap_at_stage_4_only():
    # One mature fully-open product: quality is proven, count is not.
    sg = _stage_and_gaps([_p("open_source", 5, 5)], {"adopt": 0.5, "cap": 0.5})
    assert sg["num"] == 4 and sg["gaps"] == ["resiliency"]
    # Four of them clears Stage 5, which carries no gaps at all.
    sg5 = _stage_and_gaps([_p("open_source", 5, 5) for _ in range(4)], {"adopt": 0.5, "cap": 0.5})
    assert sg5["num"] == 5 and "resiliency" not in sg5["gaps"]
    # Below Stage 4 the stage number already says no frontier open option exists, so resiliency
    # would only restate it — this is the ubiquity the old maturity gap had.
    for rows in ([_p("open_source", 2, 2)], [_p("open_weights", 5, 5)], [_p("closed", 1, 1)]):
        assert "resiliency" not in _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})["gaps"]


def test_capability_and_adoption_both_fire_when_both_apply():
    # No one-diagnostic-per-category rule any more: a fully-open option that is weak on both
    # axes reports both drivers.
    sg = _stage_and_gaps([_p("open_source", 3, 3)], {"adopt": 0.5, "cap": 0.5})
    assert sg["num"] < 4 and sg["gaps"] == ["capability", "adoption"]


def test_capability_gap_survives_alongside_openness():
    # The edge_hardware case. The single fully-open board is adopted but underpowered, while
    # mature open-ish and closed options exist. The old engine emitted one diagnostic and
    # checked openness first, so `capability` was unreachable and this never surfaced.
    rows = [_p("open_hardware", 4, 3), _p("open_weights", 5, 5), _p("closed", 5, 5)]
    sg = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert "capability" in sg["gaps"] and "openness" in sg["gaps"]
    assert "adoption" not in sg["gaps"]  # adoption 4 clears its bar


def test_missing_adoption_yields_null_maturity_and_is_excluded_from_stage():
    # A product with null adoption has no maturity score (not 0.0) and must not drag
    # the category's stage down — here a mature open product should still reach stage 4.
    rows = [_p("open_source", 5, 5), _p("open_source", None, None)]
    sg = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert sg["num"] == 4  # the null-adoption product is ignored, the mature one stands


def test_void_when_no_open_option():
    sg = _stage_and_gaps([_p("closed", 1, 1)], {"adopt": 0.5, "cap": 0.5})
    assert sg["num"] == 0 and sg["gaps"] == ["void"]


def test_capability_gap_when_nothing_mature_and_weak():
    rows = [_p("open_source", 2, 2)]  # fully open but weak on both axes
    sg = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert "capability" in sg["gaps"]


def test_axes_clearing_their_cutoffs_still_names_the_axis_never_topped():
    # benchmark_eval_data's shape: fully-open products at adoption 4 with a null capability,
    # so the blend is adoption alone and tops out at 4.0, under the maturity bar while neither
    # axis is below its cutoff.
    #
    # This used to assert no gap at all, on the reasoning that adoption clears 4 so calling it
    # short would be a knowingly false label. That reasoning answered the per-product question.
    # The category-level one is different and has an honest answer: graded on adoption alone,
    # this category needs an adoption 5 to reach maturity and has never had one. `adoption` is
    # what is missing, and saying so beats the silence a reader used to get.
    #
    # Capability stays unnamed here, and that part of the old reasoning still holds: no fully-open
    # product records the axis at all, so it is unmeasured rather than deficient.
    rows = [_p("open_source", 4, None) for _ in range(3)]
    sg = _stage_and_gaps(rows, {"adopt": 0.6, "cap": 0.4})
    assert sg["num"] == 3 and sg["gaps"] == ["adoption"]


def test_stage_uses_rounded_maturity_not_float_noise():
    # 0.3*3 + 0.7*3 = 2.9999999999999996 as a float. Rounded to 2dp it is 3.00, which
    # sits at the Stage 2 boundary (best fully-open >= 3.0), not Stage 1. The stage must
    # compare the rounded value so float epsilon can't decide the rung.
    rows = [_p("open_source", 3, 3)]
    sg = _stage_and_gaps(rows, {"adopt": 0.3, "cap": 0.7})
    assert sg["num"] == 2


def _sources():
    return {
        "organizations": {"meta": {"name": "meta", "display_name": "Meta",
                                   "type": "unknown", "products": ["llama-4"]}},
        "taxonomy": {"arcs": [{"name": "Model components", "layer": "model_components",
                               "groups": [{"name": "Group", "slug": "group", "categories": ["base_pretrained"]}]}]},
        "categories": {
            "base_pretrained": {"name": "base_pretrained",
                                "display_name": "Base / pretrained models",
                                "products": ["llama-4"], "comments": ""}
        },
        "products": {"llama-4": {"name": "llama-4", "display_name": "Llama 4",
                                 "type": "model", "description": "desc",
                                 "comments": "note text"}},
        "scores": {"llama-4": {"product": "llama-4",
                               "openness": {"score": 2, "class": "restricted"},
                               "adoption": {"level": 4, "signal_type": "usage_volume"},
                               "capability": {"score": None, "basis": "n/a"}}},
    }


def test_build_payload_shape_and_order():
    payload = build_payload(_sources(), frozen_long_tail={"counts": {}, "top": []},
                            generated="2026-06-10")
    assert payload["order"] == ["base_pretrained"]
    assert payload["n_total"] == 1
    assert payload["generated"] == "2026-06-10"
    cat = payload["categories"]["base_pretrained"]
    assert cat["label"] == "Base / pretrained models"
    assert cat["arc"] == "Model components"
    assert cat["layer"] == "model_components"
    row = cat["products"][0]
    assert row["product"] == "Llama 4"
    assert row["org"] == "Meta"
    # comments field is carried under the legacy payload key version_note
    assert row["version_note"] == "note text"
    # llama-4 has no capability score, so maturity falls back to adoption (4) alone
    assert row["maturity"] == 4.0


def test_layer_order_present_and_in_arc_sequence():
    # layer_order lists the Columbia layers in taxonomy arc order; the fixture
    # has a single Model components arc, so it is just that layer.
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10")
    assert payload["layer_order"] == ["model_components"]
    # it ships right after descriptions so consumers can read the stack order up top
    assert list(payload)[:2] == ["descriptions", "layer_order"]


def test_preliminary_categories_are_excluded_from_the_public_payload():
    src = _sources()
    src["categories"]["storage"] = {
        "name": "storage",
        "display_name": "Storage",
        "products": [],
    }
    src["taxonomy"]["arcs"][0]["groups"][0]["categories"].append(
        {"name": "storage", "status": "preliminary"}
    )
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    assert payload["order"] == ["base_pretrained"]
    assert "storage" not in payload["categories"]
    assert "storage" not in payload["descriptions"]["categories"]


def test_null_adoption_serializes_maturity_null():
    src = _sources()
    src["scores"]["llama-4"]["adoption"] = {"level": None, "signal_type": "unknown"}
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    assert payload["categories"]["base_pretrained"]["products"][0]["maturity"] is None


def test_maturity_is_weighted_blend_rounded_2dp():
    # adoption 4, capability 5 with default 0.5/0.5 weights -> 4.5; cap-heavy 0.25/0.75 -> 4.75
    src = _sources()
    src["scores"]["llama-4"]["capability"] = {"score": 5, "basis": "x"}
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    assert payload["categories"]["base_pretrained"]["products"][0]["maturity"] == 4.5

    src["categories"]["base_pretrained"]["weights"] = {"adopt": 0.25, "cap": 0.75}
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    assert payload["categories"]["base_pretrained"]["products"][0]["maturity"] == 4.75


def test_long_tail_drops_now_categorized_products():
    # llama-4 carries github.com/meta-llama/llama; a frozen long-tail sample row for
    # that same repo must be filtered out (it is no longer uncategorized), while an
    # unrelated row survives.
    src = _sources()
    src["products"]["llama-4"]["github"] = [{"url": "https://github.com/meta-llama/llama"}]
    frozen = {"counts": {}, "top": [
        {"name": "meta-llama/llama", "type": "repo", "usage_label": "", "description": ""},
        {"name": "someone/uncategorized", "type": "repo", "usage_label": "", "description": ""},
    ]}
    payload = build_payload(src, frozen_long_tail=frozen, generated="2026-06-10")
    names = [t["name"] for t in payload["long_tail"]["top"]]
    assert "meta-llama/llama" not in names
    assert "someone/uncategorized" in names


def test_long_tail_keeps_rows_for_products_in_preliminary_categories():
    """The other half of the filter above, and the one review caught.

    A preliminary category is registry-visible and payload-invisible, so its products are
    not shown "above" the long-tail section. Dropping their sample rows as well would delete
    them from the map in both directions: not scored above, not listed below. The filter
    therefore runs over the PUBLISHED products, which is the same walk `n_total` counts.
    """
    src = _sources()
    src["products"]["llama-4"]["github"] = [{"url": "https://github.com/meta-llama/llama"}]
    src["taxonomy"]["arcs"][0]["groups"][0]["categories"] = [{"name": "base_pretrained", "status": "preliminary"}]
    frozen = {"counts": {}, "top": [
        {"name": "meta-llama/llama", "type": "repo", "usage_label": "", "description": ""},
    ]}
    payload = build_payload(src, frozen_long_tail=frozen, generated="2026-06-10")
    assert payload["n_total"] == 0, "a preliminary category contributes nothing to the payload"
    assert [t["name"] for t in payload["long_tail"]["top"]] == ["meta-llama/llama"]


def test_preliminary_products_reach_no_public_index():
    """Every index the payload publishes is scoped to the published categories, not to the files.

    Hiding a product from `categories` while leaving it in `organizations` or `aliases` does not
    hide it: /map/org/<slug> still lists it and a redirect still resolves to a page the payload
    does not carry. Found in review of the compilers/storage promotion, where marking one category
    preliminary left its products on their org rosters and shipped two organizations - openxla and
    mlc-ai - that existed on the map nowhere else.
    """
    src = _sources()
    src["products"]["llama-4"]["aliases"] = ["llama-4-scout"]
    src["organizations"]["meta"]["aliases"] = ["facebook"]
    src["taxonomy"]["arcs"][0]["groups"][0]["categories"] = [{"name": "base_pretrained", "status": "preliminary"}]
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    assert payload["organizations"] == {}, "an org whose only product is unpublished is not shipped"
    assert payload["aliases"] == {"products": {}, "organizations": {}}

    # and with the same category published, all three indexes carry it
    src["taxonomy"]["arcs"][0]["groups"][0]["categories"] = ["base_pretrained"]
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    assert payload["organizations"]["meta"]["products"] == ["llama-4"]
    assert payload["aliases"]["products"] == {"llama-4-scout": "llama-4"}
    assert payload["aliases"]["organizations"] == {"facebook": "meta"}


def test_descriptions_block_present_and_sourced():
    src = _sources()
    src["categories"]["base_pretrained"]["description"] = "Foundation models trained from scratch."
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    d = payload["descriptions"]
    # stages keyed 0-5, gaps keyed by name, categories keyed by slug from the source yaml
    assert set(d["stages"]) == {"0", "1", "2", "3", "4", "5"}
    assert "void" in d["gaps"] and "openness" in d["gaps"]
    assert "resiliency" in d["gaps"] and "maturity" not in d["gaps"]
    # the two score tiers ship their own legend copy, so a consumer never hardcodes 4.5/4.0
    assert set(d["tiers"]) == {"leading", "strong"}
    assert d["categories"]["base_pretrained"] == "Foundation models trained from scratch."
    # descriptions ships first so it reads as a header
    assert list(payload)[0] == "descriptions"


def test_openness_bucket_assigned_per_product():
    # restricted collapses to the closed bucket; the raw class is preserved alongside it
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10")
    op = payload["categories"]["base_pretrained"]["products"][0]["openness"]
    assert op["class"] == "restricted"
    assert op["bucket"] == "closed"


def test_openness_bucket_covers_open_and_open_ish():
    src = _sources()
    src["scores"]["llama-4"]["openness"] = {"score": 5, "class": "open_source"}
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    assert payload["categories"]["base_pretrained"]["products"][0]["openness"]["bucket"] == "open"
    src["scores"]["llama-4"]["openness"] = {"score": 3, "class": "open_weights"}
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    assert payload["categories"]["base_pretrained"]["products"][0]["openness"]["bucket"] == "open-ish"


def _mature_flag(cls, adoption, capability, weights=None):
    src = _sources()
    src["scores"]["llama-4"]["openness"] = {"score": 5, "class": cls}
    src["scores"]["llama-4"]["adoption"] = {"level": adoption, "signal_type": "usage_volume"}
    src["scores"]["llama-4"]["capability"] = {"score": capability, "basis": "x"}
    if weights is not None:
        src["categories"]["base_pretrained"]["weights"] = weights
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    return payload["categories"]["base_pretrained"]["products"][0]["mature"]


def test_mature_flag_matches_stage_engine_rule():
    # Rule: maturity is not None AND maturity >= 4.5 AND bucket == "open".
    # Fully open, blended 5.0 -> mature.
    assert _mature_flag("open_source", 5, 5) is True
    # Fully open but blended 4.0 (< 4.5 bar) -> not mature.
    assert _mature_flag("open_source", 4, 4) is False
    # Open-weights (open-ish bucket), blended 5.0 -> NOT mature: the bucket gate fails.
    assert _mature_flag("open_weights", 5, 5) is False
    # Closed, blended 5.0 -> not mature.
    assert _mature_flag("closed", 5, 5) is False
    # Exactly at the 4.5 bar, fully open -> mature (>= is inclusive).
    assert _mature_flag("open_source", 4, 5) is True


def test_mature_flag_false_when_maturity_null():
    src = _sources()
    src["scores"]["llama-4"]["openness"] = {"score": 5, "class": "open_source"}
    src["scores"]["llama-4"]["adoption"] = {"level": None, "signal_type": "unknown"}
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    row = payload["categories"]["base_pretrained"]["products"][0]
    assert row["maturity"] is None
    assert row["mature"] is False


def _row_for(cls, adoption, capability, weights=None):
    src = _sources()
    src["scores"]["llama-4"]["openness"] = {"score": 5, "class": cls}
    src["scores"]["llama-4"]["adoption"] = {"level": adoption, "signal_type": "usage_volume"}
    src["scores"]["llama-4"]["capability"] = {"score": capability, "basis": "x"}
    if weights is not None:
        src["categories"]["base_pretrained"]["weights"] = weights
    payload = build_payload(src, frozen_long_tail={}, generated="2026-06-10")
    return payload["categories"]["base_pretrained"]["products"][0]


def test_overall_score_dual_publishes_with_maturity():
    # Both keys ship for one release so the front end and the warehouse can migrate before
    # `maturity` is removed. Same value, including the null.
    row = _row_for("open_source", 4, 5)
    assert row["overall_score"] == row["maturity"] == 4.5
    null_row = _row_for("open_source", None, 5)
    assert null_row["overall_score"] is None and null_row["maturity"] is None


def test_tier_is_derived_from_the_score_across_all_buckets():
    # Leading needs a 5 on one axis: 4 and 4 blends to exactly 4.0 and is Strong.
    assert _row_for("open_source", 5, 4)["tier"] == "leading"
    assert _row_for("open_source", 4, 4)["tier"] == "strong"
    assert _row_for("open_source", 3, 4)["tier"] is None
    assert _row_for("open_source", None, 4)["tier"] is None
    # Unlike `mature`, the tier describes the product rather than the open ecosystem, so it
    # is not gated on the openness bucket.
    closed = _row_for("closed", 5, 5)
    assert closed["tier"] == "leading" and closed["mature"] is False


def test_tier_boundaries_are_inclusive_at_the_bottom():
    # 4.5 is Leading, not Strong; 4.0 is Strong, not unlabeled.
    assert _row_for("open_source", 4, 5, {"adopt": 0.5, "cap": 0.5})["overall_score"] == 4.5
    assert _row_for("open_source", 4, 5, {"adopt": 0.5, "cap": 0.5})["tier"] == "leading"
    assert _row_for("open_source", 4, 4, {"adopt": 0.5, "cap": 0.5})["tier"] == "strong"


def test_unknown_org_renders_empty_string():
    s = _sources()
    s["organizations"] = {"unknown": {"name": "unknown", "display_name": "Unknown",
                                      "type": "unknown", "products": ["llama-4"]}}
    payload = build_payload(s, frozen_long_tail={}, generated="2026-06-10")
    assert payload["categories"]["base_pretrained"]["products"][0]["org"] == ""


def test_every_product_carries_its_slug_and_org_slug():
    """Identity survives PRODUCT_KEY_ORDER — the whitelist at serialize.py:226 silently
    drops any key not listed, so this fails loudly rather than emitting a slug-less payload."""
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-01-01")
    rows = [p for c in payload["categories"].values() for p in c["products"]]
    assert rows, "fixture produced no products"
    for row in rows:
        assert row["slug"], f"{row['product']} has no slug"
        assert row["org_slug"], f"{row['product']} has no org_slug"


def _pd(cls, adoption):
    return {"openness": {"class": cls}, "adoption": {"level": adoption},
            "capability": {"score": None}, "type": "dataset"}


def test_disclosure_gap_flagged_even_at_top_stage():
    # 4 mature open corpora -> Stage 5; disclosure is a declared attribute that still
    # applies at the top rung (the frontier's own data recipe stays invisible).
    rows = [_pd("open", 5) for _ in range(4)]
    sg = _stage_and_gaps(rows, {"adopt": 1.0, "cap": 0.0}, disclosure=True)
    assert sg["num"] == 5 and sg["gaps"] == ["disclosure"]


def test_disclosure_gap_coexists_with_stage_gaps():
    rows = [_pd("open", 5), _pd("open", 3)]  # one mature open corpus -> stage 4
    sg = _stage_and_gaps(rows, {"adopt": 1.0, "cap": 0.0}, disclosure=True)
    assert sg["num"] == 4 and sg["gaps"] == ["resiliency", "disclosure"]


def test_no_disclosure_gap_when_not_declared():
    # not declared (e.g. benchmark data: open benchmarks are the shared public standard)
    rows = [_pd("open", 4), _pd("open", 3)]
    sg = _stage_and_gaps(rows, {"adopt": 1.0, "cap": 0.0})
    assert "disclosure" not in sg["gaps"]


def test_disclosure_flag_is_independent_of_closed_rows():
    # presence of a closed row no longer toggles disclosure -- it is declared, not inferred
    rows = [_pd("open", 4), _pd("closed", None)]
    assert "disclosure" in _stage_and_gaps(rows, {"adopt": 1.0, "cap": 0.0}, disclosure=True)["gaps"]
    assert "disclosure" not in _stage_and_gaps(rows, {"adopt": 1.0, "cap": 0.0})["gaps"]


def test_organizations_block_is_complete_and_deterministic():
    """Every org_slug a product points at must resolve, or the app's org links 404.
    Sorted because the payload feeds a daily bot PR and unsorted keys are review noise."""
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-01-01")
    orgs = payload["organizations"]
    assert list(orgs) == sorted(orgs), "organization keys must be sorted"
    rows = [p for c in payload["categories"].values() for p in c["products"]]
    for row in rows:
        assert row["org_slug"] in orgs, f"{row['slug']} points at missing org {row['org_slug']}"
    for slug, org in orgs.items():
        assert org["slug"] == slug
        assert org["products"] == sorted(org["products"]), f"{slug} roster must be sorted"
        assert isinstance(org["github"], list)
        for url in org["github"]:
            assert isinstance(url, str), f"{slug} github must be flat URL strings"


def _multi_org_sources():
    """Two organizations, deliberately unsorted at every level the shared _sources()
    fixture cannot exercise: zeta-labs owns two products listed out of order and two
    github entries listed out of order; alpha-labs sorts before it but is declared
    second. The shared fixture has one org, one product, and no github key at all, so
    it cannot go red on any of this -- see the review finding this test answers."""
    return {
        "organizations": {
            "zeta-labs": {"name": "zeta-labs", "display_name": "Zeta Labs", "type": "company",
                         "github": [{"url": "https://github.com/zeta-two"},
                                    {"url": "https://github.com/zeta-one"}],
                         "products": ["zeta-b", "zeta-a"]},
            "alpha-labs": {"name": "alpha-labs", "display_name": "Alpha Labs", "type": "company",
                          "products": ["alpha-x"]},
        },
        "taxonomy": {"arcs": [{"name": "Model components", "layer": "model_components",
                               "groups": [{"name": "Group", "slug": "group", "categories": ["base_pretrained"]}]}]},
        "categories": {
            "base_pretrained": {"name": "base_pretrained",
                                "display_name": "Base / pretrained models",
                                "products": ["zeta-a", "zeta-b", "alpha-x"], "comments": ""}
        },
        "products": {
            "zeta-a": {"name": "zeta-a", "display_name": "Zeta A", "type": "model", "description": "d"},
            "zeta-b": {"name": "zeta-b", "display_name": "Zeta B", "type": "model", "description": "d"},
            "alpha-x": {"name": "alpha-x", "display_name": "Alpha X", "type": "model", "description": "d"},
        },
        "scores": {
            slug: {"product": slug, "openness": {"score": 2, "class": "restricted"},
                  "adoption": {"level": 3, "signal_type": "usage_volume"},
                  "capability": {"score": None, "basis": "n/a"}}
            for slug in ("zeta-a", "zeta-b", "alpha-x")
        },
    }


def test_organizations_block_sorts_github_urls_and_out_of_order_rosters():
    """Regression for the finding that github.py:255-256 preserved source order: a
    cosmetic reorder of a YAML github: list or products: roster must not change the
    payload, or a curator's harmless edit becomes a phantom daily bot PR."""
    payload = build_payload(_multi_org_sources(), frozen_long_tail={}, generated="2026-01-01")
    orgs = payload["organizations"]
    assert list(orgs) == ["alpha-labs", "zeta-labs"]
    assert orgs["zeta-labs"]["products"] == ["zeta-a", "zeta-b"]
    assert orgs["zeta-labs"]["github"] == [
        "https://github.com/zeta-one", "https://github.com/zeta-two",
    ], "github urls must be sorted, not preserved in source order"


def _sources_with_aliases():
    src = _sources()
    # Declared out of alphabetical order, so a missing sort call would leave the payload's
    # key order matching record order instead. The payload feeds a daily automated PR in
    # another repo, where that shows up as a phantom diff.
    src["products"]["llama-4"]["aliases"] = ["llama-4-scout", "aaa-legacy-name"]
    src["organizations"]["meta"]["aliases"] = ["meta-platforms", "facebook"]
    return src


def test_aliases_are_gathered_from_the_records_and_sorted():
    payload = build_payload(_sources_with_aliases(), frozen_long_tail={}, generated="2026-01-01")
    aliases = payload["aliases"]
    assert aliases["products"] == {"aaa-legacy-name": "llama-4", "llama-4-scout": "llama-4"}
    assert aliases["organizations"] == {"facebook": "meta", "meta-platforms": "meta"}
    assert set(aliases) == {"products", "organizations"}
    assert list(aliases["products"]) == sorted(aliases["products"]), \
        "product aliases must be sorted, not left in record order"
    assert list(aliases["organizations"]) == sorted(aliases["organizations"]), \
        "organization aliases must be sorted, not left in record order"

    live = {p["slug"] for c in payload["categories"].values() for p in c["products"]}
    for old, new in aliases["products"].items():
        assert old not in live, f"alias {old} is also a live product slug"
        assert new in live, f"alias {old} points at missing product {new}"
    for old, new in aliases["organizations"].items():
        assert old not in payload["organizations"], f"alias {old} is also a live org"
        assert new in payload["organizations"], f"alias {old} points at missing org {new}"


def test_a_product_with_no_aliases_contributes_nothing():
    """Most products carry none. The gather must not invent an empty entry for them."""
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-01-01")
    assert payload["aliases"] == {"products": {}, "organizations": {}}


# --- Payload version -------------------------------------------------------
# The map surfaces this string as "which release am I looking at", so it has to be the
# version the repo actually released, not a number that can be set independently here.

def test_payload_carries_an_explicit_version():
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10",
                            version="1.2.3", released="2026-01-02")
    assert payload["version"] == "1.2.3"


def test_an_unreleased_version_is_rejected_rather_than_dated_from_elsewhere():
    """Naming a version with no changelog entry fails instead of borrowing a date."""
    with pytest.raises(ValueError, match="1.2.3"):
        build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10",
                      version="1.2.3")


def test_payload_version_defaults_to_the_release_version():
    """Left unset, the payload names the same version pyproject.toml does."""
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10")
    assert payload["version"] == repo_version()


def test_repo_version_agrees_with_the_newest_dated_changelog_entry():
    """The payload's default cannot name a version the changelog never released."""
    from tests.test_release_metadata import _changelog_newest_dated_version
    assert repo_version() == _changelog_newest_dated_version()


def test_payload_carries_an_explicit_release_date():
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10",
                            version="1.2.3", released="2026-01-02")
    assert payload["released"] == "2026-01-02"


def test_release_date_is_looked_up_by_version(tmp_path):
    """The date comes from that version's own heading, not the newest one."""
    (tmp_path / "CHANGELOG.md").write_text(
        "## [Unreleased]\n\n## [0.3.0] - 2026-09-01\n\n## [0.2.0] - 2026-08-16\n")
    assert release_date("0.2.0", root=tmp_path) == "2026-08-16"
    assert release_date("0.3.0", root=tmp_path) == "2026-09-01"


def test_release_date_rejects_a_version_with_no_dated_heading(tmp_path):
    """An unreleased version is an error here, not a silent fallback to another date."""
    (tmp_path / "CHANGELOG.md").write_text("## [Unreleased]\n\n## [0.2.0] - 2026-08-16\n")
    with pytest.raises(ValueError, match="0.9.9"):
        release_date("0.9.9", root=tmp_path)


def test_payload_release_date_defaults_to_the_changelog_date():
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10")
    assert payload["released"] == release_date(repo_version())


def test_descriptions_match_the_reference_doc():
    """The payload's stage and gap definitions are quoted verbatim in gap-analysis.md.

    They are one text with two homes: the legend a visitor reads and the reference a curator
    reads. Prose that merely agrees in substance drifts silently — nothing here could tell you
    which version was current — so the contract is character equality, and this is what enforces
    it. The doc carries the thresholds and the assignment rules around these sentences; those
    are the mechanism and are deliberately absent from the payload.
    """
    from build.serialize import ROOT, _GAP_DESC, _STAGE_DESC, _STAGE_NAMES

    # Every assertion binds a definition to its owner. Checking only that a sentence appears
    # somewhere in the file would pass with two definitions swapped, which is a drift this guard
    # exists to catch: the text would be present, attached to the wrong stage or gap.
    doc = (ROOT / "docs" / "reference" / "gap-analysis.md").read_text()
    for gap, text in _GAP_DESC.items():
        assert f"- **`{gap}`** — {text}" in doc, f"gap-analysis.md is out of sync for `{gap}`"
    for num, text in _STAGE_DESC.items():
        row = f"| **{num}** | {_STAGE_NAMES[num]} | {text} |"
        assert row in doc, f"gap-analysis.md is out of sync for stage {num}"

    # methodology.md uses its own list formatting and appends the mechanism after some
    # definitions, so this matches the labelled prefix rather than the whole line.
    # Readers know the `void` key as the existence gap (gap-analysis.md says why the key kept
    # its name); every other gap is labelled by its key.
    method = (ROOT / "docs" / "methodology.md").read_text()
    for gap, text in _GAP_DESC.items():
        label = {"void": "Existence"}.get(gap, gap.title())
        assert f"- **{label}:** {text}" in method, f"methodology.md is out of sync for `{gap}`"
    # Stages in BOTH docs, not just the reference one. Binding gaps in two files and stages in
    # one is how methodology.md kept the pre-#320 stage wording through a review that thought
    # the guard covered it.
    for num, text in _STAGE_DESC.items():
        labelled = f"- **Stage {num}: {_STAGE_NAMES[num]}.** {text}"
        assert labelled in method, f"methodology.md is out of sync for stage {num}"


# --- Payload contract ------------------------------------------------------
# The number a consumer compares against to decide whether it can read this payload at all.

def test_payload_carries_the_contract():
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10")
    assert payload["contract"] == PAYLOAD_CONTRACT


def test_payload_contract_can_be_set_explicitly():
    """Only downward, to the current contract or below — see the guard tests beneath."""
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10",
                            contract=PAYLOAD_CONTRACT)
    assert payload["contract"] == PAYLOAD_CONTRACT


def test_contract_override_rejects_a_shape_this_build_does_not_produce():
    """--contract 99 would make every consumer refuse a payload that is in fact fine."""
    with pytest.raises(ValueError, match="does not produce"):
        build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10",
                      contract=PAYLOAD_CONTRACT + 1)


def test_contract_override_rejects_a_value_no_consumer_accepts():
    for bad in (0, -1, "1", 1.5, True):
        with pytest.raises(ValueError, match="integer >= 1"):
            build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10", contract=bad)


def test_contract_is_an_integer_so_consumers_can_compare_it():
    """A consumer gates on `payload.contract > supported`, which needs an ordered type."""
    assert isinstance(PAYLOAD_CONTRACT, int) and PAYLOAD_CONTRACT >= 1


def test_the_gap_vocabulary_is_what_contract_2_promises():
    """Contract 2 names these six gap keys, as contract 1 did; it moved because
    `organizations[].country` became an ISO 3166-1 code (#684). Renaming a gap key without
    bumping the contract is the exact failure this number exists to prevent, so pin the pair
    together."""
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10")
    assert payload["contract"] == 2
    assert set(payload["descriptions"]["gaps"]) == {
        "void", "capability", "adoption", "resiliency", "openness", "disclosure"
    }


# The test above pins the DESCRIPTION dict. The values a consumer actually branches on are
# emitted separately by _stage_and_gaps as bare string literals, and nothing tied the two
# together: renaming `gaps = ["resiliency"]` there while leaving _GAP_DESC alone passed every
# contract test and shipped a payload whose categories carry a gap the descriptions do not
# define. A front end doing GAP_META[gap].label on it dereferences undefined. These two close
# that, and they are the assertion the contract number actually rests on.

def _every_gap_branch():
    """Rows chosen to reach each branch in _stage_and_gaps, so the union covers the vocabulary."""
    w = {"adopt": 0.5, "cap": 0.5}
    return [
        _stage_and_gaps([_p("closed", 1, 1)], w),                              # void
        _stage_and_gaps([_p("open_source", 5, 5)], w),                         # resiliency
        _stage_and_gaps([_p("open_source", 5, 5) for _ in range(4)], w),       # none (Stage 5)
        _stage_and_gaps([_p("open_source", 5, 2)], w),                         # capability
        _stage_and_gaps([_p("open_source", 2, 5)], w),                         # adoption
        _stage_and_gaps([_p("open_weights", 5, 5)], w),                        # openness
        _stage_and_gaps([_p("open_source", 5, 5)], w, disclosure=True),        # disclosure
    ]


def test_every_emitted_gap_has_a_description():
    """A gap the payload emits but does not describe is unreadable to a consumer."""
    emitted = {g for sg in _every_gap_branch() for g in sg["gaps"]}
    undescribed = emitted - set(_GAP_DESC)
    assert not undescribed, f"gaps emitted with no entry in _GAP_DESC: {sorted(undescribed)}"


def test_the_branches_cover_the_whole_declared_vocabulary():
    """And the reverse: a described gap nothing can emit is dead vocabulary in the contract."""
    emitted = {g for sg in _every_gap_branch() for g in sg["gaps"]}
    assert emitted == set(_GAP_DESC), (
        f"declared but never emitted: {sorted(set(_GAP_DESC) - emitted)}; "
        f"emitted but never declared: {sorted(emitted - set(_GAP_DESC))}"
    )


def test_a_built_payload_never_carries_an_undescribed_gap():
    """The same invariant at the payload level, over the real category roster."""
    payload = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10")
    described = set(payload["descriptions"]["gaps"])
    for cid in payload["order"]:
        for gap in payload["categories"][cid]["gaps"]:
            assert gap in described, f"category {cid} carries undescribed gap {gap!r}"


def _ending_sources():
    s = _sources()
    s["products"]["llama-4"]["end_of_life"] = {
        "date": "2026-12-31",
        "source": "https://example.com/sunset",
        "shows": "the service will remain active until December 31, 2026",
        "accessed": "2026-08-13",
    }
    return s


def test_end_of_life_reaches_the_payload_with_its_source():
    """The reader meets this fact in the payload, not in the YAML.

    The date alone would be an unciteable claim on the one field that most needs a citation, so
    the announcement link ships with it. The `shows` quote does not: the payload carries the
    claim, sources/ carries the audit trail.
    """
    row = build_payload(_ending_sources(), frozen_long_tail={}, generated="2026-06-10"
                        )["categories"]["base_pretrained"]["products"][0]
    assert row["end_of_life"] == {"date": "2026-12-31",
                                  "source": "https://example.com/sunset"}
    assert "shows" not in row["end_of_life"]


def test_a_product_with_no_end_of_life_carries_no_key():
    row = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10"
                        )["categories"]["base_pretrained"]["products"][0]
    assert "end_of_life" not in row


def test_ending_moves_no_score_and_no_stage():
    """The rule the field is worth having: declaring one changes nothing that is computed.

    A stage is a count of what exists now, so dropping an ending product out of it would move a
    category on a calendar tick with no evidence change and no curator acting. Where a sunset has
    really moved usage, that is an adoption level a reader can audit. Asserted on the whole row
    rather than on the score alone, so a future penalty applied to `tier` or `mature` fails here
    too.
    """
    plain = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10")
    ending = build_payload(_ending_sources(), frozen_long_tail={}, generated="2026-06-10")
    before = plain["categories"]["base_pretrained"]
    after = ending["categories"]["base_pretrained"]
    assert after["stage"] == before["stage"] and after["gaps"] == before["gaps"]
    assert {k: v for k, v in after["products"][0].items() if k != "end_of_life"} \
        == before["products"][0]


def test_ending_is_declared_rather_than_derived_from_today():
    """A date already past serializes the same as one in the future.

    Nothing compares the date to the clock, so the payload cannot change overnight for a product
    nobody touched, and no stage can move on the day a service stops.
    """
    s = _ending_sources()
    s["products"]["llama-4"]["end_of_life"]["date"] = "2019-01-01"
    row = build_payload(s, frozen_long_tail={}, generated="2026-06-10"
                        )["categories"]["base_pretrained"]["products"][0]
    assert row["end_of_life"]["date"] == "2019-01-01"
    assert row["mature"] is False and row["maturity"] == 4.0


# --- an ended product (R-2026-12-14-a) ------------------------------------------------------
# A curator's declaration that the service has gone (`end_of_life.ended`) takes the product out of
# the stage, the gaps and the active count, and keeps its row, flagged, so a reader can find it.
# docs/reference/identity.md, "A product that has ended".

_ENDED = {
    "after": "2026-09-17",
    "on_or_before": "2026-12-13",
    "source": "https://example.com/releases",
    "shows": "the last client release is dated 2026-09-17",
    "accessed": "2026-12-14",
    "ended": {"confirmed": "2026-12-13", "source": "https://example.com/retired",
              "shows": "this service is retired", "accessed": "2026-12-14"},
}


def _two_products():
    """`leader` is a mature fully-open product, so it alone lifts the category to Stage 4."""
    s = _sources()
    s["organizations"]["meta"]["products"].append("leader")
    s["categories"]["base_pretrained"]["products"].append("leader")
    s["products"]["leader"] = {"name": "leader", "display_name": "Leader", "type": "model",
                               "description": "desc"}
    s["scores"]["leader"] = {"product": "leader",
                             "openness": {"score": 5, "class": "open_source"},
                             "adoption": {"level": 5, "signal_type": "usage_volume"},
                             "capability": {"score": 5, "basis": "x"}}
    return s


def _ended_leader(**eol):
    s = _two_products()
    s["products"]["leader"]["end_of_life"] = {**copy.deepcopy(_ENDED), **eol}
    return s


def _cat(payload):
    return payload["categories"]["base_pretrained"]


def _by_slug(payload):
    return {r["slug"]: r for r in _cat(payload)["products"]}


def test_an_ended_product_leaves_the_stage_and_the_gaps():
    live = build_payload(_two_products(), frozen_long_tail={}, generated="2026-06-10")
    ended = build_payload(_ended_leader(), frozen_long_tail={}, generated="2026-06-10")
    assert _cat(live)["stage"]["num"] == 4
    # Exactly the stage the category has without the product on its roster at all.
    alone = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10")
    assert (_cat(ended)["stage"], _cat(ended)["gaps"]) == (_cat(alone)["stage"], _cat(alone)["gaps"])
    assert _cat(ended)["stage"]["num"] < 4


def test_an_ended_product_stays_in_the_payload_flagged():
    """Discoverable as retired: the row ships, with its scores as they stood."""
    live = _by_slug(build_payload(_two_products(), frozen_long_tail={}, generated="2026-06-10"))
    row = _by_slug(build_payload(_ended_leader(), frozen_long_tail={}, generated="2026-06-10"))["leader"]
    assert row["ended"] == {
        "termination": {"after": "2026-09-17", "on_or_before": "2026-12-13",
                        "source": "https://example.com/releases"},
        "confirmed": {"date": "2026-12-13", "source": "https://example.com/retired"},
    }
    # The scores, the overall score and the tier stand; only `mature`, which is what the stage
    # counts, is withdrawn.
    for key in ("openness", "adoption", "capability", "overall_score", "tier"):
        assert row[key] == live["leader"][key], key
    assert live["leader"]["mature"] is True and row["mature"] is False


def test_an_undocumented_ending_day_ships_no_end_of_life_date():
    """`end_of_life` keeps its `{date, source}` shape, so it is emitted only where a source
    documents the day; the day the ending was confirmed is never written there."""
    row = _by_slug(build_payload(_ended_leader(), frozen_long_tail={}, generated="2026-06-10"))["leader"]
    assert "end_of_life" not in row


def test_a_documented_ending_day_ships_in_both_places():
    s = _ended_leader()
    eol = s["products"]["leader"]["end_of_life"]
    del eol["after"], eol["on_or_before"]
    eol["date"] = "2026-11-30"
    row = _by_slug(build_payload(s, frozen_long_tail={}, generated="2026-06-10"))["leader"]
    assert row["end_of_life"] == {"date": "2026-11-30", "source": "https://example.com/releases"}
    assert row["ended"]["termination"] == {"date": "2026-11-30",
                                           "source": "https://example.com/releases"}
    assert row["ended"]["confirmed"]["date"] == "2026-12-13"


def test_a_lower_bound_alone_ships_as_the_termination_window():
    """Patronus's shape: a release dates the last day the service is known to have run, nothing
    dates the stop, and the confirmation is the only upper bound. The window ships open-ended."""
    s = _ended_leader()
    del s["products"]["leader"]["end_of_life"]["on_or_before"]
    payload = build_payload(s, frozen_long_tail={}, generated="2026-06-10")
    row = _by_slug(payload)["leader"]
    assert row["ended"]["termination"] == {"after": "2026-09-17",
                                           "source": "https://example.com/releases"}
    assert "end_of_life" not in row and row["mature"] is False
    assert payload["n_active"] == 1


def test_n_active_leaves_out_ended_products_and_n_total_does_not():
    live = build_payload(_two_products(), frozen_long_tail={}, generated="2026-06-10")
    ended = build_payload(_ended_leader(), frozen_long_tail={}, generated="2026-06-10")
    assert (live["n_total"], live["n_active"]) == (2, 2)
    assert (ended["n_total"], ended["n_active"]) == (2, 1)


def test_a_passed_date_without_ended_still_counts():
    """No calendar inference. A date long gone, with no curator's declaration that the service
    ended, leaves the product exactly where it was: in the stage, in the count, and `mature`."""
    s = _two_products()
    s["products"]["leader"]["end_of_life"] = {
        "date": "2019-01-01", "source": "https://example.com/sunset", "shows": "ends 2019-01-01"}
    past = build_payload(s, frozen_long_tail={}, generated="2026-06-10")
    live = build_payload(_two_products(), frozen_long_tail={}, generated="2026-06-10")
    assert (_cat(past)["stage"], _cat(past)["gaps"]) == (_cat(live)["stage"], _cat(live)["gaps"])
    assert past["n_active"] == 2
    row = _by_slug(past)["leader"]
    assert row["mature"] is True and "ended" not in row


def test_members_of_an_ended_suite_still_count_once():
    """The suite's row leaves the stage; its members' `part_of` edges are their own records and
    keep grouping them. So ending a product never RAISES a category: four mature members of one
    suite count once whether or not the suite has ended."""
    s = _sources()
    members = ["m1", "m2", "m3", "m4"]
    roster = ["suite", *members]
    s["categories"]["base_pretrained"]["products"] = roster
    s["organizations"]["meta"]["products"] = roster
    s["products"], s["scores"] = {}, {}
    for slug in roster:
        s["products"][slug] = {"name": slug, "display_name": slug, "type": "dataset",
                               "description": "d"}
        s["scores"][slug] = {"product": slug, "openness": {"score": 5, "class": "open"},
                             "adoption": {"level": 5, "signal_type": "usage_volume"},
                             "capability": {"score": 5, "basis": "x"}}
    ungrouped = build_payload(copy.deepcopy(s), frozen_long_tail={}, generated="2026-06-10")
    assert _cat(ungrouped)["stage"]["num"] == 5  # five mature rows, no lineage
    for member in members:
        s["products"][member]["lineage"] = {"part_of": ["suite"]}
    grouped = build_payload(copy.deepcopy(s), frozen_long_tail={}, generated="2026-06-10")
    assert _cat(grouped)["stage"]["num"] == 4  # one group
    s["products"]["suite"]["end_of_life"] = copy.deepcopy(_ENDED)
    ended = build_payload(s, frozen_long_tail={}, generated="2026-06-10")
    assert _cat(ended)["stage"]["num"] == 4
    assert [r["slug"] for r in _cat(ended)["products"] if "ended" in r] == ["suite"]


# --- the dead zone: a category whose best fully-open option clears both cutoffs ------------

def test_the_dead_zone_no_longer_leaves_a_category_without_a_gap():
    """The `compilers` shape. Its best fully-open product is 4/4: both axes clear their
    cutoffs of 4, so no driver gap can honestly fire off that product, yet 4.0 misses the
    4.5 maturity bar. The category reported a stage with no gaps at all, which tells a
    reader nothing about what is missing.

    32 fully-open products across 13 categories sit at exactly 4/4, so this is a structural
    dead zone rather than one category's accident."""
    rows = [_p("open_source", 4, 4)]
    sg = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert sg["num"] in (1, 2, 3)
    assert sg["gaps"], "this shape must say what is missing"


def test_the_fallback_names_the_axis_no_open_product_has_topped():
    """When the best-blended product yields no driver gap, the honest question is not what
    holds that product back but what the open ecosystem has never reached. compilers has
    three fully-open products at capability 5 (apache-tvm, iree, xla) and none at adoption
    5 across 44 products, so the gap is `adoption`: the capability exists in the open, it
    has not been adopted."""
    rows = [_p("open_source", 4, 4), _p("open_source", 2, 5)]
    sg = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert sg["gaps"] == ["adoption"]


def test_the_fallback_fires_both_when_neither_axis_has_been_topped():
    rows = [_p("open_source", 4, 4)]
    sg = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert sg["gaps"] == ["capability", "adoption"]


def test_the_fallback_does_not_displace_a_real_driver_gap():
    """It runs only where the per-product drivers are silent. A category whose best option
    is genuinely weak on an axis still reports that, unchanged."""
    sg = _stage_and_gaps([_p("open_source", 3, 3)], {"adopt": 0.5, "cap": 0.5})
    assert sg["gaps"] == ["capability", "adoption"]
    rows = [_p("open_hardware", 4, 3), _p("open_weights", 5, 5), _p("closed", 5, 5)]
    sg2 = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert "capability" in sg2["gaps"] and "adoption" not in sg2["gaps"]


def test_topping_both_axes_in_different_products_still_reports_nothing():
    """The deliberate exception, and the reason the test above is not named "never silent".
    One product tops capability, another tops adoption, and neither is mature. The parts
    exist and nobody has assembled them, which this vocabulary cannot name — so it says
    nothing rather than inventing a shortfall. Exists today in training_synthetic_datasets,
    finetuning_code, inference_code and storage, all at Stage 4 or 5, so none reaches here."""
    # The best product must clear both cutoffs for the fallback to run at all, so the two
    # axis-toppers have to sit below it on the blend: one is adoption 1 / capability 5, the
    # other adoption 5 / capability 1, and 4/4 outranks both.
    rows = [_p("open_source", 4, 4), _p("open_source", 1, 5), _p("open_source", 5, 1)]
    sg = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert sg["num"] in (1, 2, 3)
    assert sg["gaps"] == []


def test_a_fully_open_product_with_no_adoption_still_counts_toward_the_axis_maximum():
    """It is excluded from the stage arithmetic, since maturity is anchored on adoption. Its
    recorded capability is still a fact about what the open ecosystem has reached, and
    dropping it reported "nobody topped capability" because the product that did had no
    adoption band."""
    rows = [_p("open_source", 4, 4), _p("open_source", None, 5)]
    sg = _stage_and_gaps(rows, {"adopt": 0.5, "cap": 0.5})
    assert sg["gaps"] == ["adoption"], "capability 5 is recorded, so only adoption is unreached"


# --- #621: the group tier reaches the payload -----------------------------------------

def test_payload_carries_the_group_and_its_order():
    """`group` and `group_slug` on each category, `group_order` beside `layer_order`.

    A consumer rendering groups in order should not have to re-derive that order from the
    per-category `group_slug`, which is the same reason `layer_order` exists.
    """
    src = _sources()
    src["taxonomy"]["arcs"][0]["groups"][0]["name"] = "Models"
    src["taxonomy"]["arcs"][0]["groups"][0]["slug"] = "models"
    payload = build_payload(src, frozen_long_tail={}, generated="2026-09-22")
    assert payload["group_order"] == ["models"]
    assert payload["categories"]["base_pretrained"]["group"] == "Models"
    assert payload["categories"]["base_pretrained"]["group_slug"] == "models"


def test_group_order_omits_a_group_with_no_published_category():
    """`group_order` lists what the payload actually contains.

    A group holding only preliminary categories contributes nothing to `categories`, so
    listing it would promise a section with no rows behind it.
    """
    src = _sources()
    src["taxonomy"]["arcs"][0]["groups"].append(
        {"name": "Later", "slug": "later",
         "categories": [{"name": "preliminary_only", "status": "preliminary"}]}
    )
    payload = build_payload(src, frozen_long_tail={}, generated="2026-09-22")
    assert "later" not in payload["group_order"]


def test_steward_and_languages_reach_the_payload_only_where_declared():
    """Optional identity attributes follow the `end_of_life` convention: no key, not an empty one."""
    plain = build_payload(_sources(), frozen_long_tail={}, generated="2026-06-10"
                          )["categories"]["base_pretrained"]["products"][0]
    assert "steward" not in plain and "languages" not in plain

    s = _sources()
    s["products"]["llama-4"]["steward"] = "meta"
    s["products"]["llama-4"]["languages"] = ["amh", "hau"]
    row = build_payload(s, frozen_long_tail={}, generated="2026-06-10"
                        )["categories"]["base_pretrained"]["products"][0]
    assert row["steward"] == "meta" and row["languages"] == ["amh", "hau"]
    keys = list(row)
    assert keys.index("type") < keys.index("steward") < keys.index("languages") < keys.index("description")


def test_a_steward_only_org_is_in_the_organizations_index_with_an_empty_roster():
    """A steward that owns no published product still resolves, so its type and country reach a reader."""
    s = _sources()
    s["organizations"]["lf"] = {"name": "lf", "display_name": "Linux Foundation", "type": "foundation",
                                "country": "US", "products": []}
    s["organizations"]["idle"] = {"name": "idle", "display_name": "Idle", "type": "company", "products": []}
    s["products"]["llama-4"]["steward"] = "lf"
    orgs = build_payload(s, frozen_long_tail={}, generated="2026-06-10")["organizations"]
    assert orgs["lf"]["products"] == [] and orgs["lf"]["type"] == "foundation" and orgs["lf"]["country"] == "US"
    assert orgs["meta"]["products"] == ["llama-4"]
    assert "idle" not in orgs  # an org that neither owns nor stewards a published product stays out


def test_an_organizations_country_reaches_the_payload_as_written():
    s = _sources()
    s["organizations"]["meta"]["country"] = "US"
    assert build_payload(s, frozen_long_tail={}, generated="2026-06-10")["organizations"]["meta"]["country"] == "US"


# --- lineage groups: a suite and its members count once (R-2026-10-30-e) --------------------
# docs/reference/gap-analysis.md, "A suite and its members count once". Only the count of
# category-leading fully-open products (`L`) reads the groups; every row keeps its own scores.

_EVEN = {"adopt": 0.5, "cap": 0.5}


def _sp(slug, cls, adoption, capability):
    return {**_p(cls, adoption, capability), "slug": slug}


def _suite_with_members(n_members, cls="open_source"):
    """A suite and `n_members` member rows, every one of them category-leading and fully open."""
    rows = [_sp("suite", cls, 5, 5)] + [_sp(f"member-{i}", cls, 5, 5) for i in range(n_members)]
    prods = {"suite": {}, **{f"member-{i}": {"lineage": {"part_of": ["suite"]}}
                             for i in range(n_members)}}
    return rows, prods


def test_a_suite_and_its_members_count_once_toward_the_stage():
    # AfroBench and ten member rows: eleven leading fully-open rows, one body of work.
    rows, prods = _suite_with_members(10)
    roster = [r["slug"] for r in rows]
    assert _stage_and_gaps(rows, _EVEN)["num"] == 5  # without the groups, eleven rows clear 4
    sg = _stage_and_gaps(rows, _EVEN, groups=lineage_groups(roster, prods))
    assert sg["num"] == 4 and sg["gaps"] == ["resiliency"]


def test_each_row_keeps_its_own_scores():
    rows, prods = _suite_with_members(3)
    before = [dict(r) for r in rows]
    _stage_and_gaps(rows, _EVEN, groups=lineage_groups([r["slug"] for r in rows], prods))
    assert rows == before


def test_a_group_counts_once_beside_unrelated_products():
    rows, prods = _suite_with_members(3)
    unrelated = [_sp(f"other-{i}", "open_source", 5, 5) for i in range(3)]
    everything = rows + unrelated
    groups = lineage_groups([r["slug"] for r in everything], prods)
    # The group is one, the three unrelated products are three: four clears Stage 5.
    assert _stage_and_gaps(everything, _EVEN, groups=groups)["num"] == 5
    # The group and two unrelated products make three, which does not.
    fewer = rows + unrelated[:2]
    groups = lineage_groups([r["slug"] for r in fewer], prods)
    assert _stage_and_gaps(fewer, _EVEN, groups=groups)["num"] == 4


def test_a_group_counts_through_its_highest_scoring_fully_open_row():
    # The suite itself is fully open but not leading; one member is both. The group counts.
    rows = [_sp("suite", "open_source", 3, 3), _sp("member", "open_source", 5, 5),
            _sp("other-a", "open_source", 5, 5), _sp("other-b", "open_source", 5, 5),
            _sp("other-c", "open_source", 5, 5)]
    prods = {"member": {"lineage": {"part_of": ["suite"]}}}
    groups = lineage_groups([r["slug"] for r in rows], prods)
    assert _stage_and_gaps(rows, _EVEN, groups=groups)["num"] == 5


def test_members_that_are_not_fully_open_do_not_carry_the_group():
    # Every leading row in the group is open-ish, so the group adds nothing to L, and the
    # fully-open suite, which is not leading, sets B exactly as it would on its own.
    rows = [_sp("suite", "open_source", 3, 4), _sp("member-a", "open_weights", 5, 5),
            _sp("member-b", "gated", 5, 5)]
    prods = {"member-a": {"lineage": {"part_of": ["suite"]}},
             "member-b": {"lineage": {"part_of": ["suite"]}}}
    groups = lineage_groups([r["slug"] for r in rows], prods)
    grouped, plain = _stage_and_gaps(rows, _EVEN, groups=groups), _stage_and_gaps(rows, _EVEN)
    assert grouped == plain and grouped["num"] == 3 and "openness" in grouped["gaps"]


def test_a_member_of_two_suites_carries_only_one_of_them():
    rows = [_sp("suite-a", "open_source", 3, 3), _sp("suite-b", "open_source", 3, 3),
            _sp("shared", "open_source", 5, 5)]
    prods = {"shared": {"lineage": {"part_of": ["suite-a", "suite-b"]}}}
    groups = lineage_groups([r["slug"] for r in rows], prods)
    assert groups == {"suite-a": ("suite-a",), "suite-b": ("suite-b",),
                      "shared": ("suite-a", "suite-b")}
    # One leading row cannot stand for two groups.
    assert _stage_and_gaps(rows, _EVEN, groups=groups)["num"] == 4
    # With both suites leading too, each group has a row of its own: 2 groups + 2 others = 4.
    both = [_sp("suite-a", "open_source", 5, 5), _sp("suite-b", "open_source", 5, 5),
            _sp("shared", "open_source", 5, 5), _sp("other-a", "open_source", 5, 5),
            _sp("other-b", "open_source", 5, 5)]
    assert _stage_and_gaps(both, _EVEN, groups=groups)["num"] == 5


def test_a_nested_suite_folds_into_the_suite_above_it():
    prods = {"sub": {"lineage": {"part_of": ["hub"]}},
             "set": {"lineage": {"part_of": ["sub"]}}}
    groups = lineage_groups(["hub", "sub", "set", "alone"], prods)
    assert groups == {"hub": ("hub",), "sub": ("hub",), "set": ("hub",)}


def test_lineage_groups_only_join_rows_on_the_same_roster():
    # The suite sits in another category, so here the member is in no group and counts alone.
    prods = {"member": {"lineage": {"part_of": ["suite-elsewhere"]}}, "suite-elsewhere": {}}
    assert lineage_groups(["member", "other"], prods) == {}
    # The display edges group nothing.
    assert lineage_groups(["a", "b"], {"a": {"lineage": {"derived_from": ["b"]}}}) == {}


def test_lineage_groups_survive_a_cycle_validate_would_reject():
    prods = {"a": {"lineage": {"part_of": ["b"]}}, "b": {"lineage": {"part_of": ["a"]}}}
    assert set(lineage_groups(["a", "b"], prods)) == {"a", "b"}


def test_build_payload_counts_a_suite_and_its_members_once():
    # Four leading fully-open datasets in one category, three of them a suite and its members.
    s = _sources()
    slugs = ["suite", "member-a", "member-b", "other"]
    s["organizations"]["meta"]["products"] = list(slugs)
    s["categories"]["base_pretrained"]["products"] = list(slugs)
    s["categories"]["base_pretrained"]["weights"] = _EVEN
    s["products"] = {slug: {"name": slug, "display_name": slug.title(), "type": "dataset",
                            "description": "d"} for slug in slugs}
    s["scores"] = {slug: {"product": slug, "openness": {"score": 5, "class": "open_source"},
                          "adoption": {"level": 5}, "capability": {"score": 5}} for slug in slugs}
    before = build_payload(s, frozen_long_tail={}, generated="2026-06-10")
    assert before["categories"]["base_pretrained"]["stage"]["num"] == 5
    for member in ("member-a", "member-b"):
        s["products"][member]["lineage"] = {"part_of": ["suite"]}
    cat = build_payload(s, frozen_long_tail={}, generated="2026-06-10")["categories"]["base_pretrained"]
    assert cat["stage"]["num"] == 4 and cat["gaps"] == ["resiliency"]
    # Every row is still there with its own score and tier, and a member names its suite.
    assert [r["slug"] for r in cat["products"]] == slugs
    assert all(r["overall_score"] == 5.0 and r["tier"] == "leading" and r["mature"]
               for r in cat["products"])
    assert cat["products"][1]["lineage"] == {"part_of": ["Suite"]}


# ── the weekly measurement on the page ──────────────────────────────────────────────────────


def _measured_axis(**over):
    axis = {
        "level": 1,
        "reach": "<1K stars",
        "last_verified": "2026-11-29",
        "derived_from": {"route_id": "github.stargazers_count", "measured_level": 1,
                         "measurement_as_of": "2026-11-29"},
        "sources": [{"url": "https://github.com/o/r", "shows": "63 stars (July 2026)",
                     "accessed": "2026-08-13"}],
    }
    axis.update(over)
    return axis


def test_a_machine_dated_axis_leads_with_the_measurement_that_dated_it():
    """otari's page showed "63 stars (July 2026)" beside a November date the weekly run earned."""
    from build.serialize import _published_adoption

    prod = {"github": [{"url": "https://github.com/o/r"}]}
    out = _published_adoption(_measured_axis(), "r", prod)
    assert "derived_from" not in out
    first, cited = out["sources"]
    # The site prints the URL as the line's text, so it is the product's artifact.
    assert first == {"url": "https://github.com/o/r",
                     "shows": "<1K stars, from the map's weekly GitHub count",
                     "accessed": "2026-11-29", "measured": True}
    assert cited["shows"] == "63 stars (July 2026)"


def test_the_measured_count_is_shown_when_the_run_recorded_it():
    from build.serialize import measurement_source

    axis = _measured_axis(level=2, reach="10K-100K", last_verified="2026-12-20",
                          derived_from={"route_id": "pypi.downloads_30d", "measured_level": 2,
                                        "measurement_as_of": "2026-12-20", "raw_value": 56670.0})
    one = {"pypi": [{"url": "https://pypi.org/project/a/"}]}
    out = measurement_source(axis, "x", one)
    assert out["shows"] == "56,670 downloads in the last 30 days, from the map's weekly PyPI count"
    assert out["url"] == "https://pypi.org/project/a/"
    # Several primary listings: the first is linked and the text says the count is a sum.
    several = {"pypi": [{"url": "https://pypi.org/project/a/"}, {"url": "https://pypi.org/project/b/"},
                        {"url": "https://pypi.org/project/c/", "not_primary_channel": "old"}]}
    out = measurement_source(axis, "x", several)
    assert out["url"] == "https://pypi.org/project/a/"
    assert out["shows"].endswith("from the map's weekly PyPI count, summed across 2 PyPI listings")
    # Nothing declared on the route: never an empty URL, which the site renders as a self-link.
    assert measurement_source(axis, "x", {})["url"].endswith("#how-an-adoption-date-is-earned")
    # Truncated, never rounded up into the band above.
    for raw, shown in ((999.9, "999.9"), (999.99, "999.9"), (1234.56, "1,234.5")):
        axis["derived_from"]["raw_value"] = raw
        assert measurement_source(axis, "x", one)["shows"].startswith(f"{shown} downloads")


def test_a_measurement_the_axis_has_left_is_not_published():
    """Re-banded by a person, or dated by a person since: the run confirmed another band or date."""
    from build.serialize import measurement_source

    assert measurement_source(_measured_axis(level=2)) is None
    assert measurement_source(_measured_axis(last_verified="2026-12-20")) is None
    assert measurement_source(_measured_axis(derived_from=None)) is None
