import json
from datetime import date
from pathlib import Path

import pytest
import yaml

from build import reverify, source_claims
from build.check_verification import PLACEHOLDER_SHOWS


def _corpus(tmp_path: Path, dates: dict[str, tuple[str, str, str]]) -> Path:
    (tmp_path / "sources" / "scores").mkdir(parents=True)
    (tmp_path / "sources" / "categories").mkdir()
    (tmp_path / "sources" / "categories" / "cat.yaml").write_text(
        yaml.safe_dump({"name": "cat", "display_name": "Cat", "products": sorted(dates)}))
    (tmp_path / "sources" / "taxonomy.yaml").write_text(
        yaml.safe_dump({"categories": [{"name": "cat", "status": "published"}]}))
    for slug, (o, a, c) in dates.items():
        (tmp_path / "sources" / "scores" / f"{slug}.yaml").write_text(yaml.safe_dump({
            "product": slug,
            "openness": {"score": 5, "class": "open_source", "last_verified": o, "sources": []},
            "adoption": {"level": 3, "last_verified": a, "sources": []},
            "capability": {"score": 3, "basis": "feature_matrix", "last_verified": c, "sources": []},
        }))
    return tmp_path


def test_oldest_products_ranks_by_min_axis_then_slug(tmp_path):
    root = _corpus(tmp_path, {
        "zeta": ("2026-08-13", "2026-08-20", "2026-08-20"),
        "alpha": ("2026-08-13", "2026-08-13", "2026-08-13"),
        "newer": ("2026-08-30", "2026-08-30", "2026-08-30"),
    })
    ranked = reverify.oldest_products(root, limit=2)
    assert ranked == [(date(2026, 8, 13), "alpha"), (date(2026, 8, 13), "zeta")]


def test_oldest_products_ranks_only_on_the_axes_the_run_re_reads(tmp_path):
    """An openness-only run takes the products stalest on openness, not the ones whose
    capability date happens to be old."""
    root = _corpus(tmp_path, {
        "old-capability": ("2026-12-20", "2026-12-20", "2026-01-01"),
        "old-openness": ("2026-09-01", "2026-12-20", "2026-12-20"),
        "fresh": ("2026-12-21", "2026-12-21", "2026-12-21"),
    })
    assert [s for _, s in reverify.oldest_products(root, limit=1)] == ["old-capability"]
    assert [s for _, s in reverify.oldest_products(root, limit=1, axes=("openness",))] == [
        "old-openness"]


def _end(root: Path, slug: str, *, ended: bool = True) -> None:
    (root / "sources" / "products").mkdir(exist_ok=True)
    eol = {"date": "2020-01-01", "source": "https://example.com/s", "shows": "stops"}
    if ended:
        eol["ended"] = {"confirmed": "2020-01-02", "source": "https://example.com/g",
                        "shows": "retired", "accessed": "2020-01-02"}
    (root / "sources" / "products" / f"{slug}.yaml").write_text(
        yaml.safe_dump({"name": slug, "end_of_life": eol}))


def test_routine_reverification_never_plans_an_ended_product(tmp_path):
    """An ended product's record stands as it was last checked (R-2026-12-14-a): the oldest-first
    batch passes over it however old it is, and a passed date alone does not."""
    root = _corpus(tmp_path, {
        "gone": ("2026-01-01", "2026-01-01", "2026-01-01"),
        "past": ("2026-02-01", "2026-02-01", "2026-02-01"),
        "alpha": ("2026-08-13", "2026-08-13", "2026-08-13"),
    })
    _end(root, "gone")
    _end(root, "past", ended=False)
    assert [slug for _, slug in reverify.oldest_products(root, limit=5)] == ["past", "alpha"]
    queued = {row["slug"] for row in reverify.capability_worklist(root, date(2026, 12, 14))}
    assert "past" in queued and "gone" not in queued


# Minimal recipes so a dimension other than `license` (which is always required by
# default — see `build.check_rubric.license_read_keys`) is required too, matching what
# `build.check_rubric.recorded_dimensions` reads off a category's own recipe.
_SOURCE_RECIPE = {"openness": {"dimensions": {"source": {"reads": ["source"]}}}}
_CORE_GATED_RECIPE = {"openness": {"dimensions": {"core-gated": {"reads": ["core-gated"]}}}}


def _score_with_sources(tmp_path, sources, dims=("license", "source"), recipe=None):
    root = _corpus(tmp_path, {"p": ("2026-08-13", "2026-08-13", "2026-08-13")})
    if recipe is not None:
        cat_path = root / "sources" / "categories" / "cat.yaml"
        cat = yaml.safe_load(cat_path.read_text())
        cat["scoring_recipe"] = recipe
        cat_path.write_text(yaml.safe_dump(cat))
    path = root / "sources" / "scores" / "p.yaml"
    data = yaml.safe_load(path.read_text())
    # Structured shape (`{value: ...}`), matching the real corpus — see
    # sources/scores/accelerate.yaml — so `build.check_rubric.components_of` can read it.
    data["openness"]["components"] = {d: {"value": "x"} for d in dims}
    # `sources:` is the last field of an OPENNESS axis throughout the corpus, which is what
    # this fixture exercises; drop and re-add it after `components` so the fixture matches that
    # rather than leaving `sources` ahead of `components`.
    #
    # It is not true of every axis, and the earlier version of this comment said it was. Two
    # adoption axes carry a field after `sources` (`dynamo`'s `banded_quantity`, `librechat`'s
    # `last_verified`) and twenty-two capability axes carry `comparison` there. Anything relying
    # on "sources is always last" would be wrong for those; `build.components._source_span`
    # bounds the final entry by the next sibling key at the axis indent rather than by the end of
    # the block, so they are handled (#529).
    data["openness"].pop("sources", None)
    data["openness"]["sources"] = sources
    path.write_text(yaml.safe_dump(data, sort_keys=False, width=100))
    return root


def _src(url, digest, establishes, shows="the license text"):
    return {"url": url, "shows": shows, "accessed": "2026-08-13",
            "http_status": 200, "content_sha256": digest, "establishes": establishes}


def test_stamps_when_every_dimension_reconfirms(tmp_path):
    root = _score_with_sources(tmp_path, [
        _src("https://a/LICENSE", "a" * 64, ["license"]),
        _src("https://a/README", "b" * 64, ["source"]),
    ], recipe=_SOURCE_RECIPE)
    fake = lambda url, **kw: {"url": url, "http_status": 200,  # noqa: E731
                              "content_sha256": "a" * 64 if url.endswith("LICENSE") else "b" * 64}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == ["openness"]
    assert result.drifted == [] and result.transient == []


def test_drift_on_one_source_leaves_the_axis_alone(tmp_path):
    root = _score_with_sources(tmp_path, [
        _src("https://a/LICENSE", "a" * 64, ["license"]),
        _src("https://a/README", "b" * 64, ["source"]),
    ], recipe=_SOURCE_RECIPE)
    fake = lambda url, **kw: {"url": url, "http_status": 200,  # noqa: E731
                              "content_sha256": "a" * 64 if url.endswith("LICENSE") else "c" * 64}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == []
    assert result.drifted == [("openness", "https://a/README")]


def test_transient_is_not_evidence(tmp_path):
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"])], dims=("license",))
    fake = lambda url, **kw: {"url": url, "http_status": 429, "transient": True}  # noqa: E731
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == [] and result.transient == [("openness", "https://a/LICENSE")]


def test_dimension_without_digested_source_is_skipped(tmp_path):
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"])],
                               dims=("license", "core-gated"), recipe=_CORE_GATED_RECIPE)
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "a" * 64}  # noqa: E731
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == []
    assert ("openness", "core-gated has no digested establishing source") in result.skipped


def test_apply_writes_accessed_status_and_last_verified_only(tmp_path):
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"])], dims=("license",))
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "a" * 64}  # noqa: E731
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    before = (root / "sources/scores/p.yaml").read_text()
    reverify.apply(root, "p", result, date(2026, 9, 3))
    after = yaml.safe_load((root / "sources/scores/p.yaml").read_text())
    assert after["openness"]["last_verified"] == "2026-09-03"
    assert after["openness"]["sources"][0]["accessed"] == "2026-09-03"
    assert after["openness"]["sources"][0]["content_sha256"] == "a" * 64
    assert after["adoption"]["last_verified"] == "2026-08-13"
    # Only the intended lines moved.
    changed = [l for l in (root / "sources/scores/p.yaml").read_text().splitlines()
               if l not in before.splitlines()]
    assert all("2026-09-03" in l for l in changed), changed


# --- Step 1: the dimension set is the gate's, not every `components` key ---------------


def test_free_text_is_not_a_required_dimension(tmp_path):
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"])],
                               dims=("license", "free_text"))
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "a" * 64}  # noqa: E731
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == ["openness"]
    assert result.skipped == []


# --- Step 2: a `shows` match is a second confirmation path -----------------------------


def _body(tmp_path, name, text):
    body_dir = tmp_path / "bodies"
    body_dir.mkdir(exist_ok=True)
    path = body_dir / name
    path.write_text(text)
    return path


def test_shows_present_in_changed_body_confirms(tmp_path):
    body_path = _body(tmp_path, "license.html",
                      "<p>Some preamble.</p><p>the license text, now reflowed as HTML.</p>")
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"],
                                                shows="the license text")], dims=("license",))
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == ["openness"]
    assert result.reconfirmed_by_shows == [("openness", "https://a/LICENSE")]
    assert result.drifted == []


def test_shows_absent_from_changed_body_is_drift(tmp_path):
    body_path = _body(tmp_path, "license.html", "<p>Completely different content now.</p>")
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"],
                                                shows="the license text")], dims=("license",))
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == []
    assert result.drifted == [("openness", "https://a/LICENSE")]


def test_placeholder_shows_never_confirms(tmp_path):
    marker = next(iter(PLACEHOLDER_SHOWS))
    body_path = _body(tmp_path, "license.html", f"<p>{marker} plus the rest of the page.</p>")
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"],
                                                shows=marker)], dims=("license",))
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == []
    assert result.drifted == [("openness", "https://a/LICENSE")]


def test_apply_carries_the_fetched_http_status_for_a_byte_identical_source(tmp_path):
    # A byte-identical re-fetch is still a real fetch, and its response is not always a
    # bare 200 (a conditional GET can come back 304). `apply` used to hardcode 200 for
    # every reconfirmed source regardless of what was actually returned.
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"])], dims=("license",))
    fake = lambda url, **kw: {"url": url, "http_status": 304, "content_sha256": "a" * 64}  # noqa: E731
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    reverify.apply(root, "p", result, date(2026, 9, 3))
    src = yaml.safe_load((root / "sources/scores/p.yaml").read_text())["openness"]["sources"][0]
    assert src["http_status"] == 304


