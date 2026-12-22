"""The platform freshness producer judges a source the way `build/reverify.py` does.

`warehouse/models/int_source_checks/openness_source_checks.py` is the mirror of the platform
model that proposes `redate`s. Its Hub record check, its license check and its shows-match are
ports of `reverify`'s, and it reads each source's claims from the `source_claims` export
(`build/source_claims.py`). These tests run both sides over one set of inputs and require the
same verdict, so a change to either side fails CI until the other follows
(`docs/operations/proposals-bridge.md`, step 3). GitHub repository records are the one exception:
the mirrored revision ports neither the state check (`check: github`) nor the comparison of a
record with its `shows` (`check: github_facts`), and fails closed on both, which the last two tests
pin until a producer revision ports them.

The mirror imports the platform's `oso` package, which is not installed here; a stub with the
names it uses at import time stands in for it. Nothing in these tests fetches anything.
"""

import importlib.util
import itertools
import json
import re
import sys
import types
from datetime import date
from pathlib import Path

import pytest
import yaml

from build import reverify, source_claims

MIRROR = Path(__file__).resolve().parents[1] / "warehouse/models/int_source_checks/openness_source_checks.py"


def _load_mirror():
    stub = types.ModuleType("oso")
    for name in ("AsyncContext", "FetchResponse", "DataFrame"):
        setattr(stub, name, type(name, (), {}))
    stub.Column = lambda **kw: kw
    stub.Capabilities = lambda **kw: kw
    stub.model = lambda **kw: (lambda fn: fn)
    saved = sys.modules.get("oso")
    sys.modules["oso"] = stub
    try:
        spec = importlib.util.spec_from_file_location("openness_source_checks_mirror", MIRROR)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        if saved is None:
            del sys.modules["oso"]
        else:
            sys.modules["oso"] = saved
    return module


mirror = _load_mirror()


def _fetched(tmp_path: Path, body: bytes, status: int = 200) -> dict:
    path = tmp_path / f"body-{abs(hash(body))}-{status}"
    path.write_bytes(body)
    return {"http_status": status, "body_path": str(path)}


# --- constants the two sides must agree on -------------------------------------------------

def test_the_license_abstentions_are_the_declared_ones():
    declared = reverify._abstain_values(str(reverify.ROOT))
    for source, values in mirror.LICENSE_ABSTAIN.items():
        assert frozenset(values) == declared[source], source


def test_the_hub_constants_are_the_repos():
    """The platform takes only literal values at the top level, so the mirror holds each pattern
    as a string, matched case-insensitively, and each set as a list."""
    assert set(mirror.HUB_CLAIM_KIND) == set(mirror.HUB_CLAIM_STATES)
    assert {d: (mirror.HUB_CLAIM_KIND[d], {v: frozenset(states) for v, states in claims.items()})
            for d, claims in mirror.HUB_CLAIM_STATES.items()} == source_claims.HUB_CLAIMS
    assert mirror.KEY_BOUND_VALUES == reverify._KEY_BOUND_VALUES
    assert tuple(mirror.WEIGHT_SUFFIXES) == reverify._WEIGHT_SUFFIXES
    assert tuple(mirror.KNOWN_NOT_WEIGHTS) == reverify._KNOWN_NOT_WEIGHTS
    assert tuple(mirror.DATA_SUFFIXES) == reverify._DATA_SUFFIXES
    assert frozenset(mirror.NOT_DATA) == reverify._NOT_DATA
    assert mirror.PLACEHOLDER_BYTES == reverify._PLACEHOLDER_BYTES
    for name in ("CHECKPOINT_SHARD", "CHECKPOINT_METADATA", "NOT_WEIGHTS", "KNOWN_NOT_WEIGHT_NAMES",
                 "ADAPTER_FILE", "ABSENT_WEIGHTS"):
        theirs = getattr(reverify, f"_{name}")
        assert getattr(mirror, name) == theirs.pattern and theirs.flags & re.IGNORECASE, name
    assert set(mirror.GATE_ASSERTIONS) == set(reverify._GATE_ASSERTIONS)
    for state, pattern in reverify._GATE_ASSERTIONS.items():
        assert mirror.GATE_ASSERTIONS[state] == pattern.pattern and pattern.flags & re.IGNORECASE, state
    for kind, pattern in reverify._HF_RECORD_RE.items():
        assert mirror.HF_RECORD_PATTERNS[kind] == pattern.pattern, kind


