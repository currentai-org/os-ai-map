"""The `new-candidate` handler: a proposal is re-derived from the registries, never copied."""
import json
from datetime import date

import pytest
import yaml

from build import candidates, proposals

TODAY = date(2026, 12, 11)


def _corpus(tmp_path):
    root = tmp_path
    (root / "sources" / "products").mkdir(parents=True)
    (root / "sources" / "registry").mkdir()
    (root / "sources" / "organizations").mkdir()
    (root / "sources" / "taxonomy.yaml").write_text(yaml.safe_dump({"arcs": [{
        "name": "Infrastructure", "layer": "infrastructure",
        "groups": [{"name": "G", "slug": "g", "categories": [
            "orchestration_agents", {"name": "agent_memory", "status": "preliminary"},
            "inference_code"]}]}]}))
    (root / "sources" / "products" / "known.yaml").write_text(yaml.safe_dump({
        "name": "known", "aliases": ["old-name"],
        "github": [{"url": "https://github.com/known/known"}]}))
    (root / "sources" / "registry" / "orchestration_agents.yaml").write_text(
        "category: orchestration_agents\nproducts:\n"
        "# A person wrote this row.\n"
        "- slug: tail-one\n  display_name: \"Tail One\"\n  type: software\n  org: acme\n"
        "  github: \"acme/tail-one\"\n"
        "- slug: lone-tool\n  display_name: \"Lone Tool\"\n  type: software\n  org: lone-org\n"
        "  github: \"lone/lone-tool\"\n")
    (root / "sources" / "registry" / "agent_memory.yaml").write_text(
        "category: agent_memory\nproducts: []\n")
    (root / "sources" / "organizations" / "acme.yaml").write_text(
        yaml.safe_dump({"name": "acme", "display_name": "Acme", "type": "company",
                        "products": ["known"]}))
    (root / "sources" / "organizations" / "taken.yaml").write_text(
        yaml.safe_dump({"name": "taken", "display_name": "Taken", "type": "company", "products": []}))
    (root / "sources" / "org_handles.yaml").write_text(
        "version: 1\nhandles:\n"
        "- org: acme\n  platform: github\n  handle: Acme\n"
        "- org: zeta\n  platform: github\n  handle: zeta\n")
    (root / "sources" / "resolution_ledger.yaml").write_text(yaml.safe_dump({
        "version": 1, "resolutions": [
            {"repo": "ruled/out", "verdict": "excluded_boundary", "boundary": "b",
             "decided_in": "#1", "decided_on": "2026-08-30", "note": "n"},
            {"repo": "held/back", "verdict": "unresolved", "decided_in": "#2",
             "decided_on": "2026-08-30", "note": "n"}]}))
    return root


def _github(full_name, *, license="MIT", fork=False, archived=False, owner=None):
    return 200, {"full_name": full_name, "name": full_name.split("/")[1],
                 "owner": {"login": owner or full_name.split("/")[0]},
                 "license": {"spdx_id": license} if license else None,
                 "fork": fork, "archived": archived}


def _http(responses):
    calls = []

    def http(url):
        calls.append(url)
        for key, value in responses.items():
            if url.endswith(key):
                return value
        return 404, None
    http.calls = calls
    return http


def _proposal(artifacts, category="orchestration_agents", pid=None, **kw):
    first = next(iter(artifacts.values()))
    base = {
        "proposal_id": pid or f"new-candidate:{first}:{category}",
        "kind": "new-candidate", "category_slug": category, "artifacts": artifacts,
        "observed_at": "2026-12-10", "producer": {"model": "currentai.int_candidates.new_candidates"},
        "evidence": [{"url": f"https://github.com/{first}", "source": "reddit",
                      "summary": "an orchestration framework", "metrics": {"stars": 900}}],
    }
    return {**base, **kw}


def _apply(root, rows, http, **kw):
    return proposals.apply_new_candidate(root, rows, TODAY, http=http, **kw)


def _rows(root, category):
    return (yaml.safe_load((root / "sources" / "registry" / f"{category}.yaml").read_text())
            or {}).get("products") or []