def test_apply_writes_the_fetched_http_status_and_new_digest_for_a_shows_confirmed_source(tmp_path):
    body_path = _body(tmp_path, "license.html", "<p>the license text, reflowed.</p>")
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"],
                                                shows="the license text")], dims=("license",))
    fake = lambda url, **kw: {"url": url, "http_status": 304, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    reverify.apply(root, "p", result, date(2026, 9, 3))
    src = yaml.safe_load((root / "sources/scores/p.yaml").read_text())["openness"]["sources"][0]
    assert src["http_status"] == 304
    assert src["content_sha256"] == "b" * 64


# --- Step 3: SPDX comparison for license API sources ------------------------------------


def _score_with_license(tmp_path, license_value, sources):
    root = _corpus(tmp_path, {"p": ("2026-08-13", "2026-08-13", "2026-08-13")})
    path = root / "sources" / "scores" / "p.yaml"
    data = yaml.safe_load(path.read_text())
    data["openness"]["components"] = {"license": {"value": license_value}}
    data["openness"].pop("sources", None)
    data["openness"]["sources"] = sources
    path.write_text(yaml.safe_dump(data, sort_keys=False, width=100))
    return root


def test_matching_spdx_confirms_license(tmp_path):
    body_path = _body(tmp_path, "license.json", json.dumps({"license": {"spdx_id": "Apache-2.0"}}))
    root = _score_with_license(tmp_path, "Apache-2.0", [
        _src("https://api.github.com/repos/o/r/license", "a" * 64, ["license"]),
    ])
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == ["openness"]
    assert result.reconfirmed_by_spdx == [("openness", "https://api.github.com/repos/o/r/license")]


def test_a_contradicting_spdx_is_a_refutation_and_not_drift(tmp_path):
    """The distinction the whole three-valued change exists for (#655).

    Before it, a repository that now classifies as something else entirely produced the same
    `drifted` entry as a page whose bytes moved, so the strongest finding the function can
    reach was indistinguishable from noise.
    """
    body_path = _body(tmp_path, "license.json", json.dumps({"license": {"spdx_id": "MIT"}}))
    root = _score_with_license(tmp_path, "Apache-2.0", [
        _src("https://api.github.com/repos/o/r/license", "a" * 64, ["license"]),
    ])
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == []
    assert result.drifted == []
    assert result.refuted == [
        ("openness", "https://api.github.com/repos/o/r/license", "Apache-2.0", "MIT")
    ]


def test_a_refutation_does_not_fall_through_to_the_shows_match(tmp_path):
    """A `shows` string that still appears must not confirm a license the same page refutes.

    This is the ordering the two-valued version could not express: it returned False for a
    refutation, and False fell straight into `_shows_confirms`, so a page carrying both a
    changed spdx id and an unchanged marker string re-dated the axis it had just contradicted.
    """
    body_path = _body(
        tmp_path, "license.json",
        json.dumps({"license": {"spdx_id": "MIT"}, "note": "distributed under Apache-2.0"}),
    )
    root = _score_with_license(tmp_path, "Apache-2.0", [
        _src("https://api.github.com/repos/o/r/license", "a" * 64, ["license"],
             shows="distributed under Apache-2.0"),
    ])
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == []
    assert result.reconfirmed_by_shows == []
    assert [r[3] for r in result.refuted] == ["MIT"]


def test_an_unreadable_source_abstains_rather_than_refuting(tmp_path):
    """ABSTAINS is not REFUTES. A body that is not JSON concludes nothing about the license,
    so it must still reach the shows-match rather than be reported as a disagreement."""
    body_path = _body(tmp_path, "license.html", "<html>Apache-2.0 here</html>")
    root = _score_with_license(tmp_path, "Apache-2.0", [
        _src("https://api.github.com/repos/o/r/license", "a" * 64, ["license"],
             shows="Apache-2.0 here"),
    ])
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.refuted == []
    assert result.reconfirmed_by_shows == [("openness", "https://api.github.com/repos/o/r/license")]


def test_hub_cc_abstains_rather_than_refuting(tmp_path):
    """Bare `cc` names a license family with no version and no terms.

    `sources/signal_routing.yaml` declares it an abstention for the Hub alongside `other`.
    A flat abstention set shared across sources missed it, and under three valued logic that
    turned an absence of information into a refutation — the one error mode this change must
    not introduce. Abstaining, it still reaches the shows-match.
    """
    body_path = _body(tmp_path, "model.json", json.dumps({"cardData": {"license": "cc"}}))
    root = _score_with_license(tmp_path, "CC-BY-4.0", [
        _src("https://huggingface.co/api/models/o/m", "a" * 64, ["license"],
             shows="cardData"),
    ])
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.refuted == []
    assert result.reconfirmed_by_shows == [("openness", "https://huggingface.co/api/models/o/m")]


def test_a_case_only_difference_confirms_rather_than_refuting(tmp_path):
    """The Hub returns license ids in lower case as a matter of course, and the corpus records
    the SPDX spelling. `normalize_license` returns an id with no alias unchanged, so comparing
    through it alone read `apache-2.0` against `Apache-2.0` as a different license, and under
    three-valued logic that is a refutation rather than drift (#655). Tier matching already
    folds case after normalizing, so the comparison here folds it the same way.
    """
    body_path = _body(tmp_path, "model.json", json.dumps({"cardData": {"license": "apache-2.0"}}))
    root = _score_with_license(tmp_path, "Apache-2.0", [
        _src("https://huggingface.co/api/models/o/m", "a" * 64, ["license"]),
    ])
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.refuted == []
    assert result.reconfirmed_by_spdx == [("openness", "https://huggingface.co/api/models/o/m")]


def _dataset_result(tmp_path, recorded, card, url="https://huggingface.co/api/datasets/o/d"):
    body_path = _body(tmp_path, "dataset.json", json.dumps({"cardData": card}))
    root = _score_with_license(tmp_path, recorded, [_src(url, "a" * 64, ["license"])])
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    return reverify.reverify_product(root, "p", date(2026, 12, 11), axes=("openness",), fetch=fake)


def test_a_dataset_card_license_confirms_the_recorded_license(tmp_path):
    result = _dataset_result(tmp_path, "ODC-BY", {"license": "odc-by"})
    assert result.refuted == []
    assert result.reconfirmed_by_spdx == [("openness", "https://huggingface.co/api/datasets/o/d")]


def test_a_dataset_card_with_a_one_entry_license_list_confirms(tmp_path):
    result = _dataset_result(tmp_path, "CC-BY-4.0", {"license": ["cc-by-4.0"]})
    assert result.reconfirmed_by_spdx == [("openness", "https://huggingface.co/api/datasets/o/d")]


def test_a_dataset_card_that_disagrees_abstains_and_never_refutes(tmp_path):
    """Curators record what a dataset tag summarizes away, so a disagreement is not a finding.

    Measured 2026-12-11: every one of the 9 disagreements among 124 dataset-info sources was a
    per-subset license or a card contradicting its own metadata, already in the recorded value.
    """
    result = _dataset_result(tmp_path, "CC-BY-NC-SA-4.0", {"license": "cc-by-nc-4.0"})
    assert result.refuted == []
    assert result.reconfirmed_by_spdx == []


def test_a_dataset_card_with_several_licenses_abstains(tmp_path):
    result = _dataset_result(tmp_path, "CC-BY-4.0", {"license": ["cc-by-4.0", "mit"]})
    assert result.reconfirmed_by_spdx == []
    assert result.refuted == []


def test_a_dataset_card_saying_other_abstains(tmp_path):
    result = _dataset_result(tmp_path, "Apache-2.0", {"license": "other"})
    assert result.reconfirmed_by_spdx == []


def test_a_dataset_listing_is_not_read_as_one_dataset(tmp_path):
    url = "https://huggingface.co/api/datasets?author=o&limit=100"
    result = _dataset_result(tmp_path, "Apache-2.0", {"license": "apache-2.0"}, url=url)
    assert result.reconfirmed_by_spdx == []


def test_abstentions_are_read_per_source_from_the_routing_declaration():
    """The Hub and GitHub declare different abstentions, and the code must not flatten them."""
    values = reverify._abstain_values(str(reverify.ROOT))
    assert "cc" in values["huggingface_model"]
    assert "other" in values["huggingface_model"]
    assert {"cc", "other"} <= values["huggingface_dataset"]
    # GitHub declares NOASSERTION only; `other` is not its escape hatch and must not be
    # borrowed from the Hub's route.
    assert "noassertion" in values["github"]
    assert "other" not in values["github"]


def test_noassertion_spdx_does_not_confirm(tmp_path):
    body_path = _body(tmp_path, "license.json", json.dumps({"license": {"spdx_id": "NOASSERTION"}}))
    root = _score_with_license(tmp_path, "Apache-2.0", [
        _src("https://api.github.com/repos/o/r/license", "a" * 64, ["license"]),
    ])
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == []
    assert result.drifted == [("openness", "https://api.github.com/repos/o/r/license")]


# --- #527: one URL cited twice must not collapse into one confirmation ------------------

def test_both_entries_citing_one_url_are_re_dated(tmp_path):
    """The compar-ia shape. Two digested entries cite the same README for different
    dimensions; `confirmed` was keyed by URL, so they collapsed into one record and `apply`
    wrote it to whichever came first. The entry establishing `source` kept its old date and
    the axis was stamped anyway."""
    root = _score_with_sources(tmp_path, [
        _src("https://a/LICENSE", "a" * 64, ["license"]),
        _src("https://a/README", "b" * 64, ["core-gated"]),
        _src("https://a/README", "b" * 64, ["source", "core-gated"]),
    ], dims=("license", "source", "core-gated"),
        recipe={"openness": {"dimensions": {"source": {"reads": ["source"]},
                                            "core-gated": {"reads": ["core-gated"]}}}})
    fake = lambda url, **kw: {"url": url, "http_status": 200,  # noqa: E731
                              "content_sha256": "a" * 64 if url.endswith("LICENSE") else "b" * 64}
    result = reverify.reverify_product(root, "p", date(2026, 9, 9), axes=("openness",), fetch=fake)
    assert result.stamped == ["openness"]
    reverify.apply(root, "p", result, date(2026, 9, 9))

    entries = yaml.safe_load((root / "sources/scores/p.yaml").read_text())["openness"]["sources"]
    assert [e["accessed"] for e in entries] == ["2026-09-09"] * 3, (
        "every confirmed entry takes the new date, including both citations of one URL")


def test_a_stamped_axis_satisfies_the_invariant_gate(tmp_path):
    """The end-to-end form of the same bug: whatever `reverify` stamps, the gate that runs
    straight after it in the workflow must accept. This is the assertion the 2026-09-08
    scheduled run failed."""
    from build.check_verification import invariant

    root = _score_with_sources(tmp_path, [
        _src("https://a/LICENSE", "a" * 64, ["license"]),
        _src("https://a/README", "b" * 64, ["core-gated"]),
        _src("https://a/README", "b" * 64, ["source", "core-gated"]),
    ], dims=("license", "source", "core-gated"),
        recipe={"openness": {"dimensions": {"source": {"reads": ["source"]},
                                            "core-gated": {"reads": ["core-gated"]}}}})
    fake = lambda url, **kw: {"url": url, "http_status": 200,  # noqa: E731
                              "content_sha256": "a" * 64 if url.endswith("LICENSE") else "b" * 64}
    result = reverify.reverify_product(root, "p", date(2026, 9, 9), axes=("openness",), fetch=fake)
    # Without this the test would also pass by stamping nothing at all.
    assert result.stamped == ["openness"]
    reverify.apply(root, "p", result, date(2026, 9, 9))

    owner, recipes, product_types = source_claims.recipe_context(str(root))
    scores = {"p": yaml.safe_load((root / "sources/scores/p.yaml").read_text())}
    categories = {p.stem: yaml.safe_load(p.read_text())
                  for p in sorted((root / "sources/categories").glob("*.yaml"))}
    problems = invariant(scores, categories, recipes, product_types)
    # `_corpus` gives adoption and capability a date and no sources at all, which the
    # invariant rightly objects to; this test is about the axis reverify actually wrote.
    assert [p for p in problems if ":openness:" in p] == []


def test_apply_refuses_a_confirmation_whose_citation_changed_underneath_it(tmp_path):
    """The ordinal is only safe while the file it was computed against still says the same
    thing. `apply` used to recover the URL from a fresh parse at the same position, so its
    index/url agreement check compared that parse against itself and could never fire — a
    confirmation fetched for one page would be stamped onto whatever now occupies the slot,
    carrying the wrong digest with it."""
    root = _score_with_sources(tmp_path, [
        _src("https://a/LICENSE", "a" * 64, ["license"]),
        _src("https://a/OLD", "b" * 64, ["source"]),
    ], recipe=_SOURCE_RECIPE)
    fake = lambda url, **kw: {"url": url, "http_status": 200,  # noqa: E731
                              "content_sha256": "a" * 64 if url.endswith("LICENSE") else "b" * 64}
    result = reverify.reverify_product(root, "p", date(2026, 9, 9), axes=("openness",), fetch=fake)
    assert result.stamped == ["openness"]

    # The citation at the confirmed position is replaced before the write lands.
    path = root / "sources/scores/p.yaml"
    data = yaml.safe_load(path.read_text())
    data["openness"]["sources"][1]["url"] = "https://a/NEW"
    path.write_text(yaml.safe_dump(data, sort_keys=False, width=100))

    before = path.read_text()
    with pytest.raises(ValueError, match="cites"):
        reverify.apply(root, "p", result, date(2026, 9, 9))
    # The refusal comes before the single write_text, and an earlier entry in the same
    # loop was already edited in memory, so the whole file has to be byte-identical —
    # not merely unstamped.
    assert path.read_text() == before


# --- The quoted fragments inside a `shows`, not the whole curator's sentence -----------
#
# `shows` is written as a sentence ABOUT the page with the verbatim material quoted inside
# it, so the whole-sentence test tests the curator's prose. Measured 2026-09-12 over the 25
# oldest products: 72 sources drifted, 0 skipped, 0 placeholder, whole-sentence confirmed 4.


_ATROPOS_SHOWS = (
    'Repo page carries the label "Public archive" and the banner "This repository was '
    'archived by the owner on Jul 4, 2026. It is now read-only." The rendered README says '
    '"Atropos is an environment microservice framework for async RL with LLMs." and its '
    'Navigating the Repo table lists "Core library containing base classes and utilities" '
    'and "Collection of ready-to-use RL environments"; installation is '
    '"pip install atroposlib".'
)


def _shows_case(tmp_path, shows, body_text, name="page.html"):
    # A fresh corpus root per call, so one test can run two cases over one tmp_path.
    root_dir = tmp_path / f"case-{name}"
    root_dir.mkdir()
    body_path = _body(root_dir, name, body_text)
    root = _score_with_sources(root_dir, [_src("https://a/LICENSE", "a" * 64, ["license"],
                                                shows=shows)], dims=("license",))
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "b" * 64,  # noqa: E731
                              "body_path": str(body_path)}
    return reverify.reverify_product(root, "p", date(2026, 9, 12), axes=("openness",), fetch=fake)


def test_every_quoted_fragment_present_confirms_a_sentence_that_never_occurs(tmp_path):
    """The shape this change exists for: the curator's sentence is nowhere on the page, and
    every piece of verbatim material quoted inside it is."""
    body = (
        "<h1>NousResearch/atropos</h1><span>Public archive</span>"
        "<div>This repository was archived by the owner on Jul 4, 2026. It is now read-only.</div>"
        "<p>Atropos is an environment microservice framework for async RL with LLMs.</p>"
        "<td>Core library containing base classes and utilities</td>"
        "<td>Collection of ready-to-use RL environments</td>"
        "<code>pip install atroposlib</code>"
    )
    result = _shows_case(tmp_path, _ATROPOS_SHOWS, body)
    assert result.stamped == ["openness"]
    assert result.reconfirmed_by_shows == [("openness", "https://a/LICENSE")]
    assert result.drifted == []


def test_a_partial_fragment_match_still_drifts(tmp_path):
    """The atropos shape that must NOT confirm. Two of the quoted fragments are on the page
    and the rest are gone; "at least one matched" is exactly the rubber stamp this leg
    exists to refuse."""
    body = (
        "<h1>NousResearch/atropos</h1><span>Public archive</span>"
        "<p>Atropos is an environment microservice framework for async RL with LLMs.</p>"
        "<p>The README has been rewritten and the tables are gone.</p>"
    )
    result = _shows_case(tmp_path, _ATROPOS_SHOWS, body)
    assert result.stamped == []
    assert result.drifted == [("openness", "https://a/LICENSE")]


def test_a_shows_that_quotes_nothing_is_unchanged(tmp_path):
    """No quoted fragment means no fragment path, so the whole-sentence test is the only
    one available. Saying less must not make a source easier to confirm."""
    absent = _shows_case(
        tmp_path, "the repo page still describes an archived public MIT project",
        "<p>An archived public MIT project, described in quite different words.</p>")
    assert absent.stamped == []
    assert absent.drifted == [("openness", "https://a/LICENSE")]

    present = _shows_case(
        tmp_path, "the repo page still describes an archived public MIT project",
        "<p>Preamble. the repo page still describes an archived public MIT project.</p>",
        name="present.html")
    assert present.stamped == ["openness"]
    assert present.reconfirmed_by_shows == [("openness", "https://a/LICENSE")]


def test_a_placeholder_shows_never_confirms_on_fragments_either(tmp_path):
    marker = next(iter(PLACEHOLDER_SHOWS))
    shows = f'{marker}: the page carries "Licensed under the Apache License, Version 2.0".'
    body = f"<p>{marker}</p><p>Licensed under the Apache License, Version 2.0</p>"
    result = _shows_case(tmp_path, shows, body)
    assert result.stamped == []
    assert result.drifted == [("openness", "https://a/LICENSE")]


def test_fragments_below_the_length_floor_do_not_earn_a_date(tmp_path):
    """A `shows` whose only quoted material is a JSON key and a license id would otherwise
    confirm against any GitHub API response ever served."""
    shows = 'Repository JSON reads "license": "MIT" and "private": false.'
    body = '{"license": "MIT", "private": false, "name": "something else entirely"}'
    assert all(len(f) < reverify.MIN_FRAGMENT_CHARS
               for f in reverify._shows_fragments(shows)), "the fixture must stay short"
    result = _shows_case(tmp_path, shows, body)
    assert result.stamped == []
    assert result.drifted == [("openness", "https://a/LICENSE")]


def test_the_atropos_api_citation_does_not_confirm_on_json_key_names(tmp_path):
    """The measured counter-example, and the reason `atropos` still drifts on 2026-09-12.

    Every fragment quoted inside this `shows` does occur in the fresh response — they are
    the keys and values of a GitHub repository payload, and they occur in every such
    payload ever served. None of them reaches the length floor, so there is nothing here
    that could earn a date, and the axis is left alone."""
    shows = ('Repository JSON: "private": false, "visibility": "public", "archived": true, '
             '"disabled": false, "spdx_id": "MIT", "pushed_at": "2026-07-04T17:39:01Z", '
             '"open_issues_count": 0, default_branch main, created 2025-04-29.')
    body = ('{"private": false, "visibility": "public", "archived": true, "disabled": false, '
            '"spdx_id": "MIT", "pushed_at": "2026-07-04T17:39:01Z", "open_issues_count": 0}')
    fragments = reverify._shows_fragments(shows)
    assert len(fragments) == 10 and all(f in " ".join(body.split()) for f in fragments), (
        "every fragment is on the page; the floor is the only thing refusing this")
    assert max(len(f) for f in fragments) < reverify.MIN_FRAGMENT_CHARS
    result = _shows_case(tmp_path, shows, body)
    assert result.stamped == []
    assert result.drifted == [("openness", "https://a/LICENSE")]


def test_a_short_fragment_still_has_to_be_present(tmp_path):
    """Too short to earn the date is not the same as ignored. The long fragment is on the
    page; the short one it is quoted beside is not."""
    shows = ('The model card says "Released under the Apache 2.0 License." '
             'and the header reads "MIT".')
    body = "<p>Released under the Apache 2.0 License.</p>"
    result = _shows_case(tmp_path, shows, body)
    assert result.stamped == []
    assert result.drifted == [("openness", "https://a/LICENSE")]


def test_curly_quotes_delimit_a_fragment(tmp_path):
    shows = "The pricing page says “Comes bundled with your subscription” today."
    body = "<li>Comes bundled with your subscription</li>"
    assert reverify._shows_fragments(shows) == ["Comes bundled with your subscription"]
    result = _shows_case(tmp_path, shows, body)
    assert result.stamped == ["openness"]
    assert result.reconfirmed_by_shows == [("openness", "https://a/LICENSE")]