def test_every_top_level_assignment_is_a_literal():
    """The platform refuses a model whose top-level assignments are not literal values."""
    import ast
    tree = ast.parse(MIRROR.read_text())
    for node in tree.body:
        if isinstance(node, ast.Assign):
            assert all(isinstance(t, ast.Name) for t in node.targets), ast.unparse(node)
            ast.literal_eval(node.value)


# --- the Hub record check -------------------------------------------------------------------

_MODEL = "https://huggingface.co/api/models/org/m"
_DATASET = "https://huggingface.co/api/datasets/org/d"

_SIBLINGS = {
    "weights": [{"rfilename": "model-00001-of-00002.safetensors"}, {"rfilename": "config.json"}],
    "adapter": [{"rfilename": "adapter_model.safetensors"}, {"rfilename": "README.md"}],
    "none": [{"rfilename": "README.md"}, {"rfilename": "config.json"}],
    "metadata": [{"rfilename": "_METADATA"}, {"rfilename": "manifest.ocdbt"}],
    "orbax": [{"rfilename": "_METADATA"}, {"rfilename": "d/0123456789abcdef0123"}],
    "unknown": [{"rfilename": "weights.xyz"}],
    "placeholder": [{"rfilename": "model.safetensors", "size": 10}],
    "data": [{"rfilename": "data/train-00000.parquet"}, {"rfilename": "README.md"}],
    "script": [{"rfilename": "d.py"}],
    "absent": None,
}


def _record(rid, gated, private=False, disabled=False, siblings="weights", safetensors=None):
    payload = {"id": rid, "private": private, "disabled": disabled, "gated": gated}
    if _SIBLINGS[siblings] is not None:
        payload["siblings"] = _SIBLINGS[siblings]
    if safetensors is not None:
        payload["safetensors"] = {"total": safetensors}
    return json.dumps(payload).encode()


_TEXTS = ["", 'Hub record: "gated": false, safetensors shards', "behind an auto-approved access form",
          '"gated":"manual"', "ungated and gated: auto"]
_SHOWS = ["", "record lists no weight files for this SKU", "only a LoRA adapter",
          "adapter_model.safetensors is listed"]


@pytest.mark.parametrize("gated,private,disabled,siblings", list(itertools.product(
    [False, "auto", "manual", None, "weird"], [False, True, None], [False, True], list(_SIBLINGS))))
def test_the_hub_check_matches_on_a_model_record(tmp_path, gated, private, disabled, siblings):
    for rid, safetensors in (("org/m", None), ("org/m", 0), ("other/m", None)):
        body = _record(rid, gated, private, disabled, siblings, safetensors)
        for status, text, shows in itertools.product((200, 404), _TEXTS, _SHOWS):
            ours = mirror.hub_access_verdict("weights", _MODEL, status, body, "weights", "open", text, shows)
            theirs = reverify._hub_access_verdict("weights", _MODEL, _fetched(tmp_path, body, status),
                                                  "weights", "open", text, shows=shows)
            assert ours == theirs, (rid, safetensors, status, text, shows)


@pytest.mark.parametrize("key,value", list(itertools.product(
    ["availability", "ungated", "gated"],
    ["public", "yes", "false", "auto", "manual", "terms-acceptance", "hf-gated", "closed", True, None])))
def test_the_hub_check_matches_on_a_dataset_record(tmp_path, key, value):
    for gated, siblings, text in itertools.product([False, "auto", "manual"], ["data", "script", "none", "absent"],
                                                   _TEXTS):
        body = _record("org/d", gated, siblings=siblings)
        ours = mirror.hub_access_verdict("availability", _DATASET, 200, body, key, value, text)
        theirs = reverify._hub_access_verdict("availability", _DATASET, _fetched(tmp_path, body), key, value, text)
        assert ours == theirs, (gated, siblings, text)


@pytest.mark.parametrize("url", [
    "https://huggingface.co/api/models?author=org", "https://huggingface.co/api/models/org/m/tree/main",
    "https://huggingface.co/api/models/org/m?expand[]=gated", "https://huggingface.co/org/m",
])
def test_the_hub_check_matches_on_urls_it_does_not_read(tmp_path, url):
    for body in (_record("org/m", False), b"not json", b"[1, 2]"):
        assert mirror.hub_access_verdict("weights", url, 200, body, "weights", "open", "") == \
            reverify._hub_access_verdict("weights", url, _fetched(tmp_path, body), "weights", "open", "")


# --- the license check ----------------------------------------------------------------------

_RECORDED = ["Apache-2.0", "MIT", "Gemma-License", "Llama-3.1-Community-License", "CC-BY-4.0",
             "code Apache-2.0", "assumed-MIT", "Apache-2.0 + Llama-3.1-Community", ""]
