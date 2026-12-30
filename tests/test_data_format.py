"""The one-file-per-product format: the examples pass, and each rule fails on what it names."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml

from build import data_format

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "tests" / "fixtures" / "data_format"


@pytest.fixture
def tree(tmp_path):
    """A copy of the examples that a test can edit."""
    return shutil.copytree(EXAMPLES, tmp_path / "repo")


def edit(tree: Path, relative: str, **changes) -> None:
    """Set fields of one YAML file under data/; None removes a field."""
    path = tree / "data" / relative
    record = yaml.safe_load(path.read_text()) | changes
    path.write_text(yaml.safe_dump({k: v for k, v in record.items() if v is not None}))


def artifacts(tree: Path, relative: str) -> list[dict]:
    return yaml.safe_load((tree / "data" / relative).read_text())["artifacts"]


def only_error(tree: Path) -> str:
    errors, _ = data_format.run(tree)
    assert len(errors) == 1, errors
    return errors[0]


def owner(name: str, **dates) -> dict:
    return {"name": name, "role": "owner", **dates}


RELAY, ALDER, TOOLS, CLOUD = (f"products/{p}.yaml" for p in (
    "r/relay-server", "a/alder", "a/alder-tools", "a/acme-cloud"))
OVERRIDE = "overrides/acme-cloud-adoption.yaml"


def test_repository_data_is_valid():
    assert data_format.run(ROOT)[0] == []


def test_examples_pass():
    assert data_format.run(EXAMPLES) == ([], [])


def test_every_older_product_field_has_a_place():
    """A field added to the older schema with no home here fails, before any converter drops it."""
    types = data_format.read_yaml(ROOT / "data" / "artifact_types.yaml")
    old = json.loads((ROOT / "docs/schemas/product.schema.json").read_text())["properties"]
    new = json.loads((ROOT / "docs/schemas/data/product.schema.json").read_text())["properties"]
    homes = data_format.product_field_homes(types)
    assert set(homes) == set(old)
    assert set(homes.values()) <= set(new)


# --- organizations ---------------------------------------------------------------------------


@pytest.mark.parametrize("links", [
    [owner("acme-ai"), owner("birch-lab")],
    [owner("birch-lab", end_date="2026-03-02"), owner("acme-ai", start_date="2026-03-01")],
    [owner("birch-lab", end_date="2026-03-01"), owner("acme-ai")],
])
def test_two_owners_at_once_fail(tree, links):
    edit(tree, RELAY, organizations=links)
    assert "both owner at the same time" in only_error(tree)


def test_aliases_resolve_to_one_retired_slug(tree):
    """Old links resolve through aliases, so each has one live destination."""
    edit(tree, CLOUD, aliases=["alder"])
    assert "still in use" in only_error(tree)
    edit(tree, CLOUD, aliases=["relay"])
    assert "already claimed" in only_error(tree)
    edit(tree, CLOUD, aliases=None)
    edit(tree, "organizations/a/acme-ai.yaml", aliases=["birch-lab"])
    assert "still in use" in only_error(tree)


@pytest.mark.parametrize("links, message", [
    ([owner("acme-ai", end_date="2026-03-01")], "no current owner"),
    ([owner("acme-ai"), {"name": "acme-ai", "role": "steward"}], "listed twice"),
    ([owner("acme-ai", start_date="2026-02-30")], "not a date"),
    ([owner("nobody")], "has no file"),
    ([owner("acme-ai", end_date="2099-01-01")], "in the future"),
    ([owner("acme-ai", start_date="2099-01-01")], "in the future"),
])
def test_other_broken_ownership_fails(tree, links, message):
    edit(tree, RELAY, organizations=links)
    assert message in only_error(tree)


# --- category --------------------------------------------------------------------------------


def test_two_categories_fail_as_a_list(tree):
    edit(tree, RELAY, category=["serving", "chat_models"])
    assert "category" in only_error(tree)


def test_two_category_lines_fail(tree):
    """Plain PyYAML keeps the last line and says nothing."""
    path = tree / "data" / RELAY
    path.write_text(path.read_text() + "category: chat_models\n")
    assert "category is given twice" in only_error(tree)


def test_two_products_may_share_a_display_order(tree):
    edit(tree, CLOUD, display_order=10)
    assert data_format.run(tree) == ([], [])


# --- artifacts -------------------------------------------------------------------------------


@pytest.mark.parametrize("artifact, message", [
    ({"type": "mcp_server", "url": "https://example.org/x"}, "not in data/artifact_types.yaml"),
    ({"type": "model", "url": "https://huggingface.co/datasets/a/b"}, "is a dataset, not a model"),
    ({"type": "repo", "url": "https://gitlab.example.org/a/b"}, "not a URL that type 'repo'"),
    ({"type": "homepage", "url": "https://acme-ai.example.org/cloud/"}, "listed twice"),
])
def test_artifact_that_does_not_fit_the_shared_list_fails(tree, artifact, message):
    edit(tree, CLOUD, artifacts=[*artifacts(tree, CLOUD), artifact])
    assert message in only_error(tree)


@pytest.mark.parametrize("url_format, url", [
    ("https://registry.example.org/servers/{server_id}", "https://registry.example.org/servers/a"),
    ("https://{name}.apps.example.org/", "https://acme.apps.example.org/"),
    ("https://{name}.apps.example.org", "https://acme.apps.example.org"),
])
def test_a_new_type_needs_only_a_list_entry(tree, url_format, url):
    path = tree / "data" / "artifact_types.yaml"
    doc = yaml.safe_load(path.read_text())
    doc["types"].append({"artifact_type": "mcp_server", "name": "MCP server", "description": "x",
                         "sources": [{"artifact_source": "example_registry",
                                      "url_format": url_format}]})
    path.write_text(yaml.safe_dump(doc))
    edit(tree, CLOUD, artifacts=[{"type": "mcp_server", "url": url}])
    assert data_format.run(tree) == ([], [])
    edit(tree, CLOUD, artifacts=[{"type": "repo", "url": url}])
    assert "is a mcp_server, not a repo" in only_error(tree)


def test_a_product_without_an_artifact_fails(tree):
    edit(tree, CLOUD, artifacts=None)
    assert "no artifact" in only_error(tree)


def test_a_listed_exception_without_an_artifact_is_a_warning(tree, monkeypatch):
    monkeypatch.setattr(data_format, "NO_ARTIFACT", frozenset({"acme-cloud"}))
    assert "NO_ARTIFACT" in only_error(tree)  # it still has one, so the exception is out of date
    edit(tree, CLOUD, artifacts=None)
    errors, warnings = data_format.run(tree)
    assert errors == [] and len(warnings) == 1 and "no artifact" in warnings[0]


def test_an_account_link_is_a_warning(tree):
    edit(tree, CLOUD, artifacts=[{"type": "repo", "url": "https://github.com/example-acme"}])
    errors, warnings = data_format.run(tree)
    assert errors == [] and len(warnings) == 1 and "names no repo" in warnings[0]


def test_main_product_has_to_list_the_artifact(tree):
    shared = {"type": "repo", "url": "https://github.com/example-birch/alder"}
    edit(tree, TOOLS, artifacts=[shared | {"main_product": "relay-server"}])
    errors, _ = data_format.run(tree)
    assert any("doesn't list it" in e for e in errors)
    assert any("different values for main_product" in e for e in errors)


def test_main_product_on_an_unshared_artifact_fails(tree):
    entry = artifacts(tree, CLOUD)[0] | {"main_product": "acme-cloud"}
    edit(tree, CLOUD, artifacts=[entry])
    assert "no other product lists it" in only_error(tree)


@pytest.mark.parametrize("url", [
    "https://huggingface.co/example-birch/Alder-3-70B",
    "https://github.com/example-birch/alder",
])
def test_main_model_outside_the_product_fails(tree, url):
    edit(tree, ALDER, main_model=url)
    assert "isn't one of the product's own model artifacts" in only_error(tree)


# --- scores and overrides --------------------------------------------------------------------


def test_missing_scores_have_to_be_declared(tree):
    (tree / "sources/scores/acme-cloud.yaml").unlink()
    assert "no score file" in only_error(tree)


def test_unscored_product_with_scores_fails(tree):
    edit(tree, CLOUD, unscored=True)
    assert "marked unscored" in only_error(tree)


@pytest.mark.parametrize("changes, message", [
    ({"reason": None}, "'reason' is a required property"),
    ({"review_date": None}, "'review_date' is a required property"),
    ({"review_date": "2026-12-01"}, "after decided_on"),
    ({"score": 0}, "start at 1"),
    ({"axis": "popularity"}, "isn't one of"),
])
def test_incomplete_override_fails(tree, changes, message):
    edit(tree, OVERRIDE, **changes)
    assert any(message in e for e in data_format.run(tree)[0])


def test_openness_override_needs_its_class(tree):
    edit(tree, OVERRIDE, axis="openness")
    (tree / "data" / OVERRIDE).rename(tree / "data/overrides/acme-cloud-openness.yaml")
    assert "needs its class" in only_error(tree)


def test_overdue_review_is_a_warning(tree):
    edit(tree, OVERRIDE, decided_on="2020-01-01", review_date="2020-06-01")
    errors, warnings = data_format.run(tree)
    assert errors == [] and len(warnings) == 1 and "due for review" in warnings[0]


# --- files -----------------------------------------------------------------------------------


def test_file_in_the_wrong_folder_fails(tree):
    target = tree / "data/products/z"
    target.mkdir()
    (tree / "data" / CLOUD).rename(target / "acme-cloud.yaml")
    assert "belongs at data/products/a/acme-cloud.yaml" in only_error(tree)


def test_file_that_would_be_skipped_fails(tree):
    (tree / "data/products/z").mkdir()
    (tree / "data/products/z/zinc.yml").write_text("name: zinc\n")
    assert "only .yaml files are read" in only_error(tree)


def test_empty_type_list_fails(tree):
    (tree / "data/artifact_types.yaml").write_text("")
    assert "data/artifact_types.yaml" in only_error(tree)


def test_unknown_field_fails(tree):
    edit(tree, CLOUD, organisation="acme-ai")
    errors, _ = data_format.run(tree)
    assert any("'organisation' was unexpected" in e for e in errors)