def test_a_regex_metacharacter_in_a_fragment_is_matched_literally(tmp_path):
    """`.*` and the brackets are text. Compiled as a pattern the fragment would match
    almost anything; as a substring it matches only itself."""
    shows = ('The pyproject line reads '
             '"license = {text = \'MIT\'}  # (.*|[a-z]+) is not a pattern here" verbatim.')
    assert reverify._shows_fragments(shows) == [
        "license = {text = 'MIT'} # (.*|[a-z]+) is not a pattern here"]
    hit = _shows_case(
        tmp_path, shows,
        "<pre>license = {text = 'MIT'}  # (.*|[a-z]+) is not a pattern here</pre>")
    assert hit.stamped == ["openness"]
    miss = _shows_case(tmp_path, shows,
                       "<pre>anything at all, which a compiled pattern would match</pre>",
                       name="miss.html")
    assert miss.stamped == []
    assert miss.drifted == [("openness", "https://a/LICENSE")]


def test_an_unbalanced_quote_refuses_the_fragment_path(tmp_path):
    """The dangling claim is the one that matters, and it cannot be read out of the
    sentence. Pairing off what is left and confirming on that would re-date this source
    against a page carrying no archive banner at all — a partial match reached through a
    typo. So the fragment path declines and the source goes to the agent leg."""
    shows = ('The README still opens "A composable training library for large models" '
             'and the banner reads "Archived')
    assert reverify._shows_fragments(shows) is None
    result = _shows_case(
        tmp_path, shows, "<p>A composable training library for large models</p>")
    assert result.stamped == []
    assert result.drifted == [("openness", "https://a/LICENSE")]


def test_an_unbalanced_quote_still_confirms_on_the_whole_sentence(tmp_path):
    """Refusing the fragment path is not refusing the source. If the curator's sentence
    does occur verbatim, the original test fires exactly as it did before."""
    shows = ('The README still opens "A composable training library for large models" '
             'and the banner reads "Archived')
    result = _shows_case(tmp_path, shows, f"<p>Preamble. {shows}</p>")
    assert result.stamped == ["openness"]
    assert result.reconfirmed_by_shows == [("openness", "https://a/LICENSE")]


def test_a_url_inside_a_fragment_is_just_text(tmp_path):
    shows = ('The notice points at "https://example.org/license?v=2&t=1 (see terms)" '
             'for the full text.')
    assert reverify._shows_fragments(shows) == [
        "https://example.org/license?v=2&t=1 (see terms)"]
    result = _shows_case(
        tmp_path, shows,
        "<a>https://example.org/license?v=2&amp;t=1 (see terms)</a>")
    assert result.stamped == ["openness"], "the body is unescaped before matching"


def test_fragments_are_matched_after_the_same_whitespace_collapse(tmp_path):
    shows = 'The page carries "Deploy leading open source tools and AI models with confidence".'
    body = ("<p>Deploy leading open source\n   tools and AI models\twith confidence</p>")
    result = _shows_case(tmp_path, shows, body)
    assert result.stamped == ["openness"]

# ---------------------------------------------------------------------------
# --axes: the #445 limit, enforced rather than documented
# ---------------------------------------------------------------------------


def test_adoption_is_refused_and_capability_is_allowed_into_its_lane():
    """#445 limits machine re-dating to openness, and until it was enforced that limit lived only
    in prose and in how the workflow happened to invoke the tool. R-2026-12-13-a admits capability
    at the flag; which capability axes may be dated is `capability_abstention`'s, per axis."""
    msg = reverify.axes_refusal(("adoption",))
    assert msg and "limited to openness and capability" in msg and "#445" in msg
    assert reverify.axes_refusal(("openness", "adoption"))
    assert reverify.axes_refusal(("capability",)) is None
    assert reverify.axes_refusal(("openness", "capability")) is None


def test_an_axis_that_is_not_an_axis_is_refused():
    """A typo used to plan nothing and report a clean run over zero dimensions, which reads as
    success. It is now a refusal that names the known axes."""
    msg = reverify.axes_refusal(("opennes",))
    assert msg and "not an axis" in msg and "openness" in msg


def test_an_empty_axes_list_is_refused():
    assert reverify.axes_refusal(())


def test_openness_alone_is_allowed():
    assert reverify.axes_refusal(("openness",)) is None


def test_main_exits_two_on_a_refused_axis(capsys):
    assert reverify.main(["--axes", "adoption", "--dry-run", "--limit", "1"]) == 2
    assert "limited to openness and capability" in capsys.readouterr().err

def test_reverify_product_refuses_a_policy_breaking_axis(tmp_path):
    """The CLI guard protects main() only. A library caller reaching reverify_product directly
    would otherwise obtain a stamped adoption result and hand it to apply()."""
    import pytest

    with pytest.raises(ValueError, match="limited to openness and capability"):
        reverify.reverify_product(tmp_path, "anything", date(2026, 9, 12), axes=("adoption",))


def test_apply_refuses_to_write_a_date_for_a_policy_breaking_axis(tmp_path):
    """`apply` is the function that writes `last_verified`, so the check binds to the write.
    A result assembled by any other route still cannot reach the field."""
    import pytest

    result = reverify.ProductResult(slug="p")
    result.stamped = ["adoption"]
    with pytest.raises(ValueError, match="limited to openness and capability"):
        reverify.apply(tmp_path, "p", result, date(2026, 9, 12))


def test_apply_writes_nothing_and_raises_nothing_for_an_empty_result(tmp_path):
    """An empty stamped list is the ordinary no-confirmation outcome, not a policy breach."""
    path = tmp_path / "sources" / "scores"
    path.mkdir(parents=True)
    (path / "p.yaml").write_text("product: p\n")
    reverify.apply(tmp_path, "p", reverify.ProductResult(slug="p"), date(2026, 9, 12))
    assert (path / "p.yaml").read_text() == "product: p\n"


def test_the_unknown_axis_message_says_which_axis_may_be_re_dated():
    """Listing the known axes without saying which may be re-dated invites a second rejected
    attempt."""
    msg = reverify.axes_refusal(("opennes",))
    assert "only openness and capability" in msg



def test_adoption_cannot_be_re_dated_by_a_re_fetch_on_any_route(tmp_path):
    """Adoption's date has an owner, and it is not this tool.

    `build/adoption_freshness.py` earns the date by re-measuring the band from a warehouse
    observation. What this tool would offer instead is an unchanged counts endpoint, which shows
    that a page still renders rather than that a figure is still current. Two writers on one
    field with two different standards of proof is the state being refused, so every route into
    the write refuses adoption by name: the flag, the planner, and the writer.
    """
    import pytest

    assert "adoption" not in reverify.MACHINE_REDATABLE_AXES
    assert "limited to openness" in (reverify.axes_refusal(("adoption",)) or "")
    assert reverify.main(["--axes", "adoption", "--dry-run", "--limit", "1"]) == 2
    with pytest.raises(ValueError, match="limited to openness"):
        reverify.reverify_product(tmp_path, "anything", date(2026, 9, 12), axes=("adoption",))

    scores = tmp_path / "sources" / "scores"
    scores.mkdir(parents=True)
    before = yaml.safe_dump({"product": "p", "adoption": {"level": 3, "sources": []}})
    (scores / "p.yaml").write_text(before)
    result = reverify.ProductResult(slug="p")
    result.stamped = ["adoption"]
    with pytest.raises(ValueError, match="limited to openness"):
        reverify.apply(tmp_path, "p", result, date(2026, 9, 12))
    assert (scores / "p.yaml").read_text() == before


# --- the three outcomes a source can have, kept apart in the report and the PR description ---------


def test_an_unchanged_source_and_a_verified_one_are_recorded_apart(tmp_path):
    root = _score_with_sources(tmp_path, [
        _src("https://a/LICENSE", "a" * 64, ["license"], shows="Apache License, Version 2.0"),
        _src("https://a/README", "b" * 64, ["source"]),
    ], recipe=_SOURCE_RECIPE)
    body = tmp_path / "LICENSE.body"
    body.write_text("Apache License, Version 2.0, with a new footer")

    def fake(url, **kw):
        if url.endswith("LICENSE"):
            return {"url": url, "http_status": 200, "content_sha256": "c" * 64, "body_path": str(body)}
        return {"url": url, "http_status": 200, "content_sha256": "b" * 64}

    result = reverify.reverify_product(root, "p", date(2026, 9, 3), axes=("openness",), fetch=fake)
    assert result.stamped == ["openness"]
    assert result.unchanged == [("openness", "https://a/README")]
    assert result.reconfirmed_by_shows == [("openness", "https://a/LICENSE")]


def _report_product(**kw):
    base = {"slug": "p", "stamped": [], "drifted": [], "refuted": [], "transient": [], "skipped": [],
            "unchanged": [], "reconfirmed_by_shows": [], "reconfirmed_by_spdx": []}
    return {**base, **kw}


def test_outcome_counts_separate_what_was_re_dated_from_what_was_only_read():
    stamped = _report_product(stamped=["openness"], unchanged=[["openness", "u1"]],
                              reconfirmed_by_shows=[["openness", "u2"]], reconfirmed_by_spdx=[["openness", "u3"]])
    assert reverify.outcome_counts(stamped) == {
        "unchanged": 1, "verified": 2, "unresolved": 0, "redated_unchanged": 1, "redated_verified": 2}
    held = _report_product(unchanged=[["openness", "u1"]], reconfirmed_by_shows=[["openness", "u2"]],
                           drifted=[["openness", "u3"]], transient=[["openness", "u4"]],
                           refuted=[["openness", "u5", "MIT", "GPL-3.0"]])
    assert reverify.outcome_counts(held) == {
        "unchanged": 1, "verified": 1, "unresolved": 3, "redated_unchanged": 0, "redated_verified": 0}


def test_the_summary_counts_claim_checks_apart_from_distinct_sources():
    # One source cited for three claims on one stamped axis, and a second source for one claim:
    # four checks, two sources. The #1197 body read "32 source(s)" for 32 checks on 17 sources.
    report = {"products": [_report_product(
        slug="a", stamped=["openness"],
        unchanged=[["openness", "u1"], ["openness", "u1"], ["openness", "u1"]],
        reconfirmed_by_shows=[["openness", "u2"]])]}
    text = reverify.summary_markdown(report)
    assert "1 product(s) re-dated, on 4 claim check(s) across 2 source(s)" in text
    assert reverify.redated_sources(report["products"][0]) == {"u1", "u2"}


def test_a_page_two_products_cite_is_one_source():
    report = {"products": [
        _report_product(slug="a", stamped=["openness"], unchanged=[["openness", "shared"]]),
        _report_product(slug="b", stamped=["openness"], unchanged=[["openness", "shared"], ["openness", "u2"]]),
    ]}
    assert "2 product(s) re-dated, on 3 claim check(s) across 2 source(s)" in reverify.summary_markdown(report)


def test_a_source_confirmed_on_a_held_axis_is_not_a_re_dated_source():
    held = _report_product(slug="a", unchanged=[["openness", "u1"]])
    assert reverify.redated_sources(held) == set()


def test_the_summary_never_calls_a_changed_source_unchanged():
    report = {"products": [
        _report_product(slug="a", stamped=["openness"], unchanged=[["openness", "u1"]],
                        reconfirmed_by_shows=[["openness", "u2"]]),
        _report_product(slug="b", drifted=[["openness", "u3"]], unchanged=[["openness", "u4"]]),
    ]}
    text = reverify.summary_markdown(report)
    assert "1 product(s) re-dated, on 2 claim check(s) across 2 source(s)" in text
    assert "**1 unchanged.**" in text and "**1 changed, claim verified.**" in text
    assert "**1 check(s) unresolved**" in text
    assert "A further 1 unchanged and 0 verified check(s)" in text
    assert "byte-identical" not in text
    assert "a" + " " * 31 + " stamped=['openness'] unchanged=1 verified=1 drifted=0" in text


def test_summarize_prints_a_saved_report_and_fetches_nothing(tmp_path, capsys):
    saved = tmp_path / "report.json"
    saved.write_text(json.dumps({"products": [_report_product(slug="a", stamped=["openness"],
                                                              unchanged=[["openness", "u1"]])]}))
    assert reverify.main(["--summarize", str(saved)], root=tmp_path) == 0
    assert "1 product(s) re-dated, on 1 claim check(s) across 1 source(s)" in capsys.readouterr().out


# --- weights and availability, read from the Hub record the source cites -----------------

_MODEL_URL = "https://huggingface.co/api/models/o/m"
_DATASET_URL = "https://huggingface.co/api/datasets/o/d"
_WEIGHTS = [{"rfilename": "config.json"}, {"rfilename": "tokenizer.json"},
            {"rfilename": "model-00001-of-00002.safetensors"}, {"rfilename": "model-00002-of-00002.safetensors"}]
_DATA = [{"rfilename": "README.md"}, {"rfilename": "data/train-00000-of-00001.parquet"}]


def _record(repo="o/m", gated=False, private=False, disabled=False, siblings=_WEIGHTS, **extra):
    record = {"id": repo, "gated": gated, "private": private, "disabled": disabled, "siblings": siblings}
    record.update(extra)
    return record


def _fetched(tmp_path, payload, status=200, name="record.json"):
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return {"http_status": status, "content_sha256": "b" * 64, "body_path": str(_body(tmp_path, name, text))}


def _weights(tmp_path, payload, text="", value="open", url=_MODEL_URL, status=200):
    return reverify._hub_access_verdict("weights", url, _fetched(tmp_path, payload, status), "weights", value, text)


def _availability(tmp_path, payload, value, key="access", text="", url=_DATASET_URL):
    return reverify._hub_access_verdict("availability", url, _fetched(tmp_path, payload), key, value, text)


def test_ungated_weights_confirm_an_open_weights_claim_that_says_ungated(tmp_path):
    assert _weights(tmp_path, _record(), text='Hub record: "gated": false, safetensors shards')[0] == reverify.CONFIRMS


def test_a_gate_satisfies_open_weights_when_the_record_names_no_gate(tmp_path):
    """The model ladders read a gate as friction, not a cap: `weights: open` holds behind one."""
    assert _weights(tmp_path, _record(gated="manual"))[0] == reverify.CONFIRMS


@pytest.mark.parametrize("text, gated, expected", [
    ("weights download ungated", "manual", reverify.DISAGREES),
    ('Hub record: gated "manual"', False, reverify.DISAGREES),
    ("gating as auto", "auto", reverify.CONFIRMS),
    ("gated is manual and private is false", "manual", reverify.CONFIRMS),
])
def test_a_gate_the_record_names_narrows_the_claim(tmp_path, text, gated, expected):
    verdict, found = _weights(tmp_path, _record(gated=gated), text=text)
    assert verdict == expected
    assert (found != "") == (expected == reverify.DISAGREES)


def test_words_naming_two_gate_states_abstain(tmp_path):
    """`gated false ... searched for gated manual: none` names both; the record is ambiguous."""
    text = "gated false and private false. Searched the record for gated manual: none."
    assert _weights(tmp_path, _record(), text=text) == (reverify.ABSTAINS, "")


@pytest.mark.parametrize("siblings, found", [
    ([{"rfilename": "adapter_config.json"}, {"rfilename": "adapter_model.safetensors"}], "only adapters"),
    ([{"rfilename": "config.json"}, {"rfilename": "tokenizer.model"}, {"rfilename": "training_args.bin"},
      {"rfilename": "tokenizer.bin"}, {"rfilename": "README.md"}], "no weight files"),
    ([{"rfilename": "model.safetensors", "size": 135}], "no weight files"),
    ([], "no weight files"),
])
def test_a_file_list_without_real_weights_disagrees(tmp_path, siblings, found):
    verdict, why = _weights(tmp_path, _record(siblings=siblings))
    assert verdict == reverify.DISAGREES
    assert found in why