_SERVED = ["Apache-2.0", "apache-2.0", "MIT", "gemma", "llama3.1", "llama-3.1-community", "cc-by-4.0",
           "NOASSERTION", "other", "cc", "", "GPL-3.0", "model apache-2.0", None]


def _license_bodies(served):
    yield "https://api.github.com/repos/o/r/license", {"license": {"spdx_id": served}}
    yield "https://api.github.com/repos/o/r", {"license": None if served is None else {"spdx_id": served}}
    yield "https://huggingface.co/api/models/o/m", {"cardData": {"license": served}}
    yield "https://huggingface.co/api/models/o/m", {"cardData": None, "license": served}
    yield "https://huggingface.co/api/datasets/o/d", {"cardData": {"license": served}}
    yield "https://huggingface.co/api/datasets/o/d", {"cardData": {"license": [served]}}
    yield "https://huggingface.co/api/datasets/o/d", {"cardData": {"license": [served, "mit"]}}
    yield "https://github.com/o/r/blob/main/LICENSE", {"license": {"spdx_id": served}}


@pytest.mark.parametrize("recorded", _RECORDED)
def test_the_license_check_matches(tmp_path, recorded):
    # The export lists the Hub's own slugs for a Hub source only, so the list is built per URL.
    match = source_claims.license_match(recorded)
    for served in _SERVED:
        for url, payload in _license_bodies(served):
            body = json.dumps(payload).encode()
            hub_match = source_claims.license_match(recorded, url.startswith(source_claims.HUB_API_PREFIX))
            ours = mirror.license_verdict(url, body, hub_match)
            theirs = reverify._spdx_verdict(url, _fetched(tmp_path, body), recorded)
            assert ours == theirs, (url, payload)
    for body in (b"<html>no</html>", b"[]"):
        url = "https://api.github.com/repos/o/r"
        assert mirror.license_verdict(url, body, match) == reverify._spdx_verdict(url, _fetched(tmp_path, body), recorded)


# --- the shows-match ------------------------------------------------------------------------

@pytest.mark.parametrize("shows", [
    None, "", "flagship phase-C verification source", "Licensed under the Apache License",
    'card says "Apache License, Version 2.0" and "weights download freely"',
    'card says "Apache License, Version 2.0"', 'unbalanced "quote',
])
def test_the_shows_match_matches(tmp_path, shows):
    for body in (b"Licensed under the   Apache License, Version 2.0. The weights download freely.",
                 b"Licensed under the Apache License &amp; more", b""):
        assert mirror.shows_confirms(shows, body) == reverify._shows_confirms({"shows": shows}, _fetched(tmp_path, body))


# --- whole products: a run stamps exactly when the producer passes every position ----------

_RECIPE = {"openness": {"dimensions": {"weights": {"reads": ["weights"]}, "source": {"reads": ["source"]}}}}
_API = "https://huggingface.co/api/models/org/m"
_LICENSE_API = "https://api.github.com/repos/org/m/license"
_README = "https://org.test/README"
_OLD = b"recorded body"


def _corpus(tmp_path: Path, sources: list[dict], weights_detail: str = "") -> tuple[Path, dict]:
    root = tmp_path / "corpus"
    (root / "sources" / "scores").mkdir(parents=True)
    (root / "sources" / "categories").mkdir()
    (root / "sources" / "categories" / "cat.yaml").write_text(yaml.safe_dump(
        {"name": "cat", "display_name": "Cat", "products": ["p"], "scoring_recipe": _RECIPE}))
    (root / "sources" / "taxonomy.yaml").write_text(
        yaml.safe_dump({"categories": [{"name": "cat", "status": "published"}]}))
    score = {"product": "p",
             "openness": {"score": 3, "class": "open_weights", "last_verified": "2026-08-13",
                          "components": {"license": {"value": "Apache-2.0"},
                                         "weights": {"value": "open", "detail": weights_detail},
                                         "source": {"value": "open"}},
                          "sources": sources},
             "adoption": {"level": 3, "last_verified": "2026-08-13", "sources": []},
             "capability": {"score": 3, "basis": "feature_matrix", "last_verified": "2026-08-13", "sources": []}}
    (root / "sources" / "scores" / "p.yaml").write_text(yaml.safe_dump(score, sort_keys=False))
    return root, score


def _src(url, establishes, shows="the page", body=_OLD):
    import hashlib
    return {"url": url, "shows": shows, "accessed": "2026-08-13", "http_status": 200,
            "content_sha256": hashlib.sha256(body).hexdigest(), "establishes": establishes}