def test_a_new_repository_is_derived_from_github_and_appended(tmp_path):
    root = _corpus(tmp_path)
    before = (root / "sources" / "registry" / "orchestration_agents.yaml").read_text()
    http = _http({"/repos/NewOrg/Swarm-Kit": _github("NewOrg/Swarm-Kit", license="Apache-2.0")})
    report = _apply(root, [_proposal({"github": "NewOrg/Swarm-Kit"})], http)
    [p] = report["proposals"]
    assert (p["outcome"], p["slug"]) == ("applied", "swarm-kit")
    text = (root / "sources" / "registry" / "orchestration_agents.yaml").read_text()
    assert text.startswith(before), "the rows a person wrote are left byte for byte"
    assert _rows(root, "orchestration_agents")[-1] == {
        "slug": "swarm-kit", "display_name": "Swarm-Kit", "type": "software", "org": "neworg",
        "github": "NewOrg/Swarm-Kit"}
    org = yaml.safe_load((root / "sources" / "organizations" / "neworg.yaml").read_text())
    assert org["type"] == "unknown" and org["github"] == [{"url": "https://github.com/NewOrg"}]
    handles = yaml.safe_load((root / "sources" / "org_handles.yaml").read_text())["handles"]
    assert [h["org"] for h in handles] == ["acme", "neworg", "zeta"], "inserted in order"


def test_nothing_in_the_proposal_is_copied(tmp_path):
    # A renamed repository lands under the name GitHub reports, with GitHub's owner and name.
    root = _corpus(tmp_path)
    http = _http({"/repos/acme/old-name-repo": _github("Acme/Renamed")})
    _apply(root, [_proposal({"github": "acme/old-name-repo"})], http)
    row = _rows(root, "orchestration_agents")[-1]
    assert row == {"slug": "renamed", "display_name": "Renamed", "type": "software",
                   "org": "acme", "github": "Acme/Renamed"}


def test_a_hugging_face_model_is_primary_and_sets_the_type(tmp_path):
    root = _corpus(tmp_path)
    http = _http({
        "/api/models/lab/Mem-7B": (200, {"id": "lab/Mem-7B", "author": "lab",
                                          "cardData": {"license": "apache-2.0"}}),
        "/repos/lab/mem": _github("lab/mem"),
    })
    report = _apply(root, [_proposal({"huggingface_model": "lab/Mem-7B", "github": "lab/mem"},
                                     category="agent_memory")], http)
    assert report["proposals"][0]["outcome"] == "applied"
    [row] = _rows(root, "agent_memory")
    assert row == {"slug": "mem-7b", "display_name": "Mem-7B", "type": "model", "org": "lab",
                   "github": "lab/mem", "huggingface_model": "lab/Mem-7B"}
    handles = yaml.safe_load((root / "sources" / "org_handles.yaml").read_text())["handles"]
    assert {"org": "lab", "platform": "huggingface", "handle": "lab"} in handles


@pytest.mark.parametrize("artifacts, response, outcome, reason", [
    ({"github": "known/known"}, _github("known/known"), "already_current", "product known"),
    ({"github": "ACME/tail-one"}, _github("acme/tail-one"), "already_current", "registry row tail-one"),
    ({"github": "ruled/out"}, _github("ruled/out"), "rejected", "excluded_boundary"),
    ({"github": "held/back"}, _github("held/back"), "not_confirmed", "for a person"),
    ({"github": "a/forked"}, _github("a/forked", fork=True), "rejected", "fork"),
    ({"github": "a/old"}, _github("a/old", archived=True), "rejected", "archived"),
    ({"github": "a/nolicense"}, _github("a/nolicense", license=None), "rejected", "R-2026-11-18-s"),
    ({"github": "a/odd"}, _github("a/odd", license="NOASSERTION"), "not_confirmed", "NOASSERTION"),
    ({"github": "a/gone"}, (404, None), "rejected", "does not resolve"),
    ({"github": "a/limited"}, (429, None), "not_confirmed", "did not answer"),
    ({"pypi": "only-a-package"}, (200, {"info": {"name": "only-a-package"}}), "not_confirmed",
     "package- or paper-only"),
    ({"github": "taken/thing"}, _github("taken/thing"), "not_confirmed", "not declared as its handle"),
    # An undeclared account that already publishes something on the map is not given a new org.
    ({"github": "known/sibling"}, _github("known/sibling"), "not_confirmed",
     "already publishes product known (org acme)"),
    ({"github": "LONE/serve"}, _github("lone/serve"), "not_confirmed",
     "already publishes registry row lone-tool (org lone-org)"),
    ({"github": "b/old-name"}, _github("b/old-name"), "applied", ""),
])
def test_each_refusal_is_reported_and_writes_nothing(tmp_path, artifacts, response, outcome, reason):
    root = _corpus(tmp_path)
    before = {p: p.read_text() for p in (root / "sources").rglob("*.yaml")}
    key = next(iter(artifacts.values()))
    report = _apply(root, [_proposal(artifacts)], _http({key: response}))
    [p] = report["proposals"]
    assert p["outcome"] == outcome and reason in p["reason"]
    if outcome != "applied":
        assert {p: p.read_text() for p in (root / "sources").rglob("*.yaml")} == before
    else:
        # `old-name` is a retired alias, so the owner-qualified slug is taken instead.
        assert p["slug"] == "b-old-name"