_ORBAX_METADATA = [{"rfilename": "README.md"}, {"rfilename": "_CHECKPOINT_METADATA"}, {"rfilename": "_METADATA"},
                   {"rfilename": "manifest.ocdbt"}, {"rfilename": "ocdbt.process_0/manifest.ocdbt"}]


def test_an_orbax_checkpoint_counts_as_weights_by_its_data_shards(tmp_path):
    """The alphagenome shape: no file suffix any PyTorch format uses, and real weights."""
    siblings = _ORBAX_METADATA + [{"rfilename": "ocdbt.process_0/d/41569d1134215cd16b582168403f7509"}]
    assert _weights(tmp_path, _record(gated="auto", siblings=siblings), text='"gated":"auto"')[0] == reverify.CONFIRMS


@pytest.mark.parametrize("siblings", [
    _ORBAX_METADATA,
    [{"rfilename": "README.md"}, {"rfilename": "checkpoint"}, {"rfilename": "model.ckpt.index"}],
    [{"rfilename": "saved_model.pb"}, {"rfilename": "fingerprint.pb"}, {"rfilename": "variables/variables.index"}],
])
def test_checkpoint_metadata_alone_does_not_confirm_weights(tmp_path, siblings):
    """Metadata says a checkpoint was written, not that its parameters are in the repository.
    Without the data shards beside it the check neither confirms nor asserts absence."""
    assert _weights(tmp_path, _record(siblings=siblings)) == (reverify.ABSTAINS, "")


def test_a_tensorflow_checkpoint_counts_as_weights_by_its_data_shard(tmp_path):
    siblings = [{"rfilename": "checkpoint"}, {"rfilename": "model.ckpt.index"},
                {"rfilename": "model.ckpt.data-00000-of-00001"}]
    assert _weights(tmp_path, _record(siblings=siblings))[0] == reverify.CONFIRMS


def test_a_file_of_unknown_kind_beside_no_recognized_weights_abstains(tmp_path):
    """No weight file is recognized, but a file of a kind the check does not know might be one,
    so the record is not read as weightless."""
    siblings = [{"rfilename": "README.md"}, {"rfilename": "config.json"}, {"rfilename": "model.baseline"}]
    assert _weights(tmp_path, _record(siblings=siblings)) == (reverify.ABSTAINS, "")


def test_a_safetensors_header_of_zero_parameters_is_a_placeholder(tmp_path):
    payload = _record(siblings=[{"rfilename": "model.safetensors"}], safetensors={"total": 0})
    assert _weights(tmp_path, payload)[0] == reverify.DISAGREES


@pytest.mark.parametrize("name", ["onnx/model.onnx", "unet/diffusion_pytorch_model.safetensors",
                                  "model-q4_k_m.gguf", "sam3.pt", "pytorch_model.bin"])
def test_weight_formats_beyond_safetensors_count(tmp_path, name):
    assert _weights(tmp_path, _record(siblings=[{"rfilename": name}]))[0] == reverify.CONFIRMS


@pytest.mark.parametrize("payload, shown", [
    (_record(private=True), "private"),
    (_record(disabled=True), "disabled"),
])
def test_a_private_or_disabled_repository_disagrees(tmp_path, payload, shown):
    verdict, found = _weights(tmp_path, payload)
    assert verdict == reverify.DISAGREES
    assert shown in found


@pytest.mark.parametrize("payload, url, status", [
    # An `expand[]=` query returns only what it names: no visibility, no file list.
    ({"id": "o/m", "gated": False, "cardData": {}}, _MODEL_URL + "?expand[]=gated&expand[]=cardData", 200),
    # A renamed repository redirects to a record for another id.
    (_record(repo="new-org/m"), _MODEL_URL, 200),
    # A record that does not say whether the file list is complete.
    ({"id": "o/m", "gated": False, "private": False, "disabled": False}, _MODEL_URL, 200),
    # An unknown gate value.
    (_record(gated=True), _MODEL_URL, 200),
    # A listing is many artifacts.
    ([_record()], "https://huggingface.co/api/models?author=o&limit=100", 200),
    # An error body, a failed fetch, a body that is not JSON.
    ({"error": "Repository not found"}, _MODEL_URL, 401),
    (_record(), _MODEL_URL, 500),
    ("<html>bot wall</html>", _MODEL_URL, 200),
])
def test_an_incomplete_or_failed_observation_abstains(tmp_path, payload, url, status):
    assert _weights(tmp_path, payload, url=url, status=status) == (reverify.ABSTAINS, "")


@pytest.mark.parametrize("value", ["closed", "pending", "adapter-open", True])
def test_weights_values_other_than_open_are_not_read(tmp_path, value):
    assert _weights(tmp_path, _record(), value=value) == (reverify.ABSTAINS, "")


@pytest.mark.parametrize("key, value, gated, expected", [
    ("access", "public", False, reverify.CONFIRMS),
    ("gated", "false", False, reverify.CONFIRMS),
    ("ungated", "yes", False, reverify.CONFIRMS),
    ("data", "downloadable", False, reverify.CONFIRMS),
    ("access", "auto", "auto", reverify.CONFIRMS),
    ("access", "manual", "manual", reverify.CONFIRMS),
    ("gated", "terms-acceptance+contact-info", "auto", reverify.CONFIRMS),
    ("access", "HF-gated", "manual", reverify.CONFIRMS),
    ("access", "public", "auto", reverify.DISAGREES),
    ("access", "auto", "manual", reverify.DISAGREES),
    ("access", "manual", False, reverify.DISAGREES),
    # `yes` means open only as `ungated: yes`, and `false` only as `gated: false`.
    ("gated", "yes", False, reverify.ABSTAINS),
    ("ungated", "false", False, reverify.ABSTAINS),
    ("access", "internal-only", False, reverify.ABSTAINS),
])
def test_a_dataset_availability_value_names_the_access_it_claims(tmp_path, key, value, gated, expected):
    payload = _record(repo="o/d", gated=gated, siblings=_DATA)
    assert _availability(tmp_path, payload, value, key=key)[0] == expected


def test_a_gate_a_dataset_record_names_narrows_a_generic_gated_value(tmp_path):
    """`HF-gated` allows either mechanism; a `shows` that says "gating as auto" pins it."""
    payload = _record(repo="o/d", gated="manual", siblings=_DATA)
    assert _availability(tmp_path, payload, "HF-gated", text="reports gating as auto")[0] == reverify.DISAGREES


@pytest.mark.parametrize("siblings", [
    [{"rfilename": "README.md"}, {"rfilename": ".gitattributes"}],
    [{"rfilename": "README.md"}, {"rfilename": "d.py"}],
    [{"rfilename": "README.md"}, {"rfilename": "images/0001.png"}, {"rfilename": "dataset_infos.json"}],
])
def test_a_dataset_without_data_files_abstains(tmp_path, siblings):
    """The corpus may be hosted elsewhere, behind a loading script or a link in the card."""
    payload = _record(repo="o/d", siblings=siblings)
    assert _availability(tmp_path, payload, "public") == (reverify.ABSTAINS, "")


def _hub_product(tmp_path, record, shows, detail="checkpoints download from the Hub", digest="b" * 64,
                 with_body=True):
    recipe = {"openness": {"dimensions": {"weights": {"reads": ["weights"]}}}}
    root = _score_with_sources(tmp_path, [_src(_MODEL_URL, "a" * 64, ["weights"], shows=shows),
                                          _src("https://a/LICENSE", "c" * 64, ["license"])],
                               dims=("license",), recipe=recipe)
    path = root / "sources" / "scores" / "p.yaml"
    data = yaml.safe_load(path.read_text())
    data["openness"]["components"] = {"weights": {"value": "open", "detail": detail},
                                      "license": {"value": "Apache-2.0"}}
    sources = data["openness"].pop("sources")
    data["openness"]["sources"] = sources
    path.write_text(yaml.safe_dump(data, sort_keys=False, width=100))
    body = _body(tmp_path, "record.json", json.dumps(record))

    def fake(url, **kw):
        if url == _MODEL_URL:
            got = {"url": url, "http_status": 200, "content_sha256": digest}
            if with_body:
                got["body_path"] = str(body)
            return got
        return {"url": url, "http_status": 200, "content_sha256": "c" * 64}
    return reverify.reverify_product(root, "p", date(2026, 12, 11), axes=("openness",), fetch=fake)


def test_a_confirmed_hub_claim_re_dates_the_axis(tmp_path):
    result = _hub_product(tmp_path, _record(), shows='Hub record: "gated": false')
    assert result.stamped == ["openness"]
    assert result.reconfirmed_by_record == [("openness", _MODEL_URL)]
    counts = reverify.outcome_counts({
        "stamped": result.stamped, "drifted": result.drifted, "transient": result.transient,
        "unchanged": result.unchanged, "reconfirmed_by_record": result.reconfirmed_by_record})
    assert (counts["verified"], counts["redated_verified"]) == (1, 1)


def test_a_disagreeing_hub_record_is_drift_the_shows_match_cannot_rescue(tmp_path):
    """The shard name the curator quoted is still in the body, and the repository is now
    behind a manual gate the record says is not there. A surviving quote is not evidence."""
    shows = 'ungated; the file list carries "model-00001-of-00002.safetensors"'
    result = _hub_product(tmp_path, _record(gated="manual"), shows=shows)
    assert result.stamped == []
    assert result.reconfirmed_by_shows == []
    assert result.drifted == [("openness", _MODEL_URL)]
    assert [(dim, "manual" in found) for _a, _u, dim, found in result.disagreed] == [("weights", True)]


def test_an_abstaining_hub_record_still_reaches_the_shows_match(tmp_path):
    shows = 'the file list carries "model-00001-of-00002.safetensors"'
    record = {"id": "o/m", "gated": False, "siblings": _WEIGHTS}  # no visibility fields
    result = _hub_product(tmp_path, record, shows=shows)
    assert result.reconfirmed_by_record == []
    assert result.reconfirmed_by_shows == [("openness", _MODEL_URL)]
    assert result.stamped == ["openness"]


# --- an identical digest does not bypass a known structured contradiction -----------------

def test_an_unchanged_record_that_contradicts_its_claim_is_not_re_dated(tmp_path):
    """The body is byte-identical to the recorded one, and it already showed a manual gate the
    record says is not there. Byte identity would re-affirm the contradiction, so the record's
    fields are read on the unchanged body too, and the disagreement holds the axis back."""
    result = _hub_product(tmp_path, _record(gated="manual"), shows='Hub record: "gated": false', digest="a" * 64)
    assert ("openness", _MODEL_URL) not in result.unchanged
    assert result.stamped == []
    assert result.drifted == [("openness", _MODEL_URL)]
    assert [dim for _a, _u, dim, _f in result.disagreed] == ["weights"]


def test_an_unchanged_adapter_only_record_is_not_re_dated_as_open_weights(tmp_path):
    adapter = [{"rfilename": "adapter_config.json"}, {"rfilename": "adapter_model.safetensors"}]
    result = _hub_product(tmp_path, _record(siblings=adapter), shows="Hub record", digest="a" * 64)
    assert result.stamped == []
    assert [found for _a, _u, _d, found in result.disagreed] == ["file list holds only adapters"]


def test_an_unchanged_record_that_agrees_still_confirms_as_unchanged(tmp_path):
    result = _hub_product(tmp_path, _record(), shows='Hub record: "gated": false', digest="a" * 64)
    assert ("openness", _MODEL_URL) in result.unchanged
    assert result.reconfirmed_by_record == []
    assert result.stamped == ["openness"]


def test_an_unchanged_record_with_no_saved_body_stays_unchanged(tmp_path):
    """Without a body there is nothing to read, so the check abstains and byte identity stands,
    exactly as before the check existed."""
    result = _hub_product(tmp_path, _record(gated="manual"), shows='"gated": false', digest="a" * 64,
                          with_body=False)
    assert ("openness", _MODEL_URL) in result.unchanged
    assert result.stamped == ["openness"]


# --- a record cited for its absence of weights --------------------------------------------

_CONFIG_ONLY = [{"rfilename": "README.md"}, {"rfilename": "config.json"}, {"rfilename": "tokenizer.json"}]


@pytest.mark.parametrize("shows, siblings", [
    ("tokenizer and config only, no weight file.", _CONFIG_ONLY),
    ("the repository holds no weights; the tier is API-only", _CONFIG_ONLY),
    ("ships only a LoRA adapter", [{"rfilename": "adapter_config.json"}, {"rfilename": "adapter_model.safetensors"}]),
])
def test_a_record_cited_for_holding_no_weights_does_not_disagree(tmp_path, shows, siblings):
    """A product cites an API-only tier's tokenizer-and-config record to show that tier ships no
    weights, under `weights`, beside an open checkpoint's record that ships them. The file list says
    what the citation says, so it is not a contradiction of `weights: open`."""
    payload = _fetched(tmp_path, _record(siblings=siblings))
    verdict = reverify._hub_access_verdict("weights", _MODEL_URL, payload, "weights", "open", shows, shows=shows)
    assert verdict == (reverify.ABSTAINS, "")


def test_a_record_cited_for_holding_no_weights_does_not_confirm_once_weights_appear(tmp_path):
    """The citation backs a SKU's absence, not the product's weights, so weights arriving there
    leave the reading for a person rather than re-dating it."""
    shows = "tokenizer and config only, no weight file."
    payload = _fetched(tmp_path, _record())
    verdict = reverify._hub_access_verdict("weights", _MODEL_URL, payload, "weights", "open", shows, shows=shows)
    assert verdict == (reverify.ABSTAINS, "")


def test_naming_an_adapter_file_is_not_an_assertion_that_weights_are_absent(tmp_path):
    """The CoPE shape: the curator quoted "adapter_model.safetensors" while recording open weights."""
    shows = 'lists the file "adapter_model.safetensors" among its siblings'
    adapter = [{"rfilename": "adapter_config.json"}, {"rfilename": "adapter_model.safetensors"}]
    payload = _fetched(tmp_path, _record(siblings=adapter))
    verdict, found = reverify._hub_access_verdict("weights", _MODEL_URL, payload, "weights", "open", shows,
                                                  shows=shows)
    assert (verdict, found) == (reverify.DISAGREES, "file list holds only adapters")


def test_an_unchanged_record_cited_for_holding_no_weights_stays_unchanged(tmp_path):
    """Byte-identical, and showing exactly the absence its citation records: not drift."""
    result = _hub_product(tmp_path, _record(siblings=_CONFIG_ONLY),
                          shows="tokenizer and config only, no weight file.", digest="a" * 64)
    assert ("openness", _MODEL_URL) in result.unchanged
    assert result.disagreed == []
    assert result.stamped == ["openness"]


def test_the_absence_rule_reads_the_source_not_the_component_detail(tmp_path):
    """A component detail that mentions another SKU's missing weights does not excuse this
    record's: only the source's own `shows` says what this record was cited for."""
    result = _hub_product(tmp_path, _record(siblings=_CONFIG_ONLY), shows='Hub record: "gated": false',
                          detail="the API-only tiers ship no weights", digest="a" * 64)
    assert result.stamped == []
    assert [found for _a, _u, _d, found in result.disagreed] == ["file list holds no weight files"]


# --- the claims the platform producer reads, per source --------------------------------------

_WEIGHTS_RECIPE = {"openness": {"dimensions": {"weights": {"reads": ["weights"]},
                                               "source": {"reads": ["source"]}}}}


def test_license_match_lists_the_ids_the_license_check_reads_as_the_recorded_one():
    match = source_claims.license_match("Apache-2.0")
    assert "apache-2.0" in match
    # Every id it lists must be one `normalize_license` folds onto the recorded name, so the
    # producer can test membership without a copy of the alias table.
    from build.check_rubric import normalize_license
    assert all(normalize_license(m).lower() == "apache-2.0" for m in match)
    assert match == sorted(match)