def _agree(tmp_path, sources, fresh: dict[str, bytes], weights_detail=""):
    """Run reverify and the producer over one product; return (repo stamps, producer passes)."""
    import hashlib
    root, score = _corpus(tmp_path, sources, weights_detail)
    bodies = tmp_path / "bodies"
    bodies.mkdir(exist_ok=True)

    def fetch(url, **kw):
        body = fresh[url]
        path = bodies / hashlib.sha256(url.encode()).hexdigest()
        path.write_bytes(body)
        return {"url": url, "http_status": 200, "content_sha256": hashlib.sha256(body).hexdigest(),
                "body_path": str(path)}

    result = reverify.reverify_product(root, "p", date(2026, 9, 9), axes=("openness",), fetch=fetch)
    claims = source_claims.openness_source_claims(root, "p", score)
    outcomes = []
    for src, cl in zip(score["openness"]["sources"], claims):
        if not cl:
            continue
        body = fresh[src["url"]]
        outcomes.append(mirror.judge_position(cl, src["content_sha256"], hashlib.sha256(body).hexdigest(),
                                              src["url"], 200, body, src["shows"])[0])
    return result.stamped == ["openness"], all(o in ("unchanged", "verified") for o in outcomes)


def _model(gated=False, siblings="weights", rid="org/m"):
    return _record(rid, gated, siblings=siblings)


@pytest.mark.parametrize("name,record,old_record,weights_shows", [
    ("unchanged record that holds weights", _model(), _model(), "the record"),
    ("unchanged record that holds only an adapter", _model(siblings="adapter"), _model(siblings="adapter"), "the record"),
    ("unchanged record gone private", json.dumps({"id": "org/m", "private": True, "disabled": False,
                                                 "gated": False, "siblings": _SIBLINGS["weights"]}).encode(), None,
     "the record"),
    ("changed record that holds weights", _model(gated="auto"), _model(), "the record"),
    ("changed record with checkpoint metadata and no shards", _model(siblings="metadata"), _model(), "the record"),
    ("changed record with checkpoint metadata, shows still quoted", _model(siblings="metadata"), _model(),
     '"_METADATA"'),
    ("changed record cited for holding no weights", _model(siblings="weights"), _model(siblings="none"),
     "record lists no weight files"),
    ("changed record for another id", _model(rid="org/m2"), _model(), "the record"),
])
def test_a_run_and_the_producer_agree_on_the_weights_claim(tmp_path, name, record, old_record, weights_shows):
    old_record = record if old_record is None else old_record
    sources = [_src(_API, ["weights"], shows=weights_shows, body=old_record),
               _src(_README, ["source", "license"], shows="Apache License", body=_OLD)]
    fresh = {_API: record, _README: _OLD}
    stamps, passes = _agree(tmp_path, sources, fresh)
    assert stamps == passes, name


@pytest.mark.parametrize("served,readme,expect", [
    ("Apache-2.0", b"changed, and says Apache License", True),
    ("MIT", b"changed, and says Apache License", False),
    # NOASSERTION abstains, so the license API falls to its `shows`, which a JSON body does not
    # carry: neither side re-dates, whatever the README says.
    ("NOASSERTION", b"changed, and says Apache License", False),
    ("Apache-2.0", b"changed, no quote left", False),
])
def test_a_run_and_the_producer_agree_on_the_license_claim(tmp_path, served, readme, expect):
    old_api = json.dumps({"license": {"spdx_id": "Apache-2.0"}, "stars": 1}).encode()
    new_api = json.dumps({"license": {"spdx_id": served}, "stars": 2}).encode()
    sources = [_src(_LICENSE_API, ["license"], shows="Apache License", body=old_api),
               _src(_API, ["weights"], shows="the record", body=_model()),
               _src(_README, ["source", "license"], shows="Apache License", body=_OLD)]
    fresh = {_LICENSE_API: new_api, _API: _model(), _README: readme}
    stamps, passes = _agree(tmp_path, sources, fresh)
    assert stamps == passes == expect


def test_an_identical_digest_does_not_pass_a_record_that_disagrees(tmp_path):
    """The producer runs the Hub check on an unchanged body, as a run does: a record recorded
    with only an adapter cannot be re-dated for `weights: open` by being byte-identical."""
    adapter = _model(siblings="adapter")
    outcome, note = mirror.judge_position(
        [{"dimension": "weights", "check": "hub", "key": "weights", "value": "open", "detail": ""}],
        "same", "same", _API, 200, adapter, "the record")
    assert outcome == "changed" and "only adapters" in note