def test_an_unknown_category_is_rejected(tmp_path):
    root = _corpus(tmp_path)
    report = _apply(root, [_proposal({"github": "a/b"}, category="not_a_category")],
                    _http({"/repos/a/b": _github("a/b")}))
    assert report["proposals"][0]["outcome"] == "rejected"
    assert "not_a_category" in report["proposals"][0]["reason"]


def test_a_row_failing_the_schema_is_rejected(tmp_path):
    root = _corpus(tmp_path)
    bad = _proposal({"github": "https://github.com/a/b"})
    report = _apply(root, [bad], _http({}))
    assert report["proposals"][0]["outcome"] == "rejected"
    assert report["proposals"][0]["reason"].startswith("schema:")


def test_the_same_candidate_twice_in_a_run_is_written_once(tmp_path):
    root = _corpus(tmp_path)
    http = _http({"/repos/n/tool": _github("n/tool"), "/repos/N/Tool": _github("n/tool")})
    report = _apply(root, [_proposal({"github": "n/tool"}, pid="one"),
                           _proposal({"github": "N/Tool"}, category="inference_code", pid="two")], http)
    assert [p["outcome"] for p in report["proposals"]] == ["applied", "already_current"]
    assert "same candidate as one" in report["proposals"][1]["reason"]
    assert not (root / "sources" / "registry" / "inference_code.yaml").exists()


def test_two_candidates_of_one_new_owner_share_the_new_org(tmp_path):
    root = _corpus(tmp_path)
    http = _http({"/repos/fresh/a": _github("fresh/a"), "/repos/fresh/b": _github("fresh/b")})
    report = _apply(root, [_proposal({"github": "fresh/a"}), _proposal({"github": "fresh/b"})], http)
    assert [p["outcome"] for p in report["proposals"]] == ["applied", "applied"]
    assert [r["org"] for r in _rows(root, "orchestration_agents")[-2:]] == ["fresh", "fresh"]
    handles = yaml.safe_load((root / "sources" / "org_handles.yaml").read_text())["handles"]
    assert sum(h["org"] == "fresh" for h in handles) == 1


def test_a_category_file_with_an_empty_list_or_none_is_written(tmp_path):
    root = _corpus(tmp_path)
    http = _http({"/repos/m/store": _github("m/store"), "/repos/i/serve": _github("i/serve")})
    _apply(root, [_proposal({"github": "m/store"}, category="agent_memory"),
                  _proposal({"github": "i/serve"}, category="inference_code")], http)
    assert [r["slug"] for r in _rows(root, "agent_memory")] == ["store"]
    assert yaml.safe_load((root / "sources" / "registry" / "inference_code.yaml").read_text()) == {
        "category": "inference_code",
        "products": [{"slug": "serve", "display_name": "serve", "type": "software", "org": "i",
                      "github": "i/serve"}]}


def test_a_dry_run_reports_and_writes_nothing(tmp_path):
    root = _corpus(tmp_path)
    before = {p: p.read_text() for p in (root / "sources").rglob("*.yaml")}
    report = _apply(root, [_proposal({"github": "d/tool"})], _http({"/repos/d/tool": _github("d/tool")}),
                    dry_run=True)
    assert report["proposals"][0]["outcome"] == "applied"
    assert {p: p.read_text() for p in (root / "sources").rglob("*.yaml")} == before


def test_rows_of_another_kind_are_left(tmp_path):
    root = _corpus(tmp_path)
    redate = {"proposal_id": "r", "kind": "redate", "product_slug": "p", "axis": "openness",
              "observed_at": "2026-12-10", "producer": {"model": "m"},
              "evidence": [{"url": "https://a", "outcome": "unchanged"}]}
    assert _apply(root, [redate], _http({}))["proposals"] == []


def test_the_summary_lists_rows_and_flags_the_category_and_says_failures_are_real(tmp_path):
    root = _corpus(tmp_path)
    report = _apply(root, [_proposal({"github": "s/tool"}), _proposal({"github": "a/forked"})],
                    _http({"/repos/s/tool": _github("s/tool"),
                           "/repos/a/forked": _github("a/forked", fork=True)}))
    body = proposals.summary_markdown(report)
    assert "| orchestration_agents | tool | software | s (new, `type: unknown`) | github `s/tool` |" in body
    assert "R-2026-11-21-c" in body and "Every CI failure on this pull request is real" in body
    assert "by design" not in body
    assert "rejected        new-candidate:a/forked" in body
    assert "untrusted" in body and "an orchestration framework" in body