@pytest.mark.parametrize("recorded", ["", "Apache-2.0 + Llama-3.1-Community"])
def test_license_match_is_none_where_the_license_check_abstains(recorded):
    assert source_claims.license_match(recorded) is None


# A Hub slug reads through the `huggingface:` alias group, as the sweep's license rows read it.
# Measured 2026-12-11: without it, `llama2` and `llama3.1` refuted three records on two products
# (aegis-guard, llama-guard) whose recorded license they name.
@pytest.mark.parametrize("url,payload,recorded,expected", [
    ("https://huggingface.co/api/models/meta-llama/Llama-Guard-3-8B", {"cardData": {"license": "llama3.1"}},
     "Llama-3.1-Community(NOT OSI, >700M-MAU restriction)", reverify.CONFIRMS),
    ("https://huggingface.co/api/models/meta-llama/LlamaGuard-7b", {"cardData": {"license": "llama2"}},
     "Llama-2-Community(NOT OSI)", reverify.CONFIRMS),
    ("https://huggingface.co/api/models/o/m", {"license": "llama3.1"}, "Llama-3.1-Community-License", reverify.CONFIRMS),
    ("https://huggingface.co/api/datasets/o/d", {"cardData": {"license": "odc-by"}}, "ODC-By-1.0", reverify.CONFIRMS),
    # A different license is still a refutation.
    ("https://huggingface.co/api/models/o/m", {"cardData": {"license": "llama3.1"}}, "Llama-2-Community",
     reverify.REFUTES),
    # GitHub serves SPDX ids and does not read the Hub's group.
    ("https://api.github.com/repos/o/r/license", {"license": {"spdx_id": "llama3.1"}}, "Llama-3.1-Community",
     reverify.REFUTES),
])
def test_a_hub_license_slug_reads_through_the_hub_alias_group(tmp_path, url, payload, recorded, expected):
    verdict, _found = reverify._spdx_verdict(url, _fetched(tmp_path, payload), recorded)
    assert verdict == expected


def test_license_match_lists_the_hub_slugs_only_for_a_hub_source():
    assert "llama3.1" in source_claims.license_match("Llama-3.1-Community", hub=True)
    assert "llama3.1" not in source_claims.license_match("Llama-3.1-Community")
    assert source_claims.license_match("Apache-2.0", hub=True) == ["apache-2.0"]


def test_the_hub_comparison_is_the_license_rows_comparison():
    """`canonical_license(x, hub=True)` and `license_rows.canonical(x, <Hub source>)` read one
    alias declaration two ways; over every alias key and canonical name they agree."""
    from build import license_rows
    from build.check_rubric import hub_license_aliases, recorded_license_aliases
    names = (set(hub_license_aliases()) | set(hub_license_aliases().values())
             | set(recorded_license_aliases()) | set(recorded_license_aliases().values()))
    for name in sorted(names):
        assert source_claims.canonical_license(name, True) == license_rows.canonical(name, license_rows.HF_MODEL)
        assert source_claims.canonical_license(name, False) == license_rows.canonical(name, license_rows.GITHUB)


def test_a_hub_sources_export_carries_the_hub_slugs(tmp_path):
    root = _score_with_sources(tmp_path, [
        _src("https://huggingface.co/api/models/o/m", "a" * 64, ["license"]),
        _src("https://api.github.com/repos/o/r/license", "b" * 64, ["license"]),
    ], dims=("license",))
    path = root / "sources" / "scores" / "p.yaml"
    score = yaml.safe_load(path.read_text())
    score["openness"]["components"]["license"] = {"value": "Llama-3.1-Community"}
    hub, github = source_claims.openness_source_claims(root, "p", score)
    assert "llama3.1" in hub[0]["license_match"]
    assert "llama3.1" not in github[0]["license_match"]


def test_source_claims_carry_the_claim_each_source_is_checked_for(tmp_path):
    root = _score_with_sources(tmp_path, [
        _src("https://huggingface.co/api/models/o/m", "a" * 64, ["weights", "license"]),
        _src("https://o.test/README", "b" * 64, ["source"]),
        _src("https://o.test/blog", "c" * 64, ["paper"]),
    ], dims=("license", "weights", "source"), recipe=_WEIGHTS_RECIPE)
    path = root / "sources" / "scores" / "p.yaml"
    score = yaml.safe_load(path.read_text())
    score["openness"]["components"]["license"] = {"value": "Apache-2.0"}
    score["openness"]["components"]["weights"] = {"value": "open", "detail": "ungated safetensors"}
    claims = source_claims.openness_source_claims(root, "p", score)
    assert [[c["check"] for c in cs] for cs in claims] == [["hub", "license"], ["shows"], []]
    hub, lic = claims[0]
    assert hub == {"dimension": "weights", "check": "hub", "key": "weights", "value": "open",
                   "detail": "ungated safetensors"}
    assert lic["dimension"] == "license" and "apache-2.0" in lic["license_match"]
    assert claims[1] == [{"dimension": "source", "check": "shows"}]


def test_a_dimension_no_digested_source_establishes_is_exported_as_unestablished(tmp_path):
    """A run refuses a product whose required dimension no digested source establishes, and
    the producer judges one source at a time. The export marks every digested, claim-bearing
    source with that dimension as `unestablished`, which the producer cannot read and so
    reports as changed."""
    root = _score_with_sources(tmp_path, [
        _src("https://a/LICENSE", "a" * 64, ["license"]),
        {"url": "https://a/README", "shows": "x", "establishes": ["source"]},
        _src("https://a/blog", "c" * 64, ["paper"]),
    ], recipe=_SOURCE_RECIPE)
    path = root / "sources" / "scores" / "p.yaml"
    score = yaml.safe_load(path.read_text())
    result = reverify.reverify_product(root, "p", date(2026, 9, 1),
                                       fetch=lambda url, **kw: {"transient": True})
    assert result.skipped == [("openness", "source has no digested establishing source")]
    claims = source_claims.openness_source_claims(root, "p", score)
    assert claims[0][-1] == {"dimension": "source", "check": "unestablished"}
    assert claims[1] == [{"dimension": "source", "check": "shows"}]  # undigested: never judged
    assert claims[2] == []  # establishes nothing required: never fetched


def test_a_source_naming_a_shared_key_establishes_every_dimension_that_reads_it():
    """On the hardware ladders `board_design` and `form_factor` both answer from `form_factor`,
    and `availability` answers from `retail`. A source naming the key establishes each dimension
    that reads it, as the invariant gate counts it; naming one dimension establishes only that
    one."""
    required = {"form_factor": "form_factor", "board_design": "form_factor",
                "retail": "retail", "availability": "retail", "license": "license"}
    dims = source_claims.source_dimensions
    assert dims(required, {"establishes": ["form_factor"]}) == ["form_factor", "board_design"]
    assert dims(required, {"establishes": ["board_design"]}) == ["board_design"]
    assert dims(required, {"establishes": ["retail", "form_factor", "retail"]}) == [
        "retail", "availability", "form_factor", "board_design"]
    assert dims(required, {"establishes": ["paper"]}) == []
    assert dims(required, {}) == []


def test_source_dimensions_counts_exactly_what_the_invariant_gate_counts():
    """`check_verification` takes a dimension as established by a source naming the dimension
    or its recorded key. `source_dimensions` must agree with it on every combination, or a run
    holds back a product the gate passes (or the reverse). The gate side is the real
    `invariant`, run on a one-source product, not a copy of its rule."""
    import itertools
    import re

    from build.check_rubric import recorded_dimensions
    from build.check_verification import invariant

    recipe = {"openness": {
        "dimensions": {
            "form_factor": {"values": ["open", "closed"], "reads": ["form_factor"]},
            "board_design": {"values": ["open", "closed"], "reads": ["form_factor"]},
            "data": {"values": ["open", "closed"], "reads": ["data", "post-training-data"]},
        },
        "license_tier": {"reads": ["license"], "values": {}},
        "formula": [{"when": {}, "then": {"score": 5, "class": "open_source"}}],
    }}
    components = "form_factor:open;post-training-data:open;license:Apache-2.0(OSI)"
    required = recorded_dimensions(dict(c.split(":", 1) for c in components.split(";")), recipe)
    assert required == {"form_factor": "form_factor", "board_design": "form_factor",
                        "data": "post-training-data", "license": "license"}
    categories = {"hw": {"name": "hw", "products": ["p"], "scoring_recipe": recipe}}
    names = ["form_factor", "board_design", "data", "post-training-data", "license", "paper"]
    for n in range(len(names) + 1):
        for combo in itertools.combinations(names, n):
            source = {"url": "https://a", "shows": "x", "accessed": "2026-12-01", "http_status": 200,
                      "content_sha256": "a" * 64, "establishes": list(combo)}
            scores = {"p": {"product": "p", "openness": {
                "score": 5, "class": "open_source", "components": components,
                "last_verified": "2026-12-01", "sources": [source]}}}
            problems = invariant(scores, categories, {"hw": {"*": recipe}}, {})
            held = set(re.findall(r"records '(\w+)'", " ".join(problems)))
            gate = set(required) - held
            got = source_claims.source_dimensions(required, source)
            assert set(got) == gate and len(got) == len(set(got)), (combo, problems)


def test_source_claims_attribute_a_source_exactly_as_a_run_plans_it(tmp_path):
    """The export and `plan_product` share `source_dimensions`, so a source the producer is
    told to check for a dimension is one a run reads for that dimension, and no other."""
    root = _score_with_sources(tmp_path, [
        _src("https://a/LICENSE", "a" * 64, ["license"]),
        _src("https://a/README", "b" * 64, ["source", "license"]),
        _src("https://a/notes", "c" * 64, ["unrelated"]),
    ], recipe=_SOURCE_RECIPE)
    score = yaml.safe_load((root / "sources" / "scores" / "p.yaml").read_text())
    planned: dict[int, set[str]] = {}
    for dim, entries in reverify.plan_product(root, "p", score, ("openness",))["openness"].items():
        for position, _src_entry in entries:
            planned.setdefault(position, set()).add(dim)
    claims = source_claims.openness_source_claims(root, "p", score)
    exported = {i: {c["dimension"] for c in cs} for i, cs in enumerate(claims) if cs}
    assert exported == planned


def test_an_unverified_openness_block_exports_no_claims(tmp_path):
    """A run skips a block with no `last_verified`, so the producer must not re-date it."""
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"])],
                               recipe=_SOURCE_RECIPE)
    score = yaml.safe_load((root / "sources" / "scores" / "p.yaml").read_text())
    del score["openness"]["last_verified"]
    assert source_claims.openness_source_claims(root, "p", score) == [[]]


def test_an_ended_product_exports_no_claims(tmp_path):
    """The platform producer selects only sources that carry a claim, so empty claims take an
    ended product out of its batch with no change on the platform (R-2026-12-14-a)."""
    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"])],
                               recipe=_SOURCE_RECIPE)
    score = yaml.safe_load((root / "sources" / "scores" / "p.yaml").read_text())
    assert source_claims.openness_source_claims(root, "p", score) != [[]]
    _end(root, "p", ended=False)
    assert source_claims.openness_source_claims(root, "p", score) != [[]]
    _end(root, "p")
    assert source_claims.openness_source_claims(root, "p", score) == [[]]


# --- a `source` claim, read from the GitHub repository record the source cites ---------------
#
# The record confirms only its own facts (public, enabled, not archived, not a fork), and only
# beside another digested source for `source`: the software ladder's `source.machine_signal`
# says repo presence never establishes that a repo is the whole product.

_REPO_URL = "https://api.github.com/repos/o/r"
_REPO_SHOWS = "Repo metadata for p's canonical repository - private false, archived false, fork false."
_README_URL = "https://o.test/README"
#: Passed for a field to leave it out of the record entirely.
_DROP = object()


def _repo_record(full_name="o/r", **overrides):
    record = {"full_name": full_name, "private": False, "visibility": "public", "archived": False,
              "fork": False, "disabled": False, "stargazers_count": 4264, "pushed_at": "2026-12-12T09:00:00Z",
              "description": "A protocol for connecting any editor to any agent",
              "license": {"spdx_id": "Apache-2.0"}}
    record.update(overrides)
    return {k: v for k, v in record.items() if v is not _DROP}



def _github(tmp_path, payload, url=_REPO_URL, status=200, shows=_REPO_SHOWS):
    return reverify._github_record_verdict(url, _fetched(tmp_path, payload, status), shows)


def _claims_for(tmp_path, sources):
    """The exported claims, with a digested LICENSE file establishing the license appended last,
    so no claim list carries an `unestablished` entry."""
    sources = [*sources, _src("https://o.test/LICENSE", "f" * 64, ["license"])]
    root = _score_with_sources(tmp_path, sources, recipe=_SOURCE_RECIPE)
    score = yaml.safe_load((root / "sources" / "scores" / "p.yaml").read_text())
    score["openness"]["components"]["license"] = {"value": "Apache-2.0"}
    return source_claims.openness_source_claims(root, "p", score)


def test_a_repo_record_beside_another_source_for_source_exports_the_github_check(tmp_path):
    beside = _claims_for(tmp_path / "beside", [_src(_REPO_URL, "a" * 64, ["license", "source"], shows=_REPO_SHOWS),
                                               _src(_README_URL, "b" * 64, ["source"])])
    alone = _claims_for(tmp_path / "alone", [_src(_REPO_URL, "a" * 64, ["license", "source"], shows=_REPO_SHOWS)])
    assert beside[0][1] == {"dimension": "source", "check": "github", "repo": "o/r"}
    assert beside[1] == [{"dimension": "source", "check": "shows"}]
    assert alone[0][1] == {"dimension": "source", "check": "shows"}
    # A record the `github` check does not cover carries a marker the producer cannot read, so it
    # proposes nothing from a record whose `shows` it cannot compare.
    assert alone[0][2] == {"dimension": "license", "check": "github_facts"}
    assert [c["check"] for c in beside[0]] == ["license", "github"]
    # The license claim on the record is the same either way.
    assert beside[0][0] == alone[0][0]
    assert beside[0][0]["check"] == "license" and "apache-2.0" in beside[0][0]["license_match"]


def test_a_repo_record_beside_only_another_repo_record_keeps_the_shows_check(tmp_path):
    claims = _claims_for(tmp_path, [_src(_REPO_URL, "a" * 64, ["source"], shows=_REPO_SHOWS),
                                    _src("https://api.github.com/repos/o/r-sdk", "b" * 64, ["source"], shows=_REPO_SHOWS)])
    assert claims[:2] == [[{"dimension": "source", "check": "shows"}, {"dimension": "source", "check": "github_facts"}]] * 2


def test_the_source_beside_a_repo_record_must_be_digested(tmp_path):
    claims = _claims_for(tmp_path, [_src(_REPO_URL, "a" * 64, ["source"], shows=_REPO_SHOWS),
                                    {"url": _README_URL, "shows": "x", "establishes": ["source"]}])
    assert claims[0] == [{"dimension": "source", "check": "shows"}, {"dimension": "source", "check": "github_facts"}]


def test_the_exported_repo_is_owner_and_repo_as_the_url_spells_them(tmp_path):
    url = "https://api.github.com/repos/Org-Name/Repo.Name/"
    claims = _claims_for(tmp_path, [_src(url, "a" * 64, ["source"], shows=_REPO_SHOWS), _src(_README_URL, "b" * 64, ["source"])])
    assert claims[0] == [{"dimension": "source", "check": "github", "repo": "Org-Name/Repo.Name"}]


@pytest.mark.parametrize("url", ["https://api.github.com/repos/o/r/license", "https://github.com/o/r",
                                 "https://api.github.com/repos/o/r/contents/README.md",
                                 "https://API.github.com/repos/o/r"])