def test_checkpoint_metadata_alone_does_not_confirm_weights():
    """A record listing only checkpoint metadata abstains, so the shows-match decides, and a
    `shows` that is not on the page leaves the source changed."""
    claim = [{"dimension": "weights", "check": "hub", "key": "weights", "value": "open", "detail": ""}]
    record = _model(siblings="metadata")
    assert mirror.hub_access_verdict("weights", _API, 200, record, "weights", "open", "") == (mirror.ABSTAINS, "")
    assert mirror.judge_position(claim, "old", "new", _API, 200, record, "safetensors shards")[0] == "changed"


def test_a_dimension_no_source_establishes_holds_the_product_back(tmp_path):
    """A run refuses a product whose required `source` dimension no digested source establishes.
    The producer judges one source at a time; the export's `unestablished` claim makes it refuse
    too. Measured 2026-12-11, this was the one product the two disagreed on
    (`berkeley-humanoid-lite`)."""
    record = _model()
    sources = [_src(_API, ["weights", "license"], shows="the record", body=record)]
    assert _agree(tmp_path, sources, {_API: record}) == (False, False)


def test_a_claim_the_producer_cannot_read_fails_closed():
    claim = [{"dimension": "weights", "check": "something-new"}]
    assert mirror.judge_position(claim, "same", "same", _API, 200, b"", "x")[0] == "changed"


_REPO = "https://api.github.com/repos/org/m"


def test_the_github_record_check_is_a_run_only_check_until_the_producer_ports_it(tmp_path):
    """One of the two places the sides are allowed to differ, and only in the safe direction.

    The export marks a `source` claim on a bare GitHub repository record `github` when another
    digested source also establishes `source`, and a run confirms it from the record's own state
    (`reverify._github_record_verdict`). The producer revision mirrored here has no such check, so
    it reads `github` as a claim it cannot read and reports the source `changed`: a run re-dates
    the product and the producer proposes nothing. A later producer revision that ports the check
    replaces this test with a parity case like the Hub and license ones above."""
    record = json.dumps({"full_name": "org/m", "private": False, "visibility": "public", "archived": False,
                         "fork": False, "disabled": False, "stargazers_count": 2}).encode()
    old_record = json.dumps({"full_name": "org/m", "private": False, "visibility": "public", "archived": False,
                             "fork": False, "disabled": False, "stargazers_count": 1}).encode()
    sources = [_src(_API, ["weights"], shows="the record", body=_model()),
               _src(_README, ["source", "license"], shows="Apache License", body=_OLD),
               _src(_REPO, ["source"], shows="private false, archived false, fork false", body=old_record)]
    fresh = {_API: _model(), _README: _OLD, _REPO: record}
    assert _agree(tmp_path, sources, fresh) == (True, False)
    claim = [{"dimension": "source", "check": "github", "repo": "org/m"}]
    outcome, note = mirror.judge_position(claim, "same", "same", _REPO, 200, record, "x")
    assert outcome == "changed" and "(github)" in note


@pytest.mark.parametrize("establishes", [["source"], ["license"], ["license", "source"]])
@pytest.mark.parametrize("stars, changed, stamps", [(4100, True, False), (4100, False, False), (4264, True, True)])
def test_the_producer_never_proposes_a_record_it_cannot_compare_with_its_shows(tmp_path, establishes, stars, changed,
                                                                             stamps):
    """A `shows` with a quoted description and a star count, on a bare repository record. A run
    confirms it only when the count still holds, whichever claim it is cited for and even on an
    identical body. The mirrored producer has no such check, so the export marks the record
    `github_facts` and the producer reports it `changed` every time: it can miss a product a run
    re-dates, and never proposes one a run refuses."""
    description = "A protocol for connecting any editor to any agent"
    fields = {"full_name": "org/m", "private": False, "visibility": "public", "archived": False, "fork": False,
              "disabled": False, "description": description, "license": {"spdx_id": "Apache-2.0"}}
    record = json.dumps({**fields, "stargazers_count": 4264}).encode()
    recorded = json.dumps({**fields, "stargazers_count": 4000}).encode() if changed else record
    sources = [_src(_API, ["weights"], shows="the record", body=_model()),
               _src(_README, ["source", "license"], shows="Apache License", body=_OLD),
               _src(_REPO, establishes, shows=f'{stars:,} stars, description "{description}"', body=recorded)]
    fresh = {_API: _model(), _README: _OLD, _REPO: record}
    assert _agree(tmp_path, sources, fresh) == (stamps, False)