def test_a_warehouse_row_of_the_new_kind_passes_the_schema():
    row = {"proposal_id": "new-candidate:github:a/b:orchestration_agents", "kind": "new-candidate",
           "product_slug": None, "axis": float("nan"), "category_slug": "orchestration_agents",
           "artifacts": json.dumps({"github": "a/b"}), "observed_at": "2026-12-10",
           "producer_model": "m", "producer_revision": None,
           "evidence": json.dumps([{"url": "https://github.com/a/b", "source": "reddit",
                                    "summary": "s", "metrics": {"stars": 3, "likes": None}}]),
           "created_at": "2026-12-10 09:00:00"}
    proposal = proposals.row_to_proposal(row)
    assert "product_slug" not in proposal and proposal["artifacts"] == {"github": "a/b"}
    assert proposals.schema_error(proposal, proposals.load_schema()) is None


@pytest.mark.parametrize("change, fragment", [
    ({"axis": "openness"}, "should not be valid"),
    ({"artifacts": {}}, "artifacts"),
    ({"evidence": [{"url": "https://a", "outcome": "unchanged"}]}, "evidence"),
])
def test_the_schema_keeps_the_two_kinds_apart(change, fragment):
    proposal = {**_proposal({"github": "a/b"}), **change}
    assert fragment in (proposals.schema_error(proposal, proposals.load_schema()) or "")


def test_the_table_query_reads_each_kinds_own_columns():
    candidate = proposals.table_query("currentai.proposals.proposals", "new-candidate", 7)
    redate = proposals.table_query("currentai.proposals.proposals", "redate", 7)
    assert "category_slug, artifacts" in candidate and "product_slug" not in candidate
    assert "product_slug, axis" in redate and "category_slug" not in redate


def _paper_product(root):
    (root / "sources" / "products" / "song.yaml").write_text(yaml.safe_dump({
        "name": "song", "huggingface_model": [{"url": "https://huggingface.co/lab/Song-3B"}],
        "arxiv": [{"url": "https://arxiv.org/abs/2609.33757"}]}))


def _hf(ident, license="cc-by-nc-4.0"):
    return 200, {"id": ident, "author": ident.split("/")[0], "cardData": {"license": license}}


def test_a_paper_another_product_cites_does_not_make_a_candidate_that_product(tmp_path):
    # The YuE2 paper also describes the MERT-v2 encoder: sharing it is not being YuE.
    root = _corpus(tmp_path)
    _paper_product(root)
    before = {p: p.read_text() for p in (root / "sources").rglob("*.yaml")}
    http = _http({"/api/models/lab/Encoder-v2": _hf("lab/Encoder-v2"),
                  "/abs/2609.33757": (200, None)})
    report = _apply(root, [_proposal({"huggingface_model": "lab/Encoder-v2", "arxiv": "2609.33757"},
                                     category="agent_memory")], http)
    [p] = report["proposals"]
    assert p["outcome"] == "not_confirmed", p["reason"]
    assert "arxiv 2609.33757 is cited by product song" in p["reason"]
    assert "needs a person" in p["reason"]
    assert {q: q.read_text() for q in (root / "sources").rglob("*.yaml")} == before


def test_an_artifact_of_its_own_on_the_map_is_still_already_current_with_a_shared_paper(tmp_path):
    root = _corpus(tmp_path)
    _paper_product(root)
    http = _http({"/api/models/lab/Song-3B": _hf("lab/Song-3B"), "/abs/2609.33757": (200, None)})
    report = _apply(root, [_proposal({"huggingface_model": "lab/Song-3B", "arxiv": "2609.33757"},
                                     category="agent_memory")], http)
    [p] = report["proposals"]
    assert p["outcome"] == "already_current" and "huggingface_model" in p["reason"]


def test_two_candidates_sharing_only_a_paper_in_one_run_leave_the_second_for_a_person(tmp_path):
    root = _corpus(tmp_path)
    http = _http({"/api/models/lab/One": _hf("lab/One", "mit"),
                  "/api/models/lab/Two": _hf("lab/Two", "mit"),
                  "/abs/2701.00001": (200, None)})
    report = _apply(root, [
        _proposal({"huggingface_model": "lab/One", "arxiv": "2701.00001"}, category="agent_memory", pid="one"),
        _proposal({"huggingface_model": "lab/Two", "arxiv": "2701.00001"}, category="agent_memory", pid="two"),
    ], http)
    assert [p["outcome"] for p in report["proposals"]] == ["applied", "not_confirmed"]
    assert "the proposal one in this run" in report["proposals"][1]["reason"]