def test_only_the_bare_repo_endpoint_is_a_repo_record(tmp_path, url):
    assert source_claims.github_repo(url) is None
    claims = _claims_for(tmp_path, [_src(url, "a" * 64, ["source"], shows=_REPO_SHOWS), _src(_README_URL, "b" * 64, ["source"])])
    assert claims[0] == [{"dimension": "source", "check": "shows"}]


@pytest.mark.parametrize("companion", ["https://github.com/o/r", "https://github.com/O/R/", "https://github.com/o/r.git",
                                       "https://www.github.com/o/r", "https://API.github.com/repos/o/r",
                                       "https://api.github.com:443/repos/o/r", "https://api.github.com/repos/other/repo",
                                       "https://github.com/o/r-sdk"])
def test_a_repo_surface_is_not_the_source_a_record_needs_beside_it(tmp_path, companion):
    """A repository's root page, or any bare record however its host is spelled, shows only that a
    repository exists, which is what the record already shows."""
    claims = _claims_for(tmp_path, [_src(_REPO_URL, "a" * 64, ["source"], shows=_REPO_SHOWS), _src(companion, "b" * 64, ["source"])])
    assert claims[0] == [{"dimension": "source", "check": "shows"}, {"dimension": "source", "check": "github_facts"}]


@pytest.mark.parametrize("companion", ["https://github.com/o/r-sdk/blob/main/README.md",
                                       "https://github.com/o/r/blob/main/README.md",
                                       "https://api.github.com/repos/o/r/git/trees/main?recursive=1",
                                       "https://raw.githubusercontent.com/o/r/main/README.md"])
def test_a_page_with_content_or_another_repository_is_a_source_beside_the_record(tmp_path, companion):
    claims = _claims_for(tmp_path, [_src(_REPO_URL, "a" * 64, ["source"], shows=_REPO_SHOWS), _src(companion, "b" * 64, ["source"])])
    assert claims[0] == [{"dimension": "source", "check": "github", "repo": "o/r"}]


@pytest.mark.parametrize("shows", [
    # A quoted description is evidence about the content, which only the `shows` match can test.
    'Repository metadata: spdx_id Apache-2.0, not archived, described as "the open source tool-calling platform"',
    "Repo metadata - public (private false), not archived, described as an all-in-one sandbox",
    # Sentences about what the repository holds, which no record field shows.
    "Repository root. The published tree is the whole gateway and proxy, so the source dimension is public.",
    "Repo metadata: license spdx_id AGPL-3.0, not archived. One license across the tree - the carve-out is an "
    "engine that is absent from it.",
    "Repo metadata for the spec repo. It holds the specification and the documentation.",
    "Repository metadata - public, not archived, pushed to the same day.",
    # Code spans, and states recorded closed: the source was cited for that state.
    "`private: false`, `archived: false`", "Repo metadata - archived true, fork false", "private: true",
    "the repository is a fork of o/upstream", "is archived", "visibility: internal", "",
])
def test_a_shows_that_is_not_a_paraphrase_of_record_fields_keeps_the_shows_check(tmp_path, shows):
    assert source_claims.github_record_facts(shows) is None
    claims = _claims_for(tmp_path, [_src(_REPO_URL, "a" * 64, ["source"], shows=shows),
                                    _src(_README_URL, "b" * 64, ["source"])])
    assert claims[0] == [{"dimension": "source", "check": "shows"}, {"dimension": "source", "check": "github_facts"}]
    # And the verdict, if it were ever asked, abstains whichever way the record reads.
    assert _github(tmp_path, _repo_record(), shows=shows) == (reverify.ABSTAINS, "")
    assert _github(tmp_path, _repo_record(archived=True), shows=shows) == (reverify.ABSTAINS, "")


@pytest.mark.parametrize("shows", ["Repository public, SDK/client", "Repo metadata for o/other - archived false"])
def test_a_shows_naming_another_repository_keeps_the_shows_check(tmp_path, shows):
    assert source_claims.github_record_facts(shows) is not None
    claims = _claims_for(tmp_path, [_src(_REPO_URL, "a" * 64, ["source"], shows=shows),
                                    _src(_README_URL, "b" * 64, ["source"])])
    assert claims[0] == [{"dimension": "source", "check": "shows"}, {"dimension": "source", "check": "github_facts"}]
    # The name compares without case.
    upper = _claims_for(tmp_path / "upper", [_src(_REPO_URL, "a" * 64, ["source"], shows="Repo metadata for O/R"),
                                             _src(_README_URL, "b" * 64, ["source"])])
    assert upper[0] == [{"dimension": "source", "check": "github", "repo": "o/r"}]


def test_reverify_and_the_export_share_one_repo_endpoint_pattern():
    assert reverify._GITHUB_REPO_RE is source_claims.GITHUB_REPO_RE


def test_a_complete_public_record_confirms(tmp_path):
    assert _github(tmp_path, _repo_record()) == (reverify.CONFIRMS, "")
    # The owner and repository compare case-insensitively, as GitHub resolves them.
    assert _github(tmp_path, _repo_record(full_name="O/R")) == (reverify.CONFIRMS, "")


@pytest.mark.parametrize("overrides, shown", [
    ({"private": True, "visibility": "private"}, "private true, visibility private"),
    ({"archived": True}, "archived true"),
    ({"fork": True}, "fork true"),
    ({"disabled": True}, "disabled true"),
    ({"visibility": "internal"}, "visibility internal"),
])
def test_a_complete_record_in_a_state_the_claim_does_not_allow_disagrees(tmp_path, overrides, shown):
    assert _github(tmp_path, _repo_record(**overrides)) == (reverify.DISAGREES, shown)


@pytest.mark.parametrize("payload, url, status", [
    *[(_repo_record(**{name: _DROP}), _REPO_URL, 200)
      for name in ("private", "archived", "fork", "disabled", "visibility", "full_name")],
    (_repo_record(archived=None), _REPO_URL, 200),
    (_repo_record(visibility=""), _REPO_URL, 200),
    (_repo_record(full_name="new-owner/r"), _REPO_URL, 200),  # transferred or renamed
    (_repo_record(), _REPO_URL, 404),
    (_repo_record(), _REPO_URL, 301),
    ("<html>not json</html>", _REPO_URL, 200),
    ("[1, 2]", _REPO_URL, 200),
    (_repo_record(), "https://api.github.com/repos/o/r/license", 200),
    (_repo_record(), "https://github.com/o/r", 200),
])
def test_an_incomplete_or_unreadable_record_abstains(tmp_path, payload, url, status):
    assert _github(tmp_path, payload, url=url, status=status) == (reverify.ABSTAINS, "")


@pytest.mark.parametrize("shows, overrides", [
    (_REPO_SHOWS, {}),
    ("Repository public and unarchived", {}),
    ("Repo metadata", {}),
    ("Repo metadata - license spdx_id Apache-2.0, private false, archived false, default branch main - for O/R.",
     {"default_branch": "main"}),
    ("Repository metadata - full_name o/r, language Rust, license spdx_id apache-2.0, public and not archived, "
     "4,264 stars, 241 forks, last push 2026-12-12", {"language": "Rust", "forks_count": 241}),
    ("Repo metadata: language Python, size 779,592 KB, homepage o.dev.", {"language": "Python", "size": 779592,
                                                                         "homepage": "https://www.o.dev/"}),
    ("license: MIT; archived: false; fork: false.", {"license": {"spdx_id": "MIT"}}),
])
def test_a_shows_that_paraphrases_record_fields_confirms_when_the_record_bears_it_out(tmp_path, shows, overrides):
    assert source_claims.github_record_facts(shows) is not None
    assert _github(tmp_path, _repo_record(**overrides), shows=shows) == (reverify.CONFIRMS, "")


@pytest.mark.parametrize("shows, overrides", [
    ("Repo metadata - 4,000 stars, not archived", {}),  # the count moved
    ("Repo metadata - 4,264 stars, 241 forks", {"forks_count": 250}),
    ("Repo metadata - license spdx_id MIT, not archived", {}),
    ("Repo metadata - license spdx_id Apache-2.0", {"license": None}),
    ("Repo metadata - default branch main", {"default_branch": "master"}),
    ("Repo metadata - default branch main", {"default_branch": _DROP}),
    ("Repo metadata - language Go", {"language": "Rust"}),
    ("Repo metadata - pushed 2026-09-01", {}),
    ("Repo metadata - homepage o.dev", {"homepage": "https://other.dev"}),
    ("Repo metadata - homepage o.dev", {"homepage": None}),
    ("Repo metadata - size 10 KB", {"size": True}),
    ("Repo metadata for o/other - archived false", {}),
])
def test_a_stated_fact_the_record_no_longer_shows_abstains(tmp_path, shows, overrides):
    """A re-dated source keeps its `shows`, so a fact it states that the fetched record no longer
    bears out would be carried under today's date. It abstains, and the agent leg reads it."""
    assert _github(tmp_path, _repo_record(**overrides), shows=shows) == (reverify.ABSTAINS, "")


def test_a_closed_state_disagrees_before_stated_facts_are_compared(tmp_path):
    assert _github(tmp_path, _repo_record(archived=True), shows="Repo metadata - 1 stars") == \
        (reverify.DISAGREES, "archived true")


def test_the_record_is_parsed_from_its_own_bytes(tmp_path):
    """An escaped quote in a description stays text: HTML unescaping would break the JSON."""
    body = json.dumps(_repo_record(description="say &quot;hi&quot;"))
    assert _github(tmp_path, body) == (reverify.CONFIRMS, "")


def _github_product(tmp_path, record, readme_establishes=("source",), repo_establishes=("license", "source"),
                    shows=_REPO_SHOWS, digest="c" * 64, readme_body=None):
    """A product whose repository record returns `record`, and whose README is unchanged, or when
    `readme_body` is given, changed to that body."""
    root = _score_with_sources(tmp_path, [
        _src(_README_URL, "b" * 64, list(readme_establishes)),
        _src(_REPO_URL, "a" * 64, list(repo_establishes), shows=shows),
    ], recipe=_SOURCE_RECIPE)
    path = root / "sources" / "scores" / "p.yaml"
    data = yaml.safe_load(path.read_text())
    data["openness"]["components"]["license"] = {"value": "Apache-2.0"}
    sources = data["openness"].pop("sources")
    data["openness"]["sources"] = sources
    path.write_text(yaml.safe_dump(data, sort_keys=False, width=100))
    body = _body(tmp_path, "repo.json", json.dumps(record))

    readme = _body(tmp_path, "readme.txt", readme_body) if readme_body is not None else None

    def fake(url, **kw):
        if url == _REPO_URL:
            return {"url": url, "http_status": 200, "content_sha256": digest, "body_path": str(body)}
        if readme is not None:
            return {"url": url, "http_status": 200, "content_sha256": "d" * 64, "body_path": str(readme)}
        return {"url": url, "http_status": 200, "content_sha256": "b" * 64}
    return root, reverify.reverify_product(root, "p", date(2026, 12, 13), axes=("openness",), fetch=fake)


def test_a_public_repo_record_beside_an_unchanged_readme_re_dates_openness(tmp_path):
    root, result = _github_product(tmp_path, _repo_record())
    assert result.stamped == ["openness"]
    assert result.unchanged == [("openness", _README_URL)]
    assert result.reconfirmed_by_record == [("openness", _REPO_URL)]
    # The license claim on the same record is still the license check's.
    assert result.reconfirmed_by_spdx == [("openness", _REPO_URL)]
    reverify.apply(root, "p", result, date(2026, 12, 13))
    after = yaml.safe_load((root / "sources" / "scores" / "p.yaml").read_text())["openness"]
    assert after["last_verified"] == "2026-12-13"
    assert after["sources"][1]["content_sha256"] == "c" * 64 and after["sources"][1]["accessed"] == "2026-12-13"


def test_an_archived_repo_record_is_drift(tmp_path):
    _root, result = _github_product(tmp_path, _repo_record(archived=True))
    assert result.stamped == []
    assert result.reconfirmed_by_shows == [] and result.reconfirmed_by_record == []
    assert ("openness", _REPO_URL) in result.drifted
    # The source states "archived false", so the license it is also cited for is held back with it.
    assert result.disagreed == [("openness", _REPO_URL, "source", "archived true"),
                                ("openness", _REPO_URL, "license", "archived true, not false")]


def test_an_unchanged_archived_repo_record_is_not_re_dated(tmp_path):
    _root, result = _github_product(tmp_path, _repo_record(archived=True), readme_establishes=("license", "source"),
                                    repo_establishes=("source",), digest="a" * 64)
    assert ("openness", _REPO_URL) not in result.unchanged
    assert result.stamped == []
    assert [dim for _a, _u, dim, _f in result.disagreed] == ["source"]


def test_an_abstaining_repo_record_falls_back_to_the_shows_match(tmp_path):
    """An incomplete record neither confirms nor disagrees, and a paraphrase never occurs in the
    JSON, so the source drifts to the agent leg."""
    _root, result = _github_product(tmp_path, _repo_record(visibility=_DROP))
    assert result.reconfirmed_by_record == [] and result.disagreed == []
    assert result.drifted == [("openness", _REPO_URL)]
    assert result.stamped == []


def test_a_record_with_a_quoted_description_is_not_read_for_its_state(tmp_path):
    """The record still shows the repository public and the license unchanged, and the quoted
    description has changed, so neither claim the record is cited for is confirmed."""
    shows = 'Repo metadata, not archived, described as "the open source tool-calling platform for agents"'
    record = _repo_record(description="DEPRECATED: the platform is now closed source")
    assert source_claims.github_record_facts(shows) is None
    _root, result = _github_product(tmp_path, record, shows=shows)
    assert result.reconfirmed_by_record == [] and result.reconfirmed_by_shows == []
    assert result.reconfirmed_by_spdx == []
    assert result.drifted == [("openness", _REPO_URL)] * 2
    assert result.stamped == []


_DESCRIBED = 'description "A protocol for connecting any editor to any agent"'


@pytest.mark.parametrize("shows, overrides", [
    # The shape the 2026-12-22 rolling run re-dated with old figures (#1339).
    (f"Repository metadata: 4,100 stars, not archived, last pushed 2026-12-12, {_DESCRIBED}", {}),
    (f"Repository metadata: 4,264 stars, not archived, last pushed 2026-09-15, {_DESCRIBED}", {}),
    (f"Repository metadata: spdx_id MIT, not archived, {_DESCRIBED}", {}),
    (f"stargazers_count = 4,100, {_DESCRIBED}", {}),
    (f'Repo record: "stargazers_count": 4100, {_DESCRIBED}', {}),
    # A closed state, whether the source says the opposite or says nothing about it.
    (f"Repository metadata: not archived, {_DESCRIBED}", {"archived": True}),
    (f'Repo record: "archived": false, {_DESCRIBED}', {"archived": True}),
    (f"Repository metadata: {_DESCRIBED}", {"archived": True}),
    (f"Repository metadata: {_DESCRIBED}", {"private": True, "visibility": "private"}),
    (f"Repository metadata: {_DESCRIBED}", {"disabled": True}),
    (f"Repository metadata: {_DESCRIBED}", {"fork": True}),
    (f"Repository metadata: {_DESCRIBED}", {"visibility": "internal"}),
    # A closed state the source records and the record no longer shows.
    (f"Repository metadata: archived true, {_DESCRIBED}", {}),
    (f'Repo record: "archived": true, {_DESCRIBED}', {}),
    (f"The repository is archived, {_DESCRIBED}", {}),
    (f"Repository metadata: visibility internal, {_DESCRIBED}", {}),
    # Denied in words, and a state word that asserts nothing about the repository.
    (f"Repository metadata: non-archived, {_DESCRIBED}", {"archived": True}),
    (f"The repository has not been archived, {_DESCRIBED}", {"archived": True}),
    (f"Neither private nor archived, {_DESCRIBED}", {"archived": True}),
    (f"Not private, archived or a fork, {_DESCRIBED}", {"archived": True}),
    (f"A private runtime for agents, {_DESCRIBED}", {"private": True, "visibility": "private"}),
    # A quoted field value that occurs elsewhere in the record.
    (f'Repo record: "spdx_id": "MIT", {_DESCRIBED}', {"topics": ["MIT"]}),
    (f'Repo record: license "MIT", {_DESCRIBED}', {"topics": ["MIT"]}),
    (f'Repo record: "default_branch": "main", {_DESCRIBED}', {"default_branch": "dev", "topics": ["main"]}),
])
def test_a_surviving_description_does_not_rescue_a_contradicted_record(tmp_path, shows, overrides):
    _root, result = _github_product(tmp_path, _repo_record(**overrides), shows=shows, repo_establishes=("source",),
                                    readme_establishes=("license", "source"))
    assert result.reconfirmed_by_shows == []
    assert result.drifted == [("openness", _REPO_URL)]
    assert result.stamped == []


@pytest.mark.parametrize("shows, overrides", [
    (f"Repository metadata: 4,264 stars, not archived, last pushed 2026-12-12, {_DESCRIBED}", {}),
    (f"Repository metadata: spdx_id Apache-2.0, not archived, not a fork, {_DESCRIBED}", {}),
    # Prose the record cannot answer for contradicts nothing.
    (f"Repository metadata: {_DESCRIBED}; the hosted service is separate.", {}),
    # A source cited for the closed state still confirms from a record that shows it.
    (f"Repository metadata: archived true, {_DESCRIBED}", {"archived": True}),
    (f"The repository is archived, {_DESCRIBED}", {"archived": True}),
    (f'Repo record: "archived": true, "fork": false, {_DESCRIBED}', {"archived": True}),
    (f"Repository metadata: private true, {_DESCRIBED}", {"private": True, "visibility": "private"}),
    (f"Repository metadata: visibility internal, private true, {_DESCRIBED}",
     {"private": True, "visibility": "internal"}),
    # Quoted field values the record shows, and state words inside unrelated quoted text.
    (f'Repo record: "spdx_id": "Apache-2.0", {_DESCRIBED}', {}),
    (f'Topics include "archived: true" and "spdx_id MIT", {_DESCRIBED}',
     {"topics": ["archived: true", "spdx_id MIT"]}),
])
def test_a_surviving_description_still_confirms_when_the_record_agrees(tmp_path, shows, overrides):
    _root, result = _github_product(tmp_path, _repo_record(**overrides), shows=shows, repo_establishes=("source",),
                                    readme_establishes=("license", "source"))
    assert result.reconfirmed_by_shows == [("openness", _REPO_URL)]
    assert result.stamped == ["openness"]


_STALE = f"4,100 stars, {_DESCRIBED}"


@pytest.mark.parametrize("establishes", [("license",), ("license", "source")])
def test_a_matching_license_does_not_rescue_a_contradicted_record(tmp_path, establishes):
    """The served license id matches, which proves the license and not the star count beside it."""
    _root, result = _github_product(tmp_path, _repo_record(), shows=_STALE, repo_establishes=establishes,
                                    readme_establishes=("source",))
    assert result.reconfirmed_by_spdx == [] and result.reconfirmed_by_shows == []
    assert {found for *_rest, found in result.disagreed} == {"stargazers_count 4264, not 4100"}
    assert result.stamped == []


def test_a_matching_license_still_confirms_when_the_record_agrees(tmp_path):
    _root, result = _github_product(tmp_path, _repo_record(), shows=f"4,264 stars, {_DESCRIBED}",
                                    repo_establishes=("license",))
    assert result.reconfirmed_by_spdx == [("openness", _REPO_URL)]
    assert result.stamped == ["openness"]


def test_a_license_stated_under_an_alias_is_not_a_contradiction(tmp_path):
    record = _repo_record(license={"key": "apache-2.0", "name": "Apache License 2.0", "spdx_id": "Apache-2.0"})
    _root, result = _github_product(tmp_path, record, shows=f'"license": "Apache License 2.0", {_DESCRIBED}',
                                    repo_establishes=("license",))
    assert result.stamped == ["openness"]


@pytest.mark.parametrize("establishes", [("source",), ("license", "source")])
def test_an_identical_digest_does_not_rescue_a_contradicted_record(tmp_path, establishes):
    """The digest a previous run stamped over a stale statement must not carry it again."""
    _root, result = _github_product(tmp_path, _repo_record(), shows=_STALE, repo_establishes=establishes,
                                    readme_establishes=("license", "source"), digest="a" * 64)
    assert ("openness", _REPO_URL) not in result.unchanged
    assert result.stamped == []


def test_an_identical_digest_does_not_reopen_a_stated_license(tmp_path):
    """A person may have ruled on a license the record reports differently, and a run cannot see it."""
    _root, result = _github_product(tmp_path, _repo_record(license={"spdx_id": "NOASSERTION"}),
                                    shows="Repo metadata - license Apache-2.0", digest="a" * 64,
                                    repo_establishes=("license",))
    assert ("openness", _REPO_URL) in result.unchanged
    assert result.stamped == ["openness"]


@pytest.mark.parametrize("stated", [
    '"spdx_id": "MIT"', '"spdxId": "MIT"', "spdx_id MIT", "license spdx_id MIT", "license.spdx_id: MIT",
    'license "spdx_id": "MIT"', '"license": {"spdx_id": "MIT"}', 'SPDX id "MIT"',
    "Repo metadata reports license spdx_id MIT and a public repository",
])
@pytest.mark.parametrize("establishes", [("source",), ("license", "source")])
def test_an_identical_digest_does_not_rescue_a_wrong_spdx_id(tmp_path, stated, establishes):
    """`spdx_id` names the record's own field, so no ruling on the license makes a wrong value true."""
    _root, result = _github_product(tmp_path, _repo_record(), shows=f"{stated}, {_DESCRIBED}",
                                    repo_establishes=establishes, readme_establishes=("license", "source"),
                                    digest="a" * 64)
    assert ("openness", _REPO_URL) not in result.unchanged
    assert {found for *_rest, found in result.disagreed} == {"spdx_id Apache-2.0, not MIT"}
    assert result.stamped == []


@pytest.mark.parametrize("stated, spdx_id", [
    ('"spdx_id": "Apache-2.0"', "Apache-2.0"),
    ("license spdx_id apache-2.0", "Apache-2.0"),
    ("spdx_id NOASSERTION", "NOASSERTION"),
    ('"spdx_id": null', None),
    # What the field does not say is not read as a value of it.
    ("the spdx_id does not reflect the carve-out", "Apache-2.0"),
])
def test_an_identical_digest_still_confirms_the_spdx_id_the_record_shows(tmp_path, stated, spdx_id):
    record = _repo_record(license=None if spdx_id is None else {"spdx_id": spdx_id})
    _root, result = _github_product(tmp_path, record, shows=f"{stated}, {_DESCRIBED}", digest="a" * 64,
                                    repo_establishes=("license",))
    assert ("openness", _REPO_URL) in result.unchanged
    assert result.stamped == ["openness"]


_CONNECTS = "A protocol for connecting any editor to any agent"


@pytest.mark.parametrize("described", [
    f'described as "{_CONNECTS}"', f'described as a "{_CONNECTS}"', f'described as an "{_CONNECTS}"',
    f"described as \u201c{_CONNECTS}.\u201d",
    f'described as an "editor to any agent" and a "{_CONNECTS}"',
])
@pytest.mark.parametrize("digest", ["a" * 64, "c" * 64])
def test_a_matching_license_does_not_rescue_a_changed_description(tmp_path, described, digest):
    shows = f"Repository metadata: spdx_id Apache-2.0, not archived, {described}"
    changed = _repo_record(description="Closed-source editor to any agent bridge")
    (tmp_path / "changed").mkdir()
    _root, result = _github_product(tmp_path / "changed", changed, shows=shows, repo_establishes=("license",),
                                    digest=digest)
    assert [found.split(" ")[0] for *_rest, found in result.disagreed] == ["description"]
    assert result.reconfirmed_by_spdx == [] and result.stamped == []

    (tmp_path / "kept").mkdir()
    _root, result = _github_product(tmp_path / "kept", _repo_record(description=_CONNECTS), shows=shows,
                                    repo_establishes=("license",), digest=digest)
    assert result.stamped == ["openness"]


def test_a_whole_shows_found_in_the_record_does_not_rescue_a_closed_state(tmp_path):
    _root, result = _github_product(tmp_path, _repo_record(archived=True), repo_establishes=("source",),
                                    shows="A protocol for connecting any editor to any agent",
                                    readme_establishes=("license", "source"))
    assert result.reconfirmed_by_shows == [] and result.stamped == []


def test_a_confirmed_record_does_not_carry_a_drifted_companion(tmp_path):
    """The record confirms only its own position. The README beside it changed and no longer shows
    what it was cited for, so the axis is not dated."""
    _root, result = _github_product(tmp_path, _repo_record(), readme_body="This project has moved.")
    assert result.reconfirmed_by_record == [("openness", _REPO_URL)]
    assert ("openness", _README_URL) in result.drifted
    assert result.stamped == []


def test_a_repo_record_alone_for_source_does_not_re_date_on_changed_bytes(tmp_path):
    """The README establishes only the license here, so the record is the one source for `source`.
    It never confirms that claim from its own state: a repository existing is not the product."""
    _root, result = _github_product(tmp_path, _repo_record(), readme_establishes=("license",),
                                    repo_establishes=("source",))
    assert result.stamped == []
    assert result.reconfirmed_by_record == []
    assert result.drifted == [("openness", _REPO_URL)]


def test_the_summary_names_the_dates_a_record_confirmed():
    report = {"products": [_report_product(slug="a", stamped=["openness"], unchanged=[["openness", "u1"]],
                                           reconfirmed_by_record=[["openness", _REPO_URL]])]}
    text = reverify.summary_markdown(report)
    assert "**1 changed, claim verified.**" in text
    assert "1 of them confirmed by a record's own fields" in text
    assert "GitHub repository record" in text


# ---------------------------------------------------------------------------
# The capability machine lane (R-2026-12-13-a): which axes it dates, in what order, and what it
# never writes. docs/reference/evidence-and-freshness.md, "Three lanes for a capability date".
# ---------------------------------------------------------------------------

_LANE_DAY = date(2026, 12, 13)


def _cap_src(url, digest="a" * 64, shows="the README lists the feature"):
    return {"url": url, "shows": shows, "accessed": "2026-09-01", "http_status": 200,
            "content_sha256": digest}


def _capability_corpus(tmp_path, blocks):
    """One category whose products carry the given capability blocks over a dated base."""
    root = _corpus(tmp_path, {slug: ("2026-09-01", "2026-09-01", "2026-09-01") for slug in blocks})
    for slug, block in blocks.items():
        path = root / "sources" / "scores" / f"{slug}.yaml"
        data = yaml.safe_load(path.read_text())
        capability = {"score": 3, "basis": "feature_matrix",
                      "value": f"{slug} does the documented things", "confidence": "medium",
                      "note": f"{slug} sits where its peers put it.", "last_verified": "2026-09-01"}
        capability.update(block)
        capability.setdefault("sources", [_cap_src(f"https://{slug}/README")])
        # `sources` ahead of `comparison`, as the corpus orders them.
        if "comparison" in capability:
            capability["comparison"] = capability.pop("comparison")
        data["capability"] = capability
        path.write_text(yaml.safe_dump(data, sort_keys=False, width=100))
    return root


def _unchanged(url, **kw):
    return {"url": url, "http_status": 200, "content_sha256": "a" * 64}


def _no_fetch(url, **kw):
    raise AssertionError(f"the lane abstains before fetching, and fetched {url}")


def _capability(root, slug):
    return yaml.safe_load((root / "sources" / "scores" / f"{slug}.yaml").read_text())["capability"]


@pytest.mark.parametrize("basis", ["feature_matrix", "training_value"])
def test_the_lane_re_dates_a_root_whose_every_source_confirms(tmp_path, basis):
    root = _capability_corpus(tmp_path, {"p": {"basis": basis, "sources": [
        _cap_src("https://p/README"), _cap_src("https://p/docs")]}})
    before = _capability(root, "p")
    result = reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=_unchanged)
    assert result.stamped == ["capability"] and result.skipped == []
    reverify.apply(root, "p", result, _LANE_DAY)
    after = _capability(root, "p")
    assert after["last_verified"] == "2026-12-13"
    assert [s["accessed"] for s in after["sources"]] == ["2026-12-13", "2026-12-13"]
    for key in ("score", "basis", "value", "note", "confidence"):
        assert after[key] == before[key], key


@pytest.mark.parametrize("basis", ["benchmark", "evaluation_depth", "n/a"])
def test_a_basis_outside_the_lane_abstains_before_anything_is_fetched(tmp_path, basis):
    """A self-reported figure confirms forever while the field moves past it, and a leaderboard's
    figure moves under its URL; a computed band rests on counts. The agent lane reads those."""
    root = _capability_corpus(tmp_path, {"p": {"basis": basis}})
    result = reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=_no_fetch)
    assert result.stamped == []
    [(axis, reason)] = result.skipped
    assert axis == "capability" and reason.startswith("basis")
    assert reverify.abstention_kind(reason) == "by basis"


@pytest.mark.parametrize("sources, opening", [
    ([_cap_src("https://p/README"), {"url": "https://p/old", "shows": "x", "accessed": "2026-09-01"}],
     "cites 1 undigested"),
    ([], "cites no source"),
])
def test_every_cited_source_must_be_digested(tmp_path, sources, opening):
    """The openness planner ignores an undigested source; this lane needs EVERY source to
    confirm, and an undigested one has nothing to compare against, so the axis abstains."""
    root = _capability_corpus(tmp_path, {"p": {"sources": sources}})
    result = reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=_no_fetch)
    assert result.stamped == [] and result.skipped[0][1].startswith(opening)


def test_a_language_coverage_record_keeps_the_axis_in_the_agent_lane(tmp_path):
    root = _capability_corpus(tmp_path, {"p": {"language_coverage": [{"language": "hau"}]}})
    result = reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=_no_fetch)
    assert result.stamped == [] and "language_coverage" in result.skipped[0][1]


def test_one_drifted_source_leaves_the_capability_axis_alone(tmp_path):
    root = _capability_corpus(tmp_path, {"p": {"sources": [
        _cap_src("https://p/README"), _cap_src("https://p/docs", digest="b" * 64)]}})
    before = (root / "sources" / "scores" / "p.yaml").read_text()
    result = reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=_unchanged)
    assert result.stamped == [] and result.drifted == [("capability", "https://p/docs")]
    reverify.apply(root, "p", result, _LANE_DAY)
    assert (root / "sources" / "scores" / "p.yaml").read_text() == before


def test_a_changed_body_that_still_carries_the_quote_confirms(tmp_path):
    shows = 'The README lists "self-healing test execution across runs" among its features.'
    root = _capability_corpus(tmp_path, {"p": {"sources": [_cap_src("https://p/README", shows=shows)]}})
    body = _body(tmp_path, "readme.md", "## Features\n- self-healing test execution\n  across runs\n")
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "c" * 64,  # noqa: E731
                              "body_path": str(body)}
    result = reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=fake)
    assert result.stamped == ["capability"]
    assert result.reconfirmed_by_shows == [("capability", "https://p/README")]
    reverify.apply(root, "p", result, _LANE_DAY)
    assert _capability(root, "p")["sources"][0]["content_sha256"] == "c" * 64


def test_a_dependent_waits_for_its_peer(tmp_path):
    """`check_capability`'s transitive-freshness rule: a dependent is dated no later than the
    peer its band is placed against."""
    root = _capability_corpus(tmp_path, {
        "anchor": {"score": 4},
        "dep": {"relative_to": "anchor", "relation": "one_below"},
    })
    result = reverify.reverify_product(root, "dep", _LANE_DAY, axes=("capability",), fetch=_no_fetch)
    assert result.stamped == []
    assert reverify.abstention_kind(result.skipped[0][1]) == "peer not yet confirmed"
    # Re-dated earlier in the same run, or already confirmed today, the peer no longer holds it.
    ran = reverify.reverify_product(root, "dep", _LANE_DAY, axes=("capability",), fetch=_unchanged,
                                    peer_dates={"anchor": _LANE_DAY})
    assert ran.stamped == ["capability"]


def test_a_comparison_is_never_attested_by_a_machine(tmp_path):
    """The lane never writes `last_attested`, so an attested edge is dated only once the agent
    lane has re-attested it on or after the run's date; until then the gate would refuse the
    date, and the axis abstains without a fetch."""
    comparison = {"last_attested": "2026-09-01", "sources": [_cap_src("https://anchor/README")]}
    root = _capability_corpus(tmp_path, {
        "anchor": {"score": 4},
        "dep": {"relative_to": "anchor", "relation": "one_below", "comparison": comparison},
    })
    result = reverify.reverify_product(root, "dep", _LANE_DAY, axes=("capability",), fetch=_no_fetch,
                                       peer_dates={"anchor": _LANE_DAY})
    assert result.stamped == []
    assert reverify.abstention_kind(result.skipped[0][1]) == "comparison to re-attest"


def test_an_edge_the_agent_attested_today_is_dated_and_its_comparison_left_untouched(tmp_path):
    comparison = {"last_attested": "2026-12-13", "sources": [
        {**_cap_src("https://anchor/README"), "accessed": "2026-12-13"}]}
    root = _capability_corpus(tmp_path, {
        "anchor": {"score": 4},
        "dep": {"relative_to": "anchor", "relation": "one_below", "comparison": comparison},
    })
    before = _capability(root, "dep")
    result = reverify.reverify_product(root, "dep", _LANE_DAY, axes=("capability",), fetch=_unchanged)
    assert result.stamped == ["capability"]
    reverify.apply(root, "dep", result, _LANE_DAY)
    after = _capability(root, "dep")
    assert after["comparison"] == before["comparison"]
    assert after["relative_to"] == "anchor" and after["relation"] == "one_below"


def _gate(root):
    """`check_capability.check` over a fixture corpus, as the workflow runs it after a batch."""
    from build import check_capability

    scores = {p.stem: yaml.safe_load(p.read_text()) for p in (root / "sources" / "scores").glob("*.yaml")}
    owner = {slug: "cat" for slug in scores}
    return check_capability.check(scores, owner)


def test_a_batch_dates_a_chain_from_its_root_in_one_run(tmp_path):
    """Handed dependents first, the batch reorders so each peer is dated before the products
    placed against it, and every link of the chain is dated in the one run. The gate the
    workflow runs afterwards stays green."""
    root = _capability_corpus(tmp_path, {
        "root-p": {"score": 5},
        "mid": {"score": 4, "relative_to": "root-p", "relation": "one_below"},
        "leaf": {"score": 3, "relative_to": "mid", "relation": "one_below"},
    })
    assert _gate(root) == []
    files = {p.name: p.read_text() for p in (root / "sources" / "scores").glob("*.yaml")}
    dry = reverify.reverify_batch(root, ["leaf", "mid", "root-p"], _LANE_DAY, ("capability",),
                                  fetch=_unchanged, dry_run=True, log=lambda *_: None)
    assert [p["slug"] for p in dry["products"]] == ["root-p", "mid", "leaf"]
    assert all(p["stamped"] == ["capability"] for p in dry["products"])
    assert {p.name: p.read_text() for p in (root / "sources" / "scores").glob("*.yaml")} == files

    reverify.reverify_batch(root, ["leaf", "mid", "root-p"], _LANE_DAY, ("capability",),
                            fetch=_unchanged, log=lambda *_: None)
    assert {_capability(root, s)["last_verified"] for s in ("root-p", "mid", "leaf")} == {"2026-12-13"}
    assert _gate(root) == []


def test_a_peer_that_does_not_confirm_holds_back_every_product_below_it(tmp_path):
    root = _capability_corpus(tmp_path, {
        "root-p": {"score": 5, "sources": [_cap_src("https://root-p/README", digest="b" * 64)]},
        "mid": {"score": 4, "relative_to": "root-p", "relation": "one_below"},
        "leaf": {"score": 3, "relative_to": "mid", "relation": "one_below"},
    })
    report = reverify.reverify_batch(root, ["leaf", "mid", "root-p"], _LANE_DAY, ("capability",),
                                     fetch=_unchanged, log=lambda *_: None)
    by_slug = {p["slug"]: p for p in report["products"]}
    assert by_slug["root-p"]["drifted"] and not by_slug["root-p"]["stamped"]
    for slug in ("mid", "leaf"):
        assert not by_slug[slug]["stamped"]
        assert reverify.abstention_kind(by_slug[slug]["skipped"][0][1]) == "peer not yet confirmed"
    assert _gate(root) == []
    summary = reverify.summary_markdown(report)
    assert "2 capability axis(es) left to the agent lane" in summary
    assert "2 peer not yet confirmed" in summary


def test_dependency_order_terminates_on_a_cycle_and_keeps_outsiders_in_place(tmp_path):
    root = _capability_corpus(tmp_path, {
        "a": {"relative_to": "b", "relation": "at"},
        "b": {"relative_to": "a", "relation": "at"},
        "c": {"relative_to": "outside", "relation": "at"},
    })
    order = reverify.dependency_order(root, ["c", "a", "b"])
    assert sorted(order) == ["a", "b", "c"] and order[0] == "c"


def test_apply_checks_the_lane_again_where_it_writes(tmp_path):
    """A result assembled by another route cannot date a benchmark band, because `apply`
    reads the lane's conditions off the file it is about to write."""
    root = _capability_corpus(tmp_path, {"p": {"basis": "benchmark"}})
    before = (root / "sources" / "scores" / "p.yaml").read_text()
    result = reverify.ProductResult(slug="p", stamped=["capability"], reconfirmed={"capability": {
        0: reverify.Confirmation("https://p/README", _unchanged("https://p/README"))}})
    with pytest.raises(ValueError, match="machine lane abstains"):
        reverify.apply(root, "p", result, _LANE_DAY)
    assert (root / "sources" / "scores" / "p.yaml").read_text() == before


def test_apply_refuses_a_write_that_moves_anything_but_a_date_and_a_fetch_record(tmp_path, monkeypatch):
    """Re-dating never changes a value, band, basis, relation or comparison. `apply` compares the
    whole file before and after, less the date and the fetch records, and refuses otherwise."""
    root = _capability_corpus(tmp_path, {"p": {}})
    before = (root / "sources" / "scores" / "p.yaml").read_text()
    result = reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=_unchanged)
    real = reverify.components.put_field

    def also_moves_the_band(text, value, **kw):
        return real(text, value, **kw).replace("  score: 3\n", "  score: 4\n")

    monkeypatch.setattr(reverify.components, "put_field", also_moves_the_band)
    with pytest.raises(ValueError, match="more than a date and a fetch record"):
        reverify.apply(root, "p", result, _LANE_DAY)
    assert (root / "sources" / "scores" / "p.yaml").read_text() == before


def test_the_lane_bases_are_a_decision_inside_the_schema_enum():
    """The bases are a chosen subset, not a copy of the enum: they must stay inside it, and the
    instruments whose figures move or are computed must stay outside them."""
    schema = json.loads((Path(reverify.ROOT) / "docs" / "schemas" / "score.schema.json").read_text())
    enum = set(schema["properties"]["capability"]["properties"]["basis"]["enum"])
    lane = set(reverify.MACHINE_REDATABLE_CAPABILITY_BASES)
    assert lane < enum
    assert not lane & {"benchmark", "evaluation_depth", "n/a"}


def test_a_held_capability_axis_abstains_by_name(tmp_path):
    """A held axis carries no date, so the planner never reaches it; the lane names the hold as
    well, so holds stay binding even if that invariant slips (R-2026-12-13-a)."""
    root = _capability_corpus(tmp_path, {"p": {}})
    (root / "sources" / "verification_queue.yaml").write_text(yaml.safe_dump({"version": 1, "held": {
        "p": {"capability": {"because": "a read is owed", "since": "2026-12-01"}}}}))
    result = reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=_no_fetch)
    assert result.stamped == []
    [(axis, reason)] = result.skipped
    assert axis == "capability" and reverify.abstention_kind(reason) == "held"


def test_a_page_chrome_quote_cannot_earn_a_capability_date(tmp_path):
    """The Hub prints "Models trained or fine-tuned on" above the model list of most dataset pages;
    a quote of it alone says nothing about the page. Naming the dataset after it does."""
    body = _body(tmp_path, "card.html", "<h2>Models trained or fine-tuned on ai4bharat/sangraha</h2>")
    fake = lambda url, **kw: {"url": url, "http_status": 200, "content_sha256": "c" * 64,  # noqa: E731
                              "body_path": str(body)}
    chrome = 'The card lists "Models trained or fine-tuned on" the corpus.'
    root = _capability_corpus(tmp_path / "a", {"p": {"sources": [_cap_src("https://p/card", shows=chrome)]}})
    result = reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=fake)
    assert result.stamped == [] and result.drifted == [("capability", "https://p/card")]
    named = 'The card reads "Models trained or fine-tuned on ai4bharat/sangraha".'
    root = _capability_corpus(tmp_path / "b", {"p": {"sources": [_cap_src("https://p/card", shows=named)]}})
    assert reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=fake).stamped == [
        "capability"]


def test_an_unchanged_error_page_does_not_confirm_a_capability_source(tmp_path):
    root = _capability_corpus(tmp_path, {"p": {}})
    gone = lambda url, **kw: {"url": url, "http_status": 404, "content_sha256": "a" * 64}  # noqa: E731
    result = reverify.reverify_product(root, "p", _LANE_DAY, axes=("capability",), fetch=gone)
    assert result.stamped == [] and result.drifted == [("capability", "https://p/README")]


def test_every_capability_axis_left_behind_is_listed_with_its_reason(tmp_path):
    root = _capability_corpus(tmp_path, {
        "anchor": {"sources": [_cap_src("https://anchor/README", digest="b" * 64)]},
        "bench": {"basis": "benchmark"},
        "dep": {"relative_to": "anchor", "relation": "one_below"},
        "fine": {},
    })
    report = reverify.reverify_batch(root, ["anchor", "bench", "dep", "fine"], _LANE_DAY,
                                     ("capability",), fetch=_unchanged, dry_run=True, log=lambda *_: None)
    left = dict(reverify.capability_left(report))
    assert set(left) == {"anchor", "bench", "dep"}
    assert "https://anchor/README" in left["anchor"]
    assert left["bench"].startswith("basis") and left["dep"].startswith("its peer anchor")
    summary = reverify.summary_markdown(report)
    assert "Every capability axis this run left to the agent lane (3)" in summary
    assert "- `dep`: its peer anchor" in summary


def test_the_worklist_reads_the_corpus_roots_first_and_fetches_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(reverify, "_fetch", _no_fetch)
    root = _capability_corpus(tmp_path, {
        "anchor": {},
        "bench": {"basis": "benchmark"},
        "dep": {"relative_to": "anchor", "relation": "one_below"},
        "dep2": {"relative_to": "anchor", "relation": "one_below"},
        "fresh": {"last_verified": "2026-12-10"},
    })
    rows = reverify.capability_worklist(root, _LANE_DAY)
    assert [r["slug"] for r in rows][0] == "anchor" and rows[0]["dependents"] == 2
    assert "fresh" not in {r["slug"] for r in rows}
    by_slug = {r["slug"]: r["reason"] for r in rows}
    assert by_slug["bench"].startswith("basis") and by_slug["anchor"].startswith("inside the machine lane")


def test_the_bridge_dates_a_dependent_that_sorts_ahead_of_its_peer(tmp_path):
    from build import proposals

    root = _capability_corpus(tmp_path, {
        "zeta": {},
        "alpha": {"relative_to": "zeta", "relation": "one_below"},
    })
    batch = [{"proposal_id": f"redate:{slug}:capability:2026-12-12", "kind": "redate",
              "product_slug": slug, "axis": "capability", "observed_at": "2026-12-12",
              "producer": {"model": "currentai.proposals.redate", "revision": "r1"},
              "evidence": [{"url": f"https://{slug}/README", "outcome": "unchanged"}]}
             for slug in ("alpha", "zeta")]
    report = proposals.apply_redate(root, batch, _LANE_DAY, fetch=_unchanged)
    assert sorted((p["product_slug"], p["outcome"]) for p in report["proposals"]) == [
        ("alpha", "applied"), ("zeta", "applied")]
    assert _capability(root, "alpha")["last_verified"] == "2026-12-13"


def test_the_bridge_names_the_lane_rule_an_axis_was_skipped_for(tmp_path):
    from build import proposals

    root = _capability_corpus(tmp_path, {"p": {"basis": "benchmark"}})
    batch = [{"proposal_id": "redate:p:capability:2026-12-12", "kind": "redate", "product_slug": "p",
              "axis": "capability", "observed_at": "2026-12-12",
              "producer": {"model": "currentai.proposals.redate", "revision": "r1"},
              "evidence": [{"url": "https://p/README", "outcome": "unchanged"}]}]
    report = proposals.apply_redate(root, batch, _LANE_DAY, fetch=_no_fetch)
    [outcome] = report["proposals"]
    assert "skipped: basis 'benchmark'" in outcome["reason"]


def test_the_worklist_puts_a_stale_peer_ahead_of_a_more_cited_dependent(tmp_path):
    """Ranking by dependents alone would list `mid` (two placed against it) before `root` (one),
    and an agent dating `mid` first would fail check_capability's transitive-freshness rule."""
    root = _capability_corpus(tmp_path, {
        "root": {},
        "mid": {"relative_to": "root", "relation": "one_below"},
        "leaf1": {"relative_to": "mid", "relation": "one_below"},
        "leaf2": {"relative_to": "mid", "relation": "one_below"},
    })
    order = [r["slug"] for r in reverify.capability_worklist(root, _LANE_DAY)]
    assert order.index("root") < order.index("mid") < order.index("leaf1")


def test_an_undated_axis_is_reported_as_skipped_with_its_reason(tmp_path):
    """An undated axis used to leave no trace in the result, so a caller could not tell "nothing
    to read" from "read and settled nothing"."""
    from build import reverify

    root = _score_with_sources(tmp_path, [_src("https://a/LICENSE", "a" * 64, ["license"])],
                               dims=("license",))
    path = root / "sources" / "scores" / "p.yaml"
    score = yaml.safe_load(path.read_text())
    score["openness"].pop("last_verified", None)
    path.write_text(yaml.safe_dump(score, sort_keys=False))

    def no_fetch(url, **kw):
        raise AssertionError("an undated axis must not be fetched")

    result = reverify.reverify_product(root, "p", date(2026, 11, 23), fetch=no_fetch)
    assert result.stamped == []
    assert result.skipped == [("openness", "has no last_verified, so a re-date has nothing to confirm")]

    (root / "sources" / "verification_queue.yaml").write_text(yaml.safe_dump({"held": {"p": {
        "openness": {"because": "page rights undocumented", "since": "2026-11-20"}}}}))
    result = reverify.reverify_product(root, "p", date(2026, 11, 23), fetch=no_fetch)
    assert result.skipped == [("openness", "is held in sources/verification_queue.yaml "
                                           "(since 2026-11-20), and a hold is settled by a read")]
